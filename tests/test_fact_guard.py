import unittest
from auto_upload.content.fact_guard import Evidence, focus_hint


class GuardTests(unittest.TestCase):
    def test_variant_and_limits(self):
        e=Evidence("Bình ngâm nắp đỏ 2.2L. Thân chai: 0～80℃. Lọc, Nắp, Silicone: Polypropylene -20～120℃. "
                   "Thương hiệu Nhật Bản. Sản xuất tại Trung Quốc.")
        for claim in ("nắp màu trắng","Sản xuất tại Nhật Bản","thân chai chịu 120°C","nắp chịu 80°C",
                      "dung tích 3 lít","chống rò","inox","an toàn thực phẩm"):
            self.assertTrue(e.issues(claim),claim)
        for claim in ("thân chai từ 0 đến 80°C","nắp từ -20 đến 120°C","2,2 lít","2200 ml","nắp đỏ",
                      "thương hiệu Nhật Bản, sản xuất tại Trung Quốc"):
            self.assertFalse(e.issues(claim),claim)
        self.assertNotEqual(focus_hint("Bình ngâm nắp trắng"),focus_hint("Bình ngâm nắp đỏ"))

    def test_dimensions_and_metadata(self):
        e=Evidence("dài 28cm x rộng 28cm x 12.5 Hcm (tới 6.3L)")
        self.assertFalse(e.issues("28 × 28 × 12,5 cm và 6,3 lít"))
        self.assertTrue(e.issues("27 × 28 × 12.5 cm"))
        self.assertIn("image_alt",e.inspect({"image_alt":"dung tích 7 lít"}))

    def test_negated_appliance_and_no_unsupported_origin(self):
        guard=Evidence("Không sử dụng trong lò vi sóng. Sản xuất tại Trung Quốc.")
        self.assertTrue(guard.issues("Có thể sử dụng trong lò vi sóng."))
        self.assertFalse(guard.issues("Không sử dụng trong lò vi sóng."))
        self.assertTrue(guard.issues("Hàng nhập trực tiếp từ Nhật"))
        self.assertTrue(guard.issues("Có gioăng chống tràn."))

    def test_snippet_needs_catalogue_facts(self):
        from auto_upload.content.fact_guard import verified_snippet
        source={"Tên sản phẩm":"Bình ngâm thủy tinh có quai xách Shimoyama 2.2L - nắp vàng",
                "Mô tả gốc":"Thương hiệu: Shimoyama Nhật Bản. Van thoát khí tự động. Thủy tinh trong, "
                "tay cầm, miệng rộng để múc. ĐK miệng ~7.3cm. Dung tích: 2.2L"}
        focus,title,meta=verified_snippet(source)
        self.assertTrue(title.startswith(focus))
        self.assertTrue(140<=len(meta)<=155)
        source["Mô tả gốc"]=source["Mô tả gốc"].replace("2.2L","3L")
        self.assertIsNone(verified_snippet(source))
