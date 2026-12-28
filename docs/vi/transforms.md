# Transforms

Transform biến các bảng landing thành relation staging, intermediate và mart. Bạn viết một spec trung lập và một câu SELECT canonical. Binding build nó, và hai binding phải ra cùng một kết quả.

## Từ landing đến mart

1. Viết contract output: `in.*` cho staging và intermediate, `mart.*` cho mart.
2. Viết `transforms/<layer>/<domain>/<name>.transform.yaml` và file SQL mà nó trỏ tới.
3. `harness sql check <file>` kiểm SQL theo spec và danh mục hàm.
4. `harness plan <transform>` cho biết mỗi nền tảng sẽ dùng binding nào, và phần nào không hỗ trợ. Lệnh chỉ plan đúng transform đó: các transform nó đọc thì plan riêng.
5. `harness transform build <transform>` build transform đó, cùng các transform nó đọc, vào `.local/target.duckdb`. Mọi kết quả đều được kiểm theo contract.

Với demo (RET-001):

```
uv run harness demo setup --no-docker
uv run harness ingest run ing.salesdb.sales_order
uv run harness plan tr.mart.retail.monthly_net_revenue --platform duckdb
uv run harness transform build tr.mart.retail.monthly_net_revenue
uv run harness transform build tr.mart.retail.monthly_net_revenue --binding dbt
```

Lần build đầu ghi `dev_staging.stg_salesdb__sales_order` và `dev_marts.mart_monthly_net_revenue`. Bản build bằng `dbt` ghi cùng các relation đó vào `sbx_dbt_staging` và `sbx_dbt_marts`.

## Relation và sandbox

