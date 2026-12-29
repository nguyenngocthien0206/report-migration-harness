# Tham chiếu CLI

Toàn bộ lệnh và tùy chọn. Trang này sẽ được sinh tự động.

## Trạng thái

Bản khung. Trang này được viết khi giải [`docs-and-ci`](../problems/docs-and-ci.md).

## harness demo

Chạy `demo/generate.py` của project, nên chỉ dùng được trong repository này. Mọi lệnh đều có `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness demo setup [--no-docker] [--scale N] [--api-port P] [--sql-port P]` | Dựng hệ thống cũ giả lập, nạp dữ liệu và bật các nguồn của nó. Chạy lại thì làm lại từ đầu. |
| `harness demo mutate [--drift \| --gap]` | Thêm một ngày thay đổi. `--drift` đổi schema của `SalesOrder`; `--gap` thêm những đơn mà lần nạp tăng dần sẽ bỏ sót. |
| `harness demo reset` | Dừng API và SQL Server, xóa các file mà `setup` và `mutate` đã ghi trong `.local/`. File khác được giữ nguyên. |

Chi tiết: [Bắt đầu](getting-started.md#dựng-demo).

## harness inventory

| Lệnh | Việc |
| --- | --- |
| `harness inventory scan --source sqlserver [--connection NAME] [--usage FILE] [--workbooks DIR] [--root DIR] [--json]` | Liệt kê mọi object cũ kèm vai trò, mức sử dụng, lineage và đề xuất vào `inventory/inventory.yaml`. Đọc file script, hoặc đọc server khi có tên kết nối. `--workbooks` còn nối mỗi workbook trong thư mục với các export mà nó đọc. |
| `harness inventory plan [--root DIR] [--json]` | Xếp hạng các export trong `inventory/plan.yaml`. Những gì người đã điền được giữ nguyên. |
| `harness inventory plan --create` | Tạo migration cho mỗi mục đã điền đủ. Mục còn thiếu bị bỏ qua, kèm tên trường thiếu. |
| `harness inventory plan --treat-as-export OBJECT --note TEXT [--by EMAIL]` | Sửa vai trò của một object. Agent gọi thì bị từ chối. |

Chi tiết: [Extractor](extractors.md).

## harness extract

| Lệnh | Việc |
| --- | --- |
| `harness extract <ID> [--connection NAME] [--root DIR] [--json]` | Ghi bundle của một migration đang ở trạng thái `inventoried`, và bundle của các workbook mà lệnh quét đã nối với object của nó. Ở trạng thái sau đó thì bundle đã được duyệt, nên lệnh từ chối. |

Chi tiết: [Extractor](extractors.md).

## harness discover

| Lệnh | Việc |
| --- | --- |
| `harness discover <connection> [--schema S] [--tables A,B] [--from-lineage ID] [--domain D] [--root DIR] [--json]` | Nháp một contract `sys.*` cho mỗi bảng của database. Contract đã có chỉ được so sánh, không bao giờ bị sửa. |
| `harness discover <connection> --pattern P --name N` | Như trên, cho các file của một thư mục. |
| `harness discover <connection> --endpoint E --name N [--record-path R]` | Như trên, cho một API, từ trang đầu tiên. |

Chi tiết: [Ingestion](ingestion.md#discover).

## harness plan

| Lệnh | Việc |
| --- | --- |
| `harness plan <spec> [--platform P] [--root DIR] [--json]` | Cho biết binding ingestion của mỗi nền tảng đang bật, binding dự phòng, và phần `harness.physical` không được hỗ trợ. Mã thoát 1 khi có nền tảng không làm được điều spec yêu cầu. |
| `harness plan <transform> [--platform P] [--root DIR] [--json]` | Cho biết binding transform của mỗi nền tảng đang bật, đã render được ở đó chưa, và phần `physical` không được hỗ trợ. Mã thoát 1 khi không binding nào build được, hoặc một phần `physical` không optional không được hỗ trợ. |
| `harness plan <report> [--platform P] [--root DIR] [--json]` | Liệt kê mọi binding báo cáo, cái nào dùng mặc định, và vì sao không hiển thị được báo cáo. Mã thoát 1 khi binding mặc định không làm được. |

Chi tiết: [Ingestion](ingestion.md#binding), [Transforms](transforms.md#binding).

## harness ingest

| Lệnh | Việc |
| --- | --- |
| `harness ingest run <spec> [--binding B] [--env dev] [--root DIR] [--json]` | Nạp phần mới vào `.local/target.duckdb`, rồi so nguồn với landing (L0) theo từng partition và cập nhật các break. `--binding` chạy binding khác trong schema riêng. Mã thoát 1 khi có khác biệt. |

Chi tiết: [Ingestion](ingestion.md).

## harness transform

| Lệnh | Việc |
| --- | --- |
| `harness transform build [<transform>...] [--binding B] [--env dev] [--run-at TIME] [--full-refresh] [--root DIR] [--json]` | Build các transform và những transform chúng đọc, theo thứ tự, vào `.local/target.duckdb`, rồi kiểm từng kết quả theo contract. Không nêu transform: build tất cả. `--binding` build bằng binding khác trong schema sandbox của nó. `--run-at` là thời điểm chạy (ISO 8601, không ghi offset thì là UTC, mặc định là bây giờ), các phiên bản của lịch sử bắt đầu và kết thúc ở đó. `--full-refresh` build lại từ đầu và xóa lịch sử. Mã thoát 1 khi một kiểm tra fail, 2 khi spec không build được. |

Chi tiết: [Transforms](transforms.md).

## harness sql

| Lệnh | Việc |
| --- | --- |
| `harness sql check <file> [--root DIR] [--json]` | Kiểm tra một file canonical SQL theo spec của transform và danh mục hàm. Mã thoát 1 khi có lỗi. |
| `harness sql render <file> --platform P [--root DIR] [--json]` | In SQL của nền tảng P. File không qua kiểm tra thì không được render; nền tảng thiếu `typemap.yaml` hoặc `functions.yaml` cho mã thoát 2. |

Chi tiết: [Canonical SQL](canonical-sql.md).

## harness verify

| Lệnh | Việc |
| --- | --- |
| `harness verify <ID> [--steps V1-V7] [--binding transform=B] [--platform duckdb] [--root DIR] [--json]` | Chạy các bước kiểm của một migration trong sandbox `sbx_<id>_*` của nó và ghi `evidence/summary.json`. `--steps` nhận một khoảng, một danh sách hoặc một bước; mặc định là tất cả; V8 ghi `skipped` khi không cột mart nào có `harness.metricRef`. V1 tới V5 dừng ở lỗi đầu tiên. V9 ghi `evidence/parity.md` và `evidence/diffs/`, V13 ghi `evidence/recon.md`. `--json` in ra evidence. Mã thoát 1 khi có bước fail, 2 khi migration không tồn tại, `--steps` hoặc `--binding` sai, nền tảng khác `duckdb` hoặc khối parity không khớp với oracle hay contract, 3 khi không kết nối được server legacy ở mode `live`. |

Chi tiết: [Vòng đời](lifecycle.md#verify).

## harness report

| Lệnh | Việc |
| --- | --- |
| `harness report render <report> [--binding B] [--param NAME=VALUE] [--env dev] [--sandbox] [--out DIR] [--root DIR] [--json]` | Ghi báo cáo bằng từng binding vào `build/reports/<report>/<binding>/`. Mặc định: các binding trong `bindings.report`. |
| `harness report test [<report>...] [--all] [--binding B] [--param NAME=VALUE] [--build] [--env dev] [--sandbox] [--root DIR] [--json]` | Render, đọc lại và so với số đã tính. `--build` dựng luôn trang Evidence, cần Node và mạng. Mã thoát 1 khi có số lệch. |

Xem [Báo cáo](transforms.md#báo-cáo).

## harness workbook

Cả hai lệnh nhận `--root DIR` và `--json`. Chúng cần extra `excel`, và LibreOffice cho file `.xls`.

| Lệnh | Việc |
| --- | --- |
| `harness workbook extract FILE [--out DIR]` | Ghi workbook bundle của một file vào `DIR/<tên>.workbook.yaml` (mặc định `build/workbooks`) và in các mục trình bày của nó. Mã thoát 2 cho `.xlsb`, file có mật khẩu hoặc file không phải workbook; mã 3 cho `.xls` khi thiếu LibreOffice. |
| `harness workbook recompute ID\|FILE` | Tính lại các pivot của một file, hoặc của mọi workbook bundle của một migration, rồi so với giá trị Excel đã lưu. Mã thoát 1 khi có giá trị lệch, hoặc khi một pivot không được tính lại hay không so được ô nào. |

Chi tiết: [Extractor](extractors.md#workbook).

## harness oracle

| Lệnh | Việc |
| --- | --- |
| `harness oracle run <ID> [--case NAME] [--mode live\|emulated\|snapshot\|workbook_snapshot] [--connection NAME] [--out DIR] [--root DIR] [--json]` | Ghi câu trả lời của hệ thống cũ cho mọi case trong `parity.cases`, hoặc một case, vào `DIR/<case>.csv` (mặc định `build/oracle/<ID>`). Mode mặc định là `legacy.oracle.mode`. Mã thoát 1 khi snapshot không còn đúng hash đã ghi, cột khác bundle hoặc câu trả lời quá `parity.max_rows` dòng; 2 khi case không tồn tại, thiếu khối hoặc file, filter không phải canonical SQL, `--out` trỏ vào thư mục được bảo vệ hoặc mode `live`/`emulated` gặp result set không phải cái đầu tiên; 3 khi không kết nối được server cũ. |

Chi tiết: [Oracle](extractors.md#oracle).

## harness packs

Cả hai lệnh nhận `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness packs list` | Cho xem các pack mà project dùng, được pin hoặc kéo theo qua `depends_on`, kèm version, status, pin yêu cầu nó, các pack cần nó, `packs.lock` đã có nó chưa, và nó cung cấp bao nhiêu mục. |
| `harness packs lock [--check]` | Giải các pin trong `harness.yaml` và `depends_on` của từng pack, rồi ghi `packs.lock` với tên, version và sha256 của mọi pack. Chạy lại trên cùng các file thì ghi ra đúng từng byte như cũ. `--check` không ghi gì và cho mã thoát 1 khi lock thiếu hoặc đã cũ. Thiếu pack, pin không khớp, vòng phụ thuộc, hoặc `requires.harness` mà harness này không đáp ứng thì cho mã thoát 2. |

Chi tiết: [Viết một pack](writing-a-pack.md).

## harness metrics

Cả hai lệnh nhận `--root DIR` và `--json`. Binding `metricflow` cần extra `metricflow`.

| Lệnh | Việc |
| --- | --- |
| `harness metrics test [<pack>/<id>[@<major>]...] [--all] [--binding B]...` | Chạy mọi fixture của các metric qua từng semantic binding (mặc định là `bindings.semantic.default`, tức `sql_views` và `metricflow`), trong các file DuckDB dưới `build/semantic/test`, rồi kiểm các binding cho cùng kết quả. Mã thoát 1 khi một fixture fail hoặc hai binding ra dòng khác nhau; 2 khi vừa nêu metric vừa có `--all` hoặc không có cái nào, metric không tồn tại, metric không phải canonical SQL, hoặc binding không tồn tại, chưa cài hay chỉ render. |
| `harness metrics render <pack>/<id> --binding B [--out DIR]` | Render một metric cùng các metric con của nó bằng một binding vào `DIR` (mặc định `build/semantic/<binding>/duckdb/<pack>__<id>`) và liệt kê các file. Với `ossie`, in thêm những gì bản export không chứa được, lấy từ `unsupported.yaml`. |

Chi tiết: [Viết một pack](writing-a-pack.md#kiểm-và-render-metric).

## harness standards

Cả hai lệnh nhận `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness standards check [PATHS] [--format text\|json\|sarif] [--output FILE] [--today YYYY-MM-DD]` | Chạy `harness lint` và mọi plugin rule, gắn cho mỗi finding layer của rule (`core`, `pack:<name>` hoặc `org`), rồi áp các waiver trong `standards/waivers.yaml`. Cho mã thoát 1 khi còn lỗi mà không waiver nào che; waiver hết hạn cũng là một lỗi như vậy. `--today` cố định ngày để xét waiver và ngày review policy. SQL-001 cần sqlfluff (`--extra sqlfluff`); không có thì lệnh cho mã thoát 3. |
| `harness standards list` | Cho xem mọi rule, kèm severity, layer định nghĩa nó và cái gì kiểm nó: `standards`, một lệnh khác như `harness guard`, hoặc problem sẽ thêm nó. |

Chi tiết: [Tiêu chuẩn](standards.md).

## harness refdata

Mọi lệnh nhận `--root DIR` và `--json`. `--base REF` là nhánh hoặc commit để so sánh (mặc định: `HARNESS_BASE_REF`, không có thì `main`).

| Lệnh | Việc |
| --- | --- |
| `harness refdata impact <id> [--base REF]` | Build mọi mart bị ảnh hưởng với dòng cũ và dòng mới, rồi ghi `build/refdata/<id>/impact.md` và `impact.json`. Mã thoát 1 khi dữ liệu sai hoặc có mart bị vỡ, 2 khi thiếu bảng landing hoặc commit gốc. |
| `harness refdata request <id> [--base REF] [--by P]` | Như trên, rồi ghi bản duyệt nháp `<name>.approval.yaml`. Mã thoát 1 khi không có gì đổi. Agent được yêu cầu. |
| `harness refdata approve <id> --role R --decision approve\|reject\|approve_with_conditions [--condition "text\|YYYY-MM-DD"]... [--comment C] [--base REF] [--by P] [--pr N]` | Thêm quyết định của bạn. Ở `solo`, tác động được tính lại trước. Mã thoát 1 khi vai trò không cần thiết, dữ liệu đã đổi sau khi yêu cầu, hoặc bản duyệt có số khác. `enterprise` cần `--pr`. Agent bị từ chối (mã thoát 1). |
| `harness refdata status [<id>]...` | Cho biết phiên bản của từng bảng đã được duyệt chưa và vì sao. Mã thoát 1 khi còn bảng chưa được duyệt. |

Chi tiết: [Transforms](transforms.md#dữ-liệu-tham-chiếu).

## harness recon

Mọi lệnh nhận `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness recon generate` | Ghi các spec L0, L1, L2 tự sinh vào `build/recon/`. Liệt kê những gì phải viết tay kèm lý do. |
| `harness recon run [--id R \| --migration ID \| --wave W] [--level L0\|L1\|L2\|L4] [--env dev]` | So hai bên của từng đối soát và cập nhật các break của môi trường. `--level` cũng thu hẹp được `--migration` và `--wave`. Mặc định: tất cả; dữ liệu chưa có thì được liệt kê là bỏ qua. Cái nào không chạy được thì không làm dừng những cái khác. Mã thoát 1 khi có khác biệt hoặc số liệu đối chứng thiếu chữ ký hợp lệ, 2 khi spec không khớp, khi thứ được gọi đích danh chưa có dữ liệu hoặc khi không so được gì; lấy mã lớn nhất. |
| `harness recon report [--env dev]` | Ghi kết quả gần nhất vào `build/recon/report.<env>.md` và `.html`. Mã thoát 2 khi chưa chạy gì. |

Chi tiết: [Pipeline](pipelines.md#đối-soát).

## harness breaks

Mọi lệnh nhận `--root DIR` và `--json`.

| Lệnh | Việc |
| --- | --- |
| `harness breaks list [--env E] [--status S] [--recon R] [--open]` | Liệt kê các break, hạn gần nhất đứng trước. `--open` bỏ ra những gì đã đóng hoặc đã chấp nhận. |
| `harness breaks show <id> [--env dev]` | Cho xem một break và mọi việc đã xảy ra với nó. |
| `harness breaks update <id> [--env dev] [--status S] [--root-cause C] [--owner O] [--resolution T] [--incident I] [--role R] [--by P]` | Ghi nguyên nhân, người phụ trách hoặc quyết định, ghi cả vào audit log. `accepted` cần `--role` và `--resolution`, agent bị từ chối (mã thoát 1). `resolved` thì ai cũng bị từ chối: chỉ một lần chạy mới đóng được break. |

Chi tiết: [Pipeline](pipelines.md#chỗ-lệch).

## harness signoff

Mọi lệnh nhận `--root DIR` và `--json`. `--by P` cho biết ai làm (mặc định: `user.email` của Git); agent bị từ chối ở những lệnh có ghi chú.

| Lệnh | Việc |
| --- | --- |
| `harness signoff request <ID> <gate> [--evidence PATH]...` | Ghi bản ghi nháp `signoffs/<gate>.yaml` và `build/signoff/<ID>/<gate>/review.md` liệt kê mọi file evidence kèm sha256. File đưa vào bằng `--evidence` chỉ được tính khi một người duyệt thêm nó bằng `signoff record --evidence`; các lần duyệt sau sẽ phủ luôn file đó. Mã thoát 1 khi đã có bản ghi đang chờ hoặc đã duyệt. Agent được yêu cầu. |
| `harness signoff request --wave W --gate G` | Như trên cho mọi migration của wave W, với một bundle `build/signoff/W/G/review.md`. |
| `harness signoff record <ID> <gate> --role R --decision approve\|reject\|approve_with_conditions [--condition "text\|YYYY-MM-DD"]... [--comment C] [--evidence PATH]... [--pr N]` | Thêm quyết định của bạn kèm hash evidence hiện tại, rồi tính lại `status`. `enterprise` cần `--pr`. Agent bị từ chối (mã thoát 1). |
| `harness signoff close <ID> <gate> <condition>` | Đóng một điều kiện, ví dụ `G1-C1`. Chỉ người đã đặt điều kiện; agent bị từ chối. |
| `harness signoff status [<ID>]` | Cho xem từng bản ghi, trạng thái, có được tính không và vì sao. Mã thoát 0. |
| `harness signoff check [<ID>] [--apply]` | Liệt kê migration đã qua một cổng mà evidence đã đổi; mã thoát 1. `--apply` lùi trạng thái, by `harness`, và ghi audit log. Agent không được chạy `--apply`. |

Chi tiết: [Vòng đời](lifecycle.md#ký-duyệt).

## harness mcp

| Lệnh | Việc |
| --- | --- |
| `harness mcp serve [--env dev] [--root DIR]` | Phục vụ các tool MCP qua stdio. Dữ liệu trả về đã che theo `governance/policies/ai_usage.yaml`; môi trường mà policy không cho phép thì từng lần gọi bị từ chối. Cần extra `mcp`. |

Chi tiết: [Hướng dẫn cho agent](agent-guide.md#mcp-server).

## harness agent

Mọi lệnh nhận `--root DIR` và `--json`. Agent bị từ chối ở mọi lệnh (mã thoát 1).

| Lệnh | Việc |
| --- | --- |
| `harness agent prepare <ID> [--to DIR]` | Chép commit cuối sang một thư mục mới, nơi migration trở lại `specified` và không có lời giải. Mặc định: `<project>-<id>` cạnh project. Mã thoát 2 khi thư mục không trống hoặc migration chưa từng `specified`. |
| `harness agent run <ID> --runner NAME` | Cho agent làm việc trong một Git worktree tới khi verify xanh hoặc chạm giới hạn. Mã thoát 0 chỉ khi xanh, 1 cho mọi kết thúc khác và khi policy hoặc build mode từ chối, 2 khi runner không có hoặc trạng thái không đúng, 3 khi lệnh không khởi động được. |
| `harness agent batch <ID>... --runner NAME [--jobs 2]` | Như trên cho nhiều migration cùng lúc. Một cái không bắt đầu được thì các cái khác vẫn chạy. Mã thoát 1 khi có một cái không xanh. |

Chi tiết: [Hướng dẫn cho agent](agent-guide.md#chạy-không-cần-người).

## harness governance

| Lệnh | Việc |
| --- | --- |
| `harness governance codeowners [--check]` | Ghi `.github/CODEOWNERS` từ `governance/roles.yaml` và Phụ lục C của SPEC. `--check` chỉ so sánh: mã thoát 1 khi file lệch (GOV-004). |
| `harness governance audit` | Kiểm vai trò, team và principal có khớp nhau không. `enterprise` đọc team trên GitHub. Mã thoát 1 khi có phát hiện. |
