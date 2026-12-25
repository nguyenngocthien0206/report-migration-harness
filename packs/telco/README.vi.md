# Gói viễn thông

Gói này chứa phần tri thức dùng chung cho các báo cáo của nhà mạng di động: thuật ngữ, chỉ số có fixture,
entity chuẩn, check, profile parity và ghi chú về hệ thống nguồn. Gói xây dựng trên gói core; các thuật ngữ
(ngày nghiệp vụ, đồng tiền báo cáo, ảnh chụp dữ liệu) và check của core không được lặp lại ở đây.

## Gói cung cấp những gì

- **Thuật ngữ** (`glossary/terms.yaml`): các thuật ngữ về thuê bao, rời mạng, sử dụng dịch vụ, nạp tiền và
  chuyển mạng giữ số bằng tiếng Anh và tiếng Việt.
- **Chỉ số** (`metrics/`): 9 KPI và 9 chỉ số thành phần để tính ra chúng, mỗi chỉ số có ít nhất ba fixture,
  phép tính được ghi ngay trong tệp.
- **Entity chuẩn** (`reference-contracts/`): 5 bảng mà các chỉ số và check dựa vào.
- **Check** (`checks/`): 6 quy tắc viết bằng SQL chuẩn (canonical SQL), mỗi quy tắc có ví dụ đạt và không đạt.
- **Profile parity** (`parity-profiles/`): giá trị mặc định cho parity spec của một migration.
- **Ghi chú về hệ thống nguồn** (`source-systems/`): những điểm bất thường hay gặp ở hệ thống tính cước, nạp
  tiền, bản ghi sử dụng và quản lý thuê bao, cùng các câu hỏi cần đặt ra. Ghi chú nói về loại hệ thống, không
  nói về sản phẩm cụ thể nào.
- **Migration**: `TEL-001` (ARPU theo tháng), `TEL-002` (rời mạng theo loại thuê bao) và `TEL-003` (nạp tiền
  theo giờ và kênh).

## Entity chuẩn

| Entity | Mỗi dòng là một |
| --- | --- |
| `subscribers` | thuê bao, kèm đầu số, ngày kích hoạt và ngày chuyển mạng đi |
| `plans` | gói cước, kèm cước thuê bao tháng |
| `recharges` | lượt nạp tiền thành công, kèm kênh báo cáo |
| `usage_daily` | cặp thuê bao và ngày có phát sinh sử dụng; ngày không sử dụng thì không có dòng |
| `subscriber_status_history` | cặp tháng và thuê bao, có ba cờ cho biết thuê bao có hoạt động hay không: cuối tháng trước, cuối ngày đầu tháng và cuối ngày cuối tháng |

Không entity nào chứa số điện thoại đầy đủ hay tên khách hàng. Mọi ngày đều là ngày nghiệp vụ theo múi giờ của
báo cáo; dữ liệu đầu vào của dự án phải chuyển đổi sẵn (D-038). `recharged_at` là mốc thời gian duy nhất và
được ghi theo UTC.

## Chỉ số

Chỉ số theo ngày được tính theo ngày ghi trong bảng. Chỉ số theo tháng có ngày đầu tháng ở cột `month_start`,
hoặc `usage_date` nếu tính từ dữ liệu sử dụng. Kỳ không có dòng nào thỏa điều kiện thì không có dòng kết quả.

