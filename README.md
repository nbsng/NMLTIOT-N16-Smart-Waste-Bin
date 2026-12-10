# Smart Waste Bin — Hướng dẫn Deploy & Vận hành (Mosquitto + ngrok + Node-RED + Wokwi)

Tài liệu hướng dẫn triển khai và vận hành toàn bộ hệ thống giám sát thùng rác thông minh, kết hợp **telemetry real-time qua MQTT**, **theo dõi trạng thái kết nối toàn cục (`global.smartbin_connected`)**, và **truy vấn lịch sử theo khoảng thời gian từ ThingSpeak** trên **Node-RED Dashboard 2.0**.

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
                                        ├── Real-time Chart (msg.payload)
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

> **Lưu ý:** Mỗi khi tắt và mở lại `ngrok tcp 1883`, cặp `host:port` mới có thể thay đổi. Cần cập nhật lại cả trên **Wokwi** và **Node-RED MQTT broker config** nếu đổi.

---

## 5. Bước 3 — Cập nhật code trên Wokwi trỏ về ngrok

Mở dự án trên **Wokwi** (file `sketch.ino` / `main.cpp` và phần cấu hình WiFi/MQTT):

1. **Cấu hình WiFi:** Đảm bảo Wokwi kết nối được mạng ảo (`Wokwi-GUEST`, không mật khẩu).
2. **Cập nhật địa chỉ MQTT Broker theo ngrok:**

```cpp
const char* MQTT_SERVER = "0.tcp.ap.ngrok.io"; // Thay bằng host từ ngrok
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
   * WiFi connected
   * MQTT connected tới `MQTT_SERVER:MQTT_PORT`
   * Đang publish định kỳ `smartbin/telemetry/state` và `smartbin/telemetry/metrics`.

---

## 6. Bước 4 — Cấu hình Node-RED & Dashboard 2.0

### 6.1. Cấu hình MQTT Broker Node trong Node-RED
1. Mở node **`mqtt in`** (hoặc cấu hình MQTT Broker):
   * **Server:** `0.tcp.ap.ngrok.io` (hoặc `127.0.0.1` nếu Node-RED chạy cùng máy local với Mosquitto).
   * **Port:** `12345` (hoặc `1883` nếu trỏ thẳng local).
2. Subscribe các topic:
   * `smartbin/telemetry/state` → qua **`json`** node → vào `function` kiểm tra kết nối (`global.smartbin_connected`).
   * `smartbin/telemetry/metrics` → qua **`json`** node → vào `ui-template` (để cập nhật dữ liệu real-time qua `msg.payload`).

### 6.2. Cấu hình Healthcheck (Tick 5s & 3-strike)
* Một node **`inject`** lặp lại mỗi **5 giây**, set `msg.health = "__HEALTH_TICK__"`, nối vào `function` healthcheck.
* `function` healthcheck cập nhật `global.smartbin_state_miss` và `global.smartbin_connected` (`miss < 3`), đồng thời gắn `msg.connected = connected` cho các message đi xuống `ui-template`.
* Chỉ giữ **duy nhất một** `function` node ghi `global.smartbin_connected` để tránh xung đột trạng thái.

### 6.3. Cấu hình nhánh ThingSpeak (chỉ gọi khi bấm "Áp dụng")
1. Nối **output** của `ui-template` vào **`function` tạo URL ThingSpeak** (`msg.payload` chứa `{ metric, field, range, start, end }`).
2. Cấu hình `CHANNEL_ID` và `READ_API_KEY` trong `function` tạo URL.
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
   * Bấm **Áp dụng** → kiểm tra biểu đồ vẽ đúng trục tung/trục hoành, thống kê (`Hiện tại`, `Trung bình`, `Cao nhất`, `Số bản ghi`) cập nhật, và các điểm real-time mới tiếp tục nối vào biểu đồ.

---

## 8. Bước 6 — Cấu hình Email cảnh báo (Gmail SMTP + App Password — Task 9)

*(Yêu cầu đã cài `node-red-node-email` trong `$HOME\.node-red`: `npm install node-red-node-email`)*

1. Bật **Xác minh 2 bước (2-Step Verification)** cho tài khoản Google của bạn.
2. Mở [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) → tạo 1 **App Password** (16 ký tự).
3. Mở Node-RED Editor (`http://127.0.0.1:1880/`) → chọn tab **`email-alert`**:
   * Nhấp đúp node **`gmail-smtp-email`**:
     * **Server:** `smtp.gmail.com`
     * **Port:** `465`
     * **Use secure connection:** **Tick chọn** *(SSL/TLS)*
     * **Userid:** địa chỉ Gmail của bạn (`tenban@gmail.com`)
     * **Password:** App Password 16 ký tự *(viết liền không dấu cách)* → bấm **Done**.
   * Nhấp đúp node **`email-settings (Gmail)`**:
     * Đổi `senderEmail` thành địa chỉ Gmail của bạn.
     * Đổi `defaultRecipients` thành email nhận cảnh báo mặc định.
     * *(Khi demo có thể giảm `cooldownSeconds` từ `300` xuống `30` để test nhanh)* → bấm **Done**.
