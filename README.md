# Catalogue trên Windows

## Chạy từ mã nguồn

1. Cài Python 3.11 bản 64-bit trên Windows và kết nối Internet.
2. Sau khi clone, nhấp đúp **Cai_dat_lan_dau.cmd**. File này gọi `tools/setup.ps1` để tạo môi trường `.venv`, cài thư viện và tạo `.env` nếu chưa có. Ứng dụng sẽ tự mở khi cài xong.
3. Những lần sau, nhấp đúp **Mo_tool.cmd**. Khi `requirements.txt` thay đổi, chạy lại **Cai_dat_lan_dau.cmd** để cập nhật thư viện. Cấu hình hiện có được giữ nguyên.

Cấu hình kênh trong **Cài đặt** hoặc điền thông tin riêng vào `.env` rồi mở lại ứng dụng. Không đưa `.env`, dữ liệu dự án hay bản sao lưu lên Git. Để chia sẻ bản chạy sẵn, đóng gói riêng thư mục `dist/CatalogueStudio/` và đính kèm vào GitHub Releases.

## Chạy bản đóng gói

Giải nén toàn bộ bản phát hành rồi mở **CatalogueStudio.exe** bên cạnh thư mục `_internal`. Nếu đã đóng gói trong thư mục mã nguồn, có thể mở bằng **Mo_tool.cmd**. Khi có catalogue đã xử lý, ứng dụng mở Tổng quan của catalogue gần nhất.

## Quản lý nhiều dự án

Trong **Tổng quan**, chọn dự án ở đầu trang. Ứng dụng nhớ lựa chọn gần nhất. **Đổi tên** chỉ thay tên hiển thị. **Thư mục dự án** mở dữ liệu đã lưu trong Explorer. **Lưu trữ** đưa dự án xuống cuối danh sách và giữ nguyên dữ liệu.

Tên dự án hiện dưới **Catalogue Studio** ở mọi tab. Khi đổi dự án, ứng dụng nạp lại dữ liệu nhập, sản phẩm, bài cần duyệt, lịch và báo cáo. Ảnh chờ xác nhận hiện ở **Sản phẩm**, chưa tham gia đăng bài. Nhật ký mới gắn với từng dự án. Các dòng nhật ký cũ chưa có mã dự án được đối chiếu theo website và SKU nên có thể xuất hiện ở nhiều dự án dùng chung SKU. Liên kết và trạng thái WooCommerce của cùng một SKU trên cùng website được dùng chung để tránh đăng trùng. Cài đặt kết nối và model dùng chung trên máy.

- **Mở thư mục đã cắt** nhận thư mục chứa `metadata.json` của catalogue hoặc thư viện ảnh cũ. Nếu chọn thư mục nhóm ngay dưới catalogue, ứng dụng mở catalogue cha.
- **+ Tạo dự án** mở form nhập tên và chọn **Ảnh sản phẩm** hoặc **Catalogue PDF**. Khi xác nhận, ứng dụng tạo ngay `output/<tên dự án>/` và mở đúng màn hình nhập. Thư mục đã tồn tại sẽ được giữ nguyên. Muốn thêm ảnh vào dự án có sẵn, chọn lại dự án ở Tổng quan.
- Với dự án ảnh, bấm **+ Upload ảnh** để thêm ảnh lẻ hoặc thư mục. Xem [hướng dẫn nhập và nghiên cứu](docs/nhap-anh.md).
- **Quét lại** kiểm tra dữ liệu đã lưu. Sau khi ảnh đã được sao chép, muốn bổ sung ảnh từ nguồn cũ, hãy dùng **+ Upload ảnh**. Tệp trùng được bỏ qua.
- **Quản lý → Mở thư mục dự án** mở thư mục đang dùng. Dự án mới lưu `project.json`, `metadata.json` và `progress.json` ngay trong thư mục này. Dự án cũ giữ nguyên vị trí. Sao lưu cả `output/` và `automation_data/` để giữ danh sách dự án, dữ liệu cũ, cài đặt và lịch sử đăng.

