import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import httpx
from auto_upload.pdf.description_fields import extract_details
from auto_upload.content.gemini_content import Content, prepare, result
from auto_upload.publishing.wordpress_client import Publisher
from auto_upload.content.seo_checks import audit


def example():
    data = {field: "" for field in Content.model_fields}
    parts = ["<h3>Thông tin sản phẩm</h3><p>{{IMAGE_1}}</p><p>Hộp thực phẩm</p>"]
    for n in range(1,7):
        parts.append(f"<h3>Mục {n}</h3><p>Thông tin sản phẩm.</p>")
        if n==2:
            parts.append("<p>{{IMAGE_2}}</p>")
        if n==6:
            parts.append("<p>{{IMAGE_3}}</p><p>Tổng kết.</p>")
    return dict(data,title="Hộp thực phẩm",slug="hop-thuc-pham",
                focus_keyword="Hộp thực phẩm",seo_title="Hộp thực phẩm Nakaya 800ml",
                image_alt="Hộp thực phẩm có tay cầm",meta_description="Hộp thực phẩm Nakaya",
                short_description="Hộp thực phẩm Nakaya 800ml",
                content_html="".join(parts)+"<script>bad()</script>",
                keywords=[f"Từ khóa {n}" for n in range(10)],requires_review=False)


def full_example():
    data=example()
    data["content_html"]=data["content_html"].replace("Thông tin sản phẩm.</p>", "Thông tin sản phẩm. "*43+"</p>")
    return data


