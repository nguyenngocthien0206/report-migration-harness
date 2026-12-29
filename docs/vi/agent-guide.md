# Hướng dẫn cho agent

Cách một coding agent bất kỳ làm việc với harness.

## Ai quyết định việc gì

Agent viết các file trung lập: phân tích, contract, spec và canonical SQL. Harness render, chạy rồi so kết quả với báo cáo cũ. Con người duyệt. Không agent nào, của hãng nào, được duyệt, ký hay chấp nhận một chỗ lệch.

| Phần | File | Việc |
| --- | --- | --- |
| Luật | `AGENTS.md`, Part 2 | Agent được sửa gì, mỗi trạng thái thế nào là xong, thứ tự dò lỗi parity |
| Skill | `agent/skills/*/SKILL.md` | Mỗi loại việc một công thức, theo định dạng mở Agent Skills |
| Tool | `harness mcp serve` | Bối cảnh, dữ liệu đã che, các kiểm tra và verify, cho mọi client nói được MCP |
| Từ chối | `harness guard`, hook, CI | File đã duyệt giữ nguyên như cũ |
| Runner | `harness agent run` | Tự làm không cần người ngồi cạnh, tới khi verify xanh hoặc cần người quyết |

## Làm việc với agent trong một phiên

1. Cài một lần: `uv sync --extra dev-all`, rồi `uv run harness demo setup`.
2. Xem policy trong `governance/policies/ai_usage.yaml`. Thiếu file này thì các tool đọc dữ liệu không chạy.
3. Mở agent ở gốc project và giao một migration, ví dụ "Làm tiếp RET-001". Skill `migration-orient` sẽ tìm xem nó đang ở đâu.
4. Đọc kết quả: `analysis.md`, phần diff và `harness verify <ID>`. Sau đó quyết định ở cổng bằng `harness signoff`.

Claude Code không cần cài thêm gì: `.claude/skills` trỏ tới `agent/skills`, `.mcp.json` khởi động MCP server, và hook nằm trong settings của project. Dùng `/run-migration <ID>`.

## MCP server

`harness mcp serve` nói chuyện qua stdio. Nó không bao giờ ghi vào repository và không bao giờ deploy.

| Tool | Để làm gì |
| --- | --- |
| `list_migrations`, `get_migration_context` | Mỗi migration đang ở đâu và bị gì chặn |
| `get_contract`, `get_product`, `search_glossary`, `get_metric`, `get_reference_contract` | Dữ liệu có nghĩa gì |
| `get_standards`, `get_platform_profile`, `list_bindings` | Luật và công cụ nào áp dụng |
| `discover_schema`, `query_legacy`, `query_target`, `profile_table`, `lineage` | Dữ liệu đã che, và nó từ đâu tới |
| `check_sql`, `render_sql`, `plan`, `render` | Xem một spec trước khi chạy. `render` chỉ ghi vào `build/` |
| `check_standards`, `verify` | Các kiểm tra. `verify` làm việc trong sandbox của migration |
| `request_state_change` | Xin con người chuyển trạng thái. Nó ghi yêu cầu vào `.harness/requests/` và không đổi gì khác |

### Dữ liệu mà agent thấy

`max_unmasked_classification` trong `ai_usage.yaml` là mức trần. Cột vượt trần bị che ngay tại bảng, trước khi câu query chạy, nên alias, hàm, join hay `WHERE` đều chỉ thấy giá trị đã che.

| Cột | Agent nhận được |
| --- | --- |
| không vượt trần | giá trị thật |
| `confidential`, vượt trần | một mã băm. Cùng giá trị thì cùng mã trong một phiên, nên join và đếm vẫn đúng |
| `restricted`, vượt trần | `[redacted]` |
| chưa phân loại, hoặc không có trong contract nào | không có gì: cột bị bỏ ra, câu query gọi tên nó thì bị từ chối |

