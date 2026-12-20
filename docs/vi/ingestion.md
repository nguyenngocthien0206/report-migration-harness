# Ingestion

Ingestion chép nguyên trạng một object của nguồn vào landing. Bạn viết một spec trung lập. Binding chạy spec đó, và hai binding phải cho ra cùng các dòng.

## Từ nguồn đến landing

1. `harness discover <connection>` nháp một contract `sys.*` cho mỗi object của nguồn.
2. Thêm mô tả và phân loại vào bản nháp. Chủ sở hữu duyệt nó.
3. Viết contract `land.*` và spec trong `ingestion/<system>/<name>.ingest.yaml`.
4. `harness plan <spec>` cho biết mỗi nền tảng sẽ dùng binding nào và phần nào không được hỗ trợ.
5. `harness ingest run <spec>` nạp các dòng mới vào `.local/target.duckdb` rồi so hai bên (L0).

Với demo:

```
uv run harness demo setup --no-docker
export WEB_ANALYTICS_TOKEN="$(cat .local/demo-api-token)"
uv run harness plan ing.salesdb.sales_order
uv run harness ingest run ing.salesdb.sales_order
uv run harness demo mutate
uv run harness ingest run ing.salesdb.sales_order      # 28 dòng
```

## Discover

| Nguồn | Tùy chọn |
| --- | --- |
| Database | `--schema`, `--tables A,B`, `--from-lineage <ID migration>` để lấy các bảng mà một báo cáo đọc |
| File | `--pattern 'orders_*.csv' --name order_file`. CSV, JSON, JSON lines và Parquet |
| API | `--endpoint /orders --name order --record-path data`. Đọc trang đầu tiên |

`--domain` đặt phần thứ hai của ID contract. Bản nháp chỉ chứa điều thấy được: tên, kiểu, khóa, giá trị trống. Kiểu của file và API được đoán từ mẫu, nên hãy kiểm tra lại. Contract đã có không bao giờ bị sửa; lệnh chỉ liệt kê điểm khác.

## Binding

| Nguồn | Có sẵn, cho DuckDB | Binding thứ hai |
| --- | --- | --- |
| Database | `sql_copy` | `dlt` |
| File | `file_copy` | `dlt` |
| API | `http_copy` | `dlt` |

`harness.yaml` ghi các binding theo thứ tự ưu tiên, theo loại nguồn và nền tảng. Binding đầu tiên hỗ trợ mọi trường của spec sẽ được dùng. `harness plan` gọi nó là `native` khi profile của nền tảng có nêu tên nó, còn lại là `fallback`. Các dịch vụ native như Lakeflow Connect đã được tính trong kế hoạch, nhưng chưa render được.

`--binding <tên>` chạy một binding khác để so sánh. Nó nạp vào schema riêng, ví dụ `sbx_dlt_landing_salesdb`, nên không lẫn với binding đầu tiên. File được render nằm trong `build/ingestion/`; không ai sửa chúng bằng tay.

## Điều mọi binding đều làm

- **Cột** mang tên snake_case của cột nguồn và kiểu của contract landing. Giá trị không vừa kiểu sẽ dừng lần chạy. Thông báo nêu tên cột và số dòng, không bao giờ nêu giá trị.
- **Thời gian** có múi giờ được lưu theo UTC. Thời gian không có múi giờ giữ nguyên; staging sẽ đổi.
- **Nạp tăng dần** đọc từ giá trị cursor lớn nhất trong landing, tính cả giá trị đó, rồi bỏ qua dòng không đổi. Dòng không có giá trị cursor không bao giờ được nạp. L0 cho thấy chúng.
- **File** được nhận ra bằng tên và SHA-256. File không đổi thì không nạp lại. File đổi nội dung mà trùng tên sẽ thay các dòng cũ của nó. `file_key: [checksum]` lấy nội dung làm định danh.
- **Khóa** trống hoặc xuất hiện hai lần ở nguồn sẽ dừng lần chạy.
- **Lần chạy lỗi** để landing nguyên như trước. Sửa nguyên nhân rồi chạy lại.

## Khi nguồn đổi cấu trúc

`schema_evolution` trong spec có một chính sách cho mỗi loại thay đổi:

| | Thêm cột | Đổi kiểu | Mất cột |
| --- | --- | --- | --- |
| `allow` | Được nạp, có thể null | Chạy tiếp nếu landing chứa được | Dòng mới là null |
| `ignore` | Bỏ qua, có cảnh báo | Đổi về kiểu cũ, có cảnh báo | Dòng mới là null, có cảnh báo |
| `fail` | Dừng | Dừng | Dừng |

Mất cột bắt buộc, cột khóa, cột cursor hoặc cột cờ xóa thì luôn dừng. Kiểu chỉ được so ở nơi nguồn có khai báo: database và Parquet. Với CSV và JSON, giá trị quyết định.

## L0: so nguồn với landing

Sau mỗi lần chạy, harness đọc lại cả hai bên rồi so số dòng, tổng tiền, checksum từng cột, giá trị cursor lớn nhất, số dòng đã xóa và checksum từng file. Có khác biệt thì mã thoát là 1 và không có gì bị sửa. Cả hai bên được đọc toàn bộ, nên với nguồn lớn, bước này lâu bằng một lần nạp đủ.

## Secret

Spec, contract và file được render chỉ chứa tên biến môi trường, không bao giờ chứa giá trị. `default_url` trong `harness.yaml` chỉ dùng được cho file DuckDB trong máy. Pipeline `dlt` chạy trong tiến trình chỉ thấy secret của job đó, và phần gửi thống kê của nó đã tắt.

## Chưa hỗ trợ

| Việc | Thay bằng |
| --- | --- |
| `load.mode: cdc` và `deletes: hard` | Binding native có nêu chúng trong profile |
| `load.strategy: scd2` | Giữ lịch sử trong một transform |
| `format: xlsx` | Xuất sheet ra CSV |
| SFTP và object storage | Một thư mục trong máy |
| `archive_after_load` | Harness không bao giờ di chuyển file của nguồn |
| Nguồn `stream` và `saas` | Chưa có gì |

`harness plan` báo các mục này với mã thoát 1, còn `harness ingest run` từ chối với mã thoát 2. Lệnh chỉ ghi vào DuckDB và môi trường `dev`.
