# Viết một pack

Pack đóng gói kiến thức nghiệp vụ để các migration dùng lại thay vì viết lại từ đầu: glossary, metric kèm fixture, entity chuẩn, check và parity profile. `packs/core` chứa phần dùng chung cho mọi ngành; `retail-ecommerce`, `telco` và `marketing` xây trên nó.

## Cấu trúc

```
packs/<name>/
  pack.yaml                         manifest: version, status, id_prefix, requires, depends_on, provides
  README.md, README.vi.md
  glossary/terms.yaml               thuật ngữ song ngữ
  metrics/<id>.yaml                 định nghĩa metric chuẩn
  metrics/fixtures/<id>/<case>.yaml ít nhất ba file cho mỗi metric
  reference-contracts/<entity>.odcs.yaml
  checks/<id>.yaml                  canonical SQL trả về các dòng vi phạm một quy tắc
  parity-profiles/<name>.yaml       giá trị mặc định cho parity spec
  source-systems/, skills/, evals/, seeds/, binding_templates/<binding>/
```

`provides` trong `pack.yaml` liệt kê những gì thư mục có, và lint so nó với file theo cả hai chiều (PCK-001): mỗi metric, check, parity profile và reference contract được liệt kê phải có file, mỗi file phải được liệt kê, và `glossary_terms` phải bằng số term. `source_systems`, `skills` và `evals` chưa được so.

Pack có migration (`provides.evals`) phải khai `id_prefix`, gồm 2 tới 5 chữ hoa, không trùng với pack nào khác và không trùng họ mã luật nào (`CON`, `PCK` hay họ mã luật riêng của project): `RET` cho `retail-ecommerce`. `harness inventory plan` dùng nó để đánh số migration của pack, như `RET-001` (D-053). Lint kiểm mọi id trong `provides.evals` và mọi migration của pack đều bắt đầu bằng prefix đó.

## Glossary

`glossary/terms.yaml` chứa `terms`, mỗi term có `id`, `term_en`, `term_vi`, `definition_en`, `definition_vi`, và tùy chọn `synonyms_en`, `synonyms_vi`, `related`. Id không được trùng, và `related` chỉ trỏ tới term khác trong cùng file. Agent tra glossary trước khi đặt tên cột.

## Metric và fixture

Metric là định nghĩa trung lập với công cụ (SPEC 15.2): một measure viết bằng canonical SQL trên một entity chuẩn, cùng filter, cách làm tròn, grain và các edge case. Binding render metric ra công cụ; không ai viết reference SQL bằng tay.

Mỗi metric cần ít nhất ba file fixture khác nhau nằm trong thư mục riêng của nó `metrics/fixtures/<id>/`, mỗi file liệt kê đúng một lần trong `fixtures`, cộng `edge_cases` không rỗng (PCK-002). Mục liệt kê trùng, hay fixture của metric khác, không được tính. SPEC 15.3 đòi một case bình thường, một case biên và một edge case, nhưng fixture chưa có trường nào cho biết nó thuộc loại nào (Q-050), nên hãy đặt tên file theo điều nó kiểm.

Đổi công thức của metric thì phải tăng major version (PCK-003). Công thức gồm `type`, `entity`, `measure`, `filters`, `numerator`, `denominator`, `expression`, `window`, `rounding`, `time_dimension`, `grain`, `parameters` (giá trị mặc định của chúng đi vào SQL), `unit` và `currency` khi bị sửa. `harness guard` so các trường này với base branch; label `oracle-change-approved` không gỡ được luật này.

Metric cộng tiền (`simple` hoặc `cumulative` có `unit: currency`) phải khai báo đơn vị tiền (PCK-001, Q-112): cột text của entity chứa mã tiền tệ, hoặc một mã cố định.

```yaml
currency: {column: currency_code}   # hoặc {const: VND}
```

Khi không quy đổi, các dòng của một fixture phải cùng một loại tiền; fixture có hai loại tiền thì fail. Metric nhận tiền thuộc nhiều loại thì phải quy đổi (Q-121):

```yaml
currency:
  column: currency_code
  convert:
    to: VND
    entity: fx_rates          # một reference entity của pack
    rate_type: FIRST_DAY      # loại tỷ giá được dùng
    rate_date: month_start    # ngày đầu tháng của khoản tiền, hoặc `day`
```

