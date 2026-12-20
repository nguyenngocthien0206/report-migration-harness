# Extractor

Extractor đọc một object cũ rồi ghi ra một bundle: object trả về gì, đọc bảng nào, dùng thủ thuật gì. Nó chỉ đọc. Nó không chạy báo cáo của bạn và không dùng AI.

## Từ server đến migration

1. `harness inventory scan --source sqlserver` liệt kê mọi view, procedure và function kèm vai trò và đề xuất vào `inventory/inventory.yaml`.
2. `harness inventory plan` xếp hạng các export trong `inventory/plan.yaml`.
3. Người điền các trường còn trống của kế hoạch: `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`.
4. `harness inventory plan --create` tạo một `migrations/<ID>-<title>/migration.yaml` cho mỗi mục đã điền đủ. Nó không bao giờ sửa migration đã có.
5. `harness extract <ID>` ghi `legacy/bundle.yaml` và SQL của object, của các procedure ETL và của các helper mà nó cần.

Bước 1, 2 và 5 chạy lại lúc nào cũng được. Những gì người đã điền vào các trường của kế hoạch được giữ nguyên. Nếu lần quét sau không còn xếp một object vào kế hoạch, các câu trả lời về nó chờ ở mục `parked` và trở lại cùng với nó. Ghi chú (comment) trong file kế hoạch thì không giữ được, vì file được ghi lại từ đầu. Extract lại khi không có gì đổi thì file cũng không đổi. Nếu object không còn dùng một object khác nữa, lệnh extract xóa SQL của object đó và in ra `Removed`. File do người đặt vào thư mục thì được giữ lại.

## Vai trò và đề xuất

| Vai trò | Nghĩa |
| --- | --- |
| `etl` | Ghi vào bảng thật. Bảng tạm không tính. |
| `helper` | Hàm scalar, hoặc object chỉ được object khác dùng. |
| `export` | Phần còn lại: có người đọc kết quả của nó. |

| Đề xuất | Khi nào |
| --- | --- |
| `migrate` | Export đang được dùng, hoặc export mà không ai biết có được dùng không. |
| `retire` | Dữ liệu sử dụng ghi 0 lần chạy trong 180 ngày. Workbook chưa được quét, nên hãy tìm xem có workbook nào dùng nó trước đã. |
| `absorb` | Procedure ETL hoặc helper. Logic của nó chuyển vào các migration cần nó, ở mục `legacy.upstream`. Nếu nó vẫn chạy mà không export nào cần, lý do sẽ ghi rõ. |
| `merge-with:<object>` | Trên 80 phần trăm bảng và cột giống một export khác. |

Nếu vai trò bị sai, người sửa lại bằng `harness inventory plan --treat-as-export <object> --note "<lý do>"`. Kế hoạch lưu lại ai quyết định và vì sao. Agent không làm được việc này.

## Đọc từ file script

Không có `--connection` thì lệnh scan đọc file. Không cần quyền vào server.

| Đường dẫn | Nội dung |
| --- | --- |
| `inventory/sources/sqlserver/<database>/**/*.sql` | Script của các object, kèm `CREATE TABLE` của các bảng. Một file có thể chứa nhiều object, cách nhau bằng `GO`. Thiếu bảng thì không biết kiểu cột. |
| `inventory/usage/object_usage.csv` | Các cột `database`, `schema`, `object`, `executions_180d`, `last_executed_on`, `last_executed_by`. Dùng file khác: `--usage <file>`. Nhiều dòng về cùng một object, ví dụ mỗi người dùng một dòng, được cộng lại. |
| `inventory/usage/agent_jobs.csv` | Các cột `job`, `step_name`, `database`, `command`, `schedule`, `enabled` (0 hoặc 1). |

Số lần chạy để trống nghĩa là "không biết". Thiếu file usage thì chỉ có cảnh báo.

## Đọc từ server

`--connection <tên>` dùng một kết nối database trong `harness.yaml`. Một kết nối đọc mọi database trên server mà login đó mở được.

1. Cài [Microsoft ODBC driver 18](https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server) và extra `mssql`: `uv sync --extra mssql`. Driver có giấy phép riêng, nên harness không kèm theo.
2. Tạo một login chỉ đọc. Các quyền sau đã được thử trên SQL Server 2019:

