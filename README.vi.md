# report-migration-harness

[English](README.md)

Bộ công cụ trung lập giúp AI agent chuyển báo cáo cũ (dữ liệu xuất từ SQL Server và các workbook Excel dựng trên đó) sang nền tảng dữ liệu hiện đại, kèm bằng chứng số mới khớp số cũ.

## Cách hoạt động

Agent viết ý định ở dạng trung lập: contract, spec và một phương ngữ SQL duy nhất. Binding biến chúng thành artifact cho từng tool. Core không bao giờ import tool, và CI kiểm tra điều này.

## Bắt đầu nhanh

```bash
uv sync --extra dev-all
uv run harness --version
uv run harness bindings list
```

## Trạng thái

Đang ở giai đoạn đầu. Mới có khung project: binding đã đăng ký nhưng chưa được hiện thực. Xem [PROGRESS.md](PROGRESS.md).

## Tài liệu

- [Bắt đầu](docs/vi/getting-started.md)
- [Đặc tả](docs/SPEC.md)
- [Các problem đang giải](docs/problems/README.md)

## Giấy phép

[MIT](LICENSE)