## Bàn giao dự án bằng ZIP

- **Tổng quan → Quản lý → Xuất dự án (.zip)**. Gói mặc định gồm sản phẩm, giá lẻ, ảnh sản phẩm, nội dung AI hiện tại, SEO và trạng thái duyệt của kênh đang chọn. Với dự án ảnh, gói còn chứa các ảnh đang chờ và kết quả nghiên cứu. Tệp nằm trong thùng rác, phiên bản bài cũ, cấu hình đăng nhập và bản sao SQLite không được xuất.
- Mặc định bỏ ảnh toàn dòng và các cột nội bộ. Các tiêu đề nhóm có điều kiện thương mại được đổi thành số nhóm. Chỉ bật **Dữ liệu nội bộ** và **Kèm PDF gốc** khi người nhận được phép xem giá sỉ. Kiểm tra cả phần chữ, hình ảnh và thông tin do người dùng tự nhập trước khi gửi.
- Trên máy nhận, chọn kênh cần dùng trước khi nhập. Vào **Tổng quan → Quản lý → Nhập dự án (.zip)**, chọn ZIP trực tiếp, đặt tên chưa sử dụng và xác nhận. Chỉ giữ dấu duyệt từ người gửi tin cậy. Dấu duyệt được lưu theo kênh và nội dung bài. Khi đổi kênh, số bài đã duyệt có thể khác.
- **Lịch sử đăng** là tùy chọn gồm ID, trạng thái gần nhất, lịch đã hẹn và liên kết theo SKU. Chỉ được nhập khi website khớp. Thông tin đã có ở máy nhận được ưu tiên. Nhập ZIP không gửi yêu cầu đăng bài. Trước khi đăng lên website đã có sản phẩm, hãy đồng bộ để đối chiếu trạng thái thực tế.
- Bản nhận nằm tại `output/<tên mới>/`. Mở tab Sản phẩm để xem bài hoặc viết tiếp. Nếu gửi kèm PDF, bản gốc nằm tại `original.pdf`. Muốn cắt lại PDF, tạo dự án khác để giữ nguyên dữ liệu đã nhận. ZIP không mã hóa, hãy gửi qua kênh riêng.

## Nhập PDF

1. Tạo dự án **Catalogue PDF** rồi bấm **Chọn PDF**. Ứng dụng sao chép tệp vào `output/<tên dự án>/source.pdf` và hiển thị bản xem trước. Mỗi dự án PDF dùng một file nguồn. Tạo dự án khác nếu muốn cắt một catalogue khác.
2. Bấm **Cắt và lưu** để lưu ảnh và JSON theo nhóm trong cùng thư mục dự án. Dữ liệu cho tab Sản phẩm được tạo cùng lúc.
3. Trong **Ảnh đã cắt**, tìm theo STT, SKU hoặc tên nhóm. Chọn một dòng để xem đồng thời ảnh dòng và ảnh sản phẩm. Cuộn để thu phóng, kéo để di chuyển, nhấp đúp để vừa khung.

## PDF có cột khác mẫu KONBINI

