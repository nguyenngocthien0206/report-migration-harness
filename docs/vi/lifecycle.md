# Vòng đời migration

Các trạng thái, các cổng duyệt, và thứ được bảo vệ ở mỗi trạng thái.

## Các trạng thái

Một migration đi tới từng trạng thái một. Một số trạng thái nằm sau cổng duyệt (gate), cần con người ký duyệt.

| Trạng thái | Ý nghĩa | Cổng | Được bảo vệ từ đây |
| --- | --- | --- | --- |
| `inventoried` | đã có thư mục migration | | |
| `extracted` | bundle legacy hợp lệ | | bundle và SQL legacy |
| `analyzed` | đã phân tích xong | G1 | contract legacy, khối `legacy` trong manifest, bản giả lập, snapshot |
| `ingestion_ready` | ingestion và staging đã sẵn sàng | G2 | ingestion spec, contract `sys`, `land`, `in`, transform staging |
| `specified` | đã đặc tả đích | G2 | contract đích, parity, các khác biệt được chấp nhận, đối soát |
| `implemented` | verify đã chạy trên các file hiện tại | | |
| `verified` | mọi kiểm tra đều đậu | G3 | |
| `uat` | bên nghiệp vụ đang thử | | |
| `approved` | bên nghiệp vụ đã chấp nhận | G4 | |
| `shadow` | bản cũ và bản mới chạy song song | | |
| `cut_over` | báo cáo mới đã chạy chính thức | G5 | |
| `retired` | báo cáo cũ đã ngừng | G6 | |

Còn hai trạng thái nữa: `blocked`, và `retire_without_migration` (cổng G6) cho báo cáo không ai cần nữa.

Agent không sửa được bundle và SQL legacy ngay khi chúng có trên `main`, kể cả lúc còn `inventoried`. Muốn trích xuất lại thì làm trên branch mà các file đó chưa được merge, hoặc dùng label.

## Manifest cần gì ở mỗi trạng thái

`migration.yaml` đầy dần theo tiến độ migration. Mỗi trường bắt buộc từ trạng thái tạo ra nó, và ở mọi trạng thái sau đó:

| Từ | Trường |
| --- | --- |
| `inventoried` | `id`, `title`, `pack`, `owner`, `reviewers`, `priority`, `regulatory`, `status`, `history`, `legacy.system`, `legacy.tool`, `legacy.object`, `legacy.dataset` |
| `extracted` | `legacy.bundle` |
| `analyzed` | `legacy.contract`, `legacy.oracle.mode`, `presentation`, `distribution` (được rỗng) |
| `ingestion_ready` | `ingestion`, `transforms`, `target.inputs` |
| `specified` | `target.product`, `target.contract`, `target.platforms`, `parity`, `reconciliations`, `accepted_differences` (được rỗng) |
| `implemented` | `target.transform` |
| `uat` | `uat.cases` |

- Có thể điền một trường sớm hơn. Khi đó `harness lint` kiểm tra nó như mọi giá trị khác.
- `harness lint` và `harness state set` nêu tên từng trường còn thiếu.
- Migration `blocked` cần những gì nó đã cần trước khi bị chặn.

## Các lệnh

```bash
uv run harness state show RET-001
uv run harness state set RET-001 extracted
uv run harness state set RET-001 blocked --note "Đang chờ chủ báo cáo."
```

- `state show` cho biết còn thiếu gì để sang trạng thái kế tiếp và file nào đang được bảo vệ.
- Chỉ đổi trạng thái bằng `state set`. Lệnh này ghi `status` và thêm một dòng vào `history`.
- Lùi về trạng thái trước thì phải có `--note`. Trong pull request còn cần label, vì việc này mở khóa các file đã duyệt.
- Agent không bao giờ được qua cổng duyệt, không được lùi trạng thái, và sau `blocked` không được tự quay lại trạng thái nằm sau cổng duyệt.
- Harness nhận ra agent qua `--by agent:...`, hoặc qua biến môi trường `CLAUDE_CODE_CHILD_SESSION` (Claude Code tự đặt) và `HARNESS_AGENT` (tự đặt cho agent khác).

Trạng thái ghi bằng tay chỉ bị phát hiện một phần: CI thấy việc lùi trạng thái, lint thấy thiếu `oracle_hash`. `harness signoff status` cho thấy cổng nào đã qua mà không có bản ghi hợp lệ.

