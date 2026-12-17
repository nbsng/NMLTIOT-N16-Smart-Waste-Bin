# Smart Waste Bin — Hướng dẫn chạy hệ thống (Windows PowerShell)

Tài liệu cầm tay ghi rõ **từng lệnh và thao tác** để khởi chạy đầy đủ hệ thống: **Mosquitto Broker → ngrok TCP Tunnel → Node-RED → ThingSpeak → Wokwi ESP32**.

> Xem thêm sơ đồ luồng dữ liệu tại [DATA_FLOW.md](./DATA_FLOW.md).

---

## Tóm tắt nhanh thứ tự chạy (mỗi lần demo)

1. Đảm bảo **Mosquitto** đang chạy ở cổng `1883`.
2. Mở terminal 1 chạy **`ngrok tcp 1883`** → lấy `host` và `port`.
3. Cấu hình .env một lần theo bước 3.
4. Mở terminal 2 ở thư mục dự án và chạy `npm start`.
5. Cập nhật `MQTT_SERVER` & `MQTT_PORT` trên **Wokwi** → bấm **Start Simulation**.

---

## Bước 1: Chạy Mosquitto Broker (MQTT :1883)

### Cách A — Dùng Windows Service mặc định (Khuyên dùng khi chạy với ngrok)
Mosquitto đã cài tại `C:\Program Files\mosquitto\` và chạy sẵn dưới dạng service ở `127.0.0.1:1883`.

Kiểm tra trạng thái:
```powershell
Get-Service mosquitto
Get-NetTCPConnection -LocalPort 1883
```
Nếu thấy `Status: Running` và `Listen` ở cổng `1883` là **đã sẵn sàng**.  
Nếu đang `Stopped`, mở **PowerShell quyền Admin** và chạy:
```powershell
Start-Service mosquitto
```

### Cách B — Chạy thủ công bằng file `mosquitto.conf` của repo
*(Dùng khi muốn mở `0.0.0.0:1883` cho ESP32 thật trong mạng LAN hoặc lưu dữ liệu vào `../mosquitto_data/`)*
1. Tắt service mặc định (PowerShell Admin):
   ```powershell
   Stop-Service mosquitto
   ```
2. Tại thư mục repo, chạy:
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto.exe" -c .\mosquitto.conf -v
   ```

### (Tuỳ chọn) Test nhanh Mosquitto bằng PowerShell
- **Cửa sổ 1 (nghe tất cả topic `smartbin/#`):**
  ```powershell
  & "C:\Program Files\mosquitto\mosquitto_sub.exe" -h 127.0.0.1 -p 1883 -t "smartbin/#" -v
  ```
- **Cửa sổ 2 (gửi thử JSON — dùng pipe `-s` để PowerShell không làm mất dấu `"`):**
  ```powershell
  '{"person":true,"lid":true}' | & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "smartbin/telemetry/state" -s
  '{"temp":31.5,"hum":65,"fill":72,"gas":850}' | & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -t "smartbin/telemetry/metrics" -s
  ```

---

## Bước 2: Mở Tunnel cho Wokwi (`ngrok tcp 1883`)

Wokwi chạy trên cloud nên cần tunnel TCP trỏ vào `localhost:1883` trên máy bạn.

### Dùng ngrok
1. (Chỉ làm lần đầu) Cài ngrok và gắn authtoken:
   ```powershell
   winget install Ngrok.Ngrok
   ngrok config add-authtoken <AUTHTOKEN_CUA_BAN>
   ```
2. Mở **TCP tunnel** (bắt buộc là `tcp`, **KHÔNG** dùng `http`):
   ```powershell
   ngrok tcp 1883
   ```
3. Tìm dòng **Forwarding** trên màn hình ngrok:
   ```text
   Forwarding    tcp://0.tcp.ap.ngrok.io:12345 -> localhost:1883
                       ▲                 ▲
                 MQTT_SERVER         MQTT_PORT
   ```
   - `MQTT_SERVER` = `0.tcp.ap.ngrok.io`
   - `MQTT_PORT` = `12345` *(5 chữ số sau dấu `:`, **không phải `1883`**)*

> **Lưu ý:** Giữ nguyên cửa sổ terminal này khi đang chạy. Mỗi lần tắt bật lại `ngrok tcp 1883` bản free, cặp `host:port` sẽ đổi mới → cần cập nhật lại trên Wokwi.