1. Trong **Nhập dữ liệu → Catalogue PDF**, chọn file rồi bấm **Cắt và lưu**. Với bảng mới có đường kẻ và tiêu đề văn bản, cửa sổ **Ghép cột** hiển thị tên cột và một dòng ví dụ. Chọn đúng một mã định danh duy nhất và một tên sản phẩm. Các cột ảnh, STT và giá bán lẻ có thể bỏ trống. Nếu không có STT, file dùng vị trí trang và dòng trong thư mục review, không đặt STT giả.
2. Chọn **Thông tin công khai cho Gemini** cho từng trường riêng cần dùng, chẳng hạn công suất, vật liệu hoặc ánh sáng. Mặc định cột chưa nhận diện chỉ lưu trên máy. Kiểm tra lại trước khi cắt. Các trường nội bộ được nhận diện sẽ bị khóa. Mỗi JSON lưu cả nhãn, giá trị, vai trò và vùng ô trong **Dữ liệu cột**. Thư mục `automation_data/column_maps` nhớ cách ghép theo tiêu đề cho các file sau. Tiếp tục file đã cắt dùng bố cục trong SQLite.
3. Tại **Sản phẩm**, chọn một dòng rồi mở **Prompt mẫu** để tạo trước, xem hoặc sửa hướng dẫn. Nếu chưa có prompt, lần viết đầu tiên tự tạo bằng Gemini. Bước này chỉ gửi tên và vai trò các trường biên tập, không gửi giá, ảnh hay nội dung của các dòng. Khi viết bài, tool kết hợp hướng dẫn với dữ liệu riêng của từng dòng và ảnh sản phẩm nếu có.
4. Prompt nằm trong `automation_data/template_prompts`, theo thứ tự, tên và vai trò các trường dùng viết bài. Những file có cùng cấu trúc công khai dùng chung prompt. Sửa prompt chỉ áp dụng cho lần viết sau. Phiên bản trước ở thư mục `history`. Nếu API gặp lỗi, có thể nhập hướng dẫn thủ công. Mẫu KONBINI cũ giữ nguyên quy trình riêng.
5. Phù hợp nhất với một bố cục bảng trên mỗi PDF, tiêu đề một tầng, trang sau có cùng ranh giới cột. Chưa hỗ trợ tự hiểu mọi bảng scan, bảng không kẻ ô, tiêu đề phức tạp hoặc nhiều bố cục khác nhau trong một trang. Kiểm tra trước khi viết hàng loạt. Thiếu ảnh hoặc giá bán lẻ vẫn có thể viết, nhưng cần bổ sung trước khi đăng.

## Cấu trúc dự án

- `auto_upload/` chứa mã chính, chia theo chức năng trong `pdf/`, `content/`, `ui/` và `publishing/`. Hai lệnh `python engine.py` và `python automation.py` vẫn chạy từ thư mục gốc.
- `output/` lưu catalogue đã cắt. Giữ lại `automation_data/` để bảo toàn tiến độ và liên kết với website.
- Các bản chạy thử trước đây được gom vào `automation_data/backups/legacy-samples-20261217.zip`. Khi cần khôi phục, giải nén vào một thư mục riêng. Bài Nakaya nằm trong `archive/old-runs/`, còn preview đèn LED nằm trong `build/layout-demo/` của bản sao lưu.
- `tests/` chứa mã kiểm thử. `docs/examples/den-led.pdf` là đầu vào cho lần kiểm thử khi đóng gói EXE. Giữ cả hai trong dự án.
- `tools/build_windows.ps1` tạo bộ chạy trong thư mục tạm riêng, kiểm tra khởi động và cắt PDF trước khi thay bản EXE. Lệnh build tự dọn thư mục tạm. Đóng ứng dụng trước khi build và giữ dữ liệu cá nhân ngoài `dist/`.
- Chạy `python -m unittest discover -q` để kiểm thử. Hai công cụ so sánh `python -m tools.benchmark_fast` và `python -m tools.benchmark_gemini` có thể dùng hạn mức Gemini.

## Viết bài và tạo bản nháp

