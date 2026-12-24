<!-- status: draft-needs-sme-review -->
# Gói bán lẻ và thương mại điện tử

Gói này chứa phần tri thức dùng chung cho các báo cáo bán lẻ và thương mại điện tử: thuật ngữ, chỉ số có
fixture, entity chuẩn, check, profile parity và ghi chú về hệ thống nguồn. Gói xây dựng trên gói core; các
thuật ngữ (ngày nghiệp vụ, đồng tiền báo cáo, ảnh chụp dữ liệu) và check của core không được lặp lại ở đây.

## Gói cung cấp những gì

- **Thuật ngữ** (`glossary/terms.yaml`): các thuật ngữ về đơn hàng, trả hàng, tồn kho, cửa hàng và cửa hàng
  trực tuyến bằng tiếng Anh và tiếng Việt.
- **Chỉ số** (`metrics/`): 12 KPI và 6 chỉ số thành phần để tính ra chúng, mỗi chỉ số có ít nhất ba fixture,
  phép tính được ghi ngay trong tệp.
- **Entity chuẩn** (`reference-contracts/`): 8 bảng mà các chỉ số và check dựa vào.
- **Check** (`checks/`): 6 quy tắc viết bằng SQL chuẩn (canonical SQL), mỗi quy tắc có ví dụ đạt và không đạt.
- **Profile parity** (`parity-profiles/`): giá trị mặc định cho parity spec của một migration.
- **Ghi chú về hệ thống nguồn** (`source-systems/`): những điểm bất thường hay gặp ở hệ thống đơn hàng, cửa
  hàng trực tuyến và tồn kho, cùng các câu hỏi cần đặt ra. Ghi chú nói về loại hệ thống, không nói về sản
  phẩm cụ thể nào.
- **Migration**: `RET-001` (doanh thu thuần theo tháng và khu vực), `RET-002` (sản phẩm bán chạy nhất) và
  `RET-003` (vòng quay hàng tồn kho theo cửa hàng).

## Entity chuẩn

| Entity | Mỗi dòng là một |
| --- | --- |
| `orders` | đơn hàng |
| `order_lines` | dòng hàng trong đơn, kèm ngày và trạng thái của đơn |
| `returns` | lần trả hàng của một dòng hàng, kèm trạng thái của đơn |
| `inventory_snapshots` | bộ quý, cửa hàng và mặt hàng, gồm số tồn đầu quý và cuối quý |
| `products` | mặt hàng |
| `stores` | cửa hàng, cửa hàng trực tuyến hoặc kho |
| `customers` | khách hàng đã biết, không có tên hay thông tin liên hệ |
| `web_sessions` | phiên truy cập trang web hoặc ứng dụng bán hàng |

Mọi ngày đều là ngày nghiệp vụ theo múi giờ của báo cáo; dữ liệu đầu vào của dự án phải chuyển đổi sẵn
(D-038). Mỗi chỉ số chỉ đọc một entity, nên dòng hàng và lần trả hàng mang sẵn ngày, trạng thái và cờ xóa mà
chúng cần.

## Chỉ số

Chỉ số theo ngày được tính theo ngày ghi trong bảng; các chỉ số còn lại có ngày đầu kỳ ở cột `period_start`,
riêng hai chỉ số thành phần về tồn kho là `quarter_start`. Kỳ không có dòng nào thỏa điều kiện thì không có
dòng kết quả.

| Chỉ số | Loại | Tính theo | Định nghĩa |
| --- | --- | --- | --- |
| `gross_merchandise_value` | simple | ngày đặt hàng | Thành tiền các dòng hàng đã gồm VAT, không tính đơn đã hủy. |
| `net_revenue` | simple | ngày đặt hàng | Tổng giá trị đơn hàng không gồm VAT; chưa trừ hàng trả lại. |
| `orders_count` | simple | ngày đặt hàng | Số đơn chưa hủy và chưa bị xóa. |
| `average_order_value` | ratio | ngày đặt hàng | `net_revenue / orders_count` |
| `units_sold` | simple | ngày đặt hàng | Tổng số lượng trên các dòng hàng; chưa trừ hàng trả lại. |
| `basket_size` | ratio | ngày đặt hàng | `units_sold / orders_count` |
| `units_returned` (thành phần) | simple | ngày trả hàng | Tổng số lượng trả lại. |
| `return_rate` | derived | tháng | `units_returned / units_sold` |
| `refund_amount` | simple | ngày trả hàng | Số tiền đã hoàn cho khách, gồm VAT. |
| `cost_of_goods_sold` (thành phần) | simple | ngày đặt hàng | Số lượng nhân giá vốn đơn vị; chưa trừ hàng trả lại. |
| `average_inventory_value` (thành phần) | simple | quý | (đầu quý + cuối quý) / 2, theo giá vốn. |
| `closing_inventory_units` (thành phần) | simple | quý | Số lượng tồn vào ngày cuối quý. |
| `inventory_turnover` | derived | quý | `cost_of_goods_sold / average_inventory_value` |
| `stock_cover_days` | derived | quý | Tồn kho bình quân nhân 90 ngày, chia cho giá vốn hàng bán. |
| `sell_through_rate` | derived | quý | Số lượng bán / (số lượng bán + số lượng tồn cuối quý). |
| `web_sessions_count` (thành phần) | simple | ngày truy cập | Số phiên truy cập, không tính bot. |
| `converted_sessions_count` (thành phần) | simple | ngày truy cập | Số phiên có ít nhất một đơn hàng. |
| `conversion_rate` | ratio | ngày truy cập | `converted_sessions_count / web_sessions_count` |

