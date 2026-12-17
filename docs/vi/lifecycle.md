# Vòng đời migration

Các trạng thái, các cổng duyệt, và thứ được bảo vệ ở mỗi trạng thái.

## Các trạng thái

Một migration đi tới từng trạng thái một. Một số trạng thái nằm sau cổng duyệt (gate), cần con người ký duyệt.

| Trạng thái | Ý nghĩa | Cổng | Được bảo vệ từ đây |
| --- | --- | --- | --- |
| `inventoried` | đã có thư mục migration | | |
| `extracted` | bundle legacy hợp lệ | | bundle và SQL legacy |
| `analyzed` | đã phân tích xong | G1 | contract legacy, khối `legacy` trong manifest, bản giả lập, snapshot |
| `ingestion_ready` | ingestion và staging đã sẵn sàng | | ingestion spec, contract `sys`, `land`, `in`, transform staging |
| `specified` | đã đặc tả đích | G2 | contract đích, parity, các khác biệt được chấp nhận, đối soát |
| `implemented` | đã dựng mart | | |
| `verified` | mọi kiểm tra đều đậu | G3 | |
| `uat` | bên nghiệp vụ đang thử | | |
| `approved` | bên nghiệp vụ đã chấp nhận | G4 | |
| `shadow` | bản cũ và bản mới chạy song song | | |
| `cut_over` | báo cáo mới đã chạy chính thức | G5 | |
| `retired` | báo cáo cũ đã ngừng | G6 | |

Còn hai trạng thái nữa: `blocked`, và `retire_without_migration` (cổng G6) cho báo cáo không ai cần nữa.

## Các lệnh

```bash
uv run harness state show RET-001
uv run harness state set RET-001 extracted
uv run harness state set RET-001 blocked --note "Đang chờ chủ báo cáo."
```

- `state show` cho biết còn thiếu gì để sang trạng thái kế tiếp và file nào đang được bảo vệ.
- `state set` là cách duy nhất để đổi trạng thái. Lệnh này ghi `status` và thêm một dòng vào `history`.
- Lùi về trạng thái trước thì phải có `--note`.
- Agent không bao giờ được qua cổng duyệt, cũng không được lùi trạng thái.

Một số điều kiện hiện chưa kiểm tra được. Cho tới khi problem phụ trách phần đó được giải, harness từ chối chuyển sang các trạng thái này thay vì tin lời người dùng. Hiện chỉ chạy được từ `inventoried` sang `extracted`, `blocked`, và lùi trạng thái.

## Oracle

Oracle là thứ dùng để chấm một migration: SQL legacy, contract legacy và contract đích, khối parity, số liệu đối soát, fixture của metric. Agent làm rớt kiểm tra thì phải sửa phần của mình, không bao giờ sửa oracle.

Có ba lớp bảo vệ:

| Lớp | Lúc nào | Làm gì |
| --- | --- | --- |
| `harness guard --hook --path FILE` | trước khi agent sửa một file | chặn việc sửa |
| `harness lint` | sau khi sửa, và khi xác minh | so `oracle_hash` đã ghi với các file (`V2/oracle`) |
| `harness guard --base main` | trên CI, cho mỗi pull request | chặn thay đổi nếu không có label `oracle-change-approved` |

CI xét theo nhánh gốc. Pull request có hạ trạng thái, đổi chỗ thư mục hay trỏ sang contract khác thì vẫn bị chặn.

Ở chế độ build, do con người bật, hook cho phép sửa oracle của demo. CI không xét chế độ này.

## Sửa một oracle đã duyệt

1. Thống nhất với chủ báo cáo là oracle sai, và ghi lý do vào `analysis.md`.
2. Một người lùi trạng thái, ví dụ `harness state set RET-001 extracted --note "..."`.
3. Sửa các file.
4. Đi lại các trạng thái. Bước này cần ký duyệt lại và ghi `oracle_hash` mới.
5. Mở pull request. Chủ báo cáo gắn label `oracle-change-approved`.

Muốn để agent làm bước 3 thì merge bước 2 trước, hoặc dùng chế độ build, vì hook cũng xét theo nhánh gốc.