- Entity tỷ giá có các cột `rate_date` (date), `from_currency`, `to_currency`, `rate_type` (string) và `rate` (number): số đơn vị `to_currency` đổi được từ một đơn vị `from_currency`.
- Khoản tiền đã ở loại tiền `to` thì giữ nguyên và không cần tỷ giá.
- Kỳ có một khoản tiền thiếu tỷ giá thì kết quả là null, không bao giờ là tổng của các khoản còn lại. Metric ratio hoặc derived dựa trên nó cũng null.
- Làm tròn sau khi cộng. Fixture liệt kê các tỷ giá nó dùng ở `inputs.fx_rates`.

Metric `ratio` hoặc `derived` không khai báo tiền: nó lấy từ các phần của nó, và các phần không được ra hai mã cố định khác nhau (tính sau khi quy đổi), dù kết quả có đơn vị gì. Hãy viết `unit: currency`, đừng viết mã tiền như `unit: VND`.

## Kiểm và render metric

Harness sinh canonical SQL của metric từ định nghĩa. Mọi câu query trả về một dòng cho mỗi kỳ có dòng thỏa điều kiện, với hai cột: ngày đầu kỳ, đặt tên theo `time_dimension`, và giá trị, đặt tên theo metric. Kỳ không có dòng nào thỏa điều kiện thì không có dòng, không phải số 0.

- `simple`: aggregate của `measure.expr` trên các dòng qua hết filter, theo kỳ (`date_trunc` theo `grain`; cột `date` ở grain ngày thì dùng nguyên).
- `ratio`: `safe_divide(numerator, denominator)` theo kỳ, trên các kỳ của cả hai phần; null khi mẫu số bằng 0 hoặc không có dòng.
- `derived`: `expression` trên id của các phần theo kỳ, trên các kỳ của mọi phần; phần nào không có dòng cho kỳ đó thì là null, nên hãy viết `coalesce(part, 0)` khi thiếu phần nghĩa là 0.
- `cumulative`: với mỗi kỳ có dòng, aggregate của mọi dòng tới kỳ đó, hoặc trong `window` nếu có.
- Các phần của metric `ratio` hoặc `derived` được tính lại từ dòng gốc, theo đúng `grain` của metric. Vòng quay tồn kho theo quý lấy giá vốn cả quý chia cho giá trị tồn kho của quý; nó không bao giờ cộng hay lấy trung bình kết quả từng tháng. Phần có grain thô hơn thì exit 2, phần cumulative có grain khác cũng vậy (Q-111).
- `rounding` làm sau khi aggregate; parameter lấy giá trị mặc định.

Fixture được nạp vào DuckDB, mỗi entity chuẩn một bảng, kiểu cột theo reference contract của nó (`reference-contracts/<entity>.odcs.yaml`, được kiểm như ODCS 3.2.0). Cột mà một dòng bỏ trống thì là null. Dòng expected phải có đúng cột time dimension (ngày dạng ISO) và cột của metric.

`harness metrics test --all` chạy mọi fixture qua `sql_views` và `metricflow` rồi kiểm cả hai cho cùng các dòng (SPEC 24 tiêu chí 7). `harness metrics render <pack>/<id> --binding <b>` ghi ra thứ binding làm từ một metric: view cho `sql_views`, một dbt project nhỏ cho `metricflow`, trong đó MetricFlow tự lọc và tự aggregate, mỗi entity tham chiếu một semantic model (Q-089; các file trong `binding_templates/metricflow/` không được đọc), hoặc bản export Apache Ossie 0.1.1 cho `ossie`. Ossie 0.1.1 không có metric tham chiếu metric khác, window, filter, parameter, làm tròn, grain hay đơn vị, nên mỗi metric thành một biểu thức aggregate: filter và làm tròn được gộp vào biểu thức đó, phần còn lại bị mất, và `unsupported.yaml` liệt kê mọi construct bị mất hoặc bị gộp (Q-090).

