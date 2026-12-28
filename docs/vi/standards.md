# Tiêu chuẩn

Quy tắc của tổ chức dưới dạng code, và waiver (SPEC 14).

## Một lần check làm gì

`harness standards check` chạy mọi rule của SPEC 14 mà nó kiểm được trên các file của project. Mỗi finding có rule id, severity, vị trí, gợi ý sửa và layer. Lệnh cũng chạy `harness lint`, nên contract hỏng hiện ra ở đây là CON-001, còn tham chiếu thiếu là `V2/reference`. Lệnh cho mã thoát 1 khi còn lỗi mà không waiver nào che.

```bash
uv run harness standards check --today 2026-12-22
uv run harness standards check catalog/contracts --format sarif --output standards.sarif
uv run harness standards list
```

Một số rule so sánh branch với base nên chạy trong `harness guard`: PCK-003 (công thức metric) và CON-012 (đổi contract làm vỡ người dùng). RDM-001 chạy ở cả hai nơi: `standards check` kiểm các dòng của dữ liệu tham chiếu, còn guard đòi steward duyệt thay đổi. Các rule sign-off SGN-001 tới SGN-004 chạy trong `harness signoff check`. NEU-003 là `lint-imports`, còn SEC-003 là một bộ test. SEC-001 đọc policy, rồi cho các giá trị bịa ở mọi mức phân loại đi qua phần che của [MCP server](agent-guide.md#dữ-liệu-mà-agent-thấy); giá trị nào lọt ra là lỗi. Rule nào cần engine của một problem sau thì vẫn có định nghĩa trong catalog và ghi tên problem đó; `harness standards list` cho biết rule nào như vậy.

## File

| File | Chứa |
| --- | --- |
| `standards/standards.yaml` | `version` và `name` của bộ luật của tổ chức |
| `standards/rules/<topic>.yaml` | Định nghĩa rule của tổ chức hoặc của một pack, với `layer: org` hoặc `layer: pack:<name>` |
| `standards/waivers.yaml` | Ngoại lệ có hạn cho một rule trên một artifact hoặc một cột |
| `standards/sql/.sqlfluff` | Cấu hình sqlfluff cho SQL-001 |

Một rule có `id`, `title`, `severity`, `applies_to`, `params`, `message`, `fix_hint`, `rationale` và `layer`. Ví dụ: `docs/examples/standards.yaml`, `docs/examples/standards-rules.yaml` và `docs/examples/waivers.yaml`.

## Layer

Mỗi rule của SPEC 14 được định nghĩa một lần ở layer `core`, đi kèm harness. Một file rule của project có thể định nghĩa lại cùng id để đổi severity, tham số hay câu chữ:

| Layer | Thắng |
| --- | --- |
| `org` | mọi layer khác |
| `pack:<name>` | `core` |
| `core` | không layer nào |

Finding ghi layer của định nghĩa thắng. Rule ở layer `pack:<name>` thì pack đó phải được pin trong `harness.yaml`. Rule id mà cả catalog core lẫn plugin đã cài đều không biết thì check dừng với mã thoát 2. Plugin của tổ chức là hàm Python đăng ký trong entry point group `harness.standards`, đặt tên theo rule id.

## Waiver

Waiver chỉ đúng một rule và một target: id artifact, một file, hoặc một cột dạng `<contract id>#<column>`. File không phải artifact, như `CODEOWNERS` hay một trang trong `docs/`, được gọi bằng đường dẫn tính từ gốc; finding DOC-001 được waive bằng id của migration. Ví dụ:

```yaml
waivers:
  - id: WVR-0001
    rule: NAM-003
    target: "land.sales.sales_order#order_date"
    reason: Landing keeps the source column name; staging renames it.
    approved_by: governance@example.com
    expires: "2027-03-31"
```

Waiver có hiệu lực tới hết ngày `expires`. Trong thời gian đó finding vẫn được báo, kèm id của waiver, và không làm check fail. Qua ngày đó, waiver thành lỗi tại dòng của nó trong `waivers.yaml`, và finding lại được tính. Waiver không khớp finding nào thì là cảnh báo.

## SARIF và code scanning

`--format sarif` ghi một log SARIF 2.1.0. Đường dẫn tính từ gốc repo Git. GitHub code scanning bỏ qua `suppressions`, nên finding đã có waiver được ghi ở mức `note`. Workflow `standards.yml` kiểm project mẫu ở một ngày cố định, kiểm cả repo này theo ngày thật (waiver hết hạn thì fail), rồi upload file SARIF.

## Rule và ý nghĩa

Ý nghĩa của từng rule nằm trong mục của nó ở catalog (`src/harness/core/standards/catalog/`). Vài cách hiểu đáng biết:

- **CON-002, CON-004:** contract hệ thống mô tả những gì nguồn đang có, nên không cần purpose hay mô tả cột. CON-004 đòi mô tả cho property; schema object thì không cần.
- **CON-003:** role so sánh không phân biệt hoa thường (`Owner` là `owner`), và dạng mảng cũ của `team` được đếm như nhau.
- **CON-005:** contract hệ thống và legacy chép lại những gì đang có, rule này không bắt phân loại chúng.
- **CON-006:** mọi property của mart phải khai báo `semanticType`, vì thiếu nó thì không tìm ra measure; measure cần ít nhất một synonym cho mỗi locale.
- **CON-007:** khóa chính được tính là đã kiểm khi có `duplicateValues` trên đúng khóa (`arguments.properties` ở mức object, hoặc trên property khi khóa chỉ có một cột), hoặc một rule `sql` group by đúng các cột khóa và giữ các nhóm có `count(*) > 1`. Cách nào cũng phải không cho phép trùng: `mustBe: 0`, `mustBeLessOrEqualTo: 0` hoặc `mustBeLessThan: 1`.
- **CON-012:** thay đổi phá vỡ là bỏ object hay property, đổi `logicalType`, đổi khóa chính, đổi `required` theo bất kỳ chiều nào, hoặc bỏ `unique`. Thay đổi phá vỡ mà version không ở dạng `MAJOR.MINOR.PATCH` thì fail, vì không chứng minh được đã tăng major.
- **DOC-001:** chỉ đòi `analysis.md` khi migration đã tới `analyzed`.
- **ING-002:** load incremental từ nguồn `file` lấy file mới, nên không cần cursor.
- **MOD-005:** kiểm `packs.lock`, file sinh ra mà dựng lại được khi không có mạng; CODEOWNERS là GOV-004, còn `build/` không bao giờ được commit.
- **GOV-003:** policy quá `review_date` là cảnh báo, quá 30 ngày thì thành lỗi.
- **NAM-002:** để dành. SPEC 14 có bốn id cho ba check đặt tên (Q-054).
- **REC-001:** tính cả spec tự sinh. Rule này đỏ khi một spec không tự sinh được mà cũng chưa ai viết tay, và ghi rõ lý do.
- **REC-003:** chỉ đọc file: một bản ghi sign-off từ G2 trở đi có hash hiện tại của số liệu đối chứng, do data owner duyệt. `harness recon run` còn xét phần duyệt đó có được tính không.
- **SQL-001:** chạy sqlfluff với `standards/sql/.sqlfluff` như một chương trình riêng. Cài bằng `uv sync --extra sqlfluff`.
