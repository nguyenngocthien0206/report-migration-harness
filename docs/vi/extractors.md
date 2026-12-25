# Extractor

Extractor đọc một object cũ rồi ghi ra một bundle: object trả về gì, đọc bảng nào, dùng thủ thuật gì. Nó chỉ đọc. Nó không chạy báo cáo của bạn và không dùng AI.

## Từ server đến migration

1. `harness inventory scan --source sqlserver --workbooks inventory/sources/workbooks` liệt kê mọi view, procedure và function kèm vai trò và đề xuất vào `inventory/inventory.yaml`, và nối mỗi workbook trong thư mục với các export mà nó đọc. Không có `--workbooks` thì file vẫn ghi `workbooks: not_scanned`.
2. `harness inventory plan` xếp hạng các export trong `inventory/plan.yaml`.
3. Người điền các trường còn trống của kế hoạch: `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`.
4. `harness inventory plan --create` tạo một `migrations/<ID>-<title>/migration.yaml` cho mỗi mục đã điền đủ. Nó không bao giờ sửa migration đã có.
5. `harness extract <ID>` ghi `legacy/bundle.yaml` và SQL của object, của các procedure ETL và của các helper mà nó cần. Sau một lần quét có `--workbooks`, lệnh còn ghi `legacy/workbooks/<tên>.workbook.yaml` cho mỗi workbook được nối với object, và liệt kê chúng trong `legacy.workbooks`.

