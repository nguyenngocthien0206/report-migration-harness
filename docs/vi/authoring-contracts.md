# Viết contract

Cách viết contract ODCS theo từng loại, và cách kiểm tra.

## Các loại

Một contract mô tả một bảng hoặc kết quả của một câu truy vấn. Loại của nó xuất hiện ở ba nơi và phải khớp nhau: thư mục, phần đầu của id, và custom property `harness.kind`.

| Loại | Thư mục | Mô tả |
| --- | --- | --- |
| `sys` | `catalog/contracts/system/` | bảng vận hành, giữ nguyên như nguồn |
| `land` | `catalog/contracts/landing/` | bảng sau khi nạp lên nền tảng |
| `in` | `catalog/contracts/input/` | đầu vào đã chuẩn hóa mà mart được đọc |
| `legacy` | `catalog/contracts/legacy/` | kết quả của một dataset cũ |
| `mart` | `catalog/contracts/target/` | đầu ra sau khi chuyển đổi |
| `ref` | `catalog/contracts/reference/` | bảng dữ liệu tham chiếu |

Tên file là `<id>.odcs.yaml`, còn id có dạng `<loại>.<domain>.<tên>`.

## Một contract nhỏ

```yaml
apiVersion: v3.2.0
kind: DataContract
id: ref.telco.recharge_channel_map
version: 1.0.0
status: active
domain: telco
schema:
  - name: recharge_channel_map
    physicalType: table
    properties:
      - name: source_code
        logicalType: string
        required: true
        primaryKey: true
        classification: internal
        description: Raw code from the billing system.
customProperties:
  - property: harness.kind
    value: ref
```

Ví dụ đầy đủ của mọi loại nằm ở [`docs/examples/contracts/`](../examples/contracts/).

## Những quy tắc dễ bỏ sót

- Đoạn chữ có dấu phẩy, dấu hai chấm hoặc dấu nháy mà nằm trong `{}` hay `[]` thì phải để trong ngoặc kép. Nếu không, YAML sẽ cắt ra và phần sau thành key lạ.
- `synonyms` là danh sách object: `{synonym: Doanh thu thuần, locale: vi}`. Ghi chuỗi trần là sai.
- Contract legacy mô tả kết quả truy vấn, nên `physicalType` là `query`.
- ODCS không có loại server cho Fabric. Dùng `type: custom` và thêm custom property `harness.platform` với giá trị `fabric`.
- Các property `harness.*` nằm trong một danh sách cố định (SPEC, Phụ lục A). Mỗi property có nơi đặt và kiểu riêng; property lạ là lỗi.
- Cách lưu vật lý của contract landing (chia partition, cluster, định dạng file) ghi trong custom property `harness.physical`. Đừng dùng các trường ODCS `partitioned` và `partitionKeyPosition` ở đó. Ví dụ: [`land.sales.sales_order`](../examples/contracts/land.sales.sales_order.odcs.yaml).
- Không dùng cú pháp của tool: không `{{ }}`, không `ref()`, không lấy tên tool làm key.
- `harness verify` chạy các rule `quality` ở V7. Rule `sql` gọi relation là `${table}` (hoặc `{table}`, `{object}`) và cột là `${column}` (hoặc `{column}`, `{property}`) (Q-056). Tên khác nằm trong ngoặc nhọn là lỗi; ngoặc nhọn nằm trong chuỗi, như `'^[A-Z]{2}$'`, được giữ nguyên.
- Metric của library: `nullValues`, `missingValues`, `invalidValues`, `duplicateValues` và `rowCount`. `mustBeBetween: [a, b]` không tính hai đầu mút, còn `mustNotBeBetween` là phủ định của nó (Q-057). `unit: percent` là 100 × số đếm / số dòng của object; `duplicateValues` đếm mọi dòng của giá trị hoặc khóa xuất hiện hơn một lần, và bỏ qua dòng có null ở bất kỳ phần nào của khóa; null chỉ được đếm ở `nullValues`, và ở `missingValues` khi danh sách có `null` (Q-058).
- Rule fail chỉ làm V7 fail khi có `severity: error`; rule không ghi `severity` được tính là `error` (Q-063). Rule `text` là để người đọc, không được đo. Rule mà engine từ chối SQL của nó là lỗi V7. Rule `custom` với engine `harness` chạy một pack check ([Viết pack](writing-a-pack.md#check)); engine khác được báo là không chạy.

## Kiểm tra

```bash
uv run harness lint                                        # cả project
uv run harness lint catalog/contracts/target               # một thư mục
uv run harness lint path/to/contract.odcs.yaml --json      # một file, cho script và agent
```

Tham chiếu luôn được tra trên cả project, kể cả khi chỉ kiểm tra một file. Exit code là 0 khi không có lỗi, 1 khi có lỗi, và 2 khi dùng sai lệnh.

Mỗi lỗi ghi rõ file, dòng và rule, phần lớn có kèm gợi ý:

```text
catalog/contracts/landing/land.sales.sales_order.odcs.yaml:68: error V2/reference: There is no retention class `landing_09d`.
    Did you mean `landing_90d`?
```

| Rule | Ý nghĩa |
| --- | --- |
| `CON-001`, `PRD-001`, `ING-001`, `TRF-001`, `PCK-001`, `SGN-001` | artifact không khớp schema |
| `CON-009`, `CON-011`, `TRF-003` | loại, id hoặc layer không khớp với thư mục |
| `NEU-001` | có cú pháp tool trong file trung lập |
| `V2/syntax` | file không phải YAML hoặc JSON hợp lệ |
| `V2/schema` | sai schema, với loại artifact không có rule riêng |
| `V2/reference` | tên không trỏ tới đâu cả, hoặc id bị trùng |
| `V2/layout` | file nằm sai chỗ |

`harness lint` chưa xét chất lượng, ví dụ thiếu mô tả. Phần đó đi cùng [`standards`](../problems/standards.md).