- **Tổng quan** cho biết tiến độ và số sản phẩm thiếu giá. **Hàng đợi AI** tiếp tục bài chờ, bài lỗi và lượt viết bị gián đoạn của catalogue đang mở.
- **Sản phẩm → Viết tự động** lấy bài thiếu nội dung hoặc có lỗi viết trong thẻ nhóm đang mở, theo thứ tự danh sách gốc. Thẻ **Tất cả** chạy trên toàn catalogue. Chọn bài thiếu nội dung, bài lỗi hoặc cả hai, rồi kiểm tra STT trước khi chạy. Mặc định chọn tối đa 5 bài, sửa tối đa 2 lượt. Ước tính dựa trên những bản đã lưu, chưa tính thời gian chờ hoặc retry. Xem tiến độ trong **Nhật ký viết bài**, dùng **Tạm dừng**, **Dừng sau bài này** hoặc **Hàng đợi AI** để tiếp tục lượt dang dở.
- Menu **Giá bán** cho phép nhập giá dòng đang xem hoặc nhập Excel/CSV có hai cột `SKU` và `VND`. Nhập 0 khi sửa tay để về giá PDF. Cũng có thể gán ID danh mục WooCommerce cho nhóm của dòng đang xem.
- **Ảnh** lưu ảnh riêng cho sản phẩm. **So sánh PDF** nhận `metadata.json` của catalogue cũ để đối chiếu theo SKU.
- **Tính giá cho các dòng đã chọn** dùng đơn giá sỉ chuẩn, phần trăm tăng và mức làm tròn lên. Kiểm tra bảng giá trước khi lưu.
- Từ **Ảnh**, ghép ảnh trong thư mục theo tên SKU hoặc mở tìm kiếm ảnh cho SKU đang xem. Chỉ lưu ảnh sau khi chọn hoặc xác nhận.
- Dùng menu **Viết lại** để gửi các bài đã tích có cảnh báo trùng sang Gemini. Xem lại kết quả và duyệt trước khi xếp lịch.
- **Tải danh mục WooCommerce** đọc danh sách từ website để chọn theo tên khi gán nhóm. **Xem lịch tháng** hiển thị lịch đã đồng bộ của catalogue đang mở.
- Trong **Cài đặt**, dùng **Chuyển khóa vào Windows Credential Manager** nếu muốn chuyển thông tin xác thực trên máy này. Kiểm tra kết nối sau khi chuyển.
- Nếu muốn thử model riêng cho sản phẩm nhiều thông tin, đặt `GEMINI_COMPLEX_MODEL` trong `.env`. Mặc định dùng model đang chọn trên giao diện. Có thể sao lưu SQLite từ **Cài đặt**.

**Mo_tool.cmd** ưu tiên bản đóng gói trong `dist/CatalogueStudio/` và tự chạy mã nguồn bằng Python nếu thiếu EXE. Giữ cả thư mục đó khi chuyển máy. Để xây dựng lại, cài PyInstaller vào `.build-tools` bằng `python -m pip install --target .build-tools pyinstaller`, sau đó chạy `tools/build_windows.ps1`.

