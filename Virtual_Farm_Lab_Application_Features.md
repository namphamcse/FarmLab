# VIRTUAL FARM LAB — APPLICATION FEATURES

## Ứng dụng có thể làm những gì?

**Tên dự án:** Virtual Farm Lab — Distributed Farm Simulation System  
**Mục tiêu:** Xây dựng nền tảng mô phỏng nông trại ảo cho phép người dùng cấu hình môi trường, tương tác với nông trại, quan sát dữ liệu cảm biến theo thời gian thực và đánh giá các thuật toán trên kiến trúc hệ phân tán.

> Đây là bản **đặc tả chức năng dự kiến**, không phải danh sách các tính năng đã được triển khai. Các tính năng được chia thành **MVP** và **Advanced** ở cuối tài liệu.

---

## 1. Tạo và quản lý nông trại ảo (Farm Management)

Người dùng có thể tạo nhiều nông trại ảo với các điều kiện môi trường khác nhau.

**Chức năng:**

- Tạo nông trại mới.
- Đặt tên và cấu hình diện tích nông trại.
- Chọn loại đất: Sandy, Loam hoặc Clay.
- Thiết lập độ ẩm đất ban đầu.
- Chọn điều kiện thời tiết ban đầu.
- Chọn tốc độ mô phỏng: 1x, 60x, 360x.
- Xem danh sách và chi tiết các nông trại.
- Chỉnh sửa cấu hình (khi không có phiên mô phỏng đang chạy) và xóa nông trại.

**Ví dụ:**

| Thông số | Farm A | Farm B |
|---|---|---|
| Diện tích | 100 m² | 200 m² |
| Loại đất | Loam | Sandy |
| Thời tiết | Sunny | Rainy |
| Độ ẩm đất ban đầu | 30% | 45% |

Sau khi tạo, người dùng có thể chạy cả hai nông trại và so sánh diễn biến độ ẩm đất trong các điều kiện khác nhau.

## 2. Mô phỏng cảm biến môi trường (Sensor Simulation)

Hệ thống tự động sinh dữ liệu cảm biến theo thời gian, sử dụng các thuật toán mô phỏng và trạng thái nông trại thay vì tạo các số ngẫu nhiên độc lập.

| Cảm biến | Đơn vị | Nguyên tắc mô phỏng |
|---|---|---|
| Nhiệt độ không khí | °C | Chu kỳ ngày/đêm và kịch bản thời tiết |
| Độ ẩm không khí | % | Liên hệ với nhiệt độ, thời tiết |
| Cường độ ánh sáng | Lux | Chu kỳ ngày/đêm, mây và mưa |
| Lượng mưa | mm/h | Kịch bản thời tiết |
| Tốc độ gió | m/s | Kịch bản thời tiết và biến động theo thời gian |
| Độ ẩm đất | % | Nước tưới, mưa, bốc hơi, thoát nước |
| Nitrogen (N) | mg/kg | Bón phân, hấp thụ, rửa trôi |
| Phosphorus (P) | mg/kg | Bón phân, hấp thụ, rửa trôi |
| Potassium (K) | mg/kg | Bón phân, hấp thụ, rửa trôi |

**Ví dụ:** Khi Farm A ở chế độ Sunny, ánh sáng và nhiệt độ thay đổi theo thời gian trong ngày. Độ ẩm đất có xu hướng giảm khi mất nước; nồng độ NPK biến thiên theo mô hình dinh dưỡng được thiết kế.

**Yêu cầu quan trọng:** Các thông số phải có mối quan hệ logic. Khi mưa lớn, lượng mưa tăng, ánh sáng thường giảm, nước trong đất tăng; nếu vượt sức chứa của lớp đất mô phỏng, hệ thống tính đến thoát nước và rửa trôi dinh dưỡng.

## 3. Điều khiển nông trại (Farm Control)

Người dùng có thể trực tiếp tác động lên trạng thái nông trại khi mô phỏng đang chạy.

**Chức năng:**

- Tưới lượng nước tùy chọn (ví dụ 50 L).
- Bón phân NPK với loại và lượng tùy chọn.
- Thay đổi thời tiết.
- Bật/tắt chế độ tưới tự động.
- Cấu hình ngưỡng độ ẩm kích hoạt tưới.

**Ví dụ 1 — Tưới nước:**

1. Farm A đang có độ ẩm đất 20%.
2. Người dùng chọn **Irrigate 50 L**.
3. Backend nhận lệnh, gửi qua message broker đến Simulation Worker phụ trách Farm A.
4. Worker tính tác động của 50 L nước theo diện tích, độ sâu đất và các tham số của mô hình.
5. Trạng thái đất được cập nhật và dữ liệu mới xuất hiện trên Dashboard.

Mức tăng độ ẩm không phải một con số cố định áp dụng cho mọi farm.

