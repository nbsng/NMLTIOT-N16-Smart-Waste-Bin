# Chức năng 12 — Phân tích và dự đoán bằng Python

Luồng dữ liệu đi từ ThingSpeak field3 đến Python, rồi qua HTTP request của Node-RED để đưa lên Dashboard. Python dùng Pandas làm sạch lịch sử độ đầy, LinearRegression để tính xu hướng và IsolationForest để đánh dấu mẫu bất thường tiềm năng.


## Demo nhanh với dữ liệu mô phỏng

Dừng dịch vụ Python đang chạy bằng Ctrl+C rồi chạy một trong ba lệnh dưới đây trong thư mục repo.

| Kịch bản | Lệnh |
|---|---|
| Tăng đều | `.\.venv\Scripts\python.exe analytics\service.py --demo` |
| Đứng yên | `.\.venv\Scripts\python.exe analytics\service.py --demo --scenario flat` |
| Có điểm bất thường | `.\.venv\Scripts\python.exe analytics\service.py --demo --scenario anomaly` |

Flow Node-RED vẫn gọi cổng 5001. Mở Dashboard, bấm Cập nhật. Nhãn **Dữ liệu mô phỏng** sẽ xuất hiện khi dịch vụ trả về nguồn `demo`.

Kịch bản tăng đều có 41 mẫu cách nhau một phút, độ đầy từ 20% lên 60%. Mô hình dự kiến tính được tốc độ 60 điểm phần trăm/giờ và thời gian đến đầy khoảng 40 phút. Kịch bản đứng yên giữ 40%; kịch bản bất thường thêm một mẫu 85% giữa chuỗi tăng đều.

Các mẫu được tạo trong bộ nhớ và dùng cùng pipeline phân tích với chế độ cloud. Mỗi lần tạo lại kịch bản, timestamp được đặt tương đối theo hiện tại. Đây là kiểm thử bằng dữ liệu tổng hợp; chất lượng trên dữ liệu thùng thật cần được đánh giá riêng.

Khi trở về dữ liệu thật, dừng Python và chạy `.\.venv\Scripts\python.exe analytics\service.py` với Channel ID và Read API Key đã cấu hình.


## 1. Cài thư viện

Mở PowerShell trong thư mục repo, dùng Python 3.12.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r analytics\requirements.txt
```

Nếu `py` chưa tìm thấy Python, thay `py -3.12` bằng đường dẫn đầy đủ đến Python 3.12 trên máy.

## 2. Chạy Python

Trong cùng cửa sổ, nhập thông tin kênh đang nhận dữ liệu từ thùng.

```powershell
$env:THINGSPEAK_CHANNEL_ID = Read-Host "ThingSpeak Channel ID"
$env:THINGSPEAK_READ_API_KEY = Read-Host "Read API Key, Enter neu kenh public"
.\.venv\Scripts\python.exe analytics\service.py
```

Giữ cửa sổ này mở. Các biến môi trường được đặt cho riêng tiến trình Python và cửa sổ này.

- [Kiểm tra dịch vụ](http://127.0.0.1:5001/health)
- [Xem kết quả JSON](http://127.0.0.1:5001/predict?hours=24)

## 3. Import vào Node-RED

`flows.json` trong repo đã có tab `AI-DS Python`. Nếu đang chạy phiên bản cũ, vào Editor → Import → chọn `analytics/analytics-flow.json` → Import → Deploy.

Tệp import tham chiếu cấu hình Dashboard có sẵn của repo. Nếu page báo thiếu cấu hình, chọn Dashboard đang dùng trong node page `Phân tích & dự đoán`.

Mở [Dashboard phân tích](http://localhost:1880/dashboard/analytics). Flow tự gọi Python mỗi 60 giây. Bấm **Cập nhật** để xem lại kết quả ngay. Dịch vụ Python cache kết quả tối đa 15 giây. Node-RED gọi `GET http://127.0.0.1:5001/predict?hours=24`.

Dashboard hiển thị độ đầy và giờ đo gần nhất, thời điểm dự kiến đầy và số lần độ đầy thay đổi bất thường trong 24 giờ. Giờ hiển thị theo múi giờ Việt Nam. Các chỉ số kỹ thuật chỉ có trong kết quả JSON.

## 4. Cách tính để trình bày khi vấn đáp

### Làm sạch dữ liệu

Đọc tối đa 8.000 bản ghi trong khoảng đã chọn. Chuyển thời gian sang UTC và field3 sang số. Loại timestamp lỗi, giá trị ngoài 0–100%, NaN, vô cực và bản ghi ngoài khoảng thời gian. Nếu timestamp trùng, giữ bản ghi cuối.

Mức giảm từ 20 điểm phần trăm được xem là một ranh giới chu kỳ có thể do đổ rác hoặc thay đổi phép đo. Khoảng trống dữ liệu trên 30 phút cũng tạo ranh giới mới. Tập hồi quy dùng tối đa 60 phút cuối của chu kỳ mới nhất và loại các mẫu đã được đánh dấu bất thường.

### Dự đoán

Hồi quy tuyến tính khớp quan hệ độ đầy và thời gian. Nếu hệ số tăng là a điểm phần trăm/phút, tốc độ theo giờ trong kết quả JSON là 60 × a.

