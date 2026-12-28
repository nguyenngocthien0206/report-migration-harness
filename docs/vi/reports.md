# Báo cáo

Mỗi báo cáo có một spec trung lập, nhiều công cụ cùng hiển thị, và số được so với workbook cũ.

## Trạng thái

Viết khi giải [`report-layer`](../problems/report-layer.md). Việc gửi báo cáo cho người nhận thuộc bài [`deliveries`](../problems/deliveries.md), còn chạy Lightdash thật thuộc bài [`lightdash-live`](../problems/lightdash-live.md).

## Bắt đầu nhanh

```bash
uv run harness verify RET-001
uv run harness report render rpt.retail.monthly_net_revenue --sandbox
uv run harness report test --all --sandbox
```

- File nằm trong `build/reports/<report>/<binding>/`. Không ai sửa tay các file này.
- `--sandbox` đọc dữ liệu mà `harness verify` đã build cho migration của báo cáo. Không có cờ này thì harness đọc mart của `--env`, và mart đó phải được build trước.
- `--param quarter_start=2026-01-01` đổi giá trị của một tham số.

## Spec của báo cáo

Mỗi báo cáo là một file `reports/<domain>/<name>.report.yaml`. Ví dụ đầy đủ: [`docs/examples/report.yaml`](../examples/report.yaml).

| Khối | Nội dung |
| --- | --- |
| `replaces` | Các workbook cũ. RPT-002 báo lỗi khi một migration đã implemented còn workbook chưa có báo cáo nào thay. |
| `parameters` | Những gì người đọc được chọn, mỗi tham số có giá trị mặc định. `allowed_values_from: <dataset>.<column>` cho ra danh sách để chọn. |
| `datasets` | Canonical SQL trên một output port của product đích, hoặc `from: metric` kèm yêu cầu. |
| `pages`, `blocks` | `text`, `kpi`, `table`, `pivot` và `chart`. Đặt `name` cho khối khi có chỗ khác trỏ tới nó. |
| `formatting` | `labels` tiếng Anh và tiếng Việt, định dạng số, đơn vị và màu theo điều kiện. |
| `refresh` | Khi nào dựng báo cáo. Không có lịch nghĩa là dựng khi cần. |

### Dòng tổng và tỷ số

- Pivot và biểu đồ phải nói rõ cách gộp dòng: `sum`, `avg`, `min`, `max`, `count`, `ratio` hoặc `none`.
- `none` nghĩa là mỗi ô chỉ có một dòng. Nhiều hơn một dòng là lỗi, harness không tự chọn đại.
- Tỷ số cần `numerator` và `denominator`. Harness chia hai tổng cho nhau nên dòng tổng cũng đúng. Cộng ARPU của từng tháng lại thì sai.
- `totals.rows` thêm tổng cho mỗi dòng (bên phải), `totals.columns` thêm tổng cho mỗi cột (bên dưới).

### Dataset từ metric

`from: metric` đọc cột mart có contract ghi đúng metric đó (`harness.metricRef`), nên báo cáo hiện con số đã qua parity và V8. Harness từ chối những gì không cộng được an toàn: tỷ số hoặc trung bình khi bỏ bớt chiều, và kỳ thời gian mà yêu cầu bỏ ra ngoài.

## Binding

`harness plan rpt.retail.monthly_net_revenue` liệt kê mọi binding báo cáo.

| Binding | Tạo ra | Kiểm bằng cách |
| --- | --- | --- |
| `excel` | `<name>.vi.xlsx` và `<name>.en.xlsx`: mỗi trang một sheet, biểu đồ thật, dữ liệu dạng Excel table. Không công thức, không macro. | đọc lại các ô và vùng dữ liệu của biểu đồ |
| `evidence` | Một project Evidence có trang cho cả hai tiếng. | chạy các truy vấn qua connector, và khi có `--build` thì đọc số của trang đã dựng |
| `lightdash` | Chart và dashboard dạng code, metadata dbt và `lightdash.config.yml`. Phần không diễn đạt được nằm trong `unsupported.yaml`. | JSON Schema của Lightdash, và chạy các truy vấn mà file mô tả |
| `superset`, `metabase` | chưa có gì | |

### Dựng trang Evidence

```bash
uv run harness report test --all --sandbox --binding evidence --build
```

- Cần Node 22 kèm npm. Đưa Node vào `PATH`, hoặc ghi thư mục của nó vào `HARNESS_NODE`.
- Cần mạng: npm cài các package đã khóa phiên bản, và Evidence tải extension Parquet của DuckDB.
- Package được cài theo lock file, không chạy script cài đặt, và telemetry đã tắt.
- Máy không có Node vẫn render và kiểm được truy vấn. CI thì luôn build.

### Rủi ro của Evidence

- Binding ghim ở 40.1.8, bản npm cuối cùng. Phần phát triển mới nằm ở một sản phẩm khác là Evidence Core. Bài [`evidence-successor`](../problems/evidence-successor.md) sẽ quyết định dùng gì tiếp.
- Node 22 còn được vá bảo mật đến 2027-04-30.
- **Evidence gửi dữ liệu xuống trình duyệt.** Ai mở trang cũng đọc được mọi dòng của các cột mà báo cáo dùng. Đừng đăng báo cáo có dữ liệu cá nhân theo cách này.

### Dùng file Lightdash

Gộp `dbt/*.yml` và `lightdash.config.yml` vào project dbt của các mart, rồi chạy `lightdash upload`. Mỗi model dbt chỉ được có một file properties, nên đừng chép thẳng file này vào cạnh file đang có. Chưa có server nào đọc các file này.

## So với workbook cũ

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
- So cả hai chiều: dòng chỉ có ở báo cáo mới cũng là sai lệch.
- Số được so ở 15 chữ số, đúng mức Excel lưu. Cho phép lệch một đơn vị ở chữ số cuối, vì hai engine cộng theo thứ tự khác nhau. Tolerance duy nhất là của khối `parity` đã ký.
- Có sai lệch thì bước này đỏ. Owner có thể đặt `gating: false` kèm `reason` khi workbook được lưu ở một ngày khác; lúc đó chỉ còn là cảnh báo, và evidence ghi rõ lý do.
- V14 cũng đọc ngược từng báo cáo từ cả hai binding đầy đủ: số, tiêu đề cột và các sheet dữ liệu.
- Kết quả nằm trong `evidence/report-parity.md`.
- File `.xls` cần LibreOffice.

`report_parity` không thuộc phần oracle đã ký, nên thêm vào thì G1 và G2 vẫn hợp lệ.