- Phân loại lấy từ contract trên nhánh gốc: `HARNESS_BASE_REF`, không có thì `origin/main`, rồi `main`. Mỗi phiên chỉ đọc nhánh này một lần. Bản nháp có thể làm một cột chặt hơn, không thể làm nó thoáng hơn.
- Transform chưa được duyệt không mở thêm gì. Mỗi cột nó ghi ra nhạy cảm bằng các cột nó đọc và các cột trong điều kiện của nó, dù contract ghi gì. Thứ hạng thì tính như cột dùng để sắp xếp, số thứ tự dòng thì tính như mọi cột đứng sau nó. Hãy kết thúc `order by` của số thứ tự dòng bằng khóa chính của bảng: khi bảng được build đúng như bản đã duyệt, nó chỉ tính như thứ tự của nó, và kết quả giống nhau trên mọi engine. Phép đếm đơn thuần, hay gom nhóm theo một cột nguyên vẹn, không mang theo giá trị. Hai bảng được join trên cùng một khóa nhạy cảm. Khi transform đã nằm trên nhánh gốc thì contract của nó mới được tính.
- `query_target` từ chối bảng được build từ SQL khác với SQL hiện có, bảng của một lần build bị lỗi, và bảng của transform không còn nữa. Các bảng mà nó được build từ đó cũng được tính. `.harness/builds/` giữ ghi chép này. Hãy build lại bảng, hoặc chạy `verify`.
- Evidence và kết quả in ra của `verify` ghi `***` cho đúng những cột đó.
- Một query là một câu `SELECT` trên các bảng đã biết. Nó trả về tối đa `agent.limits.max_rows` dòng và dừng sau `timeout_seconds`.
- Thông báo lỗi của engine trả về không kèm giá trị, ở đây và trong các lệnh của CLI.

### Việc che dữ liệu không lo được gì

- Nó chỉ bảo vệ những gì đi qua MCP server. Agent có shell vẫn mở được file trên cùng máy. `AGENTS.md` cấm việc đó nhưng không có gì chặn về mặt kỹ thuật, nên trên máy chỉ để dữ liệu giả hoặc dữ liệu đã được phép.
- Agent thấy được có những dòng nào, có bao nhiêu dòng và những giá trị đã che nào bằng nhau. SQL Server trả dòng theo thứ tự khóa khi query không nêu thứ tự; bảng DuckDB thì được đọc theo thứ tự ngẫu nhiên. Hãy review SQL của agent như mọi đoạn code khác.
- Nó chặn việc chép, đổi tên và các cách thường gặp để đánh vần ra giá trị. Nó không chứng minh được gì trước người cố tình viết SQL để suy ra giá trị: dữ liệu thật còn cần chính sách truy cập trong database.
- Contract đã duyệt thì được tin. Nếu một transform đã review chép cột mật và contract ghi bản chép là `internal`, từ đó giá trị sẽ hiện ra. Hãy xem phân loại cùng lúc với SQL.

### Policy và audit

| Field của `ai_usage.yaml` | Việc |
| --- | --- |
| `environments_allowed_for_agents` | Môi trường khác thì bị từ chối |
| `mcp_tools_allowed_by_env` | Tool theo từng môi trường, ghi bằng tên. Tool mới chưa có trong danh sách thì vẫn đóng; `"*"` là mở tất cả |
| `llm_providers_allowed` | Runner được mang `provider` nào |
| `logging` | Có giữ prompt và câu trả lời của một lần chạy hay không |

`logging.tool_calls` không tắt được gì: các lần gọi tool luôn được ghi. Mỗi lần gọi là một dòng trong audit log (`.harness/audit/`): tool, tham số, kết quả, số dòng, các cột đã che. Log không chứa dữ liệu trả về và không chứa secret.

## Thử agent trên một migration đã làm xong

`harness agent prepare RET-001` ghi một bản sao của commit cuối vào một thư mục mới nằm cạnh project. Ở đó migration trở lại `specified`: mart, evidence, các lần duyệt sau đó, test, lời giải mẫu và lịch sử Git đều bị bỏ ra. Bản sao nằm trên nhánh `rehearsal/ret-001`, nên `main` của nó vẫn là bản đã duyệt. Chỉ con người chạy được lệnh này.

```bash
uv run harness agent prepare RET-001
cd ../report-migration-harness-ret-001
uv sync --extra dev-all
```

Commit duy nhất của bản sao được tạo và ký bằng chính cấu hình Git của bạn, vì một lần duyệt chỉ được tính khi người duyệt đã ký commit chứa nó. Lệnh sẽ cảnh báo khi G2 không được tính ở đó.

Lệnh cảnh báo khi bạn có một khóa chỉ dùng để duyệt, như [lifecycle](lifecycle.md) đề nghị, vì Git ký bằng khóa hằng ngày. Hãy ký lại commit bằng khóa duyệt, ngay trong bản sao và trước khi bật agent:

```bash
git -c gpg.format=ssh -c user.signingKey="$HOME/.ssh/harness_signoff" commit --amend --no-edit -S
git branch -f main HEAD
uv run harness signoff status RET-001
```

Mở bản sao trong một cửa sổ mới, bật agent ở đó và giao RET-001. Bản gốc không thay đổi. Xong việc thì xóa bản sao. Nếu project là public, agent vào được web vẫn có thể tìm thấy lời giải cũ trên mạng.

## Chạy không cần người

```bash
uv run harness agent run RET-001 --runner claude
uv run harness agent batch RET-001 RET-002 --runner claude --jobs 2
```

