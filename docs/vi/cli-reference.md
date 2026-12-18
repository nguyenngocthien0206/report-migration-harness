# Tham chiếu CLI

Toàn bộ lệnh và tùy chọn. Trang này sẽ được sinh tự động.

## Trạng thái

Bản khung. Trang này được viết khi giải [`docs-and-ci`](../problems/docs-and-ci.md).

## harness sql

| Lệnh | Việc |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Kiểm tra một file canonical SQL theo spec của transform và danh mục hàm. Mã thoát 1 khi có lỗi. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | In SQL của nền tảng P. File không qua kiểm tra thì không được render; nền tảng thiếu `typemap.yaml` hoặc `functions.yaml` cho mã thoát 2. |

Chi tiết: [Canonical SQL](canonical-sql.md).
