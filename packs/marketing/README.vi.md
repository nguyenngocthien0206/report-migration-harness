# Gói marketing

Gói này chứa phần tri thức dùng chung cho các báo cáo về quảng cáo: thuật ngữ, chỉ số có fixture, entity chuẩn,
check, profile parity và ghi chú về hệ thống nguồn. Gói xây dựng trên gói core; các thuật ngữ (ngày nghiệp vụ,
tỷ giá, đồng tiền báo cáo) và check của core không được lặp lại ở đây.

## Gói cung cấp những gì

- **Thuật ngữ** (`glossary/terms.yaml`): các thuật ngữ về chi phí, chiến dịch, lượt chạm, phân bổ và chuyển đổi
  bằng tiếng Anh và tiếng Việt.
- **Chỉ số** (`metrics/`): 11 KPI và 3 chỉ số thành phần hoặc dùng để so sánh, mỗi chỉ số có ít nhất ba fixture,
  phép tính được ghi ngay trong tệp.
- **Entity chuẩn** (`reference-contracts/`): 5 bảng mà các chỉ số và check dựa vào.
- **Check** (`checks/`): 7 quy tắc viết bằng SQL chuẩn (canonical SQL), mỗi quy tắc có ví dụ đạt và không đạt.
- **Profile parity** (`parity-profiles/`): giá trị mặc định cho parity spec của một migration.
- **Ghi chú về hệ thống nguồn** (`source-systems/`): những điểm bất thường hay gặp ở tệp xuất từ nền tảng quảng
  cáo, công cụ phân tích web và đơn hàng trực tuyến, cùng các câu hỏi cần đặt ra. Ghi chú nói về loại hệ thống,
  không nói về sản phẩm cụ thể nào.
- **Migration**: `MKT-001` (chi phí, doanh thu và ROAS của chiến dịch theo tháng) và `MKT-002` (số đơn và doanh
  thu theo kênh).

## Entity chuẩn

| Entity | Mỗi dòng là một |
| --- | --- |
| `campaigns` | chiến dịch, kèm kênh và trạng thái hiện tại |
| `ad_spend_daily` | cặp chiến dịch và ngày có hoạt động trên nền tảng quảng cáo |
| `touchpoints` | lượt truy cập của khách vào cửa hàng, có hoặc không gắn chiến dịch |
| `conversions` | đơn hàng trực tuyến, kèm lượt chạm chiến dịch cuối trước đó |
| `fx_rates` | bộ ngày, cặp tiền tệ và loại tỷ giá |

Các mốc thời gian được ghi theo UTC. `conversion_date` là ngày nghiệp vụ theo múi giờ của báo cáo; dữ liệu đầu vào
của dự án phải chuyển đổi sẵn (D-038). `spend_date` là ngày do nền tảng báo cáo, theo múi giờ của tài khoản quảng
cáo. `visitor_id` gắn với thiết bị của một người: cột này không bắt buộc trong `conversions` và không được đưa vào
mart.

## Chỉ số

Chỉ số theo ngày được tính theo ngày ghi trong bảng. Chỉ số theo tháng có ngày đầu tháng ở cột `period_start`. Kỳ
không có dòng nào thỏa điều kiện thì không có dòng kết quả.

| Chỉ số | Loại | Tính theo | Định nghĩa |
| --- | --- | --- | --- |
| `ad_spend` | simple | ngày phát sinh chi phí | Số tiền các nền tảng tính cho việc chạy quảng cáo, bằng VND. |
| `impressions` | simple | ngày phát sinh chi phí | Số lần quảng cáo được hiển thị. |
| `clicks` | simple | ngày phát sinh chi phí | Số lượt nhấp vào quảng cáo. |
| `ctr` | ratio | ngày phát sinh chi phí | `clicks / impressions` |
| `cpc` | ratio | ngày phát sinh chi phí | `ad_spend / clicks` |
| `cpm` | derived | ngày phát sinh chi phí | `ad_spend * 1000 / impressions` |
| `conversions` | simple | ngày đặt hàng | Số đơn hàng trực tuyến, có hoặc không gắn chiến dịch. |
| `conversion_revenue` (thành phần) | simple | ngày đặt hàng | Giá trị của mọi đơn hàng, bằng VND. |
| `attributed_revenue` | simple | ngày đặt hàng | Giá trị các đơn có lượt chạm chiến dịch cuối nằm trong thời gian nhìn lại, bằng VND. |
| `attributed_conversions` (thành phần) | simple | ngày đặt hàng | Số lượng của chính các đơn đó. |
| `new_customers` (thành phần) | simple | ngày đặt hàng | Số đơn là đơn đầu tiên của khách. |
| `cpa` | ratio | tháng | `ad_spend / attributed_conversions` |
| `roas` | ratio | tháng | `attributed_revenue / ad_spend` |
| `cac` | ratio | tháng | `ad_spend / new_customers` |