| Chỉ số | Loại | Tính theo | Định nghĩa |
| --- | --- | --- | --- |
| `active_subscribers` | simple | tháng | Số thuê bao hoạt động vào cuối tháng. |
| `net_adds` | simple | tháng | Số thuê bao hoạt động cuối tháng trừ số cuối tháng trước. |
| `opening_active_subscribers` (thành phần) | simple | tháng | Số thuê bao hoạt động vào cuối ngày đầu tháng. |
| `churned_subscribers` (thành phần) | simple | tháng | Hoạt động vào cuối ngày đầu tháng nhưng không còn hoạt động vào cuối tháng. |
| `churn_rate` | ratio | tháng | `churned_subscribers / opening_active_subscribers` |
| `prepaid_active_subscribers` (thành phần) | simple | tháng | Số thuê bao trả trước hoạt động vào cuối tháng. |
| `prepaid_postpaid_mix` | ratio | tháng | `prepaid_active_subscribers / active_subscribers`, tức tỷ trọng trả trước. |
| `usage_revenue` (thành phần) | simple | ngày sử dụng | Cước sử dụng dịch vụ. |
| `total_voice_minutes` (thành phần) | simple | ngày sử dụng | Số phút gọi. |
| `total_data_mb` (thành phần) | simple | ngày sử dụng | Dung lượng dữ liệu di động tính bằng MB. |
| `active_subscriber_days` (thành phần) | simple | ngày sử dụng | Số cặp thuê bao và ngày có phát sinh sử dụng. |
| `calendar_days_in_month` (thành phần) | simple | tháng | Số ngày dương lịch của tháng, từ 28 đến 31. |
| `average_daily_active_subscribers` (thành phần) | derived | tháng | `active_subscriber_days / calendar_days_in_month` |
| `arpu` | derived | tháng | Doanh thu sử dụng dịch vụ chia cho số thuê bao hoạt động bình quân ngày. |
| `mou` | derived | tháng | Số phút gọi chia cho số thuê bao hoạt động bình quân ngày. |
| `data_usage_per_subscriber` | derived | tháng | Số MB chia cho số thuê bao hoạt động bình quân ngày. |
| `recharge_amount` | simple | ngày nạp tiền | Số tiền khách đã nạp. |
| `recharge_count` | simple | ngày nạp tiền | Số lượt nạp tiền thành công. |

Mọi chỉ số về sử dụng dịch vụ đều không tính SIM test. `arpu`, `mou` và `data_usage_per_subscriber` được tính từ
số tổng của tháng, bằng số tổng nhân số ngày dương lịch rồi chia cho số ngày thuê bao hoạt động, không bao giờ
tính từ số bình quân đã làm tròn. Việc làm tròn thực hiện sau khi tổng hợp: số tiền, `mou` và
`data_usage_per_subscriber` lấy 2 chữ số thập phân, các tỷ số và `average_daily_active_subscribers` lấy 4 chữ số.

## Định nghĩa được chọn khi thực tế có nhiều cách tính

| Câu hỏi | Gói này | Cách khác cũng được dùng |
| --- | --- | --- |
| Thuê bao nào được tính là hoạt động khi đếm thuê bao? | Chưa chuyển mạng đi và có lần nạp tiền cách đó chưa đến 90 ngày. | 30 hoặc 60 ngày, có phát sinh bất kỳ, hoặc đến khi tài khoản hết hạn. |
| Thuê bao trả sau có theo cùng quy tắc không? | Có. | Hoạt động chừng nào hợp đồng còn hiệu lực. |
| Thuê bao nào được tính là hoạt động trong ARPU và MOU? | Có phát sinh sử dụng trong ngày. | Thuê bao hoạt động theo cách đếm thuê bao ở trên. |
| Mẫu số của ARPU là gì? | Số thuê bao hoạt động bình quân ngày, chia cho mọi ngày dương lịch. | Bình quân thuê bao đầu kỳ và cuối kỳ, hoặc mọi thuê bao có sử dụng trong tháng; cả hai cho ARPU thấp hơn. |
| ARPU gồm doanh thu nào? | Cước sử dụng dịch vụ. | Toàn bộ doanh thu dịch vụ, gồm cước tháng và cước kết nối. |
| Rời mạng tính từ mốc nào? | Thuê bao hoạt động vào cuối ngày đầu tháng. | Số cuối tháng trước, hoặc số bình quân trong kỳ. |
| Ngừng nạp tiền có phải là rời mạng không? | Có, sau 90 ngày không nạp tiền. | Chỉ tính số đã bị thu hồi. |
| Chuyển mạng đi có phải là rời mạng không? | Có, tính từ ngày chuyển mạng. | Báo cáo riêng. |
| Thuê bao đến rồi đi trong cùng tháng có tính là rời mạng không? | Chỉ khi đã hoạt động vào ngày đầu tháng. | Có, mọi thuê bao mất đi đều tính. |
| Thuê bao tăng thuần là gì? | Mức thay đổi số thuê bao hoạt động giữa hai lần chốt cuối tháng. | Số kích hoạt mới trừ số bị thu hồi. |
| Cơ cấu trả trước và trả sau thể hiện thế nào? | Tỷ trọng trả trước trên số thuê bao hoạt động. | Tỷ trọng trả sau, hoặc trả trước chia cho trả sau. |
| Tiền nạp có phải doanh thu không? | Không, đó là khoản khách trả trước. | Một số báo cáo bán hàng coi là doanh thu trả trước. |