```text
Xu hướng độ đầy = a × thời gian + b
Thời gian còn lại từ lần đo cuối = (100 − độ đầy lần đo cuối) / a
Thời điểm đầy = thời điểm lần đo cuối + thời gian còn lại
```

Kết quả được neo theo lần đo gần nhất và giả định tốc độ tăng tiếp tục. Ví dụ độ đầy 50% và tốc độ 10 điểm phần trăm/giờ tương ứng khoảng 5 giờ từ lần đo đó đến đầy.

Các ngưỡng phục vụ demo được khai báo ở đầu `service.py`.

| Điều kiện | Giá trị mặc định |
|---|---|
| Dữ liệu hồi quy | Tối thiểu 5 mẫu trải dài 5 phút |
| Dữ liệu mới | Lần đo gần nhất trong vòng 3 phút |
| Biên độ tăng | Từ 2 điểm phần trăm và hệ số tăng dương rõ |
| Mức độ khớp | R² từ 0,6 |
| Khoảng dự đoán | Trong vòng 12 giờ |

Khi đủ mẫu hồi quy, tốc độ tăng và các chỉ số mô hình vẫn có trong kết quả JSON nếu mẫu mới nhất bị đánh dấu bất thường. Khi đó hệ thống tạm dừng dự đoán thời điểm đầy. R² đo mức độ khớp với tập dữ liệu đang dùng. Khi có từ 10 mẫu, một mô hình riêng học 80% mẫu đầu theo thời gian và dự đoán phần còn lại để tính MAE, đơn vị điểm phần trăm. Mô hình xuất dự đoán được khớp trên toàn bộ tập huấn luyện hợp lệ.

### Bất thường

Isolation Forest dùng chênh lệch độ đầy, tốc độ biến thiên và độ lệch trung vị trượt 5 mẫu trong cùng chu kỳ. Cần tối thiểu 20 mẫu đặc trưng hợp lệ. Một lần bất thường được tính khi vừa bị mô hình đánh dấu, vừa có chênh lệch so với mẫu trước từ 10 điểm phần trăm. Độ lệch trung vị vẫn là đặc trưng đầu vào; mẫu giữ nguyên ở mức mới được giữ lại cho hồi quy.

Các lần giảm mạnh tại ranh giới chu kỳ được ghi riêng. Điểm bất thường cần được đối chiếu với tình huống sử dụng, vì việc thêm nhiều rác cũng có thể tạo bước tăng lớn.

## 5. Demo bằng Wokwi

Chạy Wokwi, Mosquitto, ngrok và Node-RED. Xác nhận ThingSpeak có bản ghi mới. Bấm cảm biến siêu âm bên trái, thay đổi theo bảng và giữ mỗi mức khoảng 2 phút.

| Khoảng cách | Độ đầy |
|---|---|
| 30 cm | 0% |
| 27,5 cm | 10% |
| 25 cm | 20% |
| 22,5 cm | 30% |
| 20 cm | 40% |
| 17,5 cm | 50% |

Sau khi có đủ dữ liệu và xu hướng rõ, bấm Cập nhật phân tích để xem tốc độ tăng và thời điểm đầy.

- Giữ nguyên khoảng cách để thử xu hướng đứng yên.
- Đổi từ 10 cm lên 30 cm để tạo giảm độ đầy lớn và bắt đầu chu kỳ mới.
- Khi đã có đủ mẫu, giảm khoảng cách đột ngột để thử điểm tăng mạnh.
- Dừng Wokwi hơn 3 phút để thử dữ liệu cũ.

Nếu lịch sử gần đây có nhiều mẫu 0% hoặc đứng yên, cần thu thập thêm dữ liệu tăng trước khi mô hình khớp đủ tốt.

## 6. Kiểm thử mã

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s analytics -v
```

Bộ kiểm thử dùng dữ liệu tổng hợp trong bộ nhớ để kiểm tra tăng đều, đứng yên, giảm dần, dữ liệu cũ, đã đầy, đổ rác, timestamp lỗi/trùng/tương lai và mẫu tăng đột ngột.

## 7. Xử lý lỗi và giới hạn

- Không kết nối được Python → kiểm tra cửa sổ `service.py` và `/health`.
- HTTP 502 → kiểm tra ThingSpeak Channel ID, Read API Key, Internet và field3.
- Chưa đủ dữ liệu → cần từ 5 mẫu qua 5 phút trong chu kỳ gần nhất.
- Dữ liệu cũ → kiểm tra Wokwi gửi MQTT và Node-RED ghi ThingSpeak.
- Chưa có thời điểm đầy → kiểm tra xu hướng tăng, số mẫu và R² trong [kết quả JSON](http://127.0.0.1:5001/predict?hours=24).
- Chưa chạy Isolation Forest → cần thêm mẫu đặc trưng hợp lệ.

Bản triển khai cần được đánh giá thêm trên dữ liệu thu gom thực tế dài hạn. Nhóm có thể điều chỉnh ngưỡng sau khi đo chất lượng dự đoán trên dữ liệu thực.

## Tài liệu tham khảo

- [Pandas datetime](https://pandas.pydata.org/docs/reference/api/pandas.to_datetime.html)
- [LinearRegression](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.LinearRegression.html)
- [IsolationForest](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.IsolationForest.html)
- [ThingSpeak Read Data](https://www.mathworks.com/help/thingspeak/readdata.html)
