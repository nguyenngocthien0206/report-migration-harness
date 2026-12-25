# Canonical SQL

Phương ngữ SQL duy nhất mà agent viết. Harness kiểm tra nó rồi dịch sang từng nền tảng được bật. Không ai phải tự viết SQL của Snowflake, Databricks hay T-SQL.

## Một file trông thế nào

Mỗi transform có một file `.sql` nằm cạnh spec. File chứa đúng một câu `SELECT`, có thể mở đầu bằng CTE. Bảng phải là alias đầu vào khai trong spec, không bao giờ là tên bảng thật.

```sql
select
    format_year_month(to_local(ordered_at, :business_timezone)) as report_month,
    region_code as region,
    round(sum(gross_amount / 1.1), 0) as net_revenue,
    count(*) as order_count
from orders
where order_status <> 'cancelled'
    and not is_deleted
group by format_year_month(to_local(ordered_at, :business_timezone)), region_code
```

## Quy tắc

`harness sql check` và `harness lint` báo mỗi quy tắc bị vi phạm là NEU-002 (mức error), kèm số dòng và gợi ý.

| Quy tắc | Gợi ý khi vi phạm |
| --- | --- |
| Mỗi file một câu `SELECT`; không có DDL hay DML | Dùng CTE để nối các bước. |
| Bảng là alias đầu vào hoặc tên CTE | Danh sách alias đầu vào. |
| Hàm phải có trong danh mục | Hàm canonical dùng thay, ví dụ `coalesce` thay cho `nvl`. |
| `cast` và literal có kiểu dùng kiểu logic của ODCS (`string`, `date`, `timestamp`, `integer`, `number`, `boolean`); chỉ `number(p, s)` được ghi kích thước | Danh sách các kiểu. Không dùng `::` và `timestamp with time zone`. |
| Tên định danh viết thường, kiểu snake_case, không đặt trong ngoặc kép | Tên nên viết. |
| Không phụ thuộc đồng hồ hay số ngẫu nhiên (`current_date`, `now`, `getdate`, `random`, ...), không dùng tên của phiên (`current_user`, `session_user`, `user`, `current_schema`, ...) | Truyền ngày vào bằng `:tham_số`; cột trùng tên như vậy thì ghi kèm bảng. |
| `select *` chỉ ở staging; `order by` và `limit` chỉ ở câu select cuối (hàm cửa sổ tự sắp xếp dòng của nó) | Liệt kê cột; dùng `row_number()`. |
| Chỉ dùng cú pháp của câu select ANSI: CTE, join, phép tập hợp, `case`, `cast`, `group by`/`having`, hàm cửa sổ, `in`, `between`, `like`, `is`, `exists`, `any`/`all`, `+ - * /`. Mọi thứ khác đều không qua, ví dụ `qualify`, `ilike`, `at time zone`, `\|\|`, `%`, `collate`, `interval`, `pivot`, `unnest`, biến `@`, table hint, `filter (where ...)`, `with recursive`, `rollup`, `cube`, `grouping sets`, `offset` và `fetch first` | Cách viết canonical tương ứng. |
| Không so sánh chữ với cột ngày, không cộng trừ trực tiếp trên cột ngày hay giá trị ngày viết sẵn | Viết `cast('2026-01-01' as date)`; dùng `date_add` hoặc `date_diff`. |
| Không dùng template của tool (`{{ }}`, `ref()`) | Dùng alias đầu vào và `:tham_số`. |
| Hàm nhận đúng số đối số; múi giờ viết sẵn phải là tên IANA | Chữ ký hàm trong danh mục. |
| Hàm có `unsupported_on` trùng một nền tảng đang bật trong `harness.yaml` | Dùng hàm khác, hoặc tắt nền tảng đó. |

## Hàm

Danh mục nằm ở [`platforms/_canonical/functions.yaml`](../../platforms/_canonical/functions.yaml). Mỗi hàm có chữ ký, ý nghĩa, cách xử lý null và các test vector chạy trên DuckDB.

| Nhóm | Hàm |
| --- | --- |
| Null | `coalesce`, `nullif` |
| Số | `round`, `round_half_even` (không có trên Fabric), `abs`, `greatest`, `least`, `safe_divide` |
| Ngày | `date_trunc`, `date_trunc_week`, `week_of_year`, `format_year_month`, `date_add`, `date_diff`, `hour_start`, `timestamp_add` |
| Múi giờ | `to_local`, `to_utc` |
| Chữ | `trim`, `lower`, `upper`, `concat`, `substring`, `surrogate_key` |
| Hàm gộp | `sum`, `count`, `min`, `max`, `avg` |
| Hàm cửa sổ | `row_number`, `rank`, `dense_rank`, `lag`, `lead` |

Những ý nghĩa khác với một số nền tảng:

