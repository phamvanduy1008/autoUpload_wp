# Từ catalogue đến bản nháp

Chạy các lệnh dưới đây từ thư mục dự án. Các lệnh PowerShell dùng index của catalogue đã xử lý.

~~~powershell
$index = "output/234883025abe/metadata.json"
$sku = "4955959149408"
~~~

## Cấu hình nhanh bằng .env

Điền API key, model và thông tin website trong file .env ở thư mục dự án. Dùng wp cho bài viết hoặc woo cho sản phẩm WooCommerce. Với woo, điền thêm Consumer Key và Consumer Secret. Tool tự nạp file. Giữ file này trên máy vì các giá trị được lưu dưới dạng văn bản.

~~~powershell
python automation.py gemini models
python automation.py wordpress check
python automation.py gemini generate --index $index --sku $sku --image
python automation.py wordpress publish --index $index --sku $sku
python automation.py wordpress publish --index $index --sku $sku --apply
~~~

Chọn model trong danh sách và điền GEMINI_MODEL trước khi chạy generate. Dòng publish đầu xem trước nội dung. Dòng có --apply lưu bản nháp theo mặc định.

Giao diện và lệnh `gemini generate` dùng chung cấu hình sau khi khởi động.

```env
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_FALLBACK_MODELS=gemini-3.8-flash,gemini-4-hydrogen,gemini-3.1-flash-lite
```

Có thể đổi thứ tự trong Cài đặt cho phiên hiện tại hoặc dùng `--fallback-models` trên dòng lệnh. Để trống để tắt dự phòng. Sau khi thử lại, lỗi máy chủ hoặc timeout sẽ cho model tạm nghỉ 90 giây. Lỗi 429 có thông tin hạn mức theo model cho model tạm nghỉ 5 phút. Danh sách được dùng riêng cho từng lượt chạy. Nếu tất cả model tạm nghỉ, giao diện chờ trước khi xử lý sản phẩm tiếp theo. Batch API dùng một model cho mỗi lô.

## Thông tin từ mô tả

Nút **Xuất JSON** cập nhật từng file sản phẩm. Trong “Thông tin từ mô tả”, mỗi trường có một danh sách giá trị hoặc null nếu PDF không ghi rõ. Nhãn “Công dụng/HDSD” đi vào trường chung. Mô tả gốc vẫn có đầy đủ nội dung. Các câu không kèm nhãn nằm trong mô tả gốc để đối chiếu.

## Gemini

Lưu key bằng Windows Credential Manager rồi lấy danh sách model hiện có cho tài khoản. Có thể cấp key qua biến môi trường GEMINI_API_KEY. Chọn model hỗ trợ generateContent và structured output trong bảng năng lực của Google. Dùng Flash để so chi phí ở quy mô lớn và thử dòng mạnh hơn khi cần xử lý mẫu khó.

~~~powershell
python automation.py key gemini
python automation.py gemini models
$model = "MODEL_ID_TU_DANH_SACH"
python automation.py gemini generate --index $index --sku $sku --model $model --image
~~~

Kết quả là 0001_ai.json cạnh 0001.json. File chứa nội dung, model, phiên bản prompt, số token đầu vào, đầu ra và suy luận. Mẫu 89 Khâm Thiên nằm trong auto_upload/content/SEO_PROMPT.md. Đọc requires_review và review_reason để đối chiếu bài ngắn hoặc chi tiết chưa chắc chắn. Dùng --force --sku để viết lại một sản phẩm. Với sản phẩm khó đọc có thể thêm --row-evidence. Vùng ảnh đối chiếu chỉ lấy từ STT đến tên sản phẩm, cắt trước cột mô tả và giá. Tool gửi ảnh sản phẩm mặc định. Dùng --no-image nếu muốn bỏ ảnh. Kết quả phải qua JSON Schema và bộ lọc HTML. Khi lưu bản nháp, tool điền ba vị trí ảnh bằng ảnh đã tải lên WordPress. Nếu có một ảnh, tool dùng ảnh đó ở cả ba vị trí.

Tạo file prompts.json nếu cần thêm hướng dẫn theo tên nhóm hàng hoặc danh mục. Dùng --prompts prompts.json. Thay version khi chỉnh prompt.

~~~json
{
  "version": "2026-12-14.1",
  "default": "Ưu tiên mô tả cách dùng có trong catalogue.",
  "categories": {
    "GIA DỤNG": "Nêu chất liệu và lưu ý vệ sinh nếu có."
  }
}
~~~

### Direct và Batch

Direct trả kết quả ngay theo từng sản phẩm. Điều chỉnh --workers, --rpm và --limit theo hạn mức tài khoản. Batch thích hợp với catalogue lớn có thể đợi. Google công bố chi phí Batch bằng khoảng 50% Direct và mục tiêu hoàn thành trong 24 giờ. Tool gửi tối đa 100 yêu cầu mỗi manifest. Chạy batch-get để lấy kết quả, sau đó gửi manifest mới để xử lý phần còn lại. Mỗi manifest lưu ID của job để có thể đóng tool trong lúc đợi.