4. Bấm **Deploy**. Khi thùng gần đầy/đầy hoặc khí gas vượt ngưỡng, Node-RED sẽ tự gửi email cảnh báo (có chống spam theo `cooldownSeconds` và hysteresis).

---

## 9. Bước 7 — Cấu hình Đăng nhập & Phân quyền (Supabase — Task 11)

1. Vào [supabase.com](https://supabase.com) → tạo hoặc mở Project của bạn.
2. Vào **SQL Editor → New query** → copy toàn bộ nội dung file [supabase_schema.sql](./supabase_schema.sql) → bấm **Run** để tạo bảng `users` (bật RLS) và 2 tài khoản mẫu:
   * `admin` / `admin123` (quyền `admin`)
   * `user` / `user123` (quyền `user`)
3. Lấy 2 thông số trong **Project Settings**:
   * **Project URL (`https://xxxx.supabase.co`):** ở mục **Project Settings → Data API**
   * **`service_role` / `Secret key`:** ở mục **Project Settings → API Keys** (tab *Legacy anon, service_role API keys* hoặc *Secret key*)
4. Mở Node-RED Editor → chọn tab **`auth-service`** → nhấp đúp node **`supabase-auth-settings`**:
   * Điền `url`, `serviceRoleKey` và đổi `jwtSecret` thành chuỗi bí mật của bạn → bấm **Done**.
5. Bấm **Deploy** → mở **`http://127.0.0.1:1880/dashboard/account`** để đăng nhập và quản lý tài khoản:
   * **`user`:** Xem Dashboard/Biểu đồ và bấm **Mở nắp thùng thủ công (`OPEN`)**.
   * **`admin`:** Toàn quyền, bao gồm bật/tắt **Tự động (`AUTO_ON/OFF`)**, cài đặt ngưỡng cảnh báo (`alert-configure-panel`), và tạo/khóa/xóa tài khoản + chọn email nhận cảnh báo (tự đồng bộ sang Task 9).

---

## 10. Troubleshooting nhanh

| Hiện tượng | Nguyên nhân thường gặp | Cách xử lý |
| :--- | :--- | :--- |
| Wokwi không kết nối được MQTT | Sai `host`/`port` ngrok hoặc ngrok đã tắt/đổi phiên | Kiểm tra lại terminal `ngrok tcp 1883` và cập nhật lại `MQTT_SERVER`, `MQTT_PORT` trong Wokwi |
| Nhấn **Áp dụng** nhưng không có dữ liệu lịch sử | Sai `CHANNEL_ID` / `READ_API_KEY`, sai mapping `field1..field4`, hoặc khoảng thời gian chưa có bản ghi | Gắn `debug` node sau `http request` và sau `function` chuẩn hóa để kiểm tra `feeds` trả về từ ThingSpeak |
| Bị lặp request lịch sử | Dây nối bị vòng lặp hoặc `watch` trong template gọi `this.send()` khi nhận `msg` | Kiểm tra dây nối quanh `http request` và đảm bảo chỉ gọi `this.send()` bên trong `applyFetch()` |
| Biểu đồ bị cắt chiều dọc hoặc không co giãn | `ui-template` bị ép số hàng quá nhỏ hoặc `ui-group` hẹp | Đặt `ui-group` Width = `12` và tăng số hàng / để `auto` cho `ui-template` |