# Nhập và nghiên cứu ảnh

## Thêm ảnh

1. Chọn dự án ảnh trong **Tổng quan** hoặc bấm **+ Tạo dự án**, nhập tên và chọn **Ảnh sản phẩm**.
2. Vào **Nhập dữ liệu → Ảnh sản phẩm → + Upload ảnh**. Chọn tệp, chọn thư mục, kéo thả hoặc dán bằng Ctrl + V. Ảnh JPG, PNG, WebP tối đa 40 megapixel. Có thể chọn cả thư mục con.
3. Giữ **Mỗi ảnh một sản phẩm** khi nhập danh sách. Chọn **Gộp 1 sản phẩm** nếu các ảnh là các góc chụp cùng sản phẩm. Tối đa 6 góc, ảnh đầu tiên là ảnh chính.
4. Bấm **Nhập** rồi xem số lượng thành công, trùng và lỗi trong nhật ký. Mở lại cùng dự án để nhập thêm. Hai ảnh khác nhau cùng tên sẽ được phân biệt bằng số sau tên.

Ảnh được lưu vào kho nội bộ. Tùy chọn gửi cho Gemini sau khi nhập mặc định tắt. Che dữ liệu cá nhân và giá nội bộ trước khi gửi. Kiểm tra báo cáo nhập trước khi di chuyển nguồn gốc.

## Tra cứu và duyệt thông tin

- Chọn thẻ trạng thái, tìm kiếm và sắp xếp để giới hạn phạm vi. **Nghiên cứu tự động** chạy trên những ảnh chưa tìm hoặc đang tạm dừng trong danh sách hiển thị. **Nghiên cứu đã chọn** chỉ chạy những dòng được tích và còn hiển thị. Tìm lại chủ động có thể phát sinh thêm chi phí.
- **Thử lại** xử lý cả ảnh chưa nhận diện và ảnh bị gián đoạn khi tìm nguồn. **Tìm kiếm thêm** chạy riêng ảnh đang xem. Nếu đã có tên, đặc điểm hoặc mã, công cụ dùng lại kết quả nhận diện. Khi chưa có tên và chưa có đặc điểm, công cụ đọc lại ảnh.
- Khi chạy hàng đợi, công cụ so ảnh với các dự án khác trên máy. Ứng viên gần giống chỉ hiển thị để đối chiếu. Tên và thông số của ứng viên không gửi cho Gemini. Dùng **So ảnh với dự án khác** để so lại khi kho ảnh thay đổi.
- Mỗi ảnh được tra cứu tối đa 4 truy vấn khác nhau, tùy dữ liệu có sẵn. Xem từ khóa và trích dẫn trong **Nguồn**. Lỗi Internet như 429, 503 và timeout hiện riêng. Công cụ giữ thông tin trên nhãn khi tìm nguồn thất bại. Khi Gemini trả về thông số khác đơn vị đã quy đổi hoặc mã vạch mâu thuẫn, kiểm tra mục **Cảnh báo**. Việc lọc tự động không chứng minh nguồn đúng sản phẩm.
- **Tạm dừng** và **Dừng** có hiệu lực sau ảnh đang chạy. Dùng **Tiếp tục** để xử lý phần còn lại trước khi bắt đầu hàng đợi mới.
- Nhấp đúp dòng để xem ảnh và nhập thông tin. Đối chiếu tên, SKU, thông số, nguồn và giá bán. Tích các trích dẫn phù hợp, xác nhận rồi chọn **Lưu thông tin** hoặc **Lưu và tiếp tục**. Có thể tự nhập mà không dùng Gemini. SKU nội bộ tạo từ ảnh khác với mã do nhà sản xuất cung cấp.
- Ảnh xuất hiện ngay trong **Sản phẩm**. Khi chạy hàng đợi, dòng có tên rõ được lưu tự động để viết bài mới, kể cả khi chưa có nguồn Internet. Chỉ cần ảnh và tên. Có thể bổ sung giá, mô tả và thông tin khác sau. Nếu thiếu SKU, mã IMG- được tạo từ ảnh chính. Trùng SKU hoặc ảnh sẽ dừng lưu dòng đó để kiểm tra. Tên suy từ hình dáng, dữ liệu mâu thuẫn hoặc chưa chắc chắn cần xác nhận trước khi viết. Chỉ các trích dẫn được bạn chọn mới bổ sung vào mô tả. Bài chỉ có tên sẽ được đánh dấu để duyệt. Dữ liệu đã viết cần kiểm tra lại khi thay đổi thông tin gốc.
- Tích dòng và bấm **Xóa** để ẩn khỏi dự án. Để hoàn tác, mở **Thùng rác**, tích dòng và bấm **Khôi phục**. Thao tác này giữ tệp trên đĩa, bài viết và bài trên website.

## Sửa nhận diện bằng góp ý

1. Chọn dòng ảnh đang cần sửa, bấm **Góp ý cho Gemini** dưới khung ảnh. Nút chỉ áp dụng cho dòng đang xem, kể cả khi đã tích nhiều dòng.
2. Nêu điểm sai và thông tin cần kiểm tra. Ví dụ “Đây là hộp đựng thực phẩm. Kiểm tra lại tên và hai quai, bỏ dung tích nếu không đọc được trên nhãn.”
3. Bấm **Viết lại theo góp ý** để gửi ảnh, dữ liệu nhận diện và góp ý cho Gemini. Tùy chọn tìm Google mặc định tắt. Nếu bật, công cụ dùng nhận diện mới để tìm nguồn.
4. So sánh hai bản rồi chọn **Giữ bản cũ** hoặc **Kiểm tra bản mới**. Với sản phẩm đã có mô tả, bỏ tích giữ mô tả nếu muốn thay bằng dữ kiện mới.
5. Chỉnh sửa và xác nhận trước khi lưu. SKU và giá có sẵn được giữ lại. Nếu đã có bài SEO, hãy kiểm tra lại bài đó ở tab Sản phẩm sau khi sửa thông tin.

## Lưu trữ

Dự án mới lưu tại `output/<tên dự án>/`. **Quản lý → Mở thư mục dự án** mở nơi chứa `progress.json`. Ảnh gốc và ảnh thu nhỏ nằm trong `images/`. Kết quả nghiên cứu và hàng đợi nằm trong `research/`. Các sản phẩm đã lưu liên kết với `metadata.json`. Sao lưu cả `output/`, `automation_data/` và các thư mục kết quả cũ nằm ngoài hai nơi này.

Khi đóng ứng dụng, lưu các thay đổi nhập tay trước. Nhật ký mới và tiến độ tra cứu được lưu riêng cho từng dự án.