```sql
create login harness_reader with password = '<password>';
grant connect any database to harness_reader;
grant view any definition to harness_reader;
grant view server state to harness_reader;
use msdb;
create user harness_reader for login harness_reader;
grant select on dbo.sysjobs to harness_reader;
grant select on dbo.sysjobsteps to harness_reader;
grant select on dbo.sysjobschedules to harness_reader;
grant select on dbo.sysschedules to harness_reader;
```

3. Đặt địa chỉ vào biến môi trường mà `url_secret_ref` ghi tên, ở đây là `SALESDB_URL`. Đừng bao giờ ghi nó vào file. Các ký tự `@ : / # %` trong mật khẩu phải viết theo mã hóa URL, ví dụ `%40` thay cho `@`:

```
mssql+pyodbc://harness_reader:<password>@<host>:1433/master?driver=ODBC+Driver+18+for+SQL+Server
```

Những điều cần biết:

- **Thiếu quyền là cảnh báo, không phải lỗi.** Cảnh báo nói rõ phần nào không đọc được, và lệnh scan chạy tiếp.
- **Đừng dùng `SQLAgentReaderRole` để đọc job.** Thành viên của role này còn tạo được job.
- **`ApplicationIntent=ReadOnly` không bảo vệ database.** Nó chỉ định tuyến kết nối. Các quyền ở trên mới bảo vệ.
- **Số lần chạy chỉ là ước lượng.** SQL Server quên chúng khi khởi động lại và khi bộ nhớ đệm đầy, và Query Store mặc định tắt trên bản 2017 và 2019. Thứ gì chạy lần cuối cách đây hơn 180 ngày thì không được tính. Object không có dấu vết là "không biết" và không bao giờ bị đề xuất `retire`. Muốn chắc, hãy thu thập dữ liệu sử dụng vài tháng rồi đưa vào bằng `--usage`.
- **Kiểu cột** được suy ra từ định nghĩa. Nếu login còn được chạy object (`SELECT` trên view, `EXECUTE` trên procedure) thì server tự mô tả result set đầu tiên, và bundle ghi `source: described`. Đừng cấp `EXECUTE` chỉ vì việc này: khi đó login chạy được cả procedure có ghi dữ liệu.
- **Object bị mã hóa và code CLR** không có định nghĩa đọc được. Cảnh báo nêu tên chúng.
- **Trigger và synonym không được đọc**, dù quét từ script hay từ server. Cảnh báo nêu tên từng cái. Trigger có thể sửa bảng khác khi dữ liệu đổi, nên hãy tự đọc nó.

## Khi nào cần người xem

Bundle ghi `parse_status: partial` hoặc `needs_human_review: true`, và lệnh in ra lý do. Không có gì được đoán. Các lý do thường gặp:

- SQL được ghép thành chữ rồi chạy bằng `EXEC` hoặc `sp_executesql`
- câu lệnh mà bộ đọc không hiểu, hoặc có một bảng mà harness không lần theo được
- object không có định nghĩa. Nó có thể là synonym, khi đó bảng thật mang tên khác.
- `PIVOT` và `UNPIVOT`, vì cột của chúng phụ thuộc vào dữ liệu
- cột không có tên, hoặc kiểu không suy ra được (`unknown`)

SQL được chép nguyên văn, trừ ký tự xuống dòng và dòng trống ở hai đầu. Hãy tìm mật khẩu trong đó trước khi commit: `OPENROWSET` và `OPENDATASOURCE` có thể chứa mật khẩu, và harness báo chỗ có chúng.

## Công cụ khác

`legacy.tool` trong `migration.yaml` chọn extractor.

| Công cụ | Trạng thái | Cách làm |
| --- | --- | --- |
| `sqlserver_object` | đầy đủ | Trang này. |
| `manual` | đầy đủ | Bạn tự viết `legacy/bundle.yaml` và định nghĩa, rồi `harness extract <ID>` kiểm cả hai. |
| `excel_workbook` | dự kiến | Xem [`excel-logic-extraction`](../problems/excel-logic-extraction.md). |
| `ssrs`, `crystal`, `oracle_reports`, `bo`, `cognos`, `microstrategy`, `access` | stub | `harness extract` dừng với mã thoát 2 và in ra cách làm dự kiến. Trong lúc chờ, dùng `manual`. |