| Cái gì | Ở đâu |
| --- | --- |
| Output | `<prefix><schema>.<output.name>`. Schema lấy từ server DuckDB của contract output, nếu không có thì là tên layer |
| Prefix | Binding transform đầu tiên của `harness.yaml` dùng prefix của môi trường (`dev_`). Binding khác dùng sandbox riêng `sbx_<binding>_`, để build và so cả hai |
| Input: một bảng tham chiếu | Nạp từ CSV vào schema của chính binding đó, ví dụ `dev_ref.recharge_channel_map`. Xem [Dữ liệu tham chiếu](#dữ-liệu-tham-chiếu) |
| Input là landing contract | Bảng landing của môi trường, ví dụ `dev_landing_salesdb.sales_order`, cho mọi binding |
| Input là một transform, hoặc contract mà một transform build ra | Output của transform đó, trong schema của cùng binding |

`harness transform build` chỉ ghi vào `dev`, trên file DuckDB local. Môi trường khác phải qua gate.

## Binding

| Binding | Render ra | Chạy |
| --- | --- | --- |
| `plain_sql` | Script đánh số trong `build/transform/plain_sql/duckdb/`: `create or replace view` hoặc `table ... as`, một script incremental, và `manifest.json` | Mỗi transform một transaction |
| `dbt` | Một project dbt trong `build/transform/dbt/duckdb/`: mỗi transform một model có contract enforced, test `not_null` cho cột bắt buộc, một test grain, source cho bảng landing | `dbt build` trong tiến trình riêng (`uv sync --extra dbt`) |

Hai binding nhận cùng một job đã compile và không tự quyết gì. Relation, kiểu cột, tham số và múi giờ nghiệp vụ được chốt trước khi render.

dbt chạy mà không đụng gì của bạn. `HOME` trỏ tới một thư mục rỗng, nên `~/.dbt` không bao giờ bị đọc hay ghi. File `.env` của repo không được nạp (`PYTHON_DOTENV_DISABLED=1`). Thống kê sử dụng bị tắt, target và log nằm trong thư mục build.

Render cho Databricks, Fabric, Snowflake, BigQuery và ClickHouse thuộc [`platform-rendering`](../problems/platform-rendering.md). Tới lúc đó `harness plan` vẫn nêu binding cho các nền tảng này và cảnh báo rằng chưa render được.

## Kiểm tra mỗi lần build

| Trước khi build | Sau khi build |
| --- | --- |
| SQL qua được `harness sql check` | Tên và thứ tự cột đúng contract |
| SELECT ra đúng các cột của contract | Kiểu đúng kiểu của contract (xem bên dưới) |
| Mỗi cột ra một kiểu mà typemap chấp nhận cho kiểu logic của nó, ví dụ `DECIMAL` hoặc `DOUBLE` cho `number`. VARCHAR ở chỗ contract ghi integer sẽ dừng build: hãy cast trong SQL | Cột bắt buộc không có null |
| Với pattern giữ lại dòng cũ: khóa không trùng, cột bắt buộc không null | Grain không bị trùng |
| | Điều pattern cam kết: kỳ, phiên bản không chồng nhau, trọng số, không thiếu ngày nào |

Kiểu của một cột là kiểu `render` trong typemap của kiểu logic. Với số, precision và scale lấy từ `physicalType` của property (ví dụ `decimal(18,2)`), nếu không có thì lấy mặc định của typemap (`DECIMAL(38,6)` trên DuckDB). Cả hai binding cast mọi cột về kiểu đó, nên kết quả so được với nhau.

Transform được build theo từng tầng: một tầng gồm các transform chỉ đọc các tầng trước nó, và binding build mỗi tầng trong một lần chạy. Một kiểm tra fail sẽ dừng build với exit 1. Các tầng sau không được build.

## Transform incremental

`materialization: incremental` cần khối `incremental` có `unique_key` và cursor (TRF-005). Cursor là một cột output kiểu date hoặc timestamp (Q-041): mỗi lần chạy incremental tính cả câu truy vấn rồi giữ các dòng từ cursor lớn nhất trong relation trừ đi `lookback`, nên không dòng nào được tính từ một phần input. Lần chạy đầu và `--full-refresh` build lại toàn bộ.

| Chiến lược | Một lần chạy làm gì | `plain_sql` | `dbt` |
| --- | --- | --- | --- |
| `merge` | Dòng trong cửa sổ thay dòng cùng khóa; khóa mới được thêm. `unique_key` phải bằng grain | `MERGE INTO` | `merge` |
| `append` | Thêm các dòng sau cursor lớn nhất, hoặc từ đầu lookback nếu có, khi khóa của chúng chưa có. Dòng đã có không bao giờ bị đổi (Q-042) | `INSERT` | `append`, kèm bộ lọc khóa trong model |
| `insert_overwrite` | `unique_key` là các cột partition thô hơn grain, ví dụ tháng. Mọi dòng có giá trị partition nằm trong cửa sổ bị xóa, rồi cửa sổ được chèn vào | `DELETE` và `INSERT` | `delete+insert` (Q-040) |

Cột `unique_key` phải là cột bắt buộc trong contract: khóa null không bao giờ khớp, nên dòng bị đổi sẽ được thêm lần thứ hai. Chạy incremental cho cùng kết quả như build lại toàn bộ, miễn là dòng nguồn chỉ thay đổi bên trong cửa sổ.

## Thiết kế vật lý

Khối `physical` (SPEC 31) chỉ định hình cách lưu trữ. `harness plan` kiểm nó theo profile nền tảng. Phần nào nền tảng không làm được thì bị bỏ qua kèm cảnh báo nếu khối có `optional: true`; nếu không, plan và build dừng lại. Trên DuckDB chỉ áp dụng `table_format: native`, và chưa binding nào đọc khối này: bộ conformance chứng minh build có khối này và build không có nó ra cùng kết quả, còn phần chứng minh cho partition và cluster được render sẽ có trong `platform-rendering`.

## Mẫu (pattern)

`pattern` cho biết một dòng là gì và một lần chạy thay đổi gì. Bạn viết SELECT cho các cột nghiệp vụ, phần còn lại để pattern lo (SPEC 32).

| Pattern | Một lần chạy làm gì | Field |
| --- | --- | --- |
| `select` | Build câu SELECT theo `materialization` | |
| `fact_transaction` | Mỗi sự kiện một dòng. `keys` là các cột output bắt buộc | `keys` |
| `fact_periodic_snapshot` | Mỗi đối tượng và kỳ một dòng | `snapshot_period` |
| `fact_accumulating_snapshot` | Thêm dòng mới và cập nhật dòng đã có. Mốc null không bao giờ xóa ngày đã có (Q-093) | `milestones` |
| `dimension_scd0` | Thêm khóa mới. Giá trị đầu tiên được giữ nguyên | `natural_key` |
| `dimension_scd1` | Thêm khóa mới và ghi đè khóa đã có | `natural_key` |
| `dimension_scd2` | Khi một cột được theo dõi thay đổi thì đóng phiên bản hiện tại của khóa và mở phiên bản mới | `natural_key`, `tracked_columns`, `valid_from`, `valid_to`, `is_current`, `hard_deletes` |
| `snapshot` | Lịch sử của một nguồn không có log thay đổi. Luôn ghi `valid_from` và `valid_to` (Q-092) | `unique_key`, `strategy`, và `updated_at` hoặc `check_columns` |
| `bridge` | Quan hệ nhiều-nhiều. Trọng số của mỗi giá trị của khóa đầu tiên cộng lại bằng 1 (Q-094) | `keys`, `weight` |
| `calendar` | Mỗi ngày một dòng. Harness tự viết SQL | `start`, `end`, `fiscal_year_start_month`, `week_start`, `holidays_ref` |

Cột date trong grain của `fact_periodic_snapshot` là kỳ của nó: mỗi giá trị là ngày đầu của `snapshot_period`, được kiểm mỗi lần build. Tuần bắt đầu thứ Hai, hoặc theo `week_start` của calendar mà transform đọc. Snapshot incremental giữ cột kỳ trong `unique_key` và không bao giờ append. Kỳ lưu dạng chữ, như `report_month` của RET-001, không được kiểm (Q-043).

### Pattern giữ lại dòng cũ

Accumulating snapshot, ba loại dimension và `snapshot` dùng `materialization: table`, không có khối `incremental` (Q-091). Dòng biến mất khỏi nguồn thì vẫn được giữ. Mỗi lần chạy, khóa không được trùng và cột bắt buộc không được null: nếu không, build dừng trước khi ghi bất cứ thứ gì.

### Lịch sử và thời điểm chạy

`dimension_scd2` và `snapshot` giữ các phiên bản. Contract khai báo các cột hiệu lực, SQL không đưa ra các cột đó, và grain là khóa cộng với `valid_from`. Phiên bản đang mở có `valid_to` null. Một phiên bản có hiệu lực từ `valid_from` tới trước `valid_to` (không tính `valid_to`), nên hãy join bằng `t >= valid_from and (valid_to is null or t < valid_to)`, đừng dùng `between`.

```
uv run harness transform build tr.intermediate.telco.dim_subscriber --run-at 2026-02-01T00:00:00Z
```

- Mỗi lần build có một thời điểm chạy, `--run-at`, mặc định là bây giờ, theo UTC. Phiên bản mới bắt đầu ở đó và phiên bản bị đóng kết thúc ở đó (Q-097). `strategy: timestamp` thì dùng `updated_at` của nguồn.
- Cột không được theo dõi mà thay đổi thì không ghi gì.
- `hard_deletes: close` đóng khóa đã biến mất khỏi nguồn, và mở phiên bản mới khi khóa quay lại. `ignore` để nó mở.
- Chạy lại cùng thời điểm thì không đổi gì. Thời điểm sớm hơn thì bị từ chối.
- `--full-refresh` xóa các phiên bản, và không build lại chúng được. Build có cảnh báo về việc này.
- Để một fact trỏ tới đúng một phiên bản, tính `surrogate_key(<natural key>, valid_from)` trong transform join với dimension.

Với `dbt`, một lịch sử gồm một dbt snapshot tên `<name>__history` và một bảng có các cột của contract. Bảng này mới là bản gốc: trước mỗi lần chạy, snapshot được tạo lại từ nó, nên đừng sửa hay đọc snapshot. Bạn đổi binding ưu tiên thì lịch sử vẫn được nối tiếp.

### Calendar

Calendar không có `sql` và `inputs`. Hãy chép contract `ref.core.calendar` và `ref.core.holidays` từ core pack; output có thể ít cột hơn, miễn là có `calendar_date`. Năm tài chính được gọi theo năm dương lịch mà nó kết thúc (Q-098).

### Conformed dimension và dữ liệu đến trễ

Dimension mà nhiều product dùng chung thì đăng ký trong `catalog/conformed_dimensions.yaml`:

```yaml
dimensions:
  - {dimension: subscriber, product: target.telco.subscribers, contract: in.telco.dim_subscriber}
```

Sau đó các mart đọc contract đó. Transform nào build lại cùng dimension thì vi phạm TRF-006 (Q-096).

Fact incremental phải khai báo `lookback` và `unknown_member` (TRF-007). Trong SQL, `:unknown_member` chứa giá trị đó: `coalesce(d.customer_key, :unknown_member)` (Q-095). Khi thành viên dimension đã về, lần chạy nào có lookback còn phủ tới fact đó sẽ gán lại khóa thật.

Mapping, tỷ giá và ngày lễ là [dữ liệu tham chiếu](#dữ-liệu-tham-chiếu): khi build, harness nạp các bảng mà transform đọc.

## Dữ liệu tham chiếu

Bảng map kênh, danh sách SIM test, tỷ giá và nhóm hàng làm đổi số của mọi report dùng chúng. Ở đây chúng là file trong Git, có contract, có kiểm tra, có báo cáo cho biết một thay đổi làm số nào chạy, và có steward duyệt.

### Các file của một bảng

| File | Chứa gì |
| --- | --- |
| `reference_data/<domain>/<name>.refdata.yaml` | Spec: key, cột hiệu lực, owner, steward, ai duyệt |
| `reference_data/<domain>/<name>.csv` | Các dòng dữ liệu |
| `catalog/contracts/reference/ref.<domain>.<name>.odcs.yaml` | Contract: cột, kiểu, ý nghĩa |
| `reference_data/<domain>/<name>.approval.yaml` | Bản duyệt của lần đổi gần nhất. Chỉ `harness refdata` ghi file này |

```yaml
id: ref.telco.recharge_channel_map
description: Maps raw recharge source codes to reporting channels.
contract: ref.telco.recharge_channel_map
key: [source_code]
effective_dating: {from_column: valid_from, to_column: valid_to}   # hoặc null
source: manual
owner: telco-owner@example.com
steward: telco-steward@example.com
update_cadence: on_change
approval: {all_of: [data_steward]}
data_file: recharge_channel_map.csv
```

Tên thư mục là domain trong id. Mỗi contract chỉ có một bảng tham chiếu, không transform nào ghi vào nó, và không có hai bảng trùng `physicalName`; `harness lint` kiểm các điều này. Các file phải là file thật, không phải link.

### Quy tắc cho dữ liệu

`harness standards check` báo mọi lỗi dưới mã RDM-001, kèm số dòng trong CSV.

- CSV dùng UTF-8, dấu phẩy và ngoặc kép. Header có đúng các cột của contract, đúng thứ tự.
- Ô trống là null. Ô chỉ ghi chữ `null` thì bị từ chối (Q-100).
- Ngày viết `2026-01-31`, timestamp viết `2026-01-31T08:00:00Z` theo UTC, boolean là `true` hoặc `false`. Số chỉ gồm chữ số và dấu chấm thập phân, vừa với precision và scale trong contract.
- Cột required và cột key không bao giờ trống.
- Key không trùng. Nếu có `effective_dating` thì key là `key` cộng `from_column`.
- Hai khoảng hiệu lực của cùng một key không có ngày chung. Khoảng tính cả hai đầu, `to_column` trống nghĩa là còn hiệu lực (Q-101).

Vì vậy transform join bằng `date >= valid_from and (valid_to is null or date <= valid_to)`. [Lịch sử của transform](#lịch-sử-và-thời-điểm-chạy) thì khác: `valid_to` ở đó không nằm trong khoảng.

### Nạp dữ liệu

Transform ở staging hoặc intermediate ghi tên contract làm input; mart đọc kết quả của nó, vì mart chỉ được đọc `in.*` (TRF-002). `harness transform build` nạp mọi bảng tham chiếu mà các transform đọc, trước khi build chúng, và mỗi lần đều thay cả bảng.

```yaml
inputs:
  recharges: in.telco.recharges
  channels: ref.telco.recharge_channel_map
```

Bảng nằm ở `<prefix><schema>.<name>`, ví dụ `dev_ref.recharge_channel_map`. Schema lấy từ server DuckDB của contract, không có thì là `ref`. Mỗi binding nạp một bản riêng: `plain_sql` tạo bảng rồi insert, `dbt` dùng seed. Harness đọc và kiểm CSV một lần rồi đưa cùng các dòng đó cho cả hai. Dữ liệu sai, hoặc một lần build có hai bảng trùng tên, thì build dừng trước khi ghi bất cứ gì.

`harness verify` cũng nạp và kiểm các bảng này. Bảng đổi thì evidence của những migration đọc nó hết hiệu lực.

### Một thay đổi làm số nào chạy

```
uv run harness refdata impact ref.telco.recharge_channel_map
```

Lệnh này so thư mục làm việc với commit mà nhánh của bạn tách khỏi `main`. Muốn so với nhánh khác thì dùng `--base` hoặc `HARNESS_BASE_REF`. Nó lần theo bảng tới transform, mart, metric, report và số liệu đối soát. Sau đó nó build mỗi mart bị ảnh hưởng hai lần, với dòng cũ và dòng mới, rồi báo cho từng mart:

- số dòng thêm, mất và đổi, ghép theo grain
- tổng của từng cột số, trước và sau
- cùng các số đó theo từng giá trị của mỗi cột chữ trong grain, ở chỗ có khác

Báo cáo nằm ở `build/refdata/<id>/impact.md`, bản cho công cụ là `impact.json`. Cả hai lần build đều dùng SQL của bạn và bảng landing của `dev`, nên khác biệt chỉ đến từ dữ liệu tham chiếu (Q-103). Kết quả ghi vào các schema sandbox và bị xóa khi xong.

| Mã thoát | Khi nào |
| --- | --- |
| 0 | Tính được tác động, kể cả khi chưa có gì dùng bảng |
| 1 | Dữ liệu sai quy tắc, hoặc có mart không build được hay vỡ contract với dữ liệu mới |
| 2 | Không có bảng đó, không có commit gốc, hoặc thiếu bảng landing. Thông báo ghi rõ lệnh để nạp |

### Duyệt

Bảng mới, và mọi thay đổi ở spec, CSV hay contract, đều cần duyệt. Label `oracle-change-approved` không thay được.

```
uv run harness refdata request ref.telco.recharge_channel_map      # tính tác động, rồi ghi bản duyệt nháp
uv run harness refdata approve ref.telco.recharge_channel_map --role data_steward --decision approve
uv run harness refdata status                                      # mã thoát 1 khi còn thiếu duyệt
```

1. Làm xong các file trước đã. Bản duyệt giữ hash của chúng, nên sửa thêm là phải yêu cầu lại.
2. `request` ghi phiên bản trước và sau thay đổi, cùng các tổng bị chạy. Agent được chạy lệnh này.
3. Một người đọc báo cáo rồi chạy `approve`. Agent bị từ chối. Ở `solo`, lệnh này tính lại tác động và từ chối bản nháp có số khác, nên nó cũng cần các bảng landing; nếu lúc yêu cầu có `--base` thì truyền lại đúng giá trị đó. Duyệt kèm điều kiện thì được tính ngay: bản duyệt giữ các điều kiện nhưng không có lệnh nào để đóng, nên nếu cần sửa trước thì hãy từ chối.
4. Profile `solo`: commit bản duyệt bằng khóa sign-off, giống một [cổng](lifecycle.md#ký-duyệt). Profile `enterprise`: mỗi người duyệt review pull request và truyền `--pr`. Bản duyệt chỉ giữ tổng và số dòng theo từng mart, không giữ giá trị của từng nhóm vì có thể lộ tên khách hàng: chạy `impact` để xem.

Ai duyệt: gộp vai trò ở `artifacts.reference_data` trong `governance/approval_matrix.yaml` với vai trò ghi trong spec. Nếu có dòng bị đổi trong một mart mà số liệu đối soát so với nó thì data owner cũng phải duyệt (Q-102).

`harness guard --base main` báo lỗi RDM-001 khi một bảng đổi mà không có bản duyệt hợp lệ cho đúng thay đổi đó: từ phiên bản trên nhánh gốc tới phiên bản trên nhánh của bạn. Nếu ở giữa có một thay đổi khác của bảng được merge thì phải yêu cầu lại. Xóa một bảng thì vẫn cần label.

CI không có dữ liệu landing, nên guard không tính lại được các tổng. Nó kiểm hash và phần duyệt, kiểm bản duyệt có nêu đúng các mart đang đọc bảng, và không chối một thay đổi ở mart có số liệu đối soát. Nếu có mart mới đọc bảng sau khi yêu cầu thì phải yêu cầu lại.

## Tham số

`:business_timezone` là `harness.businessTimezone` của contract output (D-047). `:unknown_member` là `unknown_member` của spec. Các tham số khác được ghi thành literal từ `default` của chúng. Tham số không có default sẽ dừng build.

## Bản tham chiếu RET-001

`transforms/staging/sales/` và `transforms/mart/retail/` chứa các transform của RET-001, contract của chúng nằm trong `catalog/contracts/`. Bản sao cho người chấm nằm ở `evals/reference/RET-001/`. Build bằng binding nào thì mart cũng bằng đáp án RET-001 của demo.

## Báo cáo

Mỗi báo cáo có một spec trung lập, nhiều công cụ cùng hiển thị, và số được so với workbook cũ. Viết khi giải [`report-layer`](../problems/report-layer.md). Việc gửi báo cáo cho người nhận thuộc bài [`deliveries`](../problems/deliveries.md), còn chạy Lightdash thật thuộc bài [`lightdash-live`](../problems/lightdash-live.md).

### Bắt đầu nhanh

```bash
uv run harness verify RET-001
uv run harness report render rpt.retail.monthly_net_revenue --sandbox
uv run harness report test --all --sandbox
```

- File nằm trong `build/reports/<report>/<binding>/`. Không ai sửa tay các file này.
- `--sandbox` đọc dữ liệu mà `harness verify` đã build cho migration của báo cáo. Không có cờ này thì harness đọc mart của `--env`, và mart đó phải được build trước.
- `--param quarter_start=2026-01-01` đổi giá trị của một tham số.

### Spec của báo cáo

Mỗi báo cáo là một file `reports/<domain>/<name>.report.yaml`. Ví dụ đầy đủ: [`docs/examples/report.yaml`](../examples/report.yaml).

| Khối | Nội dung |
| --- | --- |
| `replaces` | Các workbook cũ. RPT-002 báo lỗi khi một migration đã implemented còn workbook chưa có báo cáo nào thay. |
| `parameters` | Những gì người đọc được chọn, mỗi tham số có giá trị mặc định. `allowed_values_from: <dataset>.<column>` cho ra danh sách để chọn. |
| `datasets` | Canonical SQL trên một output port của product đích, hoặc `from: metric` kèm yêu cầu. |
| `pages`, `blocks` | `text`, `kpi`, `table`, `pivot` và `chart`. Đặt `name` cho khối khi có chỗ khác trỏ tới nó. |
| `formatting` | `labels` tiếng Anh và tiếng Việt, định dạng số, đơn vị và màu theo điều kiện. |
| `refresh` | Khi nào dựng báo cáo. Không có lịch nghĩa là dựng khi cần. |

#### Dòng tổng và tỷ số

- Pivot và biểu đồ phải nói rõ cách gộp dòng: `sum`, `avg`, `min`, `max`, `count`, `ratio` hoặc `none`.
- `none` nghĩa là mỗi ô chỉ có một dòng. Nhiều hơn một dòng là lỗi, harness không tự chọn đại.
- Tỷ số cần `numerator` và `denominator`. Harness chia hai tổng cho nhau nên dòng tổng cũng đúng. Cộng ARPU của từng tháng lại thì sai.
- `totals.rows` thêm tổng cho mỗi dòng (bên phải), `totals.columns` thêm tổng cho mỗi cột (bên dưới).

#### Dataset từ metric

`from: metric` đọc cột mart có contract ghi đúng metric đó (`harness.metricRef`), nên báo cáo hiện con số đã qua parity và V8. Harness từ chối những gì không cộng được an toàn: tỷ số hoặc trung bình khi bỏ bớt chiều, và kỳ thời gian mà yêu cầu bỏ ra ngoài.

### Binding báo cáo

`harness plan rpt.retail.monthly_net_revenue` liệt kê mọi binding báo cáo.

| Binding | Tạo ra | Kiểm bằng cách |
| --- | --- | --- |
| `excel` | `<name>.vi.xlsx` và `<name>.en.xlsx`: mỗi trang một sheet, biểu đồ thật, dữ liệu dạng Excel table. Không công thức, không macro. | đọc lại các ô và vùng dữ liệu của biểu đồ |
| `evidence` | Một project Evidence có trang cho cả hai tiếng. | chạy các truy vấn qua connector, và khi có `--build` thì đọc số của trang đã dựng |
| `lightdash` | Chart và dashboard dạng code, metadata dbt và `lightdash.config.yml`. Phần không diễn đạt được nằm trong `unsupported.yaml`, và `harness report test` ghi ra dưới dạng note. | JSON Schema của Lightdash, và chạy các truy vấn mà file mô tả |
| `superset`, `metabase` | chưa có gì | |

#### Dựng trang Evidence

```bash
uv run harness report test --all --sandbox --binding evidence --build
```

- Cần Node 22 kèm npm. Đưa Node vào `PATH`, hoặc ghi thư mục của nó vào `HARNESS_NODE`.
- Cần mạng: npm cài các package đã khóa phiên bản, và Evidence tải extension Parquet của DuckDB.
- Package được cài theo lock file, không chạy script cài đặt, và telemetry đã tắt.
- Máy không có Node vẫn render và kiểm được truy vấn. CI thì luôn build.

#### Rủi ro của Evidence

- Binding ghim ở 40.1.8, bản npm cuối cùng. Phần phát triển mới nằm ở một sản phẩm khác là Evidence Core. Bài [`evidence-successor`](../problems/evidence-successor.md) sẽ quyết định dùng gì tiếp.
- Node 22 còn được vá bảo mật đến 2027-04-30.
- **Evidence gửi dữ liệu xuống trình duyệt.** Ai mở trang cũng đọc được mọi dòng của các cột mà báo cáo dùng. Đừng đăng báo cáo có dữ liệu cá nhân theo cách này.

#### Dùng file Lightdash

Gộp `dbt/*.yml` và `lightdash.config.yml` vào project dbt của các mart, rồi chạy `lightdash upload`. Mỗi model dbt chỉ được có một file properties, nên đừng chép thẳng file này vào cạnh file đang có. Chưa có server nào đọc các file này.

### So với workbook cũ

V14 của `harness verify` so những gì người dùng từng thấy trong workbook cũ với báo cáo mới. `report_parity` trong manifest cho biết cái nào ứng với cái nào:

```yaml
report_parity:
  - name: pvt_revenue
    report: rpt.retail.monthly_net_revenue
    block: overview/by_region
    workbook: inventory/sources/workbooks/Doanh thu theo thang.xlsx
    pivot: pvtRevenue
    parameters: {from_month: "2026-01", to_month: "2026-06"}
    keys: {Region: region, ReportMonth: report_month}
    values: {NetRevenue: net_revenue, OrderCount: order_count}
```

- Khi không có pivot, `range: {sheet: Data, area: "A1:E3"}` chỉ ra vùng ô. Dòng đầu là tên cột.
- Khi hai sheet có pivot trùng tên, `sheet` cho biết là pivot nào.
- Mỗi pivot, cột công thức, cột được vẽ trên biểu đồ và workbook của migration đều cần một mục, và vùng ô không được dừng khi bên dưới vẫn còn số. Thiếu gì cũng là lỗi.
- Sheet nào có `range` thì mọi cột có tên đều phải được so. Cột không so thì ghi lý do vào `omitted: {StoreStatus: Always OPEN}`; evidence sẽ hiện lý do đó. Sheet chỉ có giá trị thường mà không mục nào, pivot nào hay biểu đồ nào đọc thì không bị báo.
- So cả hai chiều: dòng chỉ có ở báo cáo mới cũng là sai lệch.
- Số được so ở 15 chữ số, đúng mức Excel lưu. Cho phép lệch một đơn vị ở chữ số cuối, vì hai engine cộng theo thứ tự khác nhau. Tolerance duy nhất là của khối `parity` đã ký.
- Có sai lệch thì bước này đỏ. Owner có thể đặt `gating: false` kèm `reason` khi workbook được lưu ở một ngày khác; lúc đó chỉ còn là cảnh báo, và evidence ghi rõ lý do.
- V14 chặt hơn V9. V9 chỉ cảnh báo khi target lệch với snapshot của workbook; V14 thì đỏ, vì người đọc sẽ so hai báo cáo với nhau.
- V14 cũng đọc ngược từng báo cáo từ cả hai binding đầy đủ: số, tiêu đề cột và các sheet dữ liệu.
- Kết quả nằm trong `evidence/report-parity.md`.
- File `.xls` cần LibreOffice.

`report_parity` không thuộc phần oracle đã ký, nên thêm vào thì G1 và G2 vẫn hợp lệ.