**Ví dụ 2 — Bón phân:** Người dùng bón 5 kg phân NPK 16-16-8. Hệ thống quy đổi lượng phân theo quy ước thành phần dinh dưỡng của mô hình, tính nồng độ N, P, K trong đất và cập nhật dữ liệu. Cần quy định rõ đơn vị và cách quy đổi (chẳng hạn P₂O₅/K₂O sang nguyên tố P/K nếu sử dụng nhãn phân bón thương mại).

## 4. Chạy kịch bản môi trường (Scenario Simulation)

Người dùng chọn những kịch bản để quan sát và kiểm thử hành vi của nông trại.

| Kịch bản | Nội dung mô phỏng |
|---|---|
| Normal Day | Thời tiết bình thường, chu kỳ ngày/đêm |
| Heatwave | Nhiệt độ cao, bốc hơi mạnh |
| Drought | Thiếu mưa kéo dài, độ ẩm đất giảm |
| Heavy Rain | Mưa lớn, độ ẩm đất tăng |
| Storm | Mưa lớn, gió mạnh, ánh sáng giảm |
| Over-Irrigation | Tưới quá nhiều, nguy cơ ngập úng và rửa trôi |
| Fertilization | Bổ sung NPK và quan sát dinh dưỡng trong đất |

**Ví dụ:** Chọn Drought và chạy trong 7 ngày mô phỏng để kiểm tra thuật toán tưới có giữ độ ẩm đất trong phạm vi mục tiêu hay không. Các kịch bản cần hỗ trợ chạy lại với cùng cấu hình và random seed để so sánh công bằng.

## 5. Theo dõi thời gian thực (Live Dashboard)

**Dashboard hiển thị:**

- Giá trị hiện tại của các cảm biến.
- Biểu đồ nhiệt độ, độ ẩm không khí, ánh sáng và lượng mưa theo thời gian.
- Biểu đồ độ ẩm đất và NPK.
- Thời gian ảo, tốc độ và trạng thái phiên mô phỏng.
- Lịch sử tưới nước, bón phân và thay đổi thời tiết.
- Cảnh báo khi các giá trị vượt ngưỡng.

Dữ liệu mới được gửi qua WebSocket mà không cần tải lại trang. Tốc độ cập nhật trên UI phụ thuộc vào chu kỳ phát telemetry được chọn.

## 6. Quản lý quá trình mô phỏng (Simulation Management)

Người dùng có thể:

- **Start:** Bắt đầu mô phỏng.
- **Pause:** Tạm dừng đồng hồ mô phỏng.
- **Resume:** Tiếp tục từ trạng thái đã tạm dừng.
- **Stop:** Kết thúc phiên mô phỏng.
- **Reset:** Tạo lại trạng thái ban đầu theo cấu hình đã lưu.
- **Change Speed:** Chọn tốc độ thời gian mô phỏng được hỗ trợ.

**Ví dụ:** Với tốc độ **60x**, 1 phút thời gian thực tương ứng 60 phút thời gian mô phỏng. Khi Pause, trạng thái nông trại giữ nguyên cho đến khi Resume hoặc Reset.

## 7. Lưu lịch sử và đánh giá kết quả (Simulation History & Evaluation)

Ứng dụng lưu và hiển thị:

- Danh sách các phiên mô phỏng.
- Cấu hình và kết quả của từng phiên.
- Biểu đồ và dữ liệu cảm biến theo thời gian.
- Lịch sử tưới, bón phân, thay đổi thời tiết.
- Tổng lượng nước sử dụng, số lần tưới.
- Thời gian độ ẩm đất nằm ngoài ngưỡng mục tiêu.
- Dữ liệu CSV để phân tích bên ngoài.

**Ví dụ:** Chạy cùng một kịch bản với hai chiến lược tưới: tưới theo lịch cố định và tưới khi độ ẩm dưới 20%. So sánh lượng nước sử dụng, số lần tưới và thời gian đất bị thiếu nước.

## 8. Chạy nhiều nông trại đồng thời (Distributed Simulation)

Ứng dụng phân phối các phiên mô phỏng cho nhiều **Simulation Workers** độc lập.

**Chức năng:**

- Chạy nhiều farm cùng lúc.
- Phân chia farm cho các Workers.
- Mở rộng số Workers để tăng năng lực tính toán.
- Theo dõi farm do Worker nào xử lý.
- Giữ trạng thái của từng farm độc lập.

**Ví dụ:**

| Worker | Farm được xử lý |
|---|---|
| Worker 1 | Farm A, Farm B |
| Worker 2 | Farm C, Farm D |

Cả bốn farm chạy song song với điều kiện khác nhau. **Một phiên mô phỏng chỉ có một Worker nắm quyền cập nhật state ở một thời điểm** để tránh xung đột.

## 9. Theo dõi hệ thống phân tán (Distributed System Monitoring)

Ứng dụng có trang giám sát hệ thống:

- Danh sách Worker Online/Offline.
- Số farm mỗi Worker đang xử lý.
- Trạng thái phiên mô phỏng: Running, Paused, Recovering, Stopped.
- Tốc độ xử lý telemetry và độ trễ quan sát được.
- Thông báo khi một Worker gặp lỗi.
- Trạng thái khôi phục phiên (nếu tính năng failover đã được triển khai).

**Ví dụ:** Có hai Worker, Worker 1 gặp lỗi. Dashboard báo Worker 1 Offline; các farm của Worker 2 vẫn chạy bình thường. Ở bản Advanced, hệ thống có thể chuyển các farm bị gián đoạn sang Worker khác và phục hồi từ checkpoint.

## 10. Kiểm thử lỗi hệ thống (Fault Tolerance Testing)

Các kịch bản dành cho việc học và demo **Distributed Systems**:

1. Tắt một Simulation Worker, kiểm tra Worker khác vẫn hoạt động.
2. Khởi động lại Worker, kiểm tra phục hồi theo thiết kế.
3. Tạm dừng Telemetry Consumer để kiểm tra queue lưu các event tồn đọng.
4. Khởi động lại Consumer, kiểm tra xử lý các event chưa được xác nhận.
5. Kiểm tra chống ghi trùng nhờ event ID và cơ chế idempotency.
6. Tăng số Workers và so sánh throughput, độ trễ, tải xử lý.

**Lưu ý kỹ thuật:** RabbitMQ không tự bảo đảm không mất dữ liệu nếu chưa cấu hình queue bền vững, persistent messages và acknowledgment phù hợp. Khôi phục state và failover cũng cần được cài đặt rõ ràng, không chỉ dựa vào tính năng restart container.

---

## 11. Quy trình sử dụng ứng dụng — Ví dụ end-to-end

1. Người dùng mở Virtual Farm Lab.
2. Tạo **Farm A**: Loam, diện tích **100 m²**, độ ẩm ban đầu **30%**, thời tiết **Sunny**.
3. Chọn tốc độ **60x** và nhấn **Start**.
4. Backend phân phối phiên mô phỏng Farm A cho một Simulation Worker.
5. Worker tạo dữ liệu cảm biến và gửi thông qua RabbitMQ.
6. Dashboard liên tục hiển thị nhiệt độ, ánh sáng, độ ẩm đất và NPK.
7. Người dùng tưới **50 L** nước và quan sát sự thay đổi độ ẩm đất.
8. Người dùng chuyển sang kịch bản **Heavy Rain** để kiểm tra tác động của mưa.
9. Người dùng **Stop**, xem lại lịch sử và kết quả.
10. Tạo thêm farm, chạy đồng thời và quan sát phân phối công việc giữa các Workers.

### Demo quan trọng cho môn Distributed Systems

**Tạo 3 farm → chạy trên 2 Workers → tưới Farm A → quan sát telemetry → tắt một Worker → các farm của Worker còn lại vẫn chạy → khôi phục Worker hoặc failover (Advanced) → kiểm tra tính nhất quán dữ liệu.**

---

## 12. Phạm vi triển khai

### MVP — Ưu tiên bắt buộc

1. Tạo và quản lý nông trại.
2. Mô phỏng cảm biến và trạng thái đất theo thời gian.
3. Tưới nước, bón phân, thay đổi thời tiết.
4. Start/Pause/Resume/Reset Simulation.
5. Dashboard thời gian thực.
6. Lưu lịch sử mô phỏng.
7. Chạy nhiều farm trên ít nhất **2 Workers**.
8. Giao tiếp bất đồng bộ qua **RabbitMQ**.
9. Theo dõi trạng thái Workers ở mức cơ bản.
10. Chứng minh một Worker lỗi không làm toàn bộ hệ thống dừng.

### Advanced — Mở rộng

1. Automatic Worker Failover.
2. Checkpoint và State Recovery.
3. Idempotent Message Processing và Retry nâng cao.
4. Dynamic Load Balancing.
5. So sánh các thuật toán tưới tự động.
6. Đo và phân tích throughput/latency khi tăng Workers.
7. Mô hình cây trồng và môi trường nước chi tiết hơn.

---

## 13. Kết luận

**Virtual Farm Lab** không chỉ hiển thị cảm biến giả lập. Ứng dụng cho phép người dùng xây dựng môi trường nông trại, tác động đến trạng thái hệ thống, chạy nhiều kịch bản và sử dụng dữ liệu để đánh giá thuật toán.

Bên cạnh đó, mô hình **Distributed Simulation Workers** giúp nhóm thể hiện những nguyên lý của **Distributed Systems**: concurrency, asynchronous communication, workload distribution, scalability, fault isolation và (ở mức nâng cao) state recovery.

**Đầu ra mong đợi:** Một ứng dụng web có thể demo đầy đủ luồng *Create Farm → Run Simulation → Observe Sensors → Control Farm → View History → Run Multiple Workers → Inject Failure*, với các thành phần giao tiếp qua mạng và có ranh giới trách nhiệm rõ ràng.