- `/` chia theo số thực (double) trên mọi nền tảng; số nguyên không bao giờ bị cắt. Thương không chính xác tuyệt đối: `round(1.65 / 1.1, 0)` ra 1, vì thương là 1.4999999999999998.
- `round` làm tròn nửa ra xa số 0 (D-038). `round_half_even` làm tròn nửa về số chẵn. Cả hai chỉ chính xác với số thập phân (decimal): với số double, ví dụ một thương, giá trị nằm đúng ở mức nửa có thể được làm tròn khác nhau trên từng nền tảng (Q-035). Ví dụ ở đầu trang làm tròn một tổng các số double, nên thuộc đúng trường hợp này. Muốn tiền chính xác, hãy cast từng thương sang số thập phân trước khi cộng, ví dụ `sum(cast(gross_amount / 1.1 as number(18, 6)))`; cách mỗi nền tảng cast một số double cũng nằm trong Q-035.
- `greatest` và `least` bỏ qua đối số null; chỉ trả về null khi mọi đối số đều null.
- `date_trunc`, `date_add` và `date_trunc_week` trả về kiểu date. Đơn vị là `day`, `week`, `month`, `quarter`, `year`. Một `week` bắt đầu từ thứ Hai (ISO); `date_trunc_week(d, 'sunday')` cho tuần bắt đầu từ Chủ nhật.
- `date_diff(unit, start, end)` đếm số mốc đã vượt qua, nên `date_diff('month', '2026-01-31', '2026-02-01')` ra 1. Hàm không nhận `week`.
- `to_local` đọc timestamp theo UTC và trả về giờ địa phương của một múi giờ; `to_utc` làm ngược lại. Lúc đổi giờ, giờ bị bỏ qua được đọc theo độ lệch trước khi đổi, còn giờ lặp lại được đọc là lần thứ hai. Tài liệu của BigQuery và Fabric chọn cách khác, nên những thời điểm này có thể cho kết quả khác trên hai nền tảng đó cho tới khi Q-035 được giải quyết trong `platform-rendering`.
- `hour_start` trả về đầu giờ dưới dạng timestamp; `date_trunc` luôn trả về ngày nên không có đơn vị `hour`. Hàm không đổi múi giờ.
- `timestamp_add(unit, n, ts)` cộng một khoảng thời gian trôi qua và trả về timestamp, ví dụ `timestamp_add('day', -7, converted_at)`. Đơn vị là `second`, `minute`, `hour` và `day`; một ngày là 24 giờ. Khi chỉ cần ngày thì dùng `date_add`.
- `substring(text, start, length)` đếm theo ký tự, bắt đầu từ 1. Vị trí bắt đầu nhỏ hơn 1 hoặc độ dài âm, khi viết thẳng bằng số, sẽ không qua được bước kiểm tra, vì mỗi nền tảng xử lý một kiểu.
- `surrogate_key` băm các đối số bằng SHA-256 thành chuỗi hex chữ thường. Đối số null được viết là `\N`, các đối số nối với nhau bằng `|`.

## Múi giờ nghiệp vụ

Mart viết `:business_timezone` thay cho tên múi giờ. Contract đầu ra khai múi giờ trong custom property `harness.businessTimezone` (D-047). SQL sau khi render chứa múi giờ ở dạng chữ, ví dụ `'Asia/Ho_Chi_Minh'`.

- Mart dùng `:business_timezone` mà contract không có property đó thì không qua kiểm tra.
- Chỉ mart mới khai múi giờ nghiệp vụ. Transform staging và intermediate viết thẳng tên múi giờ.
- `business_timezone` là tên dành riêng: spec của transform không được khai tham số trùng tên này.

## Kiểm tra và render

```bash
harness sql check transforms/mart/retail/mart_monthly_net_revenue.sql
harness sql render transforms/mart/retail/mart_monthly_net_revenue.sql --platform databricks
```

`render` in SQL của một nền tảng và từ chối file không qua kiểm tra. Cả hai lệnh nhận `--json` và `--root`. Mã thoát: 0 là đạt, 1 là có lỗi, 2 là đầu vào sai hoặc thiếu dữ liệu nền tảng. `harness lint` chạy cùng phần kiểm tra này trên mọi file `.sql` của transform.

## Dữ liệu nền tảng

Mỗi thư mục nền tảng trong `platforms/` có ba file:

| File | Nội dung |
| --- | --- |
| `profile.yaml` | Tên, phương ngữ SQL và khả năng của nền tảng |
| `typemap.yaml` | Kiểu vật lý của từng kiểu logic ODCS, ví dụ `timestamp` → `TIMESTAMP_NTZ` |
| `functions.yaml` | Bản sửa cho những chỗ dịch chung bị sai, viết thành template trên các đối số đã render: `{0}`, `{1}`, `{args}` |

Render từ chối nền tảng thiếu `typemap.yaml` hoặc `functions.yaml`.

Giới hạn đã biết (Q-035):

- Bản dịch cho các nền tảng ngoài DuckDB được so với file golden đã soát; chưa chạy thật trên nền tảng.
- Fabric cần tên múi giờ của Windows. Bản sửa đã ánh xạ các tên IANA thông dụng; tên khác được truyền nguyên, và warehouse sẽ báo lỗi khi chạy câu truy vấn.
