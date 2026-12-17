# Smart Waste Bin — Hướng dẫn Deploy & Vận hành (Mosquitto + ngrok + Node-RED + Wokwi)

Tài liệu hướng dẫn triển khai và vận hành toàn bộ hệ thống giám sát thùng rác thông minh, kết hợp **telemetry real-time qua MQTT**, **theo dõi trạng thái kết nối toàn cục (`global.smartbin_connected`)**, và **truy vấn lịch sử theo khoảng thời gian từ ThingSpeak** trên **Node-RED Dashboard 2.0**, cùng **chatbot Gemini** để hỏi trạng thái và lịch sử cảm biến.


## Chạy thử trên máy khác từ nhánh main

### 1. Lấy mã nguồn và cài thư viện

Máy cần Node.js và npm, Node-RED, Mosquitto và ngrok. Flow được kiểm thử với Node-RED 5.0.9 và Dashboard 2.0 phiên bản 1.36.0.

```powershell
git clone --branch main https://github.com/nbsng/NMLTIOT-N16-Smart-Waste-Bin.git
cd NMLTIOT-N16-Smart-Waste-Bin
npm install -g node-red@5.0.9
npm ci
```

Nếu đã clone repo, dùng `git fetch origin` rồi `git switch main` và chạy `npm ci`.

### 2. Chuẩn bị ThingSpeak và Gemini

Tạo một channel ThingSpeak với bốn field theo đúng thứ tự.

| Field | Dữ liệu | Đơn vị |
|---|---|---|
| 1 | Nhiệt độ | °C |
| 2 | Độ ẩm | % |
| 3 | Độ đầy | % |
| 4 | Khí gas | ADC |

Lấy Channel ID cùng Write API Key và Read API Key ở tab API Keys. Mỗi người có thể tạo kênh riêng để kiểm tra dữ liệu do máy mình gửi. Nếu dùng chung một kênh, các bản ghi từ hai máy sẽ được lưu cùng nhau.

