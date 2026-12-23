# Dữ liệu tham chiếu

Bảng map kênh, danh sách SIM test, tỷ giá và nhóm hàng làm đổi số của mọi report dùng chúng. Ở đây chúng là file trong Git, có contract, có kiểm tra, có báo cáo cho biết một thay đổi làm số nào chạy, và có steward duyệt.

## Các file của một bảng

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

## Quy tắc cho dữ liệu

`harness standards check` báo mọi lỗi dưới mã RDM-001, kèm số dòng trong CSV.

- CSV dùng UTF-8, dấu phẩy và ngoặc kép. Header có đúng các cột của contract, đúng thứ tự.
- Ô trống là null. Ô chỉ ghi chữ `null` thì bị từ chối (Q-100).
- Ngày viết `2026-01-31`, timestamp viết `2026-01-31T08:00:00Z` theo UTC, boolean là `true` hoặc `false`. Số chỉ gồm chữ số và dấu chấm thập phân, vừa với precision và scale trong contract.
- Cột required và cột key không bao giờ trống.
- Key không trùng. Nếu có `effective_dating` thì key là `key` cộng `from_column`.
- Hai khoảng hiệu lực của cùng một key không có ngày chung. Khoảng tính cả hai đầu, `to_column` trống nghĩa là còn hiệu lực (Q-101).

Vì vậy transform join bằng `date >= valid_from and (valid_to is null or date <= valid_to)`. Lịch sử trong [Transforms](transforms.md#lịch-sử-và-thời-điểm-chạy) thì khác: `valid_to` ở đó không nằm trong khoảng.

## Nạp dữ liệu

Transform ở staging hoặc intermediate ghi tên contract làm input; mart đọc kết quả của nó, vì mart chỉ được đọc `in.*` (TRF-002). `harness transform build` nạp mọi bảng tham chiếu mà các transform đọc, trước khi build chúng, và mỗi lần đều thay cả bảng.

```yaml
inputs:
  recharges: in.telco.recharges
  channels: ref.telco.recharge_channel_map
```

Bảng nằm ở `<prefix><schema>.<name>`, ví dụ `dev_ref.recharge_channel_map`. Schema lấy từ server DuckDB của contract, không có thì là `ref`. Mỗi binding nạp một bản riêng: `plain_sql` tạo bảng rồi insert, `dbt` dùng seed. Harness đọc và kiểm CSV một lần rồi đưa cùng các dòng đó cho cả hai. Dữ liệu sai thì build dừng trước khi ghi bất cứ gì.

`harness verify` cũng nạp và kiểm các bảng này. Bảng đổi thì evidence của những migration đọc nó hết hiệu lực.

## Một thay đổi làm số nào chạy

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

## Duyệt

Bảng mới, và mọi thay đổi ở spec, CSV hay contract, đều cần duyệt. Label `oracle-change-approved` không thay được.

```
uv run harness refdata request ref.telco.recharge_channel_map      # tính tác động, rồi ghi bản duyệt nháp
uv run harness refdata approve ref.telco.recharge_channel_map --role data_steward --decision approve
uv run harness refdata status                                      # mã thoát 1 khi còn thiếu duyệt
```

1. Làm xong các file trước đã. Bản duyệt giữ hash của chúng, nên sửa thêm là phải yêu cầu lại.
2. `request` ghi phiên bản trước và sau thay đổi, cùng các tổng bị chạy. Agent được chạy lệnh này.
3. Một người đọc báo cáo rồi chạy `approve`. Agent bị từ chối. Duyệt kèm điều kiện thì được tính ngay: bản duyệt giữ các điều kiện nhưng không có lệnh nào để đóng, nên nếu cần sửa trước thì hãy từ chối.
4. Profile `solo`: commit bản duyệt bằng khóa sign-off, giống một [cổng](lifecycle.md#ký-duyệt). Profile `enterprise`: mỗi người duyệt review pull request và truyền `--pr`.

Ai duyệt: gộp vai trò ở `artifacts.reference_data` trong `governance/approval_matrix.yaml` với vai trò ghi trong spec. Nếu có dòng bị đổi trong một mart mà số liệu đối soát so với nó thì data owner cũng phải duyệt (Q-102).

`harness guard --base main` báo lỗi RDM-001 khi một bảng đổi mà không có bản duyệt hợp lệ cho đúng thay đổi đó: từ phiên bản trên nhánh gốc tới phiên bản trên nhánh của bạn. Nếu ở giữa có một thay đổi khác của bảng được merge thì phải yêu cầu lại. Xóa một bảng thì vẫn cần label.

CI không có dữ liệu landing, nên guard kiểm hash và chữ ký chứ không kiểm các tổng. Các tổng là số mà `request` đã tính và người duyệt đã thấy.
