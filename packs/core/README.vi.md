<!-- packs/core/README.vi.md - status: draft-needs-sme-review -->
# Gói core

Gói core chứa phần tri thức dùng chung cho mọi ngành. Gói này không có KPI và không có entity
chuẩn: những thành phần đó thuộc về các gói ngành.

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

## Các gói ngành dùng gói core như thế nào

- Khai báo `depends_on: [{name: core, version: "^1.0"}]` trong `pack.yaml`.
- Dùng lại các thuật ngữ ở đây thay vì định nghĩa lại trong glossary của ngành. (`related` chỉ
  liên kết các thuật ngữ trong cùng một tệp.)
- Gắn một check của core vào một cột bằng cách ánh xạ alias đầu vào (`checked`) và các cột vai trò
  (`value`, `currency_code`, `timezone_name`, `day`, `series`), và ghi đè tham số khi cần.
- Xây dựng profile parity của ngành từ một profile của core, và ghi rõ lý do cho mọi ngưỡng sai
  lệch lớn hơn 0.