Việc làm tròn thực hiện sau khi cộng: số tiền và các chỉ số chi phí lấy 2 chữ số thập phân, `ctr` và `roas` lấy 4
chữ số. Tỷ số của nhiều chiến dịch, nhiều ngày hoặc nhiều tháng được tính lại từ số tổng, không bao giờ lấy trung
bình của các tỷ số.

Tỷ số trả về null khi mẫu số bằng 0 hoặc khi một thành phần không có dòng nào trong kỳ. Điều này áp dụng cả với
`roas` của tháng có chi phí nhưng không có doanh thu gán cho chiến dịch: chỉ số trả về null, không phải 0.

## Phân bổ chuyển đổi

`conversions` lưu lượt chạm chiến dịch cuối của mọi đơn hàng, dù lượt đó đã cũ bao lâu. Sau đó, `attributed_revenue`
và `attributed_conversions` chỉ giữ các đơn có lượt chạm cách đơn hàng không quá `lookback_days` ngày (mặc định là
7). Giới hạn được tính theo thời gian chính xác: lượt chạm đúng 7 lần 24 giờ trước khi đặt hàng vẫn được tính, sớm
hơn một phút thì không. Hãy đặt tham số này giống nhau ở cả hai chỉ số, nếu không `cpa` và `roas` sẽ nói về hai tập
đơn hàng khác nhau.

Check `last_touch_equals_touchpoints` tìm lại lượt chạm chiến dịch cuối từ bảng `touchpoints`.

## Tiền tệ

Chi phí quảng cáo thường được thanh toán bằng USD, còn doanh thu thu về bằng VND. Vì vậy các chỉ số tiền tệ quy đổi
qua `fx_rates` (D-038):

- Mỗi khoản tiền được nhân với tỷ giá từ loại tiền của nó sang VND, loại `FIRST_DAY`, ghi ngày đầu tiên của tháng
  phát sinh. Không dùng tỷ giá theo ngày hay tỷ giá của tháng khác.
- Khoản tiền bằng VND được giữ nguyên và không cần tỷ giá.
- Kỳ có một khoản tiền thiếu tỷ giá thì trả về null, không cộng phần còn lại. Mọi tỷ số dựa trên đó cũng là null.

Check `spend_without_rate` liệt kê các tháng và loại tiền đang chờ tỷ giá.

## Định nghĩa được chọn khi thực tế có nhiều cách tính