class AutomationTests(unittest.TestCase):
    def test_rewrite_limit_and_feedback(self):
        from auto_upload.automation import generate_article
        from unittest.mock import Mock
        client = Mock()
        client.models.generate_content.return_value = SimpleNamespace(
            text=json.dumps(example()), usage_metadata=SimpleNamespace(prompt_token_count=8))
        product = {"Tên sản phẩm":"Hộp","Mã sản phẩm":"ABC","Ảnh":"sample.png"}
        key,parts,config = prepare(Path("0001.json"),product,"test",{},False)
        draft = generate_article(client,Mock(),"test",key,parts,config,"1",product)
        self.assertEqual(client.models.generate_content.call_count,3)
        self.assertEqual(draft["usage"]["input"],24)
        self.assertTrue(draft["content"]["requires_review"])
        feedback = client.models.generate_content.call_args.kwargs["contents"][0].parts[-1].text
        self.assertIn("kiểm tra dữ liệu nguồn",feedback)

    def test_yoast_product(self):
        product = {"Tên sản phẩm":"Hộp","Mã sản phẩm":"4955959149408","Ảnh":"0001_img.png"}
        publisher = Publisher({"url":"https://example.org","user":"test","mode":"woo",
                               "rpm":100000},"","",":memory:",httpx.MockTransport(
                               lambda req:httpx.Response(200,json={"meta_data":[],"slug":"hop-thuc-pham"})))
        try:
            payload = publisher.publish(Path("0001.json"),product,example())
            self.assertEqual(payload["slug"],"hop-thuc-pham")
            self.assertNotIn("global_unique_id",payload)
            product["GTIN"]="4006381333931"
            payload = publisher.publish(Path("0001.json"),product,example())
            self.assertEqual(payload["global_unique_id"],product["GTIN"])
            meta = {m["key"]:m["value"] for m in payload["meta_data"]}
            self.assertEqual(meta["_yoast_wpseo_focuskw"],"Hộp thực phẩm")
            self.assertEqual(len(publisher.verify_seo({"id":1},payload)["yoast_check"]["unverified"]),3)
            checks = audit(product,example())["checks"]
            self.assertEqual(len(checks),19)
            self.assertTrue(checks["Từ khóa trong slug"])
            self.assertFalse(checks["Mô tả ngắn"])
        finally:
            publisher.close()

    def test_description_and_gemini_boundary(self):
        description = "- Dung tích: 800ml - Kích thước: 153x100x90mm\n- Chất liệu: PP\n- Công dụng/HDSD: Đựng thực phẩm"
        details = extract_details(description)
        self.assertEqual(details["Dung tích"],["800ml"])
        self.assertEqual(details["Công dụng và hướng dẫn sử dụng"],["Đựng thực phẩm"])
        product = {"Mô tả sản phẩm":description+"\nGiá sỉ: 31,500","Thông tin từ mô tả":details,
                   "Đơn giá sỉ":"31,500"}
        key,parts,config = prepare(Path("0001.json"),product,"test",{"version":"1"},False)
        self.assertNotIn("31,500",parts[0].parts[0].text)
        self.assertEqual(config.response_mime_type,"application/json")
        self.assertIn("89 Khâm Thiên",config.system_instruction)
        self.assertNotEqual(key,prepare(Path("0001.json"),product,"test",{"version":"2"},False)[0])
        response = SimpleNamespace(text=json.dumps(example()),usage_metadata=SimpleNamespace(prompt_token_count=5))
        data = result(response,"test",key,"1","direct")
        self.assertNotIn("bad()",data["content"]["content_html"])
        self.assertTrue(data["content"]["requires_review"])
        self.assertIn("kiểm tra dữ liệu nguồn",data["content"]["review_reason"])
        self.assertEqual(len(data["content"]["keywords_csv"].split(", ")),10)
        self.assertEqual(data["usage"]["input"],5)

    def test_reconcile_wordpress_and_woocommerce(self):
        for mode in ("wp","woo"):
            with self.subTest(mode=mode), TemporaryDirectory() as temp:
                created = []
                remote = []
                def handler(request):
                    if "/media" in request.url.path:
                        return httpx.Response(200,json=[{"id":4,"source_url":"https://example.org/photo.png"}])
                    if request.url.path.endswith("/tags"):
                        return httpx.Response(200,json=[{"id":8}])
                    if request.url.path.endswith("/categories/42"):
                        return httpx.Response(200,json={"id":42})
                    if request.method=="GET":
                        body = remote[0] if request.url.path.endswith("/1") else remote
                        return httpx.Response(200,json=body)
                    payload = json.loads(request.content)
                    created.append(payload)
                    remote.append({"id":1,"status":"draft","link":"https://example.org/?p=1"})
                    raise httpx.ReadTimeout("response lost",request=request)
                config = {"url":"https://example.org","user":"tester","mode":mode,"rpm":100000}
                product = {"Tên sản phẩm":"Hộp","Mã sản phẩm":"0000123",
                           "Giá quy đổi (VND)":{"Giá bán lẻ đề xuất":45000},"Đơn giá sỉ":"31,500",
                           "Ảnh":"0001_img.png"}
                path = Path(temp)/"0001.json"
                path.with_name("0001_img.png").write_bytes(b"mock image bytes")
                db = Path(temp)/"wp.sqlite"
                def connect():
                    return Publisher(config,"test","test",db,httpx.MockTransport(handler))
                p = connect()
                try:
                    with self.assertRaises(httpx.ReadTimeout):
                        p.publish(path,product,full_example(),preview=False,category_id=42 if mode=="woo" else None)
                finally:
                    p.close()
                p = connect()
                try:
                    self.assertEqual(p.publish(path,product,full_example(),preview=False)["id"],1)
                finally:
                    p.close()
                self.assertEqual(len(created),1)
                self.assertEqual(created[0]["status"],"draft")
                self.assertNotIn("31,500",json.dumps(created))
                body = created[0]["description" if mode=="woo" else "content"]
                self.assertNotIn("{{IMAGE_",body)
                self.assertEqual(body.count('src="https://example.org/photo.png"'),3)
                self.assertEqual(body.count('THÔNG TIN LIÊN HỆ - TƯ VẤN'),1)
                self.assertLess(body.rindex("<img"),body.index('THÔNG TIN LIÊN HỆ - TƯ VẤN'))
                self.assertTrue(body.rstrip().endswith("tạo dựng niềm tin</strong></span></p>"))
                if mode=="woo":
                    self.assertEqual(created[0]["categories"],[{"id":42}])
                    self.assertEqual(created[0]["regular_price"],"45000")
                    self.assertEqual(created[0]["sku"],"0000123")


if __name__=="__main__":
    unittest.main()