### Phương án dự phòng miễn phí (nếu ngrok yêu cầu thêm thẻ để mở TCP)
Chạy lệnh **Pinggy TCP** trên PowerShell (không cần cài thêm app hay thẻ):
```powershell
ssh -p 443 -R0:localhost:1883 tcp@a.pinggy.io
```
Lấy `host` và `port` từ dòng `tcp://<host>:<port>` mà Pinggy trả về rồi điền vào Wokwi giống hệt ngrok.

---

## Bước 3: Chạy Node-RED & mở Dashboard

Cài thư viện lần đầu bằng `npm ci` trong thư mục dự án.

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

Mở [Chatbot](http://localhost:1880/dashboard/chatbot-gemini) để kiểm tra.

Sau khi log hiện `Started flows` và `Connected to broker: smart_subscriber@mqtt://localhost:1883`:
- **Node-RED Editor:** http://127.0.0.1:1880/
- **Dashboard 2.0 (Trang chủ):** http://127.0.0.1:1880/dashboard/home
- **Dashboard 2.0 (Biểu đồ lịch sử):** http://127.0.0.1:1880/dashboard/chart
- **Dashboard 2.0 (Đăng nhập & Quản trị):** http://127.0.0.1:1880/dashboard/account

> **Lưu ý:**
> - **Không cần đổi** cấu hình MQTT broker trong Node-RED (giữ nguyên `localhost:1883`).
> - Nếu lần đầu mở Editor thấy cảnh báo *"The flow credential file is encrypted..."*, chỉ cần bỏ qua rồi bấm **Deploy** là hết.

---

## Bước 4: Cấu hình ThingSpeak (lưu & xem biểu đồ lịch sử)

*(Chỉ cần làm 1 lần cho tới khi đổi Channel)*

### 4.1. Trên [thingspeak.com](https://thingspeak.com)
1. Vào **Channels → My Channels → New Channel**.
2. Tick bật đúng 4 field theo thứ tự:
   - **Field 1:** `temp` (Nhiệt độ, °C)
   - **Field 2:** `hum` (Độ ẩm, %)
   - **Field 3:** `fill` (Độ đầy, %)
   - **Field 4:** `gas` (Khí gas, ADC)
3. Bấm **Save Channel** → vào tab **API Keys** copy 3 mã: **Channel ID**, **Write API Key**, **Read API Key**.

### 4.2. Cấu hình ThingSpeak

Điền các biến ThingSpeak trong .env như bước 3 rồi khởi động lại Node-RED.

---

## Bước 5: Cấu hình & chạy ESP32 trên Wokwi

1. **WiFi:** Giữ SSID là `Wokwi-GUEST`, mật khẩu rỗng `""`.
2. **Cập nhật MQTT Broker** bằng `host` và `port` lấy ở **Bước 2**:
   ```cpp
   const char* MQTT_SERVER = "0.tcp.ap.ngrok.io"; // Thay bằng host từ ngrok/Pinggy
   const int   MQTT_PORT   = 12345;               // Thay bằng port từ ngrok/Pinggy
   ```
3. **Đảm bảo đúng các MQTT Topic:**
   - **ESP32 Publish:**
     - `smartbin/telemetry/metrics` → `{"temp": 29.5, "hum": 68.0, "fill": 45, "gas": 420}`
     - `smartbin/telemetry/state` → `{"person": false, "lid": false}` *(gửi định kỳ ≤ 5s/lần để Dashboard giữ trạng thái Connected)*
   - **ESP32 Subscribe (nhận lệnh từ Dashboard):**
     - `smartbin/cmd/lid` → `OPEN`, `AUTO_ON`, `AUTO_OFF`
     - `smartbin/cmd/alert_config` → JSON cấu hình ngưỡng & chuông
4. Bấm **Start Simulation** trên Wokwi → kiểm tra Serial Monitor báo `WiFi connected` & `MQTT connected` → kiểm tra số liệu nhảy trên Dashboard (`http://127.0.0.1:1880/dashboard`).

---

## Bước 6: Cấu hình Email cảnh báo (Gmail SMTP + App Password — Task 9)

*(Chỉ cần làm 1 lần; yêu cầu đã cài `node-red-node-email` trong `$HOME\.node-red`)*

1. Bật **Xác minh 2 bước (2-Step Verification)** cho tài khoản Google của bạn.
2. Mở [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) → tạo 1 **App Password** (16 ký tự).
3. Mở Node-RED Editor (`http://127.0.0.1:1880/`) → chọn tab **`email-alert`**:
   - Nhấp đúp node **`gmail-smtp-email`**:
     - **To:** **Để trống hoàn toàn** *(bắt buộc để trống để node nhận danh sách email động từ `msg.to` của Supabase / `defaultRecipients`)*
     - **Server:** `smtp.gmail.com`
     - **Port:** `465`
     - **Use secure connection:** **Tick chọn** *(SSL/TLS)*
     - **Userid:** địa chỉ Gmail của bạn (`tenban@gmail.com`)
     - **Password:** App Password 16 ký tự *(viết liền không dấu cách)* → bấm **Done**.
   - Nhấp đúp node **`email-settings (Gmail)`**:
     - Đổi `senderEmail` thành địa chỉ Gmail của bạn.
     - Đổi `defaultRecipients` thành email nhận cảnh báo mặc định.
     - *(Khi demo có thể giảm `cooldownSeconds` từ `300` xuống `30` để test nhanh)* → bấm **Done**.
4. Bấm **Deploy**. Khi thùng gần đầy/đầy hoặc khí gas vượt ngưỡng, Node-RED sẽ tự gửi email cảnh báo (có chống spam theo `cooldownSeconds`).

---

## Bước 7: Cấu hình Đăng nhập & Phân quyền (Supabase — Task 11)

*(Chỉ cần làm 1 lần)*

1. Vào [supabase.com](https://supabase.com) → tạo hoặc mở Project của bạn.
2. Vào **SQL Editor → New query** → copy toàn bộ nội dung file `supabase_schema.sql` → bấm **Run** để tạo bảng `users` (bật RLS) và 2 tài khoản mẫu:
   - **`admin` / `admin123`** (quyền `admin`)
   - **`user` / `user123`** (quyền `user`)
3. Lấy 2 thông số trong **Project Settings**:
   - **Project URL (`https://xxxx.supabase.co`):** ở mục **Project Settings → Data API**
   - **`service_role` / `Secret key`:** ở mục **Project Settings → API Keys** (tab *Legacy anon, service_role API keys* hoặc *Secret key*)
4. Lưu URL, service role key và khóa ký JWT vào các biến `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `JWT_SECRET` trong .env rồi khởi động lại bằng `npm start`.
5. Mở **`http://127.0.0.1:1880/dashboard/account`** để đăng nhập và quản lý tài khoản:
   - **`user`:** Xem Dashboard/Biểu đồ và bấm **Mở nắp thùng thủ công (`OPEN`)**.
   - **`admin`:** Toàn quyền, bao gồm bật/tắt **Tự động (`AUTO_ON/OFF`)**, cài đặt ngưỡng cảnh báo (`alert-configure-panel`), và tạo/khóa/xóa tài khoản + chọn email nhận cảnh báo (tự đồng bộ sang Task 9).

---

## Xử lý nhanh các lỗi hay gặp

| Lỗi / Hiện tượng | Nguyên nhân | Cách khắc phục |
| :--- | :--- | :--- |
| URL ngrok ra `https://...ngrok-free.dev` | Chạy nhầm `ngrok http` | Bấm `Ctrl+C`, chạy lại **`ngrok tcp 1883`** |
| Wokwi không nối được MQTT | Sai `MQTT_SERVER`/`MQTT_PORT` hoặc ngrok đã đổi port | Kiểm tra lại cửa sổ `ngrok tcp 1883` và cập nhật lại code Wokwi |
| Dashboard báo **Not connected** | Không nhận được `smartbin/telemetry/state` quá 15 giây | Kiểm tra Wokwi đang chạy và đang publish `smartbin/telemetry/state` |
| Node-RED báo `Failed to parse JSON string` khi test tay | PowerShell 5.1 làm mất dấu `"` khi dùng `-m` | Pipe JSON qua `-s` như hướng dẫn ở Bước 1 |
| Biểu đồ lịch sử trống | Thiếu dữ liệu hoặc sai kênh | Kiểm tra cấu hình ThingSpeak trong .env rồi khởi động lại Node-RED |
| Cảnh báo credentials khi mở Node-RED | `flows_cred.json` mã hóa bằng key máy khác | Bấm **Deploy** trong Editor để Node-RED tạo lại bằng key máy bạn |
| Gửi mail báo `Error: No recipients defined` (`EENVELOPE`) | Ô **`To`** trong node `gmail-smtp-email` bị điền chữ nên `msg.to` không ghi đè được | Mở node `gmail-smtp-email`, **xóa trắng ô `To`**, bấm **Done → Deploy** |
| Đăng nhập báo `Lỗi máy chủ: fetch is not defined` | Sandbox Function node của Node-RED không expose global `fetch` | Đã khắc phục trong `flows.json` bằng module `https` của Node.js; hãy khởi động lại Node-RED |