Tạo key trong Google AI Studio và kiểm tra project có hạn mức Free Tier cho model `gemini-3.5-flash-lite`. Một số project yêu cầu xác minh. Dữ liệu gửi gồm câu hỏi, trạng thái MQTT và thống kê cảm biến từ ThingSpeak. [Google AI Studio](https://aistudio.google.com/apikey) · [Gemini Free Tier](https://ai.google.dev/gemini-api/docs/pricing)

### 3. Khởi động Mosquitto và ngrok

Trong PowerShell thứ nhất, kiểm tra broker.

```powershell
Test-NetConnection 127.0.0.1 -Port 1883 -InformationLevel Quiet
```

Nếu trả về `False`, chạy Mosquitto và giữ cửa sổ mở.

```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -v
```

Trong PowerShell thứ hai, mở đường hầm và giữ cửa sổ mở.

```powershell
ngrok tcp 127.0.0.1:1883
```

Nếu ngrok chưa có trong PATH, dùng đường dẫn đầy đủ đến `ngrok.exe`. Đăng ký authtoken trên máy trước lần chạy đầu. Tài khoản ngrok Free cần xác minh thẻ để dùng TCP endpoints. [Điều kiện ngrok TCP](https://ngrok.com/docs/gateway/endpoints/tcp)

### 4. Khởi động Node-RED cùng cấu hình riêng

Lần đầu chạy trong thư mục dự án, tạo file cấu hình cá nhân nếu chưa có.

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Điền giá trị sau dấu bằng, lưu file rồi đóng Notepad.

- `GEMINI_API_KEY` dùng cho chatbot. Để nguyên `GEMINI_MODEL` nếu dùng model mặc định.
- `THINGSPEAK_CHANNEL_ID`, `THINGSPEAK_READ_API_KEY` và `THINGSPEAK_WRITE_API_KEY` dùng cho lịch sử, biểu đồ và ghi số đo. Kênh công khai có thể bỏ trống khóa đọc.
- `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` và `JWT_SECRET` dùng cho đăng nhập và quản trị. Tạo JWT_SECRET riêng một lần bằng `node -e "console.log(require('crypto').randomBytes(32).toString('hex'))"` rồi lưu kết quả vào .env.

Mỗi lần khởi động, chạy trong thư mục dự án.

```powershell
npm start
```

Lệnh này tự nạp .env vào tiến trình Node-RED và chạy flows.json của dự án. Biến đã đặt trong PowerShell được ưu tiên. Khi sửa .env, dừng bằng Ctrl+C rồi chạy lại npm start. Giữ .env trên máy cá nhân. Python chạy ở cửa sổ khác vẫn dùng cấu hình trong analytics/README.md.

- [Node-RED Editor](http://localhost:1880/)
- [Trang chủ](http://localhost:1880/dashboard/home)
- [Lịch sử cảm biến](http://localhost:1880/dashboard/chart)
- [Chatbot Gemini](http://localhost:1880/dashboard/chatbot-gemini)

Trong chatbot, nhấn Enter để gửi hoặc Shift+Enter để xuống dòng. Chọn 1, 6 hoặc 24 giờ để thay đổi khoảng lịch sử.

Node-RED kết nối broker `localhost:1883`. Mỗi người dùng ngrok trên máy mình và giữ các topic `smartbin/...` khớp với firmware.

### 5. Chạy bản Wokwi của mình

Firmware, sơ đồ và thư viện nằm trong thư mục `wokwi/`. Mở project gốc rồi lưu thành bản sao, hoặc tạo project ESP32 mới và thay nội dung ba tệp `sketch.ino`, `diagram.json`, `libraries.txt` bằng bản trong repo. [Project Wokwi của nhóm](https://wokwi.com/projects/481317931596069889)

Trong `sketch.ino`, thay `YOUR_NGROK_HOST` và port `12345` bằng host và port trên dòng Forwarding của máy mình.

```cpp
const char* MQTT_BROKER = "YOUR_NGROK_HOST";
const int   MQTT_PORT  = 12345;
```

Ví dụ `tcp://0.tcp.ap.ngrok.io:19040` tương ứng host `0.tcp.ap.ngrok.io`, port `19040`. Giữ Node-RED ở `localhost:1883` rồi chạy mô phỏng.

### 6. Kiểm thử

| Thao tác | Kết quả cần thấy |
|---|---|
| Chạy Wokwi, chờ khoảng 30 giây | Dashboard báo kết nối và có bốn số đo |
| Đặt cảm biến siêu âm bên trái ở 8 cm | Ô độ đầy lên khoảng 88% sau chu kỳ gửi số đo |
| Đặt cảm biến bên phải ở 50 cm, bấm Mở nắp trên web | Servo trong Wokwi mở rồi đóng sau khoảng 10 giây |
| Bật cảnh báo đầy ngưỡng 80%, bật/tắt còi và bấm Áp dụng | Còi trong Wokwi thay đổi theo cấu hình |
| Chạy vài phút, xem Private View của ThingSpeak | Có điểm dữ liệu mới |
| Chọn metric, khoảng thời gian rồi bấm Áp dụng ở trang biểu đồ | Lịch sử cảm biến và thống kê hiển thị |
| Hỏi chatbot “Độ ẩm hiện tại là bao nhiêu?” | Trả lời dựa trên số đo MQTT mới nhất |
| Chọn 1 giờ, hỏi chatbot về độ đầy trung bình và số mẫu | Trả lời dựa trên thống kê ThingSpeak |
| Dừng Wokwi hơn 15 giây | Dashboard báo mất kết nối |

Metrics gửi mỗi 15 giây là trung bình các mẫu trong chu kỳ. Chatbot xử lý từng câu hỏi độc lập, sử dụng lịch sử của khoảng đã chọn. Nhật ký sự kiện nắp và cảnh báo cần có phần lưu trữ riêng để truy vấn. Thời gian do model diễn giải cần đối chiếu với múi giờ Việt Nam khi demo. Biểu đồ hiện tải lịch sử khi bấm Áp dụng.

Nếu Gemini báo HTTP 429, kiểm tra hạn mức project trong AI Studio. Nếu thùng không có dữ liệu mới, kiểm tra host/port ngrok và nghe bản tin MQTT bằng `mosquitto_sub -h localhost -t "smartbin/telemetry/#" -v`.

### Cấu hình máy cá nhân khi dùng Git

API key và authtoken được nhập trên từng máy. `flows_cred.json`, file `.env`, cấu hình và trạng thái runtime được `.gitignore` loại khỏi các commit mới. Khóa từng có trong các commit cũ vẫn tồn tại trong lịch sử Git; chủ khóa có thể thu hồi và tạo khóa thay thế khi cần.


## Chức năng 12 — Python AI/DS

Phân tích lịch sử độ đầy từ ThingSpeak bằng Pandas và Scikit-learn, tính tốc độ tăng, dự đoán thời điểm đầy và đánh dấu bất thường bằng Isolation Forest. Kết quả hiển thị tại `/dashboard/analytics`. Dịch vụ Python chạy ở cổng 5001.

Xem [hướng dẫn triển khai, demo và giải thích mô hình](analytics/README.md). Nếu đang dùng Node-RED phiên bản cũ, import thêm `analytics/analytics-flow.json` sau khi chạy dịch vụ Python.

---

## 1. Kiến trúc tổng quan

```text
[ESP32 / Wokwi Simulation]
   │  MQTT Publish (TCP qua ngrok host:port)
   │  - smartbin/telemetry/metrics  (temp, hum, fill, gas)
   │  - smartbin/telemetry/state    (person, lid)
   ▼
[ngrok TCP Tunnel]  ──(chuyển tiếp TCP)──►  [Local Mosquitto Broker :1883]
                                                    │
                                            MQTT Subscribe
                                                    │
                                                    ▼
                                      [Node-RED Server & Dashboard 2.0]
                                        ├── Healthcheck (tick 5s + 3-strike)
                                        │     └── global.smartbin_connected
                                        ├── Dashboard số đo cảm biến
                                        └── History Fetcher (Áp dụng) ──► [ThingSpeak Read API]
                                                                          (field1..field4)
```

---

## 2. Prerequisites (Yêu cầu trước khi chạy)

* **Eclipse Mosquitto** (cài trên máy local chạy broker, ví dụ Windows hoặc Linux).
* **ngrok** (đã đăng ký tài khoản và cấu hình `authtoken` để mở TCP tunnel).
* **Node-RED** kèm **Node-RED Dashboard 2.0** (`@flowfuse/node-red-dashboard`).
* **Tài khoản ThingSpeak** có Channel đã cấu hình các field:
  * `field1`: Nhiệt độ (`temp`, °C)
  * `field2`: Độ ẩm (`hum`, %)
  * `field3`: Độ đầy thùng rác (`fill`, %)
  * `field4`: Nồng độ khí gas (`gas`, ADC)
* **Wokwi** (trình giả lập ESP32 trên web hoặc VS Code extension) để chạy firmware gửi MQTT.

---

## 3. Bước 1 — Cấu hình và khởi chạy Mosquitto Broker

### 3.1. Tạo file cấu hình `mosquitto.conf`
Tạo file cấu hình (ví dụ `C:\Program Files\mosquitto\smartbin.conf` hoặc `./mosquitto.conf`):

```conf
listener 1883 0.0.0.0
allow_anonymous true
persistence true
persistence_location ./mosquitto_data/
log_dest stdout
log_type error
log_type warning
log_type notice
log_type information
```

> **Ghi chú bảo mật:** Nếu dùng cho môi trường mở hoặc muốn xác thực, hãy đặt `allow_anonymous false` và tạo file `password_file` bằng `mosquitto_passwd`.

### 3.2. Khởi chạy Mosquitto
Mở terminal/command prompt và chạy:

```bash
mosquitto -c ./mosquitto.conf -v
```

### 3.3. Kiểm tra broker hoạt động
Mở thêm một terminal khác và test publish/subscribe local:

```bash
# Terminal test subscribe
mosquitto_sub -h 127.0.0.1 -p 1883 -t "smartbin/#" -v

# Terminal test publish
mosquitto_pub -h 127.0.0.1 -p 1883 -t "smartbin/telemetry/state" -m '{"person":true,"lid":false}'
```

Nếu `mosquitto_sub` nhận được message ngay lập tức nghĩa là broker local đã sẵn sàng trên cổng `1883`.

---

## 4. Bước 2 — Mở cổng bằng ngrok TCP Tunnel

Vì ESP32 trên Wokwi chạy trên cloud và cần kết nối tới Mosquitto ở máy local của bạn, hãy mở **TCP tunnel** trỏ tới cổng `1883`:

```bash
ngrok tcp 1883
```

Sau khi chạy, ngrok sẽ hiển thị dòng địa chỉ dạng:

```text
Forwarding    tcp://0.tcp.ap.ngrok.io:12345 -> localhost:1883
```

Trong đó:
* **MQTT Host / Server:** `0.tcp.ap.ngrok.io` *(host thực tế sẽ thay đổi mỗi lần khởi động lại nếu dùng free tier)*
* **MQTT Port:** `12345` *(port thực tế do ngrok cấp)*

> **Lưu ý:** Mỗi khi tắt và mở lại `ngrok tcp 1883`, cặp `host:port` mới có thể thay đổi. Cập nhật host/port trên **Wokwi** nếu đổi. Khi Node-RED cùng máy Mosquitto, giữ broker **localhost:1883**.

---

## 5. Bước 3 — Cập nhật code trên Wokwi trỏ về ngrok

Mở dự án trên **Wokwi** (file `sketch.ino` / `main.cpp` và phần cấu hình WiFi/MQTT):

1. **Cấu hình WiFi:** Đảm bảo Wokwi kết nối được mạng ảo (`Wokwi-GUEST`, không mật khẩu).
2. **Cập nhật địa chỉ MQTT Broker theo ngrok:**

```cpp
const char* MQTT_BROKER = "0.tcp.ap.ngrok.io"; // Thay bằng host từ ngrok
const int   MQTT_PORT   = 12345;              // Thay bằng port TCP từ ngrok
```

3. **Kiểm tra topic publish từ ESP32:**
   * **Metrics (real-time):** `smartbin/telemetry/metrics`
     Payload ví dụ:
     ```json
     {"temp": 29.5, "hum": 68.0, "fill": 45, "gas": 420}
     ```
   * **State (healthcheck 5s):** `smartbin/telemetry/state`
     Payload ví dụ:
     ```json
     {"person": false, "lid": false}
     ```

4. **Chạy mô phỏng trên Wokwi** và quan sát Serial Monitor để xác nhận:
   * Firmware in dòng `Metrics sent` mỗi khoảng 15 giây.
   * Dùng `mosquitto_sub` để xác nhận broker thực nhận `smartbin/telemetry/state` và `smartbin/telemetry/metrics`. Dòng log serial vẫn được in khi MQTT chưa gửi thành công.

---

## 6. Bước 4 — Cấu hình Node-RED & Dashboard 2.0

### 6.1. Cấu hình MQTT Broker Node trong Node-RED
1. Mở node **`mqtt in`** (hoặc cấu hình MQTT Broker):
   * **Server:** `localhost` khi Node-RED chạy cùng máy Mosquitto.
   * **Port:** `1883`.
2. Subscribe các topic:
   * `smartbin/telemetry/state` → qua **`json`** node → vào `function` kiểm tra kết nối (`global.smartbin_connected`).
   * `smartbin/telemetry/metrics` → qua **`json`** node → vào `ui-template` (để cập nhật dữ liệu real-time qua `msg.payload`).

### 6.2. Cấu hình Healthcheck (Tick 5s & 3-strike)
* Một node **`inject`** lặp lại mỗi **5 giây**, set `msg.health = "HEALTH_TICK"`, nối vào `function` healthcheck.
* `function` healthcheck cập nhật `global.smartbin_state_miss` và `global.smartbin_connected` (`miss < 3`), đồng thời gắn `msg.connected = connected` cho các message đi xuống `ui-template`.
* Chỉ giữ **duy nhất một** `function` node ghi `global.smartbin_connected` để tránh xung đột trạng thái.

### 6.3. Cấu hình nhánh ThingSpeak (chỉ gọi khi bấm "Áp dụng")
1. Nối **output** của `ui-template` vào **`function` tạo URL ThingSpeak** (`msg.payload` chứa `{ metric, field, range, start, end }`).
2. Đặt biến môi trường `THINGSPEAK_CHANNEL_ID` và `THINGSPEAK_READ_API_KEY` trước khi khởi động Node-RED.
3. Nối sang **`http request`** (`Method: GET`, `Return: a parsed JSON object`).
4. Nối sang **`function` chuẩn hóa feeds** → trả về `msg.chartMode = "history"`, `msg.metric`, và `msg.payload` là mảng `[{ ts, val }]` → nối vào **input** của `ui-template`.
5. **Không nối ngược** đầu ra sau `http request` quay lại đầu vào trigger request để tránh vòng lặp.

### 6.4. Cấu hình Layout & Kích thước trên Dashboard 2.0
* **`ui-group`:** Đặt **Width = 12** (chiếm trọn 12 cột).
* **`ui-template`:** Đặt **12 columns** và chiều cao `auto` (hoặc đủ số hàng, khoảng `12–14 rows`) để không bị cắt mất biểu đồ hoặc trục thời gian.

---

## 7. Bước 5 — Deploy & Kiểm thử end-to-end

1. Bấm **Deploy** trên Node-RED Editor.
2. Mở trang **Dashboard 2.0** trên trình duyệt.
3. **Kiểm tra kết nối:** Khi ESP32 trên Wokwi gửi `smartbin/telemetry/state` đều đặn, badge hiển thị **Đã kết nối**; khi dừng gửi trên Wokwi, sau ~15s (3 nhịp tick x 5s) trạng thái chuyển sang **Mất kết nối** và nút **Áp dụng** tự động khóa.
4. **Kiểm tra chuyển đổi Metric & Lịch sử ThingSpeak:**
   * Chọn tab thông số (**Độ đầy**, **Nhiệt độ**, **Độ ẩm**, **Khí gas**) và khoảng thời gian (`1h`, `6h`, `24h`, `7d`).
   * Bấm **Áp dụng** → kiểm tra biểu đồ vẽ đúng trục tung/trục hoành, thống kê (`Hiện tại`, `Trung bình`, `Cao nhất`, `Số bản ghi`) cập nhật. Bấm Áp dụng lần nữa để tải thêm các bản ghi mới.

---

## 8. Troubleshooting nhanh

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
| :--- | :--- | :--- |
| Wokwi không kết nối được MQTT | Sai `host`/`port` ngrok hoặc ngrok đã tắt/đổi phiên | Kiểm tra lại terminal `ngrok tcp 1883` và cập nhật lại `MQTT_BROKER`, `MQTT_PORT` trong Wokwi |
| Nhấn **Áp dụng** nhưng không có dữ liệu lịch sử | Sai `CHANNEL_ID` / `READ_API_KEY`, sai mapping `field1..field4`, hoặc khoảng thời gian chưa có bản ghi | Gắn `debug` node sau `http request` và sau `function` chuẩn hóa để kiểm tra `feeds` trả về từ ThingSpeak |
| Bị lặp request lịch sử | Dây nối bị vòng lặp hoặc `watch` trong template gọi `this.send()` khi nhận `msg` | Kiểm tra dây nối quanh `http request` và đảm bảo chỉ gọi `this.send()` bên trong `applyFetch()` |
| Biểu đồ bị cắt chiều dọc hoặc không co giãn | `ui-template` bị ép số hàng quá nhỏ hoặc `ui-group` hẹp | Đặt `ui-group` Width = `12` và tăng số hàng / để `auto` cho `ui-template` |

## 8. Bước 6 — Cấu hình Email cảnh báo (Brevo SMTP — Task 9)

Gói `node-red-node-email` đã có trong package.json và được cài bằng `npm ci`.

1. Đăng nhập [app.brevo.com](https://app.brevo.com):
   * Vào **SMTP & API → tab SMTP** → bấm **Generate a new SMTP key** để lấy **Login** và **SMTP Key**.
   * Vào **Senders, Domains & Dedicated IPs → Senders** để đảm bảo email dùng làm người gửi (`senderEmail`) đã được xác thực (**Verified**).
2. Mở Node-RED Editor (`http://127.0.0.1:1880/`) → chọn tab **`email-alert`**:
   * Nhấp đúp node **`brevo-smtp-email`**:
     * **Server:** `smtp-relay.brevo.com`
     * **Port:** `587`
     * **Use secure connection:** bỏ chọn *(dùng STARTTLS)*
     * **Userid:** dán **Login** từ Brevo SMTP
     * **Password:** dán **SMTP Key** từ Brevo → bấm **Done**.
   * Nhấp đúp node **`email-settings (Brevo)`**:
     * Đổi `senderEmail` thành email đã xác thực trên Brevo.
     * Đổi `defaultRecipients` thành email nhận cảnh báo mặc định.
     * *(Khi demo có thể giảm `cooldownSeconds` từ `300` xuống `30` và `globalMinIntervalSeconds` từ `60` xuống `15` để test nhanh)* → bấm **Done**.
3. Bấm **Deploy**. Khi thùng gần đầy/đầy hoặc khí gas vượt ngưỡng, Node-RED sẽ tự động gửi email cảnh báo cho **tất cả user** đã đăng ký trong Supabase (có chống spam đa tầng theo `cooldownSeconds`, `globalMinIntervalSeconds`, `maxEmailsPerHour` và hysteresis).

---

## 9. Bước 7 — Cấu hình Đăng nhập & Đăng ký (Supabase — Task 11)

1. Vào [supabase.com](https://supabase.com) → tạo hoặc mở Project của bạn.
2. Vào **SQL Editor → New query** → copy toàn bộ nội dung file [supabase_schema.sql](./supabase_schema.sql) → bấm **Run** để tạo bảng `users` (bật RLS, chỉ có 1 quyền duy nhất là `user`) và 1 tài khoản mẫu:
   * `user` / `user123` (quyền `user`)
3. Vào **Project Settings → API** copy 2 thông số:
   * **Project URL** (`https://xxxx.supabase.co`)
   * **`service_role` secret key**
4. Lưu URL, service role key và khóa ký JWT vào các biến `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `JWT_SECRET` trong `.env` rồi khởi động lại bằng `npm start`.
5. Mở bất kỳ trang Dashboard nào (ví dụ `http://127.0.0.1:1880/dashboard/home`):
   * Nếu chưa đăng nhập, hệ thống sẽ chỉ hiển thị **Form Đăng nhập** (chặn toàn bộ trang thông số cảm biến, biểu đồ và chatbot).
   * Bấm **Đăng ký ngay** ngay trong form để tạo tài khoản mới (không cần xác thực email); tài khoản mới tự động đăng nhập và được thêm vào danh sách nhận email cảnh báo.

---

## 10. Troubleshooting nhanh