Số tăng thuần tính từ ngày cuối tháng trước, còn rời mạng tính từ ngày đầu tháng. Thuê bao mất đi đúng vào ngày
đầu tháng làm giảm số tăng thuần nhưng không nằm trong số rời mạng của tháng nào.

Tỷ số trả về null khi mẫu số bằng 0: `churn_rate` khi không có thuê bao đầu kỳ, `prepaid_postpaid_mix` khi không có
thuê bao hoạt động. Mốc 90 ngày không phải là tham số của chỉ số, vì dữ liệu đầu vào đã xác định thuê bao nào hoạt
động trước khi chỉ số đọc đến.

## Tiền tệ

Mọi số tiền đều có loại tiền ở cột `currency_code`, và mỗi chỉ số chỉ cộng các số tiền cùng một loại tiền. Gói
này không quy đổi: dự án có nhiều loại tiền phải quy đổi ngay trong dữ liệu đầu vào (D-038).

## Check

| Check | Mức độ | Phát hiện |
| --- | --- | --- |
| `recharge_without_subscriber` | lỗi | lượt nạp tiền có thuê bao không nằm trong danh sách |
| `recharge_not_positive` | lỗi | lượt nạp có số tiền bằng 0, nhỏ hơn 0 hoặc để trống |
| `usage_outside_service_period` | lỗi | phát sinh sử dụng trước ngày kích hoạt hoặc sau ngày chuyển mạng đi |
| `active_after_port_out` | lỗi | thuê bao vẫn ghi là hoạt động từ ngày chuyển mạng đi trở về sau |
| `previous_end_equals_closing` | lỗi | trạng thái cuối tháng trước khác với trạng thái cuối tháng ở dòng của tháng liền trước |
| `unmapped_channel_share` | cảnh báo | ngày có quá nhiều lượt nạp thuộc kênh `OTHER` |

## Profile parity

- `usage_and_recharge`: so sánh chính xác, có kiểm tra số tổng. Dùng cho số tiền, số lượt, số phút và dung lượng.
- `subscriber_ratios`: tỷ số được lệch một đơn vị ở chữ số thập phân thứ tư, không kiểm tra số tổng. Dùng cho báo
  cáo có tỷ lệ rời mạng, số thuê bao hoạt động bình quân ngày hoặc tỷ số khác.

## Cách sử dụng

- Khai báo một hợp đồng dữ liệu `in.*` hiện thực một entity chuẩn bằng
  `harness.implementsReference: telco/recharges@1` và ánh xạ các cột bằng `harness.columnMap`.
- Gắn chỉ số cho một cột của mart bằng `harness.metricRef: telco/churn_rate@1`. Khi đó `harness verify` sẽ chạy
  các fixture trên mart.
- Báo cáo cũ dùng định nghĩa khác thì giữ nguyên định nghĩa đó: khớp số liệu mới là căn cứ, không phải gói này.
  Ghi rõ khác biệt trong `analysis.md` và không gắn tham chiếu chỉ số.

## Nguồn

Nội dung do dự án tự viết: tên gọi, định nghĩa, fixture và ghi chú. Không mở hay sao chép bất kỳ mô hình dữ liệu
ngành nào (D-053).
