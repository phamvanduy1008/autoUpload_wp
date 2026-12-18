import unittest
from unittest.mock import patch
import json
from auto_upload.content.optimized_writer import fast_article, Patches, Fix, RULES, stream, Complete
from unittest.mock import Mock


class FastWriterTests(unittest.TestCase):
    def test_length_gate_excludes_intro_and_footer(self):
        from auto_upload.content.seo_checks import main_words,require_length
        from auto_upload.content.contact_footer import CONTACT_FOOTER
        prefix="<h3>Thông tin sản phẩm</h3>"+("mở bài "*100)+"<h3>Chọn túi</h3>"
        html=prefix+"từ "*999+"<figure>chú thích</figure>"+CONTACT_FOOTER
        self.assertEqual(main_words(html),999)
        with self.assertRaisesRegex(ValueError,"999/1.000"):
            require_length({"content_html":html})
        self.assertEqual(require_length({"content_html":prefix+"từ "*1000}),1000)

    def test_short_batch_article_expands_before_saving(self):
        from auto_upload.content.optimized_writer import Complete,Article,fast_article,RULES
        from auto_upload.content.seo_checks import require_length
        from types import SimpleNamespace
        focus="Túi đựng"
        short=Complete(title=focus,focus_keyword=focus,image_alt=focus,seo_title=focus,
            introduction=focus,short_description=focus,meta_description=focus,
            image_caption=focus,suggested_category="Gia dụng",review_reason="",
            keywords=[f"test{i}" for i in range(10)],
            sections=[dict(heading=focus,paragraphs=[focus]) for _ in range(3)])
        long=Article.model_validate(short.model_dump())
        for section in long.sections:
            section.paragraphs=[focus+" "+"Ví dụ đơn giản. "*21 for _ in range(4)]
        with patch("auto_upload.content.optimized_writer.stream",side_effect=[short,long]) as api:
            data=fast_article(None,None,"test","key",[SimpleNamespace(parts=[])],"v",
                              {"Tên sản phẩm":focus},[],RULES,0)
        self.assertEqual([c.args[5] for c in api.call_args_list],["fast","expand"])
        self.assertGreaterEqual(require_length(data["content"]),1000)

    def test_container_route_needs_source_and_rejects_claims(self):
        from auto_upload.content.container_writer import profile, compose, Tip, Examples
        from auto_upload.content.optimized_writer import unverified
        desc = ("Dung tích: 600ml - Kích thước: 120x90x cao 80mm. "
                "Thân bằng nhựa Polypropylene (PP) không chứa BPA -10°C ~ 120°C. "
                "Nắp bằng nhựa PE mềm dẻo -10 ~ 60°C kín khít có tay cầm. "
                "Dùng cho gia đình và nhà hàng.")
        public = {"Tên sản phẩm":"Hộp đựng thực phẩm nắp dẻo Example 600ml",
                  "Nguồn gốc":"Nhật Bản","Danh mục":"Gia dụng","Mô tả gốc":desc}
        focus,meta="Hộp Example 600ml","sản xuất tại Nhật Bản"
        facts=profile(public,focus,meta)
        self.assertEqual(facts[:3],("120","90","80"))
        unsafe = Tip(situation="Hộp có nhiều ngăn chia tiện lợi cho gia đình",
                     action="Tay cầm gắn liền thân hộp",example="Nhân viên sẽ cung cấp thêm tài liệu",
                     advice="Hộp có biểu tượng chiếc cốc trên bao bì")
        raw,count=compose(public,focus,meta,facts,Examples(tips=[unsafe]*8),unverified)
        self.assertEqual(count,0)
        self.assertIn("120°C",str(raw))
        public["Mô tả gốc"]=desc.replace("60°C","")
        self.assertIsNone(profile(public,focus,meta))

    def test_source_checks(self):
        from auto_upload.content.optimized_writer import unverified, container_seo
        source = ("Thân bằng nhựa Polypropylene (PP) không chứa BPA. Nắp bằng nhựa PE mềm dẻo. "
                  "Có tay cầm. Đựng thức ăn, gia vị, đồ khô. Sản xuất tại Nhật.")
        for claim in ["Tay cầm gắn liền thân hộp", "không lo trơn trượt", "chịu nhiệt 250°C",
                      "được khách hàng đánh giá cao", "đạt tiêu chuẩn", "bảo vệ sức khỏe"]:
            self.assertTrue(unverified(claim,source),claim)
        product = {"Tên sản phẩm":"Hộp đựng thực phẩm có tay cầm Example 600ml",
                   "Thông số":{"Dung tích":["600ml"]},"Mô tả gốc":source,"Nguồn gốc":"Nhật Bản"}
        focus,meta = container_seo(product)
        self.assertEqual(focus,"Hộp Example 600ml")
        self.assertIn(focus,meta)
        self.assertTrue(140<=len(meta)<=155)
        product["Thông số"]["Dung tích"] = ["400ml"]
        self.assertEqual(container_seo(product),("",""))

    def test_patch_only_failed_field(self):
        focus = "Hộp thực phẩm"
        product = {"Tên sản phẩm":focus, "Ảnh":"test.png","Mã sản phẩm":"123"}
        paragraph = focus+" "+" ".join(["ví dụ "*6+"."]*29)
        raw = dict(focus_keyword=focus, introduction=focus, title=focus,
                   seo_title=focus+" cho căn bếp gia đình và nhà hàng Nhật Bản",
                   meta_description=focus, short_description=focus+" ví dụ"*5+". Ví dụ"*4,
                   keywords=[f"test{i}" for i in range(10)], image_alt=focus,
                   image_caption=focus,suggested_category="Đồ dùng",review_reason="",
                   sections=[dict(heading=focus if i<3 else "Ví dụ",paragraphs=[paragraph])
                             for i in range(3)])
        with patch("auto_upload.content.optimized_writer.stream",return_value=Patches(edits=[
                Fix(id="meta_description",text=focus+(" ví dụ"*7+".")*3)])) as api:
            data = fast_article(None,None,"test","key",None,"v1",product,[],RULES,2,saved=raw)
            api.assert_called_once()
            self.assertEqual(list(json.loads(api.call_args.args[2][-1])),["meta_description"])
            self.assertFalse(data["content"]["requires_review"])
            self.assertEqual(data["content"]["content_html"].count("{{IMAGE_"),3)
            self.assertNotIn("1.000",data["content"]["review_reason"])

    def test_partial_patch_cannot_change_unrequested_fields(self):
        focus="Túi đựng"
        raw=dict(title=focus,focus_keyword=focus,image_alt=focus,seo_title=focus,
                 introduction=focus,short_description=focus,meta_description=focus,
                 image_caption=focus,suggested_category="Gia dụng",review_reason="",
                 keywords=[f"test{i}" for i in range(10)],
                 sections=[dict(heading=focus,paragraphs=[focus]) for _ in range(3)])
        fixes=Patches(edits=[Fix(id="title",text="Tên khác"),
                             Fix(id="seo_title",text="Túi đựng thực phẩm"),
                             Fix(id="meta_description",text="Túi đựng chính hãng")])
        with patch("auto_upload.content.optimized_writer.stream",return_value=fixes):
            result=fast_article(None,None,"test","key",None,"v1",{"Tên sản phẩm":focus},[],RULES,1,saved=raw)
        self.assertEqual(result["content"]["title"],focus)
        self.assertEqual(result["content"]["seo_title"],"Túi đựng thực phẩm")
        self.assertNotIn("chính hãng",result["content"]["meta_description"])

    def test_grounded_metadata_and_conflicts(self):
        from auto_upload.content.fact_guard import Evidence
        source = Evidence("Túi size M. Thương hiệu Nhật Bản. Sản xuất tại Trung Quốc. Hộp có nam châm.")
        for claim in ("Miếng nam châm ở mặt sau hộp","Bám mọi bề mặt kim loại",
                      "đạt chuẩn nhà máy","Quy trình sản xuất đảm bảo tính đồng bộ"):
            self.assertTrue(source.issues(claim),claim)
        self.assertFalse(source.issues("Hộp có nam châm."))
        self.assertTrue(source.issues("Nam châm mặt sau"))
        self.assertTrue(source.issues("Sản phẩm an toàn"))
        self.assertTrue(source.issues("Sản xuất trực tiếp tại Nhật Bản"))
        self.assertTrue(source.field_issues("seo_title","Túi size M Nhật Bản"))
        self.assertFalse(source.field_issues("seo_title","Túi size M thương hiệu Nhật Bản"))
        self.assertTrue(Evidence("Size M, size L").issues("Găng tay size L"))
        screen=Evidence("trừ màn hình LCD")
        self.assertTrue(screen.field_issues("short_description","Dùng lau màn hình"))
        self.assertTrue(screen.issues("Tránh LCD. Dùng cho LCD."))
        self.assertFalse(screen.issues("Không dùng cho màn hình LCD."))

    def test_conflicting_brand_and_size_not_in_summary(self):
        from auto_upload.content.fact_guard import Evidence
        from auto_upload.content.gemini_content import public_data
        from auto_upload.content.product_summary import summary
        product={"Tên sản phẩm":"Găng tay Simoyama - size L",
                 "Mô tả sản phẩm":"Kích cỡ: Size M. Thương hiệu: Shimoyama Nhật Bản",
                 "Thông tin từ mô tả":{"Chất liệu":["Nitrile - Kích cỡ: Size M"],
                                       "Thương hiệu":["Shimoyama Nhật Bản"]}}
        facts=Evidence(product["Tên sản phẩm"]+" "+product["Mô tả sản phẩm"])
        self.assertEqual(len(facts.conflicts),2)
        self.assertTrue(facts.issues("Găng tay Simoyama"))
        rendered=summary(public_data(product))
        self.assertNotRegex(rendered,"(?i)size [lm]|shimoyama|simoyama")
        self.assertIn("Nitrile",rendered)

    def test_local_cleanup_drops_only_redundant_origin(self):
        from auto_upload.content.optimized_writer import local_cleanup
        from types import SimpleNamespace
        public={"Tên sản phẩm":"Túi","Mô tả gốc":"Sản xuất tại Trung Quốc."}
        section=SimpleNamespace(heading="Nơi sản xuất",paragraphs=[
            "Túi được sản xuất tại Trung Quốc.",
            "Sản phẩm này được sản xuất trực tiếp tại Trung Quốc.",
            "Sản phẩm sản xuất tại Trung Quốc có hình minh họa."])
        body=SimpleNamespace(focus_keyword="Túi",title="Túi",image_alt="Túi",seo_title="Túi",
                             introduction="Túi",meta_description="Túi",short_description="Túi",sections=[section])
        local_cleanup(body,public["Mô tả gốc"],public)
        self.assertEqual(len(section.paragraphs),2)
        self.assertIn("minh họa",section.paragraphs[-1])

    def test_sparse_source(self):
        from auto_upload.content.seo_checks import length_range
        text="Túi PE dạng rút. "
        self.assertEqual(length_range({"Mô tả sản phẩm":(text+"\n")*50}), (1000,1200))
        self.assertEqual(length_range({"Mô tả sản phẩm":text*80}), (1000,1200))

    def test_daily_quota_stops(self):
        client = Mock()
        error = Exception()
        error.code = 429
        error.details = "RequestsPerDayPerProject"
        client.models.generate_content_stream.side_effect = error
        log = []
        with self.assertRaises(Exception):
            stream(client,"test",[],"",Complete,"fast",log,Mock(),"MINIMAL")
        self.assertTrue(log[0]["daily"])
        client.models.generate_content_stream.assert_called_once()