1. Vào **Cài đặt**, kiểm tra tên miền và chọn model. Ứng dụng đọc .env lúc khởi động, dùng chế độ woo. Xem [AUTOMATION.md](docs/AUTOMATION.md) về cấu hình. Nút kiểm tra kết nối chỉ đọc.
2. Trong **Sản phẩm**, chọn thẻ tiêu đề bảng PDF rồi tích từng dòng hoặc **Chọn đang hiện**. Có thể chuyển nhóm và chọn thêm. Viết và duyệt thủ công chỉ áp dụng cho dòng đã tích đang hiển thị. Viết tự động theo nhóm, độc lập với ô tìm kiếm và các dấu tích. Bấm **Tất cả** và chọn bộ lọc **Đã chọn** với ô tìm kiếm trống để rà lại.
3. **Viết bài AI** bỏ qua bài hợp lệ. **Viết lại** xử lý một dòng đã tích. Khung bên phải xem bài của dòng tô sáng và SEO nội bộ. **Mở rộng** mở HTML trong trình duyệt. **Phiên bản** nhập final.json khớp nguồn. Khi sửa, giữ ba dấu ảnh và duyệt lại. Bản trước được sao lưu trong thư mục _versions.
4. Mở **Duyệt bài** để đối chiếu nguồn, bài viết và SEO. Dùng **Duyệt và tiếp tục** (Ctrl+Enter), Ctrl+E để sửa hoặc Ctrl+G để góp ý. Duyệt chỉ lưu trạng thái trên máy.
5. Sang **Đăng và lịch** để thực hiện thao tác web. Tab tự lọc các sản phẩm đã tích khi có lựa chọn. Tác vụ web hàng loạt chỉ áp dụng cho dòng đang hiện và đã tích. Muốn hẹn riêng, chỉ tích một dòng. **Thao tác khác** chứa các lệnh cập nhật nháp và hủy lịch. **Lưu bản nháp** tạo sản phẩm mới cùng ảnh qua REST, chỉ liên kết thẻ và danh mục đã có. Nếu trên bia89khamthien.com không có danh mục tương ứng, ưu tiên Sản phẩm khác.
6. Với SKU đã tồn tại, dùng **Đồng bộ** để đọc ID và trạng thái, **Mở sản phẩm trên web** để xem. Đồng bộ không tải nội dung web về máy. Muốn thay nội dung, giá và ảnh của một nháp, dùng **Cập nhật nháp**. **Đăng công khai** sẽ công khai bản nháp trên web sau khi xác nhận. Với sản phẩm mới đã duyệt, ứng dụng tạo nháp rồi kiểm tra SKU, ID, ảnh và giá trước khi công khai. Nếu có lỗi, đồng bộ lại trước khi thử tiếp.
7. **Báo cáo** cho phép xuất Excel danh sách sản phẩm và tối đa 500 sự kiện gần nhất trên website đang chọn. Token chỉ tính các phiên bản đang lưu. Mỗi ngày mở ứng dụng, thư mục `automation_data/backups` nhận một bản ZIP SQLite. Sao lưu riêng thư mục `output` để giữ ảnh và bài viết.

### Kiểm tra nhanh link sau khi đăng

Cửa sổ **Đăng và lịch → Link bài đăng** luôn mở ở tab **Tất cả**. Số bài từng tab thay đổi theo từ khóa tìm kiếm. Chọn **Vừa lưu** để xem các SKU thành công của lượt gần nhất trong phiên này. Chọn **Đã đăng** để chỉ lấy đường dẫn công khai. Bấm vào link để mở hoặc chọn **Sao chép danh sách** để lấy các link đang hiển thị, mỗi dòng một link. Bản nháp và bài đã hẹn cần đăng nhập WordPress để xem trước. Danh sách dùng trạng thái đã lưu của từng website. Sau khi lịch chạy trên máy chủ, tích các sản phẩm và bấm **Đồng bộ** để cập nhật.

## Đối chiếu bài với catalogue

Tab Sản phẩm lưu các bản viết trước rồi mới sửa những trường cần kiểm tra. Mỗi bài có 120 giây xử lý chung cho cả hai lượt, gồm thời gian chờ API và thử lại. Thời gian xếp hàng sau SKU khác được tính riêng. Nếu lượt sửa gặp lỗi, mở **Chọn bản đã lưu** để kiểm tra phiên bản trước khi duyệt.

Tool dùng số từ của các dòng mô tả công khai sau khi bỏ dòng trùng để gợi ý độ dài. Bảng thông số, đoạn giới thiệu, tiêu đề và phần liên hệ không tính vào thân bài.

| Số từ mô tả gốc | Khoảng tham khảo cho thân bài |
|---|---|
| Dưới 40 | 45–220 |
| 40–99 | 80–350 |
| 100–179 | 120–500 |
| 180–299 | 180–750 |
| Từ 300 | 250–1.200 |

