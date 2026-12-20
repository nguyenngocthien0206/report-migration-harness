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

## harness sql

| Lệnh | Việc |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Kiểm tra một file canonical SQL theo spec của transform và danh mục hàm. Mã thoát 1 khi có lỗi. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | In SQL của nền tảng P. File không qua kiểm tra thì không được render; nền tảng thiếu `typemap.yaml` hoặc `functions.yaml` cho mã thoát 2. |

Chi tiết: [Canonical SQL](canonical-sql.md).