| Câu hỏi | Gói này | Cách khác cũng được dùng |
| --- | --- | --- |
| Đơn hàng được tính cho lượt chạm nào? | Lượt cuối từ một chiến dịch, tính trọn cả đơn. | Lượt đầu tiên, hoặc mọi lượt chạm, mỗi lượt một phần. |
| Truy cập trực tiếp có được tính không? | Không, được bỏ qua. | Có, lấy lượt truy cập cuối bất kể nguồn, nên ít đơn gắn với chiến dịch hơn. |
| Lượt chạm được phép cũ bao lâu? | 7 ngày, tính theo thời gian chính xác (`lookback_days`). | 28 hoặc 30 ngày, hoặc tính tròn theo ngày; cả hai gán nhiều đơn hơn cho chiến dịch. |
| Quảng cáo chỉ được xem có được tính không? | Không. | Có, trong báo cáo của nhiều nền tảng quảng cáo. |
| CPA tính trên những đơn nào? | Đơn có lượt chạm chiến dịch cuối trong thời gian nhìn lại. | Mọi đơn hàng, cho ra chi phí thấp hơn. |
| CAC tính trên những khách nào? | Mọi khách hàng mới, có hoặc không đến từ chiến dịch. | Chỉ khách có lượt chạm chiến dịch, cho ra chi phí cao hơn. |
| CPA, ROAS và CAC gồm chi phí nào? | Số tiền nền tảng quảng cáo tính. | Cộng thêm phí đại lý, nội dung, công cụ và tiền lương. |
| Thế nào là khách hàng mới? | Khách đặt đơn đầu tiên tại cửa hàng; chưa xác định được thì không tính là mới. | Tính cả khách quay lại sau một năm trở lên. |
| Dùng tỷ giá nào? | Tỷ giá ngày đầu tháng. | Tỷ giá trong ngày, bình quân tháng hoặc tỷ giá trên hóa đơn. |
| Doanh thu là số nào? | Giá trị tại thời điểm đặt hàng. | Giá trị sau khi trừ đơn hủy và hàng trả lại. |
| Chiến dịch phải ở trạng thái nào? | Trạng thái nào cũng được; chiến dịch tạm dừng vẫn giữ chi phí và đơn hàng của mình. | Chỉ các chiến dịch đang chạy. |
| Đơn hàng thuộc tháng nào? | Tháng đặt hàng. | Tháng khách nhấp quảng cáo, để chi phí và đơn hàng nằm cùng kỳ. |

## Check

| Check | Mức độ | Phát hiện |
| --- | --- | --- |
| `last_touch_equals_touchpoints` | lỗi | đơn hàng có lượt chạm chiến dịch cuối đã lưu khác với dữ liệu lượt chạm |
| `last_touch_after_conversion` | lỗi | đơn hàng có lượt chạm chiến dịch cuối muộn hơn thời điểm đặt hàng |
| `order_appears_twice` | lỗi | đơn hàng có nhiều hơn một dòng |
| `rate_appears_twice` | lỗi | ngày và loại tiền có nhiều hơn một tỷ giá cùng loại, làm khoản tiền bị nhân lên |
| `spend_without_rate` | lỗi | tháng và loại tiền có chi phí nhưng chưa có tỷ giá |
| `spend_without_campaign` | lỗi | chi phí của chiến dịch không có trong danh sách |
| `clicks_above_impressions` | cảnh báo | ngày và chiến dịch có số lượt nhấp lớn hơn số lượt hiển thị |

## Profile parity

- `campaign_performance`: tỷ số được lệch một đơn vị ở chữ số thập phân thứ tư, không kiểm tra số tổng. Số tiền có 2
  chữ số thập phân và số đếm vẫn phải bằng nhau. Báo cáo không có tỷ số thì đặt `fail_on_total` là true trong
  manifest.

## Cách sử dụng

- Khai báo một hợp đồng dữ liệu `in.*` hiện thực một entity chuẩn bằng
  `harness.implementsReference: marketing/conversions@1` và ánh xạ các cột bằng `harness.columnMap`. Nguồn chỉ có
  một loại tiền thì ánh xạ thành hằng số: `currency_code: {const: USD}`.
- Gắn chỉ số cho một cột của mart bằng `harness.metricRef: marketing/roas@1`. Khi đó `harness verify` sẽ chạy các
  fixture trên mart.
- Báo cáo cũ dùng định nghĩa khác thì giữ nguyên định nghĩa đó: khớp số liệu mới là căn cứ, không phải gói này. Ghi
  rõ khác biệt trong `analysis.md` và không gắn tham chiếu chỉ số.

## Nguồn

Nội dung do dự án tự viết: tên gọi, định nghĩa, fixture và ghi chú. Không mở hay sao chép bất kỳ mô hình dữ liệu
ngành nào (D-053). Mọi số tiền, tỷ giá và mã chiến dịch trong fixture đều là số liệu giả định.