Tỷ số của một tháng hay một quý được tính từ số tổng của cả kỳ, không bao giờ tính từ các tỷ số theo ngày.
Việc làm tròn thực hiện sau khi tổng hợp: `net_revenue` và `average_order_value` làm tròn đến hàng đơn vị,
các số tiền khác 2 chữ số thập phân, các tỷ số 4 chữ số, `stock_cover_days` 1 chữ số.

## Định nghĩa được chọn khi thực tế có nhiều cách tính

| Câu hỏi | Gói này | Cách khác cũng được dùng |
| --- | --- | --- |
| Có tính đơn đang xử lý không? | Có, ở mọi chỉ số. Chỉ `net_revenue` có tham số `include_pending` để bỏ các đơn này ra. | Chỉ tính đơn đã hoàn tất, như kế toán. |
| GMV có gồm đơn đã hủy không? | Không; tham số `include_cancelled` cho phép tính thêm. | Tính mọi đơn đã đặt. |
| Doanh thu thuần đã trừ hàng trả lại chưa? | Chưa, mới chỉ trừ VAT và chiết khấu. | Đã trừ hàng bán bị trả lại, như kế toán Việt Nam. |
| Giá trị đơn hàng trung bình có gồm VAT không? | Không. | Có, theo số tiền khách trả. |
| Hàng trả lại tính vào lúc nào? | Ngày khách trả hàng. | Kỳ của đơn hàng gốc. |
| Tỷ lệ trả hàng tính theo số lượng? | Đúng. | Theo giá trị, hoặc theo số đơn. |
| Có trừ giá vốn của hàng trả lại không? | Không. | Có, khi hàng được nhập lại kho. |
| Tồn kho bình quân tính thế nào? | Đầu quý và cuối quý. | Mọi ngày cuối tháng, hoặc từng ngày. |
| Vòng quay tính theo năm? | Không, theo quý. | Quy đổi ra cả năm, cao gấp khoảng bốn lần. |
| Một quý có bao nhiêu ngày? | 90, là tham số `days_in_period`. | Đúng số ngày thực tế, từ 90 đến 92. |
| Tỷ lệ bán hết hàng so với lượng nào? | Số lượng bán cộng số lượng còn tồn. | Số lượng nhập trong kỳ. |
| Tỷ lệ chuyển đổi theo phiên hay theo người? | Theo phiên, không tính bot. | Theo người truy cập. |
| Quy mô giỏ hàng là gì? | Số sản phẩm mỗi đơn. | Số dòng hàng mỗi đơn, hoặc số tiền. |

Tỷ số trả về null khi mẫu số bằng 0 hoặc không có. Khi chỉ tử số không có dòng nào, `return_rate` và
`inventory_turnover` bằng 0: tháng đó không ai trả hàng, hoặc quý đó không bán được gì.

## Tiền tệ

Mọi số tiền đều có loại tiền ở cột `currency_code`, và mỗi chỉ số chỉ cộng các số tiền cùng một loại tiền. Gói
này không quy đổi: dự án có nhiều loại tiền phải quy đổi ngay trong dữ liệu đầu vào (D-038).

## Check

| Check | Mức độ | Phát hiện |
| --- | --- | --- |
| `order_lines_sum_equals_order_total` | lỗi | đơn có tổng các dòng hàng khác tổng đơn |
| `order_line_without_product` | lỗi | dòng hàng có mã không nằm trong danh mục sản phẩm |
| `return_quantity_exceeds_sold` | lỗi | trả nhiều hơn số đã bán, hoặc không tìm thấy dòng hàng gốc |
| `return_before_order` | lỗi | ngày trả hàng sớm hơn ngày đặt hàng |
| `opening_stock_equals_previous_closing` | lỗi | tồn đầu quý khác tồn cuối quý trước |
| `negative_stock` | cảnh báo | số tồn nhỏ hơn 0 |

## Profile parity

- `retail_sales`: so sánh chính xác, có kiểm tra số tổng. Dùng cho số tiền, số lượng và số đếm.
- `inventory`: tỷ số được lệch một đơn vị ở chữ số thập phân thứ tư, không kiểm tra số tổng. Dùng cho báo cáo có
  vòng quay hàng tồn kho hoặc tỷ số khác.

## Cách sử dụng

- Khai báo một hợp đồng dữ liệu `in.*` hiện thực một entity chuẩn bằng
  `harness.implementsReference: retail-ecommerce/orders@1` và ánh xạ các cột bằng `harness.columnMap`.
- Gắn chỉ số cho một cột của mart bằng `harness.metricRef: retail-ecommerce/net_revenue@1`. Khi đó
  `harness verify` sẽ chạy các fixture trên mart.
- Báo cáo cũ dùng định nghĩa khác thì giữ nguyên định nghĩa đó: khớp số liệu mới là căn cứ, không phải gói này.
  Ghi rõ khác biệt trong `analysis.md` và không gắn tham chiếu chỉ số.

## Nguồn

Nội dung do dự án tự viết: tên gọi, định nghĩa, fixture và ghi chú. Không mở hay sao chép bất kỳ mô hình dữ liệu
ngành nào (D-053).
