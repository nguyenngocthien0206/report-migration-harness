# Bắt đầu

Cài đặt harness và kiểm tra nó chạy được.

## Yêu cầu

- [uv](https://docs.astral.sh/uv/). Nếu máy chưa có Python 3.12, uv sẽ tự cài.
- Git.
- Không bắt buộc: Docker có Compose, khoảng 2 GB RAM trống và CPU x86-64, để chạy SQL Server của demo.

## Cài đặt

```bash
uv sync --extra dev-all
uv run harness --version
```

## Kiểm tra cài đặt

```bash
uv run harness doctor
uv run harness bindings list
```

`doctor` kiểm tra môi trường. `bindings list` liệt kê mọi binding, trạng thái mục tiêu, đã được hiện thực chưa, và các package của nó đã cài chưa.

## Dựng demo

Demo là một hệ thống cũ giả lập: 3 database, 8 workbook Excel, một thư mục nhận file mỗi ngày và một API. Không có gì trong đó lấy từ công ty thật.

```bash
uv run harness demo setup
```

Lệnh chạy dưới 30 giây. Lần đầu còn phải tải image SQL Server, chiếm gần 2 GB trên đĩa.

| Thành phần | Ở đâu |
| --- | --- |
| Database dạng file DuckDB | `.local/legacy/` |
| SQL Server 2019 | `127.0.0.1:14330`, user `sa`, mật khẩu trong `.local/demo-sa-password` |
| File chi phí quảng cáo mỗi ngày | `.local/drops/adspend/` |
| API touchpoint | `http://127.0.0.1:8765/touchpoints`, token trong `.local/demo-api-token` (hoặc token của bạn trong `WEB_ANALYTICS_TOKEN`) |
| Workbook và T-SQL | `inventory/sources/` |

- **Giấy phép:** bật SQL Server nghĩa là chấp nhận [điều khoản của Microsoft](https://go.microsoft.com/fwlink/?linkid=857698) cho bản Developer, chỉ dùng để phát triển và kiểm thử.
- **Không có Docker:** dùng `--no-docker`. Khi Docker không trả lời, lệnh cũng tự làm vậy và in cảnh báo. Các phần khác vẫn chạy, và kết quả của hệ thống cũ lấy từ bản DuckDB (`emulated`).
- **Trên máy ARM**, ví dụ Apple Silicon, SQL Server bị bỏ qua: Microsoft chỉ phát hành image cho x86-64 và không hỗ trợ giả lập.
- **Cổng đang bận:** truyền `--api-port` hoặc `--sql-port`.

Thay đổi dữ liệu nguồn như một hệ thống đang chạy, hoặc xóa hết:

```bash
uv run harness demo mutate
uv run harness demo reset
```

## Trạng thái

Phần migrate các báo cáo demo thuộc những [problem](../problems/README.md) sau.