Điểm độ dài chỉ là một tiêu chí nội bộ. Khi thiếu dữ kiện, tool có thể lưu bài ngắn hơn và báo cần kiểm tra. Hãy đối chiếu kích thước, tên hãng, nơi sản xuất và cảnh báo sử dụng với ảnh dòng gốc. Ưu tiên sửa sai thông tin trước khi tối ưu meta và cách diễn đạt. Bộ kiểm tra theo quy tắc có thể bỏ sót cách diễn đạt khác hoặc cảnh báo nhầm khi catalogue liệt kê nhiều biến thể.

## Lịch chạy trên máy chủ

- Hẹn giờ cho bài đã duyệt trên máy hoặc bản nháp đã đồng bộ. Với bài chưa có ID, tool tạo nháp rồi mới gửi lịch. Bài có ID giữ nguyên nội dung đang lưu trên web. Không tạo lại bài khi phát hiện trùng SKU.
- Điền **Ngày bắt đầu**, **Số ngày liên tiếp**, **Số bài mỗi ngày**, **Giờ bắt đầu mỗi ngày** và **Cách nhau** (phút). Ví dụ 2 ngày × 2 bài từ 08:00 cách nhau 45 phút sẽ đăng lúc 08:00 và 08:45 mỗi ngày. Với 1 ngày × 10 bài từ 08:00 cách nhau 60 phút, bài cuối đăng lúc 17:00.
- Tool chỉ xếp các bài đã tích. Nếu dư chỗ, ngày cuối có thể ít bài hơn. Nếu thiếu chỗ, bấm nút gợi ý tăng số ngày hoặc giảm số bài đã chọn. Nếu vượt nửa đêm hoặc trùng lịch đã đồng bộ, chỉnh lại giờ trước khi gửi.
- Bấm **Xem trước lịch** để sửa riêng từng ngày giờ. Bài chưa viết, chưa duyệt hoặc đã đăng có thể xem lịch dự kiến nhưng không thể gửi. Bấm **Gửi lịch lên web** sau khi kiểm tra. Tất cả giờ hiển thị theo Việt Nam. Giờ đầu cần đủ xa để xử lý cả hàng đợi, tối thiểu 5 phút tại thời điểm gửi từng bài.
- Tool dùng WordPress REST `wp/v2/product/{id}` để lưu trạng thái future và thời điểm UTC, sau đó đọc lại từng ID. Website cần công bố route này và cho tài khoản quyền xuất bản. Kiểm tra trùng giờ dựa trên lịch đã đồng bộ. Bộ lọc **Có thể hẹn** hiển thị các bài đủ điều kiện. Chọn **Đã hẹn** để xem lịch đã lưu. Muốn đổi lịch, chọn bài đã hẹn và hẹn lại. **Hủy lịch** đưa bài về nháp.
- Chỉ tắt máy khi **tất cả** dòng cần đăng đã hiện Đã hẹn với đúng ngày giờ. Đóng ứng dụng không hủy lịch đã nhận. Các bước chưa gửi như viết AI và tải ảnh cần máy đang chạy. WP-Cron phụ thuộc hoạt động máy chủ, có thể trễ khi web ít truy cập. Để chạy đều, quản trị hosting có thể thiết lập cron định kỳ. Sau giờ đăng, dùng **Đồng bộ** để xác nhận. Nên thử một sản phẩm được phép công khai trước khi chạy số lượng lớn.
- Nếu timeout, xem **Báo cáo** và đồng bộ trước khi thử lại. Không gửi lại lệnh tạo một cách tự động khi chưa xác nhận kết quả. Giữ lại automation_data/desktop.sqlite và wordpress.sqlite để giữ tiến độ.

## Chỉnh đường cắt PDF

Mở công cụ nâng cao riêng bằng `python -m auto_upload.ui.preview`. Nút **Quét bảng** tiếp tục các trang chưa quét, giữ lại chỉnh sửa đã lưu.

