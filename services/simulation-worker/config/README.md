# Model parameters — F1 + F2

Tài liệu này ghi rõ các tham số vật lý, đơn vị đo, công thức quy đổi và giả định cho mô hình đất (soil) và dinh dưỡng NPK (nutrients) của F2. Cùng một bộ `SoilModelParams` (`DEFAULT_SOIL_PARAMS`) trong `config/parameters.py` được dùng đồng nhất khi khởi tạo `SimulationState`, khi chạy mỗi tick và khi xuất 9 chỉ số telemetry.

## 1. Tham số lớp đất và chuyển đổi đơn vị

- **Độ sâu tầng đất mô phỏng (`soil_depth_mm`)**: `200.0 mm` (`0.20 m`).
  - Với độ ẩm thể tích ban đầu `30%`, lượng nước ban đầu trong đất là `200 × 30 / 100 = 60.0 mm`.
  - Giới hạn hợp lệ: `(0, +inf)`.
- **Khối lượng đất khô (`dry_soil_mass_kg`)**:
  `dry_soil_mass_kg = area_m2 × (soil_depth_mm / 1000) × bulk_density_kg_m3`
- **Tưới nước (`IRRIGATE`)**:
  Tưới `V` lít trên diện tích `A m²` tương đương `V / A mm` chiều cao cột nước trước thất thoát (`1 L / m² = 1 mm`).
- **Mưa (`WeatherReading.rainfall_mm_h`)**:
  Trong bước mô phỏng `delta_sim_seconds`, lượng mưa trước thất thoát là `rainfall_mm_h × (delta_sim_seconds / 3600)`. Ví dụ: `6 mm/giờ` trong `1800 giây` cho `3.0 mm`.
- **Xuất telemetry**:
  - `soil_moisture_percent = clamp(soil_water_mm / soil_depth_mm × 100, 0, 100)`
  - `nutrient_mg_kg = nutrient_g × 1000 / dry_soil_mass_kg`

## 2. Bảng profile theo loại đất (`SoilProfile`)

| Loại đất | Khối lượng riêng (`kg/m³`) | Bão hòa (`%`) | Sức chứa đồng ruộng (`%`) | Điểm héo (`%`) | Tốc độ thoát nước (`1/giờ`) | Hệ số rửa trôi |
|---|---:|---:|---:|---:|---:|---:|
| `sandy` | 1550 | 38 | 18 | 8 | 0.60 | 1.35 |
| `loam` | 1300 | 46 | 32 | 14 | 0.30 | 1.00 |
| `clay` | 1200 | 52 | 40 | 22 | 0.12 | 0.70 |

**Giả định vật lý cân bằng nước:**
1. Lượng nước khả dụng đầu tick gồm `soil_water_mm + rain_mm`.
2. Bốc hơi thoát nước tiềm năng (`ET`) tỷ lệ theo `reference_et_mm_h = 0.18 mm/h`, nhiệt độ (`temperature_c`), thiếu hụt ẩm không khí (`air_humidity_percent`), bức xạ ánh sáng (`light_lux`), tốc độ gió (`wind_speed_m_s`) và hệ số độ ẩm đất (`soil_water_mm / field_capacity_mm`). Không vượt quá lượng nước hiện có.
3. Nước vượt ngưỡng bão hòa (`saturation_mm`) thoát ngay trong tick dưới dạng tràn bão hòa (`overflow_mm`).
4. Phần nước còn lại vượt quá sức chứa đồng ruộng (`field_capacity_mm`) thoát nước trọng lực theo hàm mũ `1 - exp(-drainage_rate_per_hour × dt_hours)`.
5. Tổng nước cuối tick + bốc hơi + thoát nước bảo toàn chính xác `soil_water_mm + rain_mm`.

## 3. Tham số NPK và bón phân (`FERTILIZE`)

- **Nồng độ nền ban đầu**: `N = 120.0 mg/kg`, `P = 45.0 mg/kg`, `K = 180.0 mg/kg`.
  - Quy đổi sang gram nguyên tố theo `dry_soil_mass_kg`: `mass_g = concentration_mg_kg × dry_soil_mass_kg / 1000`.
- **Quy đổi nhãn phân bón N–P₂O₅–K₂O sang nguyên tố (gram)**:
  - `N_g = fertilizer_kg × 1000 × (n_percent / 100)`
  - `P_g = fertilizer_kg × 1000 × (p2o5_percent / 100) × 0.4364` (tỷ lệ nguyên tử `2P / P₂O₅ = 61.948 / 141.945`)
  - `K_g = fertilizer_kg × 1000 × (k2o_percent / 100) × 0.8301` (tỷ lệ nguyên tử `2K / K₂O = 78.196 / 94.196`)
  - Ràng buộc đầu vào: `fertilizer_kg > 0`, mỗi thành phần `% ∈ [0, 100]` và `n_percent + p2o5_percent + k2o_percent <= 100`.
- **Hấp thu (uptake) & rửa trôi (leaching)**:
  - Hấp thu theo giờ ở điều kiện đủ ẩm: `N = 0.0012 /h`, `P = 0.0005 /h`, `K = 0.0009 /h`, giảm theo `min(1, soil_water_mm / field_capacity_mm)`.
  - Rửa trôi khi có `drainage_mm > 0`: dùng hệ số di động `N = 0.45`, `P = 0.04` (P ít di động nhất), `K = 0.20` nhân với `leaching_multiplier` của loại đất và tỷ lệ nước thoát `drainage_mm / max(soil_water_mm + drainage_mm, 0.1 × soil_depth_mm)`.