Mỗi lần chạy có một Git worktree trong `.harness/worktrees/` và một nhánh `agent/<id>/<run>`, đều lấy từ commit cuối. Sau mỗi câu trả lời của agent, harness của checkout chính chấm kết quả rồi gửi các finding còn mở làm prompt tiếp theo.

Bên chấm không tin gì trong worktree, cũng không tin các cài đặt Git mà worktree dùng chung với checkout chính. Nó dừng những gì agent còn để chạy, chép file của agent vào một bản clone mới, lấy dữ liệu nguồn từ checkout chính, rồi chạy guard và verify ở đó. File mà Git bỏ qua thì không được tính. Nếu có file thay đổi trong lúc chấm, lần chạy kết thúc. Verify cũng nằm trong giới hạn thời gian.

Agent vẫn chạy bằng user của bạn. Cách này bắt được lỗi và cách đi tắt; nó không phải bức tường chống một chương trình tấn công máy của bạn. Tiến trình tự xóa biến môi trường chỉ tìm được trên Linux.

| `stop` | Nghĩa là | Làm gì tiếp |
| --- | --- | --- |
| `green` | mọi bước của verify đều đạt | review nhánh, rồi tới cổng |
| `same_symptom` | hai lần verify đỏ liên tiếp với cùng các finding | đọc `analysis.md` rồi quyết định |
| `max_iterations`, `budget` | chạm một giới hạn trong `agent.limits` | xem các finding cuối cùng |
| `guard_violation` | file đã duyệt hoặc luật của lần chạy đã bị sửa, hoặc có file thay đổi trong lúc chấm | đừng merge; tìm hiểu vì sao |
| `agent_failed` | lệnh của agent kết thúc với lỗi | đọc `response.txt` |

- Mã thoát 0 chỉ khi `green`. Không có gì được duyệt, push hay merge.
- Chỉ bắt đầu được từ `specified` hoặc `implemented`, chỉ khi `ai_usage.yaml` cho phép provider, và không bao giờ khi checkout chính đang ở build mode.
- `.harness/runs/<run>/` giữ `run.json`, các dòng audit và, cho mỗi vòng, prompt, câu trả lời cùng kết quả verify. Git bỏ qua thư mục này. Giá trị của secret bị cắt ra: secret có tên trong `harness.yaml`, secret trong các biến như `*_KEY` hay `*_TOKEN`, và mật khẩu trong URL.
- Worktree không có `evals/reference`, nhưng nó chung lịch sử Git với checkout chính, nên `git show` vẫn tìm ra lời giải mẫu. Muốn thử agent trên một migration đã làm xong thì dùng `harness agent prepare`.
- Xóa worktree bằng `git worktree remove <thư mục>` khi nhánh đã merge hoặc bị bỏ.

### Runner

Runner là một lệnh trong `harness.yaml`:

```yaml
agent:
  limits: {max_rows: 1000, timeout_seconds: 60, max_iterations: 5, budget_minutes: 45}
  runners:
    my-agent: {provider: my-provider, cmd: "my-agent --headless", prompt_via: stdin}
```

`prompt_via` là `stdin`, `argument` (prompt là tham số cuối) hoặc `file` (tham số cuối là đường dẫn tới file chứa prompt). Đừng dùng flag tắt hết kiểm tra quyền, hook hay skill. Chỉ cho phép những gì công việc cần: sửa file, `uv run harness`, vài lệnh `git` và các tool MCP.

Runner `claude` theo các flag trong tài liệu chính thức, kiểm ngày 2026-12-28. Không test tự động nào gọi model thật.

## Các agent khác

Agent nào đọc được file và chạy được lệnh đều làm việc được ở đây. Đây là ví dụ lấy từ tài liệu của hãng ngày 2026-12-28, chưa thử với project này. Nguồn nằm trong [`REFERENCES.md`](../REFERENCES.md).

| | Codex CLI | Gemini CLI | Copilot CLI |
| --- | --- | --- | --- |
| Chạy không cần người | `codex exec -` | `gemini -p "<prompt>"` | `copilot -p "<prompt>"` |
| `AGENTS.md` | tự đọc | khai tên trong `context.fileName` | tự đọc |
| Skill | link `.agents/skills/<name>` | link `.agents/skills/<name>` | tự thấy `.claude/skills` |
| MCP server | `.codex/config.toml` | `.gemini/settings.json` | `.mcp.json` |

Lệnh của MCP server là `uv run --extra dev-all harness mcp serve --root <project>`.

Agent của hãng khác không chạy hook của Claude Code. Hãy đặt `HARNESS_AGENT=1` cho nó để harness biết đó là agent, và để `harness guard` trong CI kiểm nhánh của nó. Runner tự đặt biến này.
