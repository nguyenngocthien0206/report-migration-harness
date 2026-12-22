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

Đổi công thức của metric thì phải tăng major version (PCK-003). Công thức gồm `type`, `entity`, `measure`, `filters`, `numerator`, `denominator`, `expression`, `window`, `rounding`, `time_dimension`, `grain`, `parameters` (giá trị mặc định của chúng đi vào SQL) và `unit`. `harness guard` so các trường này với base branch; label `oracle-change-approved` không gỡ được luật này.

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

Test chạy từng example trên DuckDB và so số dòng với `violations`. Migration map các alias vào cột của chính nó; chạy check trong `harness verify` sẽ có ở `verify-pipeline`.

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
