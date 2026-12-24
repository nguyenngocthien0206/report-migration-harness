# Pipeline

Lịch chạy và phụ thuộc ở dạng trung lập, và đối soát ở từng chặng.

## Trạng thái

Mới viết một phần. Phần lịch chạy được viết khi giải [`orchestration`](../problems/orchestration.md).

## Đối soát

Parity cho thấy báo cáo mới giống báo cáo cũ. Đối soát (reconciliation) cho thấy không con số nào bị rơi giữa đường, cả trong lúc migration lẫn về sau.

| Mức | So cái gì | Lấy từ đâu |
| --- | --- | --- |
| L0 | nguồn với landing, theo partition | tự sinh cho mỗi ingestion spec |
| L1 | landing với staging và phần cách ly (quarantine) của nó | tự sinh cho mỗi transform staging |
| L2 | input staging với mart, có bridge | tự sinh cho mỗi mart có trỏ tới metric (`harness.metricRef`) |
| L3 | báo cáo cũ với mart | [parity](lifecycle.md#parity) |
| L4 | mart với số liệu đối chứng | viết tay |

```bash
uv run harness recon generate
uv run harness recon run --migration RET-001
uv run harness recon report
```

`harness ingest run` chạy L0 sau mỗi lần nạp, còn V13 của `harness verify` chạy L0, L1, L2 và L4 của một migration trong sandbox của nó.

### Spec tự sinh và spec viết tay

`harness recon generate` ghi các spec tự sinh vào `build/recon/`, chỉ để đọc. Các lệnh khác tự sinh lại chúng.

- L2 tự sinh lấy từ định nghĩa của metric, không lấy từ SQL của mart. Nếu không, SQL sai thì phép kiểm cũng sai theo.
- Thứ gì không suy ra được thì không đoán. Lệnh liệt kê nó kèm lý do, và REC-001 đỏ cho tới khi có spec viết tay trong `reconciliations/`. Ví dụ: metric tỷ lệ, thiếu `harness.columnMap`, transform staging đọc hai bảng landing.
- Spec viết tay thay cho spec tự sinh trùng id. Khi đó `harness guard` đòi owner gắn label `oracle-change-approved`.

### L0: partition

- Partition là cột partition đầu tiên của contract landing, tính theo ngày nếu là ngày hoặc giờ. Không có thì lấy ngày của cursor, còn nguồn file thì lấy từng file.
- Mỗi partition so số dòng, tổng của từng cột có `harness.controlTotal`, số dòng đã xóa và checksum từng cột. Khi số dòng đã lệch thì bỏ checksum, vì chắc chắn nó cũng lệch.
- Dòng thay đổi ở nguồn sau lần nạp cuối không phải là bị mất, chúng chờ lần nạp sau. L0 bỏ chúng ra ở cả hai bên và cảnh báo có bao nhiêu dòng như vậy. File mới trong thư mục thì khác: `recon run` báo break cho tới khi nó được nạp, vì trong file không có gì cho biết nó có bị lần nạp trước bỏ sót hay không.
- Khi có khóa thiếu ở landing dù cursor của nó thấp hơn mốc cao nhất đã nạp, không lần nạp nào sau đó mang nó về nữa. L0 khi đó ghi nguyên nhân `ingestion_gap`.

### L2: bridge

Bridge giải thích vì sao tổng ở mart thấp hơn hay cao hơn tổng ở input:

```yaml
bridge:
  - name: cancelled_orders
    description: Cancelled orders are not revenue.
    predicate: order_status = 'cancelled'
    expected: reduces
```

- Các mục áp dụng theo thứ tự. Đơn vừa hủy vừa bị xóa chỉ tính cho mục đầu tiên khớp với nó.
- Phần không mục nào giải thích được phải nằm trong dung sai. Dung sai lớn hơn 0 thì phải có `reason`.
- Mục nào làm tổng đi ngược với `expected` thì fail.
- `counts: true` so số partition của hai bên. Số dòng của input và số dòng của mart không so với nhau được.
- Khi cả hai bên đều trống thì L2 và L4 fail, vì một filter gõ sai cũng cho ra kết quả y như vậy.

Tổng của các số double thay đổi ở vài chữ số cuối khi thứ tự dòng khác đi. Vì vậy số double chỉ giữ 12 chữ số, tính từ số lớn nhất trong dòng so sánh: tổng cỡ một tỷ vẫn đúng tới hai chữ số lẻ, cỡ mười tỷ thì đúng tới một chữ số lẻ. Ngoài dung sai, phép so còn cho phép thêm đúng phần lệch mà việc làm tròn đó có thể gây ra. Cột kiểu decimal thì giữ chính xác.

`harness recon report` vẽ mỗi bridge thành dạng thác nước, từ tổng bên trái tới tổng bên phải.

### L4: số liệu đối chứng

Bên nghiệp vụ đưa số, để trong `reconciliations/control_figures/<nguồn>/<kỳ>.yaml`. Data owner ký chúng ở G2 hoặc cổng sau đó, và `sign_off` trỏ tới bản ghi đó. Nếu bản ghi không có hash hiện tại của file, hoặc phần duyệt không được tính, thì số liệu bị từ chối và không có gì được so. REC-003 phát hiện hash thiếu hoặc cũ mà không cần chạy gì.

## Chỗ lệch

Mỗi dòng không khớp khi chạy `harness recon run` hoặc `harness ingest run` là một chỗ lệch (break). Chúng nằm trong `.harness/breaks/<env>.jsonl`, ngoài Git. File này chỉ ghi thêm.

```bash
uv run harness breaks list --open
uv run harness breaks show brk-0123456789ab
uv run harness breaks update brk-0123456789ab --status investigating --owner me@example.com
```

- Cùng đối soát, môi trường, partition và số đo thì luôn là cùng một break. Chạy lại thì tăng `occurrences`.
- Chỉ một lần chạy mới đóng được break, khi hai bên khớp lại. Nếu lệch trở lại thì break mở lại và hạn xử lý tính từ đầu.
- `governance/policies/change.yaml` đặt số giờ cho từng mức nghiêm trọng ở `break_sla_hours`. `breaks list` cho thấy hạn và break nào đã trễ.
- `accepted` cần `--role`, `--resolution` và các vai trò mà ma trận duyệt đòi cho `accepted_difference`. Agent bị từ chối. Break đã chấp nhận thì không còn hạn và không chặn cổng nào. Độ lệch lớn thêm hoặc đổi dấu thì break mở lại.
- Break đã chấp nhận không làm V13 xanh. Muốn vậy thì sửa dữ liệu, hoặc ghi dung sai hay một mục bridge kèm lý do vào spec để được review.
- Break critical chưa ai xử lý thì giữ migration ở ngoài `verified`, `approved` và `cut_over`. Việc này chỉ có tác dụng trên máy có kho break, vì CI không thấy kho đó.
- Chấp nhận break yếu hơn ký duyệt ở cổng: không có chữ ký nào, và harness tin tên trong `--by` nếu không có biến môi trường của agent. Ngoài mode build, hook không cho agent sửa `.harness/`. Điều gì bên nghiệp vụ thật sự chấp nhận thì nên ghi vào spec, dưới dạng dung sai hoặc mục bridge (Q-109).

Gặp break thì làm gì: [Xử lý sự cố](troubleshooting.md#đối-soát-bị-lệch).
