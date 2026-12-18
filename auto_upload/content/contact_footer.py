"""Approved site copy appended at render time, outside the generated article."""
from html import unescape
import re

CONTACT_FOOTER = """<h3><strong><span style="color: #008000;">THÔNG TIN LIÊN HỆ - TƯ VẤN</span></strong></h3>
<p><span style="color: #ff0000;">Mọi thông tin về sản phẩm chúng tôi tổng hợp, sưu tầm, cung cấp ý kiến khách quan.
Giá sản phẩm chỉ mang tính chất tham khảo. Giỏ hàng mang tính chất sưu tầm, chọn lọc. "Không dùng cho việc đặt hàng."</span></p>
<p><span style="color: #800080;"><em>* Tuân thủ nghị định 105/2017/NĐ-CP của Chính phủ về sản xuất, kinh doanh rượu:</em></span></p>
<ul>
  <li>Website không có chức năng đặt hàng. Không mua bán trực tuyến đối với sản phẩm rượu mạnh.</li>
  <li>Các sản phẩm CÓ CỒN KHÔNG DÀNH CHO người dưới 18 tuổi, Người điều khiển phương tiện tham gia giao thông, phụ nữ đang mang thai.</li>
  <li>Sử dụng rượu bia có kiểm soát đảm bảo an toàn sức khỏe và tuân thủ pháp luật</li>
</ul>
<p>*<em style="color: #800080;">Quý khách có nhu cầu, hãy liên hệ số hotline để được tư vấn.</em></p>
<ul>
  <li>Showroom 1: <strong>89 Khâm Thiên, Quận Đống Đa, Hà Nội</strong></li>
  <li>Cơ sở 2: <strong>Số 2 ngõ 278 Tôn Đức Thắng, Quận Đống Đa, Hà Nội</strong></li>
</ul>
<p>
  <span style="color: #008000;"><a style="color: #008000;" href="https://89khamthien.com/">89 KHÂM THIÊN</a></span><br>
  <strong><span style="color: #ff0000;"><a style="color: #ff0000;" href="https://ruoumanh89khamthien.com/">RƯỢU MẠNH 89 KHÂM THIÊN</a></span></strong><br>
  <strong><span style="color: #ff00ff;"><a style="color: #ff00ff;" href="https://ruouphache89khamthien.com/">RƯỢU PHA CHẾ 89 KHÂM THIÊN</a></span></strong><br>
  <strong><span style="color: #0000ff;"><a style="color: #0000ff;" href="https://ruouvang89khamthien.com/">RƯỢU VANG 89 KHÂM THIÊN</a></span></strong><br>
  <strong><span style="color: #50b848;"><a style="color: #50b848;" href="https://bia89khamthien.com/">BIA 89 KHÂM THIÊN</a></span></strong>
</p>
<p><span style="color: #ff0000;"><strong>89 Khâm Thiên hân hạnh cùng khách hàng tạo dựng niềm tin</strong></span></p>"""


def append_contact_footer(body):
    from auto_upload.channels import branded
    if not branded():return body
    for heading in re.findall(r"<h3\b[^>]*>(.*?)</h3\s*>", body, re.IGNORECASE | re.DOTALL):
        text = unescape(re.sub(r"<[^>]*>", "", heading))
        if " ".join(text.upper().split()) == "THÔNG TIN LIÊN HỆ - TƯ VẤN":
            return body
    return body.rstrip() + "\n" + CONTACT_FOOTER
