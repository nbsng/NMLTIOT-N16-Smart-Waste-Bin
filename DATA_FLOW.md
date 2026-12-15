# Smart Waste Bin — Luồng dữ liệu hệ thống (Wokwi + ngrok + Mosquitto + Node-RED + ThingSpeak)

Tài liệu tóm tắt toàn bộ luồng dữ liệu đi và về giữa **ESP32 giả lập trên Wokwi**, **ngrok**, **Mosquitto Broker**, **Node-RED**, **ThingSpeak Cloud**, và **Dashboard 2.0** (dựa trên `flows.json`).

---

## 1. Sơ đồ kiến trúc tổng thể

```text
[ESP32 giả lập trên Wokwi]  (WiFi: Wokwi-GUEST)
       ▲  │
       │  │  MQTT qua TCP (host:port do ngrok cấp)
       │  ▼
[ngrok TCP Tunnel]  ──(forward vào localhost:1883)──►  [Mosquitto Broker :1883 (Local)]
                                                                 ▲  │
                                                                 │  │ MQTT (localhost:1883)
                                                                 │  ▼
                                                         [Node-RED :1880 (Local)]
                                                      ┌──────────┼──────────┐
                                                      │          │          │
                                           HTTP GET   │          │          │  Socket.IO
                                        (Write/Read)  │          │          │  (Real-time UI)
                                                      ▼          │          ▼
                                              [ThingSpeak Cloud] │   [Dashboard 2.0]
                                               (Lưu field1..4)   │   (/dashboard/home
                                                                 │    & /dashboard/chart)
```

---

## 2. Chi tiết 4 luồng dữ liệu chính

### Luồng 1: Dữ liệu cảm biến real-time & lưu Cloud (`metrics`)
1. **Wokwi ESP32** đọc 4 cảm biến (nhiệt độ, độ ẩm, độ đầy, khí gas) và publish JSON `{"temp", "hum", "fill", "gas"}` qua **ngrok** tới **Mosquitto** ở topic `smartbin/telemetry/metrics`.
2. **Node-RED** (`get-telemetry`) nhận dữ liệu từ Mosquitto rồi rẽ ra **3 hướng đồng thời**:
   - **Hiển thị trực tiếp:** Cập nhật ngay 4 đồng hồ đo (`Nhiệt độ`, `Độ ẩm`, `Độ đầy`, `Khí Gas`) trên **Dashboard → Trang chủ** (`/dashboard/home`).
   - **Kiểm tra cảnh báo:** Đẩy giá trị hiện tại vào bảng **Cài đặt cảnh báo** (`alert-configure-panel`) để so sánh với ngưỡng và đổi trạng thái `OK / ALERT`.
   - **Lưu lịch sử lên Cloud:** Qua node `parse-telemetry` → `update-telemetry-cloud`, Node-RED gửi `HTTP GET` tới **ThingSpeak Write API** để lưu `field1..field4`.

### Luồng 2: Trạng thái thùng rác & kiểm tra kết nối (`state`)
1. **Wokwi ESP32** gửi định kỳ JSON `{"person", "lid"}` qua **ngrok → Mosquitto** ở topic `smartbin/telemetry/state`.
2. **Node-RED** (`health-check`) nhận tin để reset bộ đếm mất kết nối (`global.smartbin_state_miss = 0`). Song song đó cứ mỗi **5 giây**, node `health-tick` cộng thêm 1 nhịp. Nếu quá **3 nhịp (~15 giây)** không nhận được tin thì hệ thống đánh dấu `global.smartbin_connected = false` (**Mất kết nối**).
3. Node-RED đẩy trạng thái **Connected / Not connected**, **Nắp thùng (ĐANG MỞ / ĐANG ĐÓNG)** và **Người ở gần (CÓ NGƯỜI / KHÔNG CÓ)** lên **Dashboard** (`bin-state-panel`, `alert-configure-panel`, `chart`). Khi mất kết nối, các nút áp dụng cảnh báo và tải biểu đồ sẽ tự động khóa.

### Luồng 3: Xem lịch sử từ ThingSpeak (Dashboard → ThingSpeak → Dashboard)
1. Trên **Dashboard → Biểu đồ** (`/dashboard/chart`), người dùng chọn 1 trong 4 thông số (`fill`, `temp`, `hum`, `gas`) + khoảng thời gian (`1h`, `6h`, `24h`, `7d`) rồi bấm **Áp dụng**.
2. **Node-RED** (`api-call-setup` → `http request`) gọi `HTTP GET` tới **ThingSpeak Read API** (`https://api.thingspeak.com/channels/<CHANNEL_ID>/feeds.json`) theo `CHANNEL_ID`, `READ_API_KEY` và khung thời gian đã chọn.
3. Dữ liệu trả về được chuẩn hóa thành mảng `[{ ts, val }]` rồi trả ngược về node **`chart`** trên **Dashboard** để vẽ đồ thị lịch sử và hiển thị thống kê (*Hiện tại, Trung bình, Cao nhất, Số bản ghi*).

### Luồng 4: Điều khiển ngược (Dashboard → Node-RED → Mosquitto → ngrok → Wokwi ESP32)
- **Điều khiển nắp thùng:** Bấm **Mở nắp thùng** (giữ mở 10s) hoặc gạt công tắc **Tự động (ON/OFF)** trên `bin-state-panel` → **Node-RED** (`set-lid`) publish `OPEN` / `AUTO_ON` / `AUTO_OFF` lên topic `smartbin/cmd/lid` → **Mosquitto → ngrok → Wokwi ESP32**.
- **Cài đặt cảnh báo & chuông:** Chỉnh ngưỡng 4 thông số / bật tắt **Alert** / bật tắt **Chuông** rồi bấm **Apply** trên `alert-configure-panel` → **Node-RED** (`set-alert`) publish JSON cấu hình lên topic `smartbin/cmd/alert_config` → **Mosquitto → ngrok → Wokwi ESP32**.

---

## 3. Bảng tra cứu nhanh MQTT Topics & ThingSpeak Fields

### MQTT Topics
| Topic | Chiều dữ liệu | Payload ví dụ |
| :--- | :--- | :--- |
| `smartbin/telemetry/metrics` | ESP32 → Node-RED | `{"temp": 31.5, "hum": 65, "fill": 72, "gas": 850}` |
| `smartbin/telemetry/state` | ESP32 → Node-RED | `{"person": true, "lid": false}` |
| `smartbin/cmd/lid` | Node-RED → ESP32 | `OPEN`, `AUTO_ON`, `AUTO_OFF` |
| `smartbin/cmd/alert_config` | Node-RED → ESP32 | `{"alertEnabled": true, "buzzerEnabled": true, "rules": {...}}` |

### ThingSpeak Fields
| Field | Thông số | Đơn vị |
| :--- | :--- | :--- |
| `field1` | Nhiệt độ (`temp`) | °C |
| `field2` | Độ ẩm (`hum`) | % |
| `field3` | Độ đầy thùng rác (`fill`) | % |
| `field4` | Nồng độ khí gas (`gas`) | ADC |

---

## 4. Lưu ý vận hành với Wokwi
- **WiFi Wokwi:** `Wokwi-GUEST` (không mật khẩu).
- **ngrok:** Chạy `ngrok tcp 1883` và cập nhật `MQTT_SERVER`, `MQTT_PORT` vào code Wokwi mỗi khi khởi động lại ngrok bản miễn phí.
- **Node-RED:** Giữ nguyên MQTT broker là `localhost:1883`, truy cập Editor tại `http://127.0.0.1:1880/` và Dashboard tại `http://127.0.0.1:1880/dashboard`.
