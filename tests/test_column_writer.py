import unittest
from unittest.mock import patch

from auto_upload.content import column_writer as cw
from auto_upload.content import optimized_writer as ow
from auto_upload.content.fact_guard import Evidence
from auto_upload.content.gemini_content import public_data


class TestColumnWriter(unittest.TestCase):
    def setUp(self):
        self.product = {"Tên sản phẩm":"Đèn bàn LED 2", "Mã sản phẩm":"LED-02",
                        "Dữ liệu cột":[dict(label=k,value=v,role="detail") for k,v in
                         [("Công suất","6 W"),("Ánh sáng","Trắng"),("Vật liệu","Nhựa ABS"),
                          ("Giá sỉ","123000")]]}
        self.plan = cw.Plan(lead="5 W",review_reason="",topics=[
            cw.Topic(label="Công suất: 5 W",style="compare"),
            cw.Topic(label="Ánh sáng: Trắng",style="question"),
            cw.Topic(label="Vỏ ngoài chống chói",style="statement")])

    def test_whitelist_and_repair(self):
        draft = cw.Draft(introduction="Đèn bàn LED 2 có ánh sáng trắng ấm.",
                         short_description="Vỏ ngoài chống chói",meta_description="5 W",review_reason="",
                         sections=[cw.Passage(heading="Công suất",text="Đèn bàn LED 2 có công suất 5 W."),
                                   cw.Passage(heading="Vật liệu",text="Đèn bàn LED 2 có vỏ ngoài chống chói."),
                                   cw.Passage(heading="Đèn bàn LED 2 dùng nhựa gì?",text="Đèn bàn LED 2 dùng nhựa ABS.")])
        with patch.object(ow,"stream",side_effect=[draft,cw.Verdict(rejected=["p1"])]) as api:
            data=ow.fast_article(None,None,"mock","id",None,"test",self.product,[],"",2)
        self.assertEqual(api.call_count,2)
        self.assertIn("introduction",data["column_plan"]["rejected"])
        self.assertNotIn("123000",str(api.call_args_list))
        self.assertNotIn("repair_body",data)
        text=str(data["content"]).casefold()
        for bad in ["5 w","trắng ấm","vỏ ngoài","chống chói","123000"]:
            self.assertNotIn(bad,text)
        for good in ["6 w","trắng","nhựa abs","đèn bàn led 2 dùng nhựa gì?"]:
            self.assertIn(good,text)

    def test_angles_and_review(self):
        fields = cw.brief_fields(self.product,public_data(self.product))
        self.assertNotEqual(cw.direction(fields,0),cw.direction(fields,1))
        self.assertNotIn("đèn",cw.direction({"Dung tích":"1 L"},0))
        base=cw.compose(public_data(self.product),fields,self.plan)
        draft=cw.Draft(introduction="Đèn bàn LED 2 có ánh sáng trắng.",
                       short_description=base["short_description"],meta_description=base["meta_description"],
                       sections=[cw.Passage(heading="Đèn bàn LED 2",text=t) for t in
                                 ("Đèn bàn LED 2 có chân kim loại.","Đèn bàn LED 2 dùng 12 V.","Đèn bàn LED 2 có nhựa ABS.")],
                       review_reason="")
        blocked=cw.integrate(base,draft,"Đèn bàn LED 2 6 W Nhựa ABS Trắng",["chân kim loại"])
        self.assertEqual(blocked,["p0","p1"])
        self.assertNotIn("kim loại",str(base))
        self.assertNotIn("12 V",str(base))

    def test_lighting_snippets(self):
        for i in (1,2):
            name=f"Đèn bàn LED {i}"
            fields={"Công suất":f"{i+4} W","Ánh sáng":"Trắng ấm" if i==1 else "Trắng","Vật liệu":"Nhựa ABS"}
            base={"focus_keyword":name}
            draft=cw.lighting_copy(base,fields,i-1)
            self.assertEqual(len(draft),3)
            self.assertIn(name,base["meta_description"])
            self.assertNotIn("{w}",str(draft))
            self.assertNotIn(f"{7-i} W",str(base))
            self.assertTrue(all(name in t["text"] for t in draft))
            self.assertIsNone(cw.lighting_copy({"focus_keyword":"Bộ đồ chơi"},fields,0))

    def test_different_columns(self):
        p=self.product
        p["Dữ liệu cột"]=[dict(label=k,value=v,role="detail") for k,v in
                          [("Kiểu","ABC"),("Màu","Đỏ"),("Tốc độ","32 rpm")]]
        u=public_data(p)
        fields=cw.brief_fields(p,u)
        self.assertEqual(list(fields),["Kiểu","Màu","Tốc độ"])
        result=cw.compose(u,fields,self.plan)
        self.assertNotIn("5 W",str(result))
        self.assertIn("32 rpm",str(result))
        p["Mô tả sản phẩm"]="Có hướng dẫn riêng"
        self.assertFalse(cw.brief_fields(p,public_data(p)))

    def test_unverified_claims(self):
        evidence=Evidence("Đèn bàn 6 W ánh sáng trắng")
        for claim in ["3000 K","500 lm","chống chói","tiết kiệm điện"]:
            self.assertTrue(evidence.issues(claim),claim)
        self.assertFalse(evidence.issues("6 W"))
