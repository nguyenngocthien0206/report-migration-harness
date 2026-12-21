# Tham chiếu CLI

Toàn bộ lệnh và tùy chọn. Trang này sẽ được sinh tự động.

## Trạng thái

Bản khung. Trang này được viết khi giải [`docs-and-ci`](../problems/docs-and-ci.md).

## harness demo

Chạy `demo/generate.py` của project, nên chỉ dùng được trong repository này. Mọi lệnh đều có `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness demo setup [--no-docker] [--scale N] [--api-port P] [--sql-port P]` | Dựng hệ thống cũ giả lập, nạp dữ liệu và bật các nguồn của nó. Chạy lại thì làm lại từ đầu. |
| `harness demo mutate [--drift \| --gap]` | Thêm một ngày thay đổi. `--drift` đổi schema của `SalesOrder`; `--gap` thêm những đơn mà lần nạp tăng dần sẽ bỏ sót. |
| `harness demo reset` | Dừng API và SQL Server, xóa các file mà `setup` và `mutate` đã ghi trong `.local/`. File khác được giữ nguyên. |

Chi tiết: [Bắt đầu](getting-started.md#dựng-demo).

## harness inventory

| Lệnh | Việc |
| --- | --- |
| `harness inventory scan --source sqlserver [--connection NAME] [--usage FILE] [--root DIR] [--json]` | Liệt kê mọi object cũ kèm vai trò, mức sử dụng, lineage và đề xuất vào `inventory/inventory.yaml`. Đọc file script, hoặc đọc server khi có tên kết nối. |
| `harness inventory plan [--root DIR] [--json]` | Xếp hạng các export trong `inventory/plan.yaml`. Những gì người đã điền được giữ nguyên. |
| `harness inventory plan --create` | Tạo migration cho mỗi mục đã điền đủ. Mục còn thiếu bị bỏ qua, kèm tên trường thiếu. |
| `harness inventory plan --treat-as-export OBJECT --note TEXT [--by EMAIL]` | Sửa vai trò của một object. Agent gọi thì bị từ chối. |

Chi tiết: [Extractor](extractors.md).

## harness extract

| Lệnh | Việc |
| --- | --- |
| `harness extract <ID> [--connection NAME] [--root DIR] [--json]` | Ghi bundle của một migration đang ở trạng thái `inventoried`. Ở trạng thái sau đó thì bundle đã được duyệt, nên lệnh từ chối. |

Chi tiết: [Extractor](extractors.md).

## harness discover

| Lệnh | Việc |
| --- | --- |
| `harness discover <connection> [--schema S] [--tables A,B] [--from-lineage ID] [--domain D] [--root DIR] [--json]` | Nháp một contract `sys.*` cho mỗi bảng của database. Contract đã có chỉ được so sánh, không bao giờ bị sửa. |
| `harness discover <connection> --pattern P --name N` | Như trên, cho các file của một thư mục. |
| `harness discover <connection> --endpoint E --name N [--record-path R]` | Như trên, cho một API, từ trang đầu tiên. |

Chi tiết: [Ingestion](ingestion.md#discover).

## harness plan

| Lệnh | Việc |
| --- | --- |
| `harness plan <spec> [--platform P] [--root DIR] [--json]` | Cho biết binding ingestion của mỗi nền tảng đang bật, binding dự phòng, và phần `harness.physical` không được hỗ trợ. Mã thoát 1 khi có nền tảng không làm được điều spec yêu cầu. |
| `harness plan <transform> [--platform P] [--root DIR] [--json]` | Cho biết binding transform của mỗi nền tảng đang bật, đã render được ở đó chưa, và phần `physical` không được hỗ trợ. Mã thoát 1 khi không binding nào build được, hoặc một phần `physical` không optional không được hỗ trợ. |

Chi tiết: [Ingestion](ingestion.md#binding), [Transforms](transforms.md#binding).

## harness ingest

| Lệnh | Việc |
| --- | --- |
| `harness ingest run <spec> [--binding B] [--env dev] [--root DIR] [--json]` | Nạp phần mới vào `.local/target.duckdb`, rồi so nguồn với landing (L0). `--binding` chạy binding khác trong schema riêng. Mã thoát 1 khi có khác biệt. |

Chi tiết: [Ingestion](ingestion.md).

## harness transform

| Lệnh | Việc |
| --- | --- |
| `harness transform build [<transform>...] [--binding B] [--env dev] [--full-refresh] [--root DIR] [--json]` | Build các transform và những transform chúng đọc, theo thứ tự, vào `.local/target.duckdb`, rồi kiểm từng kết quả theo contract. Không nêu transform: build tất cả. `--binding` build bằng binding khác trong schema sandbox của nó. Mã thoát 1 khi một kiểm tra fail, 2 khi spec không build được. |

Chi tiết: [Transforms](transforms.md).

## harness sql

| Lệnh | Việc |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Kiểm tra một file canonical SQL theo spec của transform và danh mục hàm. Mã thoát 1 khi có lỗi. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | In SQL của nền tảng P. File không qua kiểm tra thì không được render; nền tảng thiếu `typemap.yaml` hoặc `functions.yaml` cho mã thoát 2. |

Chi tiết: [Canonical SQL](canonical-sql.md).
