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

- **Cột** mang tên snake_case của cột nguồn và kiểu của contract landing. Giá trị không vừa kiểu sẽ dừng lần chạy. Thông báo nêu tên cột và số dòng, không bao giờ nêu giá trị. Cột kiểu `float`, `real` hoặc `double` được lưu với 6 chữ số thập phân; nếu phải cắt bớt chữ số thì lần chạy dừng. Khi đó đặt `load.type_overrides`, ví dụ `decimal(38,12)`: số được làm tròn đến 12 chữ số thập phân, có cảnh báo.
- **Thời gian** có múi giờ được lưu theo UTC. Thời gian không có múi giờ giữ nguyên; staging sẽ đổi.
- **Nạp tăng dần** đọc từ giá trị cursor lớn nhất trong landing, tính cả giá trị đó, rồi bỏ qua dòng không đổi. Dòng không có giá trị cursor không bao giờ được nạp. L0 cho thấy chúng. Điểm bắt đầu được đọc từ chính landing, nên sau `drop table` mọi thứ được nạp lại.
- **File** được nhận ra bằng tên và SHA-256. File không đổi thì không nạp lại. File đổi nội dung mà trùng tên sẽ thay các dòng cũ của nó. `file_key: [checksum]` lấy nội dung làm định danh. `file_key: [name, checksum]` giữ mọi phiên bản của một file, có cảnh báo; bước kiểm tra khóa báo đỏ khi phiên bản mới lặp lại khóa cũ.
- **Khóa** trống hoặc xuất hiện hai lần ở nguồn sẽ dừng lần chạy.
- **Lần chạy lỗi** để landing nguyên như trước. Sửa nguyên nhân rồi chạy lại.
- **Bảng landing** thuộc về binding đã tạo ra nó, vì mỗi binding thêm cột riêng. Khi đổi binding ưu tiên, hãy xóa bảng rồi nạp lại. Lần chạy sẽ dừng và nói rõ điều này.

## Khi nguồn đổi cấu trúc

`schema_evolution` trong spec có một chính sách cho mỗi loại thay đổi:

| | Thêm cột | Đổi kiểu | Mất cột |
| --- | --- | --- | --- |
| `allow` | Được nạp, có thể null | Chạy tiếp nếu landing chứa được | Dòng mới là null |
| `ignore` | Bỏ qua, có cảnh báo | Đổi về kiểu cũ, có cảnh báo | Dòng mới là null, có cảnh báo |
| `fail` | Dừng | Dừng | Dừng |

Mất cột bắt buộc, cột khóa, cột cursor hoặc cột cờ xóa thì luôn dừng. Kiểu chỉ được so ở nơi nguồn có khai báo: database và Parquet. Với CSV và JSON, giá trị quyết định. Cột thời gian mới có thêm hoặc vừa mất múi giờ thì luôn dừng, vì cùng một giờ sẽ chỉ một thời điểm khác. Với file và API, mọi giá trị phải đúng `physicalType` trong contract nguồn: `timestamp with time zone` phải có múi giờ, còn `timestamp` thì không được có.

API, JSON và JSON lines bỏ luôn field trống. Field thiếu ở đó là null, không phải mất cột, dù `drop_columns` ghi gì. Nếu không bản ghi mới nào có field đó, lần chạy đưa ra cảnh báo. Nếu nguồn đã bỏ hẳn field, L0 báo đỏ, vì landing vẫn còn giá trị cũ.

Cột mới chỉ có giá trị ở những dòng được nạp từ lúc này. Dòng cũ vẫn là null, và L0 báo đỏ nếu ở nguồn chúng có giá trị. Muốn điền đủ thì xóa bảng rồi nạp lại.

## L0: so nguồn với landing

Sau mỗi lần chạy, harness đọc lại cả hai bên rồi so số dòng, tổng tiền, checksum từng cột, giá trị cursor lớn nhất, số dòng đã xóa và checksum từng file, cả tổng lẫn theo từng partition. Có khác biệt thì mã thoát là 1, một [break](pipelines.md#chỗ-lệch) ghi rõ partition được mở ra, và dữ liệu không bị sửa gì. Với database, giá trị cursor lớn nhất được đọc trước khi nạp, nên dòng mà binding bỏ sót vẫn lộ ra, kể cả khi không nạp được dòng nào.

Cả hai bên được đọc toàn bộ, nên với nguồn lớn, bước này lâu bằng một lần nạp đủ. API được đọc thêm một lần trước khi nạp để thấy mọi field. Nguồn thay đổi trong lúc chạy có thể làm L0 đỏ; lần chạy sau sẽ khớp lại.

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
