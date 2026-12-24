# Xử lý sự cố

Các lỗi thường gặp và cách sửa.

## Trạng thái

Mới viết một phần. Phần còn lại được viết khi giải [`docs-and-ci`](../problems/docs-and-ci.md).

## Đối soát bị lệch

Xem từ L0 đi lên. Thiếu dòng ở L0 thì mart cũng lệch theo, nên sửa mức đỏ thấp nhất trước.

| Thấy gì | Nguyên nhân thường gặp | Làm gì |
| --- | --- | --- |
| L0, `row_count` ở landing thấp hơn, nguyên nhân `ingestion_gap` | có dòng mang cursor cũ đến sau khi lần nạp đã đi qua mốc đó | Xóa bảng landing rồi nạp lại. Nếu vẫn tái diễn thì chọn cursor mà nguồn gán đúng lúc ghi dòng. |
| L0, `checksum.<cột>` lệch, số dòng bằng nhau | giá trị ở nguồn đổi mà cursor không đổi, hoặc kiểu dữ liệu làm mất chữ số | So kiểu ở hai contract. Xóa bảng landing rồi nạp lại. |
| L0, `row_count` ở landing cao hơn | có dòng đã bị xóa ở nguồn | Chưa theo được dòng bị xóa hẳn ([Ingestion](ingestion.md#chưa-hỗ-trợ)). Dùng cột đánh dấu xóa của nguồn, hoặc xóa bảng landing rồi nạp lại. |
| L1, `row_count` ở staging thấp hơn | SQL staging lọc hoặc join làm mất dòng | Giữ lại các dòng đó, hoặc chuyển chúng sang `<bảng staging>__quarantine` kèm mã lý do. |
| L2, `unexplained` vượt dung sai | mart loại những dòng mà không mục bridge nào nhắc tới, hoặc join làm nhân đôi dòng | Xem một partition đỏ trong `harness recon report`. Sửa SQL, hoặc thêm mục bridge còn thiếu. |
| L2, một mục bridge fail | các dòng của nó đẩy tổng theo chiều ngược lại, ví dụ số tiền âm | Kiểm điều kiện của mục đó và dấu của số tiền. |
| L4, số liệu bị từ chối | chưa ai ký, hoặc file đã đổi sau khi ký | Data owner ký file hiện tại. |
| L4, `net_revenue` lệch | mart sai hoặc số liệu sai | Khi L0 tới L2 đều xanh thì hỏi lại nơi đưa số. Không bao giờ sửa số cho khớp. |

`harness breaks update --root-cause` ghi lại nguyên nhân đã tìm ra.