1. Chọn trang và dòng trong danh sách. Số ở đầu là nhóm, sau dấu / là STT gốc. Khung đỏ là dòng đang chọn, khung xanh là các dòng khác.
2. Chỉnh **Mép trên** và **Mép dưới** theo điểm PDF tính từ đầu trang. Chọn **Lưu đường cắt và xuất lại dòng** để cập nhật đúng ảnh đó. Không thay đổi đường cắt của dòng bên cạnh. Chọn **Xuất overlay** trước khi chạy nếu muốn tạo lại toàn bộ ảnh debug.
3. **Cắt / Tiếp tục** xuất PNG 300 DPI cho dòng chưa hoàn tất hoặc mất ảnh. **Thử lại lỗi** chỉ chạy dòng có trạng thái error. Mỗi tiến trình mở PDF riêng. Dùng 1–2 tiến trình nếu máy ít RAM. Không chạy đồng thời hai cửa sổ với cùng PDF.
4. Giữ nguyên `progress.sqlite` để tiếp tục sau gián đoạn. Khi chạy `engine.py` riêng với PDF ngoài dự án, kết quả vẫn lưu tại `output/<12 ký tự đầu SHA-256>` cạnh PDF.

## Dữ liệu JSON

Chọn **Xuất JSON** để đọc lại dữ liệu từ PDF mà không cắt lại ảnh. Chọn một dòng rồi bấm **Xem JSON** để mở bằng ứng dụng mặc định. Lệnh tương đương là `python engine.py "catalogue.pdf" --mode json`. Các chế độ cắt và thử lại cũng cập nhật JSON. Khi lưu đường cắt thủ công, chỉ cập nhật bộ file của dòng đó. Đây là file kết quả tự sinh, nên lưu bản riêng nếu muốn biên tập thủ công.

Mỗi bộ gồm 0001.json, 0001.png và 0001_img.png. JSON dùng UTF-8, lưu nhãn tiếng Việt, tiêu đề nhóm, ghi chú, mô tả nguyên văn theo dòng và tham chiếu hai ảnh. Các nhãn nhiều tầng nối bằng dấu / để phân biệt giá. Trường “Tiêu đề cột gốc” lưu nhãn theo thứ tự trái sang phải. “Giá quy đổi (VND)” chỉ chuyển giá dạng số. Ô trống là null. “Nguồn” lưu vị trí trong PDF và ô dùng chung. “Cần kiểm tra” đánh dấu ngoại lệ. Dữ liệu gồm giá sỉ và chính sách thưởng, chỉ dùng nội bộ.

Bộ đọc tiêu đề hiện hỗ trợ bảng 15 cột có lớp chữ như bốn nhóm của catalogue KONBINI. Với bố cục không nhận dạng được, kiểm tra cảnh báo và các cột chưa có tên. Tool không OCR toàn bộ nội dung PDF scan.

## Ảnh sản phẩm

**Cắt / Tiếp tục** lưu cả ảnh dòng 0001.png và ảnh sản phẩm 0001_img.png trong cùng thư mục nhóm. Dùng **Tách ảnh sản phẩm còn thiếu** để bổ sung riêng các ảnh sản phẩm, hoặc chọn **Xem ảnh sản phẩm** để mở ảnh của dòng đang chọn. Nút lưu đường cắt xuất lại cả hai ảnh. Từ dòng lệnh dùng python engine.py "catalogue.pdf" --mode images.

Tool ưu tiên ảnh nhúng ở kích thước gốc. Với ảnh xoay hoặc nhiều lớp, tool render vùng hình trên PDF ở 300 DPI, giữ bố cục chung. Ảnh nhỏ trong PDF vẫn có độ chi tiết giới hạn. Các mã có chung ô hình dùng cùng ảnh. Tên file trong review và duplicates giữ nguyên phần tên của ảnh dòng tương ứng và thêm _img. Trong metadata.json, image_path, image_status, image_error và image_info lưu đường dẫn, trạng thái, lỗi, vùng ảnh và thông tin nguồn.

## Quy tắc

