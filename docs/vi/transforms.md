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
| | Grain không bị trùng |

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

| Đã build | Làm trong [`modeling-patterns`](../problems/modeling-patterns.md) |
| --- | --- |
| `select`, `fact_transaction`, `fact_periodic_snapshot` | `dimension_scd0/1/2`, `snapshot`, `fact_accumulating_snapshot`, `bridge`, `calendar`, conformed dimension, unknown member |

Các fact đã build phải thỏa (SPEC 32):

- `fact_transaction`: `keys` là các cột output bắt buộc. Thành viên dimension bị thiếu nhận khóa unknown member, nên khóa không bao giờ null.
- `fact_periodic_snapshot`: không bao giờ append. Khi grain có đúng một cột date, cột đó là kỳ: mỗi giá trị là ngày đầu của `snapshot_period` (tuần bắt đầu thứ Hai), được kiểm mỗi lần build, và snapshot incremental giữ cột đó trong `unique_key`. Kỳ lưu dạng chữ, như `report_month` của RET-001, không được kiểm (Q-043).

Cả hai binding từ chối các mẫu còn lại và nêu tên bài đó. Dữ liệu tham chiếu (mapping, tỷ giá, danh sách loại trừ) làm trong [`reference-data`](../problems/reference-data.md).

## Tham số

`:business_timezone` là `harness.businessTimezone` của contract output (D-047). Các tham số khác được ghi thành literal từ `default` của chúng. Tham số không có default sẽ dừng build.

## Bản tham chiếu RET-001

`transforms/staging/sales/` và `transforms/mart/retail/` chứa các transform của RET-001, contract của chúng nằm trong `catalog/contracts/`. Bản sao cho người chấm nằm ở `evals/reference/RET-001/`. Build bằng binding nào thì mart cũng bằng đáp án RET-001 của demo.
