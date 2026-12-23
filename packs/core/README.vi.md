# Gói core

<!-- status: draft-needs-sme-review (phần entity chuẩn và chỉ số, thêm ở bản 1.1.0) -->

Gói core chứa phần tri thức dùng chung cho mọi ngành: thuật ngữ, check và profile parity dùng chung,
cùng một nhóm nhỏ chỉ số về giao dịch tính trên một entity chuẩn dùng chung. Các chỉ số đặc thù của
ngành, như doanh thu thuần của bán lẻ hay tỷ lệ rời mạng của viễn thông, thuộc về các gói ngành.

## Gói cung cấp những gì

- **Thuật ngữ** (`glossary/terms.yaml`): các thuật ngữ chung về dữ liệu và báo cáo bằng tiếng Anh
  và tiếng Việt, như ngày nghiệp vụ, múi giờ nghiệp vụ, đồng tiền báo cáo, mức chi tiết dữ liệu,
  ngưỡng sai lệch cho phép, khớp số liệu và chênh lệch đối soát.
- **Check** (`checks/`): các check chất lượng dữ liệu viết bằng SQL chuẩn (canonical SQL). Mỗi
  check trả về các dòng vi phạm và có sẵn ví dụ đạt và không đạt.
  - `non_negative`: giá trị nhỏ hơn 0. Giá trị null không bị coi là vi phạm.
  - `expected_currency`: mã tiền tệ khác với tham số `currency` (mặc định `VND`). Giá trị null là
    vi phạm.
  - `expected_timezone`: tên múi giờ khác với tham số `timezone` (mặc định `Asia/Ho_Chi_Minh`).
    Giá trị null là vi phạm.
  - `date_continuity`: thiếu ngày giữa hai ngày của cùng một chuỗi số liệu theo ngày. Mức độ là
    cảnh báo, vì có chuỗi bỏ qua ngày vì lý do chính đáng.
- **Profile parity** (`parity-profiles/`): giá trị mặc định cho parity spec của một migration.
  - `default`: so sánh chính xác, có cắt khoảng trắng.
  - `counts`: so sánh chính xác, có kiểm tra số tổng.
  - `financial_amounts`: mỗi số tiền lệch tối đa một đơn vị tiền nhỏ nhất, có kiểm tra số tổng.

Giá trị mặc định theo D-038: đồng tiền báo cáo là VND và múi giờ nghiệp vụ là `Asia/Ho_Chi_Minh`.
Cả hai đều là tham số, không phải giá trị cố định. Gói core không bao giờ đặt múi giờ nghiệp vụ cho
báo cáo: hợp đồng dữ liệu đầu ra của báo cáo khai báo giá trị này.

## Chỉ số

Các chỉ số đọc entity chuẩn `transactions` (`reference-contracts/transactions.odcs.yaml`): mỗi dòng
là một giao dịch bán hoặc hoàn tiền, gồm ngày nghiệp vụ, số tiền dương đã quy về đồng tiền báo cáo,
trạng thái (`completed`, `pending`, `cancelled`), cờ xóa mềm và mã khách hàng (có thể trống). Mọi chỉ
số đều tính theo ngày của `transaction_date`; ngày không có dòng nào thỏa điều kiện thì không có dòng
kết quả. Mỗi chỉ số có ít nhất ba fixture trong `metrics/fixtures/<id>/`: một trường hợp thông
thường, một trường hợp biên và một trường hợp đặc biệt.

| Chỉ số | Loại | Định nghĩa |
| --- | --- | --- |
| `gross_sales_amount` | simple | Tổng giá trị các giao dịch bán đã hoàn tất và chưa bị xóa. |
| `refund_amount` | simple | Tổng giá trị các giao dịch hoàn tiền đã hoàn tất và chưa bị xóa, tính vào chính ngày hoàn tiền. |
| `paying_customers` | simple | Số khách hàng khác nhau có giao dịch bán đã hoàn tất; giao dịch vãng lai không tính. Không cộng dồn được qua các ngày. |
| `sales_per_paying_customer` | ratio | `gross_sales_amount / paying_customers`; trả về null khi không có khách hàng nào. |
| `net_sales_amount` | derived | `gross_sales_amount - refund_amount`, thành phần nào không có thì tính là 0; ngày chỉ có hoàn tiền sẽ ra số âm. |
| `gross_sales_amount_7d` | cumulative | `gross_sales_amount` của ngày đó và sáu ngày dương lịch liền trước. |

Mặc định không tính giao dịch đang chờ xử lý (`pending`); tham số `include_pending` cho phép tính
thêm các giao dịch này. Số tiền được làm tròn 2 chữ số thập phân sau khi tổng hợp. Các chỉ số không
bao giờ quy đổi tiền tệ hay múi giờ: hợp đồng dữ liệu đầu vào của dự án phải cung cấp sẵn ngày
nghiệp vụ và một đồng tiền báo cáo duy nhất (D-038).

## Các gói ngành dùng gói core như thế nào

- Khai báo `depends_on: [{name: core, version: "^1.0"}]` trong `pack.yaml`.
- Dùng lại các thuật ngữ ở đây thay vì định nghĩa lại trong glossary của ngành. (`related` chỉ
  liên kết các thuật ngữ trong cùng một tệp.)
- Gắn một check của core vào một cột bằng cách ánh xạ alias đầu vào (`checked`) và các cột vai trò
  (`value`, `currency_code`, `timezone_name`, `day`, `series`), và ghi đè tham số khi cần.
- Xây dựng profile parity của ngành từ một profile của core, và ghi rõ lý do cho mọi ngưỡng sai
  lệch lớn hơn 0.
- Tham chiếu một chỉ số của core từ hợp đồng dữ liệu mart bằng `harness.metricRef: core/<metric>@1`,
  sau khi ánh xạ các cột đầu vào của mart sang `transactions` bằng `harness.columnMap`.
