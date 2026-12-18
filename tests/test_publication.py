import unittest
from unittest.mock import Mock, patch
from pathlib import Path
import httpx
from auto_upload.catalogue_jobs import Shop,digest
from auto_upload.ui.desktop_worker import Jobs


class PublicationTest(unittest.TestCase):
    def test_short_remote_article_cannot_be_published(self):
        pub=Mock(route="wc/v3/products")
        pub.request.return_value=[dict(sku="A",status="draft",id=7,regular_price="100",
            images=[{"id":12}],description="<h3>Thông tin</h3><h3>Chi tiết</h3>Túi zip")]
        with self.assertRaisesRegex(ValueError,"2/1.000"):
            Shop(pub,Mock()).publish_now("A",7)
        self.assertEqual([call.args[0] for call in pub.request.call_args_list],["GET"])

    def test_approved_product_staged_before_publication(self):
        product={"Mã sản phẩm":"A","Giá quy đổi (VND)":{"Giá bán lẻ đề xuất":100}}
        row=dict(path=Path("a.json"),pid=None,sku="A",price=100,source=digest(product))
        worker=Jobs("Đăng ngay",[],"","","")
        worker.shop=Mock()
        worker.store=Mock()
        worker.store.prices.return_value={}
        worker.store.remote.return_value={"A":(7,"draft","")}
        worker.store.approved.return_value={}
        with patch("auto_upload.ui.desktop_worker.read",return_value=product), patch(
                "auto_upload.ui.desktop_worker.article_for",return_value={"content":{}}), patch(
                "auto_upload.ui.desktop_worker.photo_path") as photo:
            with self.assertRaises(ValueError):
                worker.process(row)
            worker.store.approved.return_value={"a.json":digest({})}
            photo.return_value.is_file.return_value=False
            with self.assertRaises(ValueError):
                worker.process(row)
            worker.shop.draft.assert_not_called()
            worker.shop.publish_now.assert_not_called()
            photo.return_value.is_file.return_value=True
            worker.process(row)
            self.assertEqual([c[0] for c in worker.shop.method_calls],["draft","publish_now"])
            worker.shop.publish_now.assert_called_once_with("A",7,expected_price=100)

    def test_safe_retry_and_server_mismatch(self):
        pub=Mock(route="wc/v3/products")
        shop=Shop(pub,Mock())
        row=dict(sku="A",status="draft",description="<h3>Thông tin sản phẩm</h3><h3>Mục</h3>"+"từ "*1000,id=7,regular_price="100",images=[{"id":12}])
        for change in [dict(status="publish"),dict(id=9),dict(regular_price="99"),dict(images=[])]:
            pub.request.reset_mock()
            pub.request.return_value=[dict(row,**change)]
            with self.assertRaises(ValueError):
                shop.publish_now("A",7,expected_price=100)
            self.assertEqual(pub.request.call_count,1)
        pub.request.reset_mock()
        pub.request.side_effect=[[row],httpx.ReadTimeout("timeout"),[dict(row,status="publish")]]
        shop.publish_now("A",7,expected_price=100)
        self.assertEqual([c.args[0] for c in pub.request.call_args_list],["GET","PUT","GET"])