- Mỗi tiêu đề lớn có nền màu và chữ in hoa trong bảng mẫu mở một nhóm riêng. Tiêu đề phụ đánh số 1.1, 2.1… giữ nguyên nhóm cha. Ký tự cấm trong tên trên Windows được thay bằng dấu gạch ngang. Tên đầy đủ nằm trong metadata.json.
- STT 4 rồi 6 tạo 0004.png và 0006.png. Không tạo 0005.png. STT trùng trong nhóm được tách vào duplicates kèm trang và vị trí dòng. STT không đọc được lưu vào review theo trang và vị trí dòng. Không tự gán số cho ô trống.
- report.json liệt kê khoảng thiếu [đầu, cuối] tính từ 1 tới STT lớn nhất từng nhóm, ID trùng, ID thiếu STT, trang bất thường và dòng cần xem. metadata.json ghi từng ảnh, tọa độ [trái, trên, phải, dưới], cột, STT, SKU dạng chữ, trạng thái và lỗi. debug chứa ảnh trang đánh dấu đường cắt.
- PARTIAL_BORDER ghi nhận đường kẻ bị ngắt trong PDF gốc. Nếu chữ hoặc ảnh băng qua đường chia trong ô gộp, tool lấy nguyên ô chung cho từng dòng và tăng chiều cao PNG, giữ nguyên tỷ lệ ở 300 DPI. Trường cells trong metadata.json ghi tọa độ và danh sách STT dùng chung. Khung Preview và debug chỉ thể hiện dải dòng gốc. Chỉnh mép dòng không đổi tọa độ ô chung đã xác định khi quét.
- OPEN_TOP, OPEN_BOTTOM, POSSIBLE_SPLIT và POSSIBLE_CONTINUATION là dấu hiệu nghi ngờ vắt trang, cần xem hai trang liên tiếp. Tool không tự ghép trang. NO_GRID hoặc NO_ROWS cần xem trang nguồn. OCR_VERIFY cần đối chiếu STT. NO_STT và NO_SKU là trường chưa đọc được.

## Giới hạn

Thuật toán dành cho bảng thẳng có đường kẻ như mẫu. Nếu thiếu nhãn cột thì mặc định STT ở cột đầu và SKU ở cột thứ ba. Nhận diện tiêu đề, ô gộp và vắt trang là suy đoán theo bố cục. Scan không có lớp chữ có thể đưa cả header vào review. OCR chỉ dùng cho STT, không đọc SKU từ ảnh. Với bố cục mới hãy kiểm tra overlay trước khi dùng hàng loạt. Các ô SKU xuống dòng có thể chứa khoảng trắng do PDF ngắt chữ.

## Môi trường và kiểm thử

Python 3.11 trên Windows. Máy hiện tại đã có thư viện và PyMuPDF trong .phase0_lib. Máy mới dùng môi trường ảo, chạy pip install -r requirements.txt và cài Tesseract có dữ liệu eng trong PATH nếu cần OCR.

- python engine.py "catalogue.pdf" --debug --workers 2
- python engine.py "catalogue.pdf" --mode scan
- python engine.py "catalogue.pdf" --mode retry
- python engine.py "catalogue.pdf" --id 34 (ID nội bộ trong metadata, không phải STT)
- python -m tools.verify "catalogue.pdf" kiểm tra PNG và đối chiếu hai ô trên PDF có lớp chữ theo cấu trúc mẫu.
- python -m unittest -v tests.test_engine kiểm tra bảng giả lập, OCR, hai kích thước trang, đường kẻ hở, mất ảnh, thử lại lỗi, STT trùng và thiếu.

File mẫu KONBINI có 64 trang, 926 dòng gồm 925 STT và 1 ô trống ở trang 4. Bốn nhóm lần lượt có 34, 383, 240 và 269 dòng. Đã kiểm tra thông tin PNG và đối chiếu ô STT, SKU với metadata bằng PyMuPDF. Đây không phải kiểm tra thủ công nội dung mọi ảnh.