Cột mart có `harness.metricRef: <pack>/<id>@<major>` được kiểm với fixture của metric ở bước V8 của `harness verify` ([Vòng đời](lifecycle.md#verify)).

`packs/retail-ecommerce` là pack mẫu để làm theo: 18 metric trên 8 entity chuẩn, fixture có ghi cách tính kết quả trong comment.

## Check

Check là canonical SQL trả về các dòng vi phạm một quy tắc. `checks/<id>.yaml` gồm:

| Trường | Ý nghĩa |
| --- | --- |
| `id` | tên file |
| `title_en`, `title_vi`, `description_en`, `description_vi` | quy tắc là gì và khi nào dùng |
| `severity` | `error` hoặc `warning` |
| `inputs` | các alias đầu vào và cột của chúng kèm logical type: `{checked: {value: number}}` |
| `params` | tham số có `type`, `default` và `description`, dùng trong SQL dưới dạng `:name` |
| `sql` | canonical SQL trên các alias; chỉ dùng hàm có trong catalog |
| `examples` | ít nhất hai: một cái có `violations: 0` và một cái lớn hơn 0, mỗi cái có các dòng `inputs` và tùy chọn `params` |

Test chạy từng example trên DuckDB và so số dòng với `violations`.

Contract chạy một check qua quality rule loại `custom` với engine `harness` (Q-059), đặt ở schema object hoặc ở một property của nó. `columns` map mọi cột mà check đọc vào một cột của cùng object; `params` đặt các tham số mà check khai báo. `harness verify` chạy rule này ở V7, và mỗi dòng check trả về là một finding với severity của rule:

```yaml
quality:
  - id: mart_rev_not_negative
    type: custom
    engine: harness
    implementation:
      check: core/non_negative
      columns: {value: net_revenue}
    severity: error
```

`harness lint` báo lỗi khi check không tồn tại, khi map `columns` khác với input của check, khi trỏ tới cột của object khác, và khi đặt tham số mà check không khai báo. Check dùng theo cách này đọc một input.

`packs/core` có `non_negative`, `expected_currency`, `expected_timezone` và `date_continuity`.

## Parity profile

Profile chứa giá trị mặc định cho parity spec của một manifest; manifest ghi tên nó trong `parity.profile` dưới dạng `<pack>/<name>`:

| Trường | Ý nghĩa |
| --- | --- |
| `name` | tên file |
| `description_en`, `description_vi` | hợp với loại báo cáo nào |
| `normalize` | `trim_strings`, `case_insensitive_keys`, `null_equals_empty` |
| `measures` | `abs_tolerance`, `rel_tolerance`, và `reason`, bắt buộc khi có ngưỡng lớn hơn 0 |
| `max_key_mismatch` | số key được phép chỉ có ở một bên |
| `fail_on_total` | lệch số tổng có làm parity fail hay không |

`packs/core` có `default`, `counts` và `financial_amounts`.

## Version, pin và lock

Version của pack theo SemVer 2.0.0. `harness.yaml` pin các pack, và `depends_on` pin các pack mà một pack cần, bằng một dải:

| Pin | Nghĩa là |
| --- | --- |
| `^1.2` | `>=1.2.0, <2.0.0` |
| `^0.2` | `>=0.2.0, <0.3.0` |
| `~1.2` | `>=1.2.0, <1.3.0` |
| `=1.2.3` | đúng 1.2.3 |
| `>=1.2, <2` | cả hai; dấu phẩy nghĩa là "và" |

Version trơn như `1.2.3` bị từ chối, vì npm hiểu nó là đúng bản đó còn Cargo hiểu là `^1.2.3` (Q-052). Bản pre-release chỉ khớp pin có ghi pre-release của cùng version.

`harness packs lock` giải các pin, đi theo `depends_on`, kiểm `requires.harness`, rồi ghi `packs.lock` với tên, version và sha256 của từng pack. Hash tính trên các file trong thư mục pack, sắp theo đường dẫn, đã chuẩn hóa ký tự xuống dòng; file ẩn và file Git ignore, như `__pycache__/`, bị bỏ qua. `harness packs lock --check` báo lỗi khi lock thiếu hoặc đã cũ, và CI chạy lệnh này.

## Viết một pack mới

1. Tạo `packs/<name>/pack.yaml` với `status: skeleton`, `provides` rỗng, và `id_prefix` nếu pack sẽ có migration.
2. Thêm nội dung, và liệt kê từng file trong `provides`.
3. Chạy `uv run harness lint packs/<name>` tới khi ra 0 findings.
4. Pin pack trong `harness.yaml`, rồi chạy `uv run harness packs lock`.
5. Nâng `status` lên `beta` hoặc `stable` khi SME đã soát nội dung.