Sau khi extract, [oracle](#oracle) chạy object cho từng case của migration.

Bước 1, 2 và 5 chạy lại lúc nào cũng được. Những gì người đã điền vào các trường của kế hoạch được giữ nguyên. Nếu lần quét sau không còn xếp một object vào kế hoạch, các câu trả lời về nó chờ ở mục `parked` và trở lại cùng với nó. Ghi chú (comment) trong file kế hoạch thì không giữ được, vì file được ghi lại từ đầu. Extract lại khi không có gì đổi thì file cũng không đổi. Nếu object không còn dùng một object khác nữa, lệnh extract xóa SQL của object đó và in ra `Removed`. File do người đặt vào thư mục thì được giữ lại.

## Vai trò và đề xuất

| Vai trò | Nghĩa |
| --- | --- |
| `etl` | Ghi vào bảng thật. Bảng tạm không tính. |
| `helper` | Hàm scalar, hoặc object chỉ được object khác dùng. |
| `export` | Phần còn lại: có người đọc kết quả của nó. |

| Đề xuất | Khi nào |
| --- | --- |
| `migrate` | Export đang được dùng, export mà không ai biết có được dùng không, hoặc export không còn chạy nhưng có workbook đọc nó được sửa trong 180 ngày qua hay không ghi ngày lưu. |
| `retire` | Dữ liệu sử dụng ghi 0 lần chạy trong 180 ngày, và mọi workbook nối với nó đều ghi ngày lưu trước khoảng đó. Không có `--workbooks` thì lý do ghi rằng workbook chưa được quét. |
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

## Workbook

Extractor `excel_workbook` đọc file `.xlsx`, `.xlsm` và `.xls`. Nó không bao giờ chạy macro, không tính lại công thức và không làm mới query. Cài extra: `uv sync --extra excel`.

- **`.xls`** được đọc qua một bản sao mà LibreOffice headless chuyển sang `.xlsx`, trong một profile mới ở thư mục tạm, với macro bị tắt và VBA không được nạp cũng không chạy được. Cài LibreOffice trước (Ubuntu: `sudo apt install libreoffice-calc-nogui`). Không có nó thì đọc `.xls` thoát với mã 3, còn lệnh quét vẫn liệt kê file nhưng không nối và kèm cảnh báo. Bundle ghi file gốc: `file.path` và `file.sha256` là file được giao, `file.format` là `xlsx`, và `converted_from` ghi thêm công cụ chuyển và phiên bản của nó. Bản sao không được giữ lại (Q-068).
- **`.xlsb` và file có mật khẩu** bị từ chối (mã thoát 2, D-040, Q-064). Hãy lưu file thành `.xlsx` hoặc `.xlsm`, hoặc xin chủ file một bản không mật khẩu.
- **VBA** được phát hiện trên file gốc và không bao giờ được đọc. `vba.detected` là true khi file có VBA project, macro sheet, file nhúng, hoặc bất cứ gì không loại trừ được. Một người export các module ra text từ VBA editor vào `inventory/sources/workbooks/<tên file>.vba/` (`.bas`, `.cls`, `.frm`). Bundle liệt kê mỗi file export kèm hash, và `modules` chỉ lấy từ text đó: các procedure, các lệnh làm đổi dữ liệu (`Delete`, `RemoveDuplicates`, `Clear`, `Copy`, `Sort`, ghi vào `.Value`...) kèm dòng và điều kiện `If` mà chúng chạy trong đó, và các kết nối ra ngoài. PRS-001 báo lỗi khi một file export bị thiếu hoặc bị sửa sau khi bundle được ghi.

Bundle chứa gì (SPEC 5.4.1):

| Phần | Đọc từ |
| --- | --- |
| `data_sources` | Kết nối, query Power Query (text M) và sheet chứa dữ liệu export được dán vào, mỗi cái được lệnh quét nối với một export object. |
| `sheets` | Vùng đang dùng, table và named range. `manual: true` đánh dấu sheet được nhập tay: chỉ có hằng số, không công thức, không phải dữ liệu export hay bản sao của nó, không có pivot (Q-067). |
| `formulas` | Công thức gom theo pattern R1C1, kèm các ô, các vùng chúng đọc và các hàm chúng gọi. Công thức tính từ các ô là `business_logic_candidate`; lookup vào sheet nhập tay là `hidden_reference_data`. |
| `pivots` | Rows, columns, values kèm cách tổng hợp, page filter kèm các item được chọn, calculated field và item, grand total. `filters[].reference_data` chỉ ra danh sách nhập tay chứa các item mà filter ẩn đi, ví dụ danh sách SIM test. |
| `power_query` | Các bước của mỗi query. Bước đọc nguồn không có transformation; các bước khác là `filter`, `type_change`, `added_column`, `merge`, `timezone_shift` hoặc `other`. |
| `charts` | Loại, tiêu đề, và pivot hoặc vùng của series đầu tiên. |
| `snapshot` | Dữ liệu export trong workbook kèm gợi ý về ngày của nó (ngày lưu file, tháng hoặc ngày mới nhất trong dữ liệu). |

### Mục trình bày

Từ `analyzed` trở đi, mỗi mục của workbook bundle cần một disposition trong `presentation` của manifest (PRS-001, SPEC 39). Tham chiếu của một mục là `workbook:<tên bundle>/<mục>` (Q-066):

| Mục | Tham chiếu |
| --- | --- |
| Pattern công thức | `formulas[i]` |
| Value, filter, calculated field hoặc item của pivot | `pivots/<tên>/values[i]`, `filters[i]`, `calculated_fields[i]`, `calculated_items[i]` |
| Bố cục pivot | `pivots/<tên>/layout` |
| Bước Power Query có transformation | `power_query/<tên>/steps[i]` |
| Thao tác VBA | `vba/modules/<module>/operations[i]` |
| VBA chưa có text export | `vba` |
| Biểu đồ | `charts[i]` |

Mục giữ lại dạng `mart` hoặc `refdata` cần một negative test (LGC-003): một wrong transform `tests/golden/wrong_transforms/<ID>/<tên>.yaml` có `migration: <ID>` và tham chiếu đó trong `covers` (Q-065). Việc chạy wrong transform thuộc về [`parity`](../problems/parity.md).

### Tính lại pivot

`harness workbook recompute <ID hoặc file>` cộng dữ liệu mà pivot đọc (cột công thức lấy giá trị đã lưu), áp filter và calculated field, rồi so mọi giá trị pivot hiển thị với giá trị Excel đã lưu. Giá trị được so ở 15 chữ số có nghĩa, đúng độ chính xác Excel giữ cho một số. Mã thoát 1 kèm tên từng ô bị lệch. Pivot không được tính lại (kiểu tổng hợp như `stdDev`, giá trị hiển thị dạng tỷ lệ, không tìm thấy dữ liệu) cũng ra mã 1 kèm lý do, nên pass luôn có nghĩa là đã so giá trị.

## Oracle

Oracle trả lời một câu hỏi: với một case, hệ thống cũ trả về gì? Parity so báo cáo mới với câu trả lời này, nên lần nào chạy cũng phải ra giống nhau.

### Chạy

```
harness oracle run RET-002 --case q2_2026 --json
```

- Không có `--case` thì chạy mọi case trong `parity.cases`.
- Không có `--mode` thì dùng mode trong `legacy.oracle.mode`.
- Câu trả lời ghi vào `build/oracle/<ID>/<case>.csv` (`--out` đổi thư mục, nhưng không được trỏ vào thư mục được bảo vệ như `legacy/` hay `evidence/`). Lệnh không đổi gì khác. File CSV không có dòng header "generated", vì nó phải giống golden từng byte (Q-077).
- `--connection` chọn một kết nối database khác trong `harness.yaml` cho mode `live` và `emulated`.
- Mã thoát 1 khi snapshot không còn đúng hash đã ghi, khi cột khác result set trong bundle, hoặc khi hệ thống cũ trả về quá `parity.max_rows` dòng (đếm trước khi lọc). Mã 2 khi case không tồn tại, thiếu khối hoặc file, filter không phải canonical SQL, `--out` trỏ vào thư mục được bảo vệ, hoặc mode `live`/`emulated` gặp result set không phải cái đầu tiên. Mã 3 khi không kết nối được server cũ.

### Các mode

| Mode | Câu trả lời lấy từ đâu |
| --- | --- |
| `live` | View (`select * from ...`) hoặc procedure (`exec ...` với tham số của case) trên kết nối chỉ-đọc tới hệ thống cũ. Procedure chạy trong một transaction rồi rollback. |
| `emulated` | Định nghĩa của object, dịch sang engine tham chiếu, chạy trên bản demo của database cũ: địa chỉ trong biến môi trường nếu đó là file DuckDB, nếu không thì `default_url` của kết nối. Procedure có temp table, vòng lặp hay ghi dữ liệu thì cần một `legacy/emulation.sql` đã được duyệt (LGC-001). |
| `snapshot` | File xuất từ hệ thống cũ, `legacy.oracle.snapshot`, hash phải bằng `legacy.oracle.sha256`. Snapshot của một procedure chỉ trả lời case đầu tiên. |
| `workbook_snapshot` | Dữ liệu dán trong workbook của người dùng, `{sheet, range, as_of}`. Nguồn có thể đã đổi từ ngày `as_of`, nên kết quả không chặn (gating) trừ khi owner đặt `gating: true`. |

Mọi mode đều trả giá trị theo kiểu của result set trong bundle, nên `live` và `emulated` so được từng giá trị. CI kiểm hai mode này bằng nhau cho mọi case demo.

### Filter và logic Excel

- `parity.cases[].legacy_filter` chọn các dòng của một case cho view, ví dụ `ReportMonth between '2026-01' and '2026-06'`.
- `legacy.oracle.postfilter` tái hiện những gì Excel ẩn đi, ví dụ một pivot filter: `CategoryCode <> 'GIFT'`.
- `legacy.oracle.deduplicate` liệt kê các cột mà báo cáo dùng để bỏ dòng trùng, giống "Remove duplicates" trong Excel: `[OrderID]`. Mỗi khóa giữ lại một dòng, trước cả hai filter trên. Nếu các dòng cùng khóa mà khác nhau ở bất kỳ cột nào thì lệnh fail với mã thoát 1, vì không có gì cho biết báo cáo giữ dòng nào (Q-122).
- `parity.measures.<cột>.legacy_expr` tái hiện một giá trị Excel tính ra, ví dụ `round(NetRevenueRaw, 0)`. Measure cũng có thể mang tên một cột do công thức của workbook thêm vào (`added_column` trong bundle của workbook), ví dụ `ROAS` tính từ hai cột khác. Tên nào khác đều là lỗi (Q-123).

Các filter và `legacy_expr` đều là canonical SQL: chỉ dùng hàm trong catalog, `:Param` cho tham số của case. Chúng gọi các cột kết quả của oracle đúng như bundle ghi. Chúng chạy sau khi đã lấy câu trả lời, nên dùng được cả cho procedure và snapshot. Ngày tháng cần cast: `cast('2026-01-01' as date)`.

### Giả lập

Dialect của hệ thống cũ lấy từ kết nối (`dialect: tsql`). Mỗi dialect có bộ sửa riêng. Hiện chỉ T-SQL có bộ sửa. Dialect khác vẫn chạy được `live` và `snapshot`; còn `emulated` thì từ chối với mã thoát 2.

Bản dịch giữ lại những nghĩa T-SQL mà một bản dịch thường làm mất:

- cast sang `char(n)` và `varchar(n)` cắt chuỗi, và `char` thêm khoảng trắng cho đủ độ dài;
- các style ngày 20, 23, 112, 120 và 126 của CONVERT ra đúng như SQL Server viết;
- chia decimal là chia chính xác, cắt bỏ các chữ số sau scale;
- chia số nguyên vẫn ra số nguyên;
- `+` giữa hai chuỗi là nối chuỗi;
- `AVG` của int hay decimal theo đúng SQL Server;
- `DATEADD` trên `date` vẫn ra date;
- `CROSS APPLY` và `OUTER APPLY` thành lateral join.

Chỗ nào không giữ được nghĩa thì dừng với mã thoát 2 và yêu cầu một `emulation.sql`.

`emulation.sql` là đúng một câu SELECT T-SQL mang nghĩa của procedure:

- temp table thành CTE;
- biến thành cột của một CTE, hoặc viết thẳng vào chỗ dùng;
- tham số vẫn là `@Name`.

DBA đọc được nó đặt cạnh procedure. File này nằm trong oracle hash từ `analyzed` (D-046), nên G1 duyệt nó.

### Chuẩn

- LGC-001: object có procedural feature ở mode `emulated` phải trỏ tới một emulation đã duyệt, và file đó là đúng một SELECT, không temp table, không `INTO`. Mode `live` thì đạt.
- LGC-002: mọi procedure trong `lineage.upstream_chain` của bundle phải có quyết định trong `legacy.upstream` (`transform`, `ingest_output` hoặc `drop`).

## Công cụ khác

`legacy.tool` trong `migration.yaml` chọn extractor.

| Công cụ | Trạng thái | Cách làm |
| --- | --- | --- |
| `sqlserver_object` | đầy đủ | Trang này. |
| `manual` | đầy đủ | Bạn tự viết `legacy/bundle.yaml` và định nghĩa, rồi `harness extract <ID>` kiểm cả hai. |
| `excel_workbook` | đầy đủ | [Workbook](#workbook). Nó đọc các workbook của một export; `legacy.tool` vẫn là công cụ của export object. |
| `ssrs`, `crystal`, `oracle_reports`, `bo`, `cognos`, `microstrategy`, `access` | stub | `harness extract` dừng với mã thoát 2 và in ra cách làm dự kiến. Trong lúc chờ, dùng `manual`. |