~~~powershell
python automation.py gemini batch --index $index --model $model --limit 100 --manifest batch-01.json
python automation.py gemini batch-get --manifest batch-01.json
python automation.py cost --products 2000 --input-tokens 1500 --output-tokens 1800 --input-rate 0.75 --output-rate 3.75
~~~

Ước tính ngày 14/12/2026 với giá Gemini 3.8 Flash Standard từ bảng Google và giả định 1.500 input, 1.800 output kể cả token suy luận mỗi sản phẩm. Direct khoảng 15,75 USD và Batch khoảng 7,88 USD. Đo trên mẫu thực tế và nhập lại giá đúng với model đã chọn. Chi phí ảnh phụ thuộc số token thực tế. Nếu tạo Batch bị mất phản hồi, đối chiếu display_name trong manifest với danh sách job trên Google trước khi gửi lại.

- [Danh sách model và năng lực](https://aistudio.google.com/docs/models)
- [Structured output](https://aistudio.google.com/docs/structured-output)
- [Batch API và giới hạn](https://aistudio.google.com/docs/batch-api)
- [Giá Gemini Developer API](https://aistudio.google.com/docs/pricing)

## WordPress và WooCommerce

Tạo sites.json với một profile cho mỗi website. Dùng mode wp cho bài viết hoặc woo cho sản phẩm. Giá WooCommerce đọc từ “Giá bán lẻ đề xuất”. Đặt tiền tệ của cửa hàng là VND trước khi dùng giá catalogue. SKU và xuất xứ lấy từ dữ liệu nguồn.

~~~json
{
  "shop": {
    "url": "https://shop.example.com",
    "mode": "woo",
    "user": "publisher",
    "rpm": 20,
    "gallery": {}
  },
  "blog": {
    "url": "https://blog.example.com",
    "mode": "wp",
    "user": "publisher",
    "rpm": 20,
    "post_ids": {},
    "seo_meta": {}
  }
}
~~~

Lưu Consumer Key, Consumer Secret và Application Password trong Windows Credential Manager. Có thể dùng biến môi trường CATALOGUE_WOO_KEY, CATALOGUE_WOO_SECRET và CATALOGUE_WP_PASSWORD. WooCommerce dùng Application Password cho media và cặp key REST riêng cho sản phẩm. Tên hồ sơ và URL dưới đây là ví dụ.

~~~powershell
python automation.py key "wp:https://shop.example.com:publisher"
python automation.py key "woo-key:https://shop.example.com"
python automation.py key "woo-secret:https://shop.example.com"
python automation.py wordpress check --sites sites.json --site shop
python automation.py wordpress publish --sites sites.json --site shop --index $index --sku $sku
python automation.py wordpress publish --sites sites.json --site shop --index $index --sku $sku --apply
~~~

Lệnh không có --apply in nội dung xem trước. --apply tạo draft. Bỏ --sku để chạy theo catalogue. Nếu catalogue lặp SKU, lệnh dùng dòng đầu tiên theo thứ tự PDF. Dùng --update để cập nhật mục đã tồn tại. Có thể dùng --status publish --apply để công bố hoặc --status future --date 2027-01-04T09:00:00+07:00 --apply để hẹn giờ bài WordPress. Với nội dung có review_notes, xác nhận sau khi duyệt bằng --reviewed. Gallery WooCommerce nhận danh sách tên PNG cạnh JSON qua gallery[SKU]. post_ids[SKU] cho phép đối chiếu với bài cũ đã tạo bên ngoài tool.

ID và URL của mục đã tạo, IDs ảnh và kết quả HTTP lưu trong automation_data/wordpress.sqlite. Sau timeout, lần chạy sau đọc SKU hoặc slug trên server trước khi gửi lại. Nếu yêu cầu tạo vẫn chưa xác định, tool giữ trạng thái chờ đối chiếu. Kiểm tra danh sách draft, thùng rác và media trên server trước khi xử lý bản ghi chờ.

### SEO

Lưu tiêu đề SEO, mô tả SEO và focus keyword trong file AI. Với bài WordPress, điền seo_meta của profile để ánh xạ các trường này sang meta mà website đã đăng ký. Tool kiểm tra schema OPTIONS trước khi gửi. WordPress có trường title, excerpt và slug qua REST. Đăng ký meta riêng cần show_in_rest và quyền ghi. API SEO công khai của Yoast dùng để đọc. Trường chuyên biệt của Yoast hoặc Rank Math cần xác minh trên site và có thể cần plugin cầu nối. Luồng WooCommerce gửi giá, SKU và thuộc tính qua REST. Schema Product do WooCommerce hoặc plugin SEO của website dựng theo cấu hình site.

- [WordPress REST Posts](https://developer.wordpress.org/rest-api/reference/posts/)
- [WordPress Application Passwords](https://developer.wordpress.org/rest-api/using-the-rest-api/authentication/)
- [Đăng ký custom meta WordPress](https://developer.wordpress.org/rest-api/extending-the-rest-api/modifying-responses/)
- [Yoast REST API](https://developer.yoast.com/customization/apis/rest-api/)
- [Rank Math headless CMS](https://rankmath.com/kb/headless-cms-support/)
- [WooCommerce REST API v3](https://woocommerce.github.io/woocommerce-rest-api-docs/)