Một số điều kiện hiện chưa kiểm tra được. Cho tới khi problem phụ trách phần đó được giải, harness từ chối chuyển sang các trạng thái này thay vì tin lời người dùng. Hiện chạy được `extracted`, `analyzed` (khi có bản ghi G1 hợp lệ), `ingestion_ready` (sau khi `harness verify` cho thấy V4 và mọi L0, L1 đều đạt trên các file hiện tại), `implemented` (sau khi `harness verify` đã chạy trên các file hiện tại), `verified` (khi có bản ghi G3 hợp lệ và mọi bước đều đạt), `blocked`, `retire_without_migration`, và lùi trạng thái.

## Verify

`harness verify` chạy các kiểm tra của SPEC 11 cho một migration, trong sandbox riêng của nó, rồi ghi evidence. Manifest ghi rõ những gì được kiểm: `ingestion`, `transforms` và `target`. Có thể điền các khối này trước `ingestion_ready`.

```bash
uv run harness demo setup
uv run harness verify RET-001 --steps V1-V7
uv run harness verify RET-001 --steps V1-V7 --binding transform=dbt --json
```

| Bước | Kiểm gì |
| --- | --- |
| V1 standards | `harness standards check` trên các file của migration. Finding đã có waiver thì không tính. |
| V2 integrity | Lint, các field manifest mà trạng thái hiện tại cần, oracle hash đã ghi, và postfilter cho pivot filter (từ `extracted`). |
| V3 canonical SQL | `harness sql check` trên SQL của mọi transform. |
| V4 ingestion | Mọi bảng mà lineage legacy đọc đều có ingestion spec (từ `extracted`), hoặc có một mục trong `legacy.upstream` cho biết cái gì thay nó: một transform thay cho từng procedure ETL ghi ra bảng đó, khi ấy các bảng nguồn của procedure phải có ingestion spec, dữ liệu tham chiếu thay cho một bảng tra cứu (Q-120), hoặc một ingestion spec nạp cùng dữ liệu đó từ file hay API gốc (`ingest_output`, Q-124). Mọi ingestion binding loại full đổ nguồn vào sandbox, L0 đạt, và các binding đổ ra cùng các dòng. Nếu chỉ có một binding full thì có một cảnh báo rằng không có gì được so. |
| V5 build | Render và build mọi transform bằng binding được chọn. Transform nào không được build thì bước này fail: kèm thông báo của engine khi nó từ chối câu SELECT (cột không tồn tại, cast lỗi), hoặc chỉ sang V6 khi cột khác với contract. |
| V5b equivalence | Build bằng transform binding full còn lại rồi so từng relation theo từng dòng. Nếu chỉ có một binding full thì có một cảnh báo rằng không có gì được so. |
| V6 schema | Mọi relation so với contract của nó: cột, kiểu, required, grain. Thiếu cột thì finding chỉ ra file SQL cần sửa. |
| V7 quality | Các quality rule ODCS của contract và các pack check mà chúng gọi. Chỉ finding có severity `error` mới làm bước này fail. |
| V8 metric conformance | Với mỗi cột mart có `harness.metricRef`, trên mỗi fixture của metric: các dòng fixture được đổ vào những contract `in.*` hiện thực entity của metric (`harness.implementsReference`, map qua `harness.columnMap`), các transform tới mart chạy bằng canonical SQL trong bộ nhớ, rồi cột mart được so với `expected` ở mức tổng của fixture (Q-088). Metric cũng được chạy qua `bindings.semantic.default`. Chỉ tính các input `in.*` mà mart đọc: mỗi entity đúng một input, cùng major với reference contract. Finding: `V8/fixture`, `V8/binding`, `V8/metric`; binding nào chưa cài tool thì cho một cảnh báo `V8/binding` và bị bỏ ra. Không cần build. Ghi `skipped` khi không cột mart nào trỏ tới metric. |
| V9 parity | Oracle legacy của mọi case trong `parity.cases` so với mart đã build, như SPEC 11.1 mô tả. Xem [Parity](#parity). |
| V13 reconciliation | L0, L1, L2 và L4 của migration trên những gì V4 đã nạp và V5 đã build. Note ghi tên mức nào chưa có đối soát; không có đối soát nào thì bước này ghi `skipped`. Bước này không đọc và không ghi các [break](pipelines.md#chỗ-lệch) của môi trường, nên break đã chấp nhận không làm nó xanh. |
| V14 so báo cáo | Mọi báo cáo trong `reports` qua từng binding báo cáo đầy đủ, so với số harness tính, và các mục `report_parity` so với workbook cũ. Xem [Báo cáo](transforms.md#so-với-workbook-cũ). Bỏ qua kèm ghi chú khi manifest không liệt kê báo cáo nào. |
| V10 bảo mật | Mỗi persona trong `security.personas`: kết quả legacy với tham số và postfilter của persona đó, so với mart đã lọc bằng `target_filter`, theo cách so của V9. Oracle mode không trả lời được cho persona thì bước này fail. Không có persona thì đạt, kèm ghi chú. |
| V11 hiệu năng | Thời gian build mart và đọc mart, so với `performance.duckdb.max_seconds`. Không có ngân sách thì đạt, kèm ghi chú. DuckDB không đo được số byte đã đọc. |
| V12 tài liệu | Mọi mục của `analysis.md` đều có nội dung, và contract, cột cùng transform của migration đều có mô tả. |

- V1 tới V4 dừng ở bước fail đầu tiên; các bước sau nó ghi `skipped` kèm note. V5 chỉ chặn V5b khi chính việc build hỏng; transform nào bị bỏ ra thì V5 fail nhưng V5b vẫn so phần còn lại. V6 và V7 chạy mỗi khi có thứ đã được build, kể cả sau khi V5 fail, trên các relation đã build được (Q-061). V8 chạy trên fixture nên không cần build: nó chạy khi V1 tới V3 đã đạt, kể cả khi V4 hay V5 fail, và chạy trước V9, nên công thức mart bị sửa thì V8 fail trước. V9 chạy khi transform target đã được build, V13 khi mọi transform đã được build; nếu không thì ghi `skipped`.
- Khi V4 hoặc V5 không được chọn, nó vẫn chạy cho các bước cần nó, và lỗi của nó được báo ở bước đầu tiên trong các bước đó.
- `--steps` nhận `V1-V7`, `V3,V6` hoặc `V5b`. Một khoảng đi theo thứ tự ở bảng trên, nên `V1-V7` có cả V5b.
- `--binding transform=<b>` chọn binding cho V5; V5b dùng binding full còn lại đã được cài.
- Hiện chỉ chạy `duckdb`. Các nền tảng khác sẽ có ở [`platform-rendering`](../problems/platform-rendering.md).
- Mã thoát 0 khi mọi bước đã chạy đều đạt, 1 khi có bước fail, 2 khi gọi sai hoặc spec sai, 3 khi thiếu tool hoặc engine không chạy được (file bị khóa hoặc không có). Câu SQL mà engine từ chối là một finding, không phải mã thoát 3.

### Sandbox

Verify không bao giờ đụng tới `dev_*`. Nó làm việc trong các schema đặt theo tên migration, lấy từ `sandbox` trong `harness.yaml` (`sbx_ret_001_` cho RET-001), và xóa chúng trước mỗi lần chạy:

- Ingestion binding được ưu tiên đổ vào `sbx_ret_001_<schema landing>`. Các ingestion binding khác đổ vào `sbx_ret_001_<binding>_<schema landing>`.
- Mỗi transform binding build vào `sbx_ret_001_<binding>_<schema>` và đọc landing của ingestion binding được ưu tiên.
- Pack check đọc các view trong `sbx_ret_001_checks`.
- Bản render nằm ở `build/verify/<ID>/<binding>/`.

### Evidence

Verify ghi `migrations/<thư mục>/evidence/summary.json`, được kiểm theo `evidence.schema.json`. Chỉ harness được ghi file này.

| Field | Chứa gì |
| --- | --- |
| `run_id`, `git_sha`, `status` | Lần chạy. Ngoài Git repository thì `git_sha` là `0000000`. |
| `versions` | Standards, các pack trong `packs.lock`, contract của migration, platform profile, và từng binding kèm version của tool. |
| `hashes` | `oracle` (oracle hash đã ghi), `inputs` (các file neutral mà migration dùng) và `rendered` (bản render của các transform binding). |
| `steps` | Trạng thái, finding, thời gian, artifact và note của từng bước. |
| `parity` | `cases`: với mỗi case là oracle mode, số dòng mỗi bên, số khóa khớp, số khóa thiếu ở mỗi bên, số measure lệch, số accepted difference đã áp và tổng theo từng measure. |
| `reconciliation` | `recons`: với mỗi đối soát là mức, có đạt không, đã so bao nhiêu và lệch bao nhiêu. Chi tiết nằm ở `evidence/recon.md`. |

Không secret nào được ghi ra (SEC-003): giá trị của mọi biến mà một `*_secret_ref` trong `harness.yaml` trỏ tới đều bị che.

`implemented` cần một `summary.json` có hash `inputs` khớp với các file hiện tại, và trong đó V1 tới V7 cùng V5b đều đã chạy và đạt (Q-060). Sửa một contract, một spec hay một file SQL thì phải chạy verify lại. Bản ghi sign-off và `status`, `history` của manifest không nằm trong hash, nên việc yêu cầu ký duyệt hay chuyển trạng thái không làm evidence cũ đi. `ingestion_ready` cũng cần đúng hash đó, với V4 và mọi L0, L1 của migration đều đạt. `verified` cần evidence khớp với các file hiện tại, đã commit, và mọi bước trong đó đều đạt: `skipped` không được tính. Nó cũng cần một bản ghi G3 hợp lệ.

[Break](pipelines.md#chỗ-lệch) critical chưa ai xử lý thì chặn `verified`, `approved` và `cut_over`.

### Parity

V9 chạy mỗi case của `parity.cases` qua bảy bước:

1. Oracle trả lời case theo mode của `legacy.oracle`, giống `harness oracle run`.
2. Target chạy `select <các cột được map> from <mart đã build> where <target_filter>`. Filter là canonical SQL trên các cột của target contract.
3. Lấy dữ liệu hai bên về, mỗi bên tối đa `parity.max_rows` dòng (Q-082).
4. Chuẩn hóa giá trị theo `parity.normalize`: `trim_strings`, `case_insensitive_keys`, `null_equals_empty`. Một khóa xuất hiện hai lần ở một bên là lỗi grain, và case dừng ở đó.
5. Nối khóa đủ hai phía. Một measure khớp khi chênh lệch nằm trong `abs_tolerance`, hoặc trong `rel_tolerance` của giá trị lớn hơn. Attribute phải bằng nhau.
6. Áp các accepted difference. Một accepted difference có `expected` không khớp với cái parity tìm thấy, hoặc không gặp khác biệt nào, làm case fail.
7. So tổng theo từng measure, với tolerance của một giá trị. Tổng sai chỉ làm case fail khi có `fail_on_total`.

V9 ghi `skipped` khi manifest chưa có khối `parity`; khối này bắt buộc từ `specified`.

Khi `legacy.oracle` có khối `workbook_snapshot` và dùng một mode khác, mỗi case còn được so với workbook snapshot, như SPEC 6.6 yêu cầu (Q-087). Phần so này có mục riêng trong `parity.md`, file riêng `diffs/<case>.workbook_snapshot.csv` và một mục riêng trong `summary.json` với `oracle_mode: workbook_snapshot`. Finding của nó chỉ là cảnh báo, trừ khi snapshot đặt `gating: true`; accepted difference chỉ áp cho oracle chính.

Tolerance lấy từ parity profile của pack (`parity.profile`, ví dụ `core/financial_amounts`). Giá trị trong manifest thắng giá trị của profile.

V9 ghi hai loại file cạnh `summary.json`:

- `evidence/parity.md` là báo cáo cho người duyệt đọc: mỗi case một bảng, các tổng, tối đa 20 dòng lệch, và một hint.
- `evidence/diffs/<case>.csv` luôn có cùng các cột (các khóa, `status`, rồi `<cột>_legacy` và `<cột>_target` cho mỗi measure và attribute) và liệt kê mọi khóa lệch với `status` (`missing_in_target`, `missing_in_legacy`, `measure_mismatch` hoặc `accepted`) và giá trị của mỗi bên.

Cả hai đều che giá trị của cột có classification cần mask, hoặc có `harness.personalData`. Finding cũng không bao giờ trích giá trị đó, và `summary.json` bỏ tổng của measure đó ra (Q-084).

Mỗi lỗi có một finding `V9/<loại>`. Các loại là của SPEC Phụ lục D. Parity thử từ mẫu cụ thể nhất tới loại gom chung, và hint ghi loại đầu tiên khớp (Q-083). Khi tự chẩn đoán bằng tay, hãy đi theo thứ tự của Phụ lục D.

| Loại | Parity thấy gì | Xem ở đâu |
| --- | --- | --- |
| `grain` | Một khóa xuất hiện hai lần ở một bên. | Các khóa của `parity` và grain của mart. |
| `binding` | V5b cũng fail. | Renderer, không phải SQL. |
| `time` | Hai kỳ kề nhau đổi ngược chiều và phần lớn bù trừ cho nhau. | Business timezone, ranh giới kỳ. |
| `units_currency` | Target bằng legacy nhân một hệ số gần như không đổi (1.1, 1000, 100 hoặc nghịch đảo của chúng). | VAT, đơn vị, tiền tệ. |
| `rounding` | Mọi chênh lệch đều nằm trong một đơn vị theo scale, hoặc trong 0.0001% của giá trị. Không bao giờ áp dụng khi chỉ có số nguyên, như số đếm và thứ hạng (Q-115). | Làm tròn theo dòng hay theo tổng. |
| `nulls` | Một bên null, bên kia có giá trị. | `coalesce` và filter null. |
| `reference_data` | Khóa chỉ có ở một bên, với `OTHER` hoặc `UNKNOWN`. | Mapping và bảng tham chiếu. |
| `filters` | Mọi trường hợp còn lại: thiếu khóa, chênh lệch cùng một chiều, hoặc cùng các giá trị nhưng nằm ở khóa khác. | Filter theo trạng thái, xóa mềm và ngày, cách xếp hạng khi bằng điểm, rồi tới ingestion. |

Harness không bao giờ tự kết luận báo cáo legacy sai. Khi chỉ còn một chênh lệch, hint sẽ nói: nếu tin legacy sai thì viết bằng chứng vào `analysis.md` và nhờ người duyệt một accepted difference. Không bao giờ nới tolerance để pass.

Các finding khác: `V9/total` (một tổng vượt tolerance), `V9/accepted` (một accepted difference không đúng), `V9/oracle` (oracle không trả lời được case) và `V9/target` (target trả về nhiều hơn `max_rows` dòng). Khối parity ghi một cột không có trong oracle hay contract, một profile không tồn tại, hoặc một filter không phải canonical SQL thì thoát mã 2. Không kết nối được server legacy ở mode `live` thì thoát mã 3.

Golden "transform sai" trong `tests/golden/wrong_transforms/<ID>/` kiểm rằng parity bắt được từng quirk của một báo cáo demo. Mỗi file thay một transform bằng bản sai và ghi step cùng hint hoặc rule phải fail (Q-085). Khi một step trước đó cũng bắt được lỗi này, `expect.first` ghi tên step đó: step đó phải fail đầu tiên, và step ghi trong `expect` vẫn phải fail đúng hint hoặc rule (Q-113).

## Ký duyệt

Một cổng chỉ mở khi có bản ghi hợp lệ `migrations/<thư mục>/signoffs/<gate>.yaml`. Người duyệt là con người. Agent được yêu cầu ký duyệt, nhưng không bao giờ được ghi, đóng điều kiện hay áp dụng việc lùi trạng thái.

```bash
uv run harness signoff request RET-001 G1          # bản ghi nháp + build/signoff/RET-001/G1/review.md
uv run harness signoff record RET-001 G1 --role data_owner --decision approve
uv run harness signoff record RET-001 G1 --role sme --decision approve_with_conditions --condition "Xác nhận quy tắc hàng trả|2027-01-15"
uv run harness signoff status RET-001
uv run harness state set RET-001 analyzed
```

Bản ghi hợp lệ khi đủ các điều sau:

- Mọi vai trò trong `governance/approval_matrix.yaml` đã duyệt (thêm các vai trò `add_if_regulatory` khi manifest ghi `regulatory: true`), và không ai từ chối.
- Không principal nào bắt đầu bằng `agent:` (SGN-001).
- Mọi file evidence vẫn có đúng sha256 đã ghi lúc duyệt, và mỗi lần duyệt đều phủ các file mà cổng xem theo mặc định, nên không bỏ bớt file nào được.
- Điều kiện của các cổng trước đã đóng. Ai đặt điều kiện thì người đó đóng: `harness signoff close RET-001 G1 G1-C1`. Đóng điều kiện là sửa bản ghi, nên bản ghi phải được tính lại: với solo, commit nó có ký bằng khóa sign-off. Trên một branch, guard chỉ chấp nhận việc sửa bản ghi của cổng mà base đã qua khi việc sửa đó chỉ đóng điều kiện. Với enterprise, `close` chỉ kiểm tên (`--by` hoặc `user.email` của Git), không kiểm review trên forge.
- Phần kiểm theo profile đạt (bên dưới).

Mặc định mỗi cổng xem những gì: G1 và G2 xem các file mà trạng thái của chúng bảo vệ, G1 xem thêm `analysis.md`. G3 xem `evidence/summary.json` và các file mà các bước của nó liệt kê. G4, G5 và G6 xem `evidence/uat/`, `evidence/shadow/` và `evidence/decommission/` (Q-062). Vì vậy file mới của một cổng không làm bản ghi của các cổng khác mất hiệu lực.

Số liệu đối chứng (L4) chỉ được tính khi bản ghi trong `sign_off` của nó hợp lệ; trước đó V1 và V13 của migration sẽ fail (REC-003). Vì vậy migration nào có số liệu đối chứng thì qua G1, ký G2 (bao luôn các số đó), rồi mới chạy verify.

`ingestion_ready` không có bản ghi riêng: chỉ con người được chuyển vào, và bản ghi G2 bao luôn các file của nó (Q-048). `retire_without_migration` cần G6 do riêng `data_owner` ký.

### Profile solo

Một người giữ mọi vai trò (`governance/roles.yaml`). Bản ghi chỉ được tính khi commit cuối cùng sửa nó được ký bằng **khóa sign-off**, có public key nằm trong `governance/allowed_signers`. Commit ký bằng khóa thường ngày của bạn, hoặc do agent ký, không được tính; bản ghi cũ được một lần merge đem về đè lên thay đổi mới hơn cũng không được tính. Solo chỉ dành cho dữ liệu giả lập: guard fail (SGN-004) khi một connection trỏ ra ngoài `.local/` hoặc ngoài loopback, khi một environment dùng nền tảng khác `duckdb`, hoặc khi secrets binding không phải `env` (Q-044).

Tạo khóa một lần, có passphrase, và không bao giờ nạp vào ssh-agent (hoặc dùng khóa FIDO cần chạm):

```bash
ssh-keygen -t ed25519 -f ~/.ssh/harness_signoff -C "harness sign-off"
echo "<you>@users.noreply.github.com namespaces=\"git\" $(cut -d' ' -f1,2 ~/.ssh/harness_signoff.pub)" > governance/allowed_signers
```

Commit bản ghi bằng khóa đó:

```bash
git add migrations/RET-001-monthly-net-revenue/signoffs/G1.yaml
git -c gpg.format=ssh -c user.signingKey="$HOME/.ssh/harness_signoff" commit -S -m "signoff(RET-001): G1"
```

Pull request có bản ghi ký duyệt phải merge bằng **Create a merge commit**. Squash và rebase làm mất chữ ký, và bản ghi không còn được tính trên `main` (Q-045).

`governance/allowed_signers` chỉ được tính theo bản đã commit: khóa thêm trong working tree không được tin, và agent không bao giờ được sửa file này. Muốn đổi, mọi commit đụng tới file phải ký bằng khóa mà nhánh gốc đã tin, và PR cần label `oracle-change-approved`, vì `governance/**` được coi là đã duyệt trên nhánh gốc (Q-046).

### Profile enterprise

Vai trò được gán cho các team trên forge theo từng domain. Sau `harness signoff request`, bạn push branch và mở pull request chứa bản ghi nháp: harness không bao giờ push (Q-049). Mỗi lần duyệt nêu pull request đó: `harness signoff record ... --pr N`. Harness đọc nó trên GitHub và kiểm:

- pull request có sửa bản ghi, đang mở hoặc đã merge, và review đến sau lúc yêu cầu ký duyệt;
- commit mà review đã xem chứa đúng lần yêu cầu đó và mọi file evidence đã duyệt, y như bây giờ, và lần duyệt phủ mọi file mà cổng xem tại commit đó, kể cả file đã bị xóa sau này (Q-047). Hãy duyệt sau lần sửa evidence cuối cùng; một lần push sau đó không mang theo lời duyệt trước. Giữ commit đó trong lịch sử: merge bằng merge commit, và checkout đủ lịch sử trên CI;

- review quyết định cuối cùng của login đó là `APPROVED` (Q-047), và người duyệt không phải người mở pull request;
- `governance/principals.yaml` gán login đó cho đúng email của lần duyệt;
- người duyệt thuộc một team của vai trò, trong domain của migration;
- có ít nhất `min_distinct_humans_per_gate` người khác nhau duyệt, không ai là tác giả (SGN-002);
- lần duyệt break-glass được các vai trò thường xem lại trong số ngày làm việc của matrix, tính theo giờ review trên GitHub (SGN-003);
- migration regulatory có người duyệt G3 khác người duyệt G4.

Đặt `GITHUB_REPOSITORY` (`owner/name`) và secret `GITHUB_TOKEN` (quyền đọc pull request và thành viên organization). `GITHUB_API_URL` trỏ sang API khác, ví dụ GitHub Enterprise Server.

### Khi evidence thay đổi

File đã được duyệt ở một cổng mà migration đã đi qua thì không được đổi. Nếu đổi, bản ghi thành `invalidated` và migration lùi về trạng thái ngay trước cổng đó:

```bash
uv run harness signoff check            # mã thoát 1, liệt kê những gì phải lùi
uv run harness signoff check --apply    # một người ghi bước lùi, by harness, kèm danh sách file
```

Mục "Parity diagnosis log" của `analysis.md` là ngoại lệ: nó được viết sau G1, nên thêm dòng mới vào cuối mục này thì G1 vẫn có hiệu lực. Mục này phải nằm cuối file, các dòng đã duyệt phải giữ nguyên, và dòng mới không được mở một mục khác (Q-143).

Guard fail (SGN-001) cho tới khi bước lùi có trong pull request, và `signoff request` không cho tạo bản ghi mới cho tới lúc đó. Mỗi bước ghi một dòng vào audit log (`.harness/audit/audit.jsonl`). Sau đó báo cho chủ báo cáo và yêu cầu ký duyệt lại.

Trên CI, guard đọc những gì nhánh gốc đã duyệt. Bản ghi của cổng đã qua trên nhánh gốc phải còn nguyên, evidence nó duyệt cũng vậy. Cổng được qua trên branch cần bản ghi hợp lệ ngay lúc đó, ký bằng khóa mà nhánh gốc tin.

`.github/CODEOWNERS` được sinh từ `governance/roles.yaml`: chạy `harness governance codeowners` sau khi đổi vai trò. Guard fail khi file này lệch (GOV-004). `harness governance audit` kiểm vai trò, team và principal có khớp nhau không.

## Oracle

Oracle là thứ dùng để chấm một migration: SQL legacy, contract legacy và contract đích, khối parity, số liệu đối soát, fixture của metric. Agent làm rớt kiểm tra thì phải sửa phần của mình, không bao giờ sửa oracle.

Có ba lớp bảo vệ:

| Lớp | Lúc nào | Làm gì |
| --- | --- | --- |
| `harness guard --hook --path FILE` | trước khi agent sửa một file | chặn việc sửa |
| `harness lint` | sau khi sửa | so `oracle_hash` đã ghi với các file (`V2/oracle`) |
| `harness guard --base main` | trên CI, cho mỗi pull request | chặn thay đổi nếu không có label `oracle-change-approved` |

CI xét theo nhánh gốc. Pull request có hạ trạng thái, đổi chỗ thư mục hay trỏ sang đầu vào khác với bản đã duyệt thì vẫn bị chặn. File mới lấy trùng id của một file đã duyệt, hoặc của một đối soát tự sinh, cũng vậy.

Dữ liệu tham chiếu có bản duyệt riêng, label không thay được. Xem [Transforms](transforms.md#duyệt).

Hook so với `main`. Nếu nhánh đã duyệt có tên khác thì đặt `HARNESS_BASE_REF`.

Ở chế độ build, do con người bật, hook cho phép sửa oracle của demo. CI không xét chế độ này.

## Sửa một oracle đã duyệt

1. Thống nhất với chủ báo cáo là oracle sai, và ghi lý do vào `analysis.md`.
2. Một người lùi trạng thái, ví dụ `harness state set RET-001 extracted --note "..."`.
3. Sửa các file.
4. Đi lại các trạng thái. Bước này cần ký duyệt lại và ghi `oracle_hash` mới.
5. Mở pull request. Chủ báo cáo gắn label `oracle-change-approved`.

Muốn để agent làm bước 3 thì merge bước 2 trước, hoặc dùng chế độ build, vì hook cũng xét theo nhánh gốc.
