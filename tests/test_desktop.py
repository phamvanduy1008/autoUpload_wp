import unittest
from datetime import datetime,time,timedelta
from tempfile import TemporaryDirectory
from pathlib import Path
import httpx
import json

from auto_upload.catalogue_jobs import Registry,Shop,slots,now,VN,utc_string,Publisher,digest,sidecar
from tests.test_automation import full_example as example


class DesktopTests(unittest.TestCase):
    def test_worker(self):
        from unittest.mock import patch
        import auto_upload.ui.desktop_worker as dw
        self.remote=[dict(id=77,sku='003',type='product',status='draft',name='Example',description=example()['content_html'])]
        row=dict(pid=77,sku='003',when=self.when,remote='draft',due='')
        def create(site,user):
            return Publisher(dict(mode="woo",user=user,url=site,rpm=999999),"","",":memory:",
                             httpx.MockTransport(self.reply))
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"worker.sqlite"
            with patch.object(dw,"publisher",create),patch.object(dw,"Registry",lambda site:Registry(site,db)):
                worker=dw.Jobs("Hẹn giờ",[row],self.site,"test","test")
                worker.start()
                self.assertTrue(worker.wait(10000))
                self.assertEqual((worker.done,worker.failures),(1,0))
                self.assertEqual(worker.completed_skus,["003"])
                reg=Registry(self.site,db)
                try:self.assertEqual(reg.remote()["003"][1],"future")
                finally:reg.close()

    def setUp(self):
        self.site="https://example.org"
        self.reg=Registry(self.site,":memory:")
        self.addCleanup(self.reg.close)
        self.calls=[]
        self.remote=[]
        self.lost=False
        self.pub=Publisher(dict(mode="woo",user="test",url=self.site,rpm=999999),"","",":memory:",
                           httpx.MockTransport(self.reply))
        self.addCleanup(self.pub.close)
        self.shop=Shop(self.pub,self.reg)
        self.when=(now()+timedelta(days=2)).replace(second=0,microsecond=0)

    def reply(self,req):
        path=req.url.path
        self.calls.append((req.method,path))
        if path.endswith("/media"):
            body=[dict(id=11,source_url=self.site+"/photo.png")]
        elif path.endswith("/tags"):
            body=[dict(id=1)]
        elif path.endswith("/products"):
            if req.method=="GET":
                body=self.remote
            else:
                item=json.loads(req.content)
                self.assertEqual(item["status"],"draft")
                body=dict(item,id=77,type="product",date_gmt=utc_string(now()))
                self.remote.append(body)
        else:
            body=self.remote[0]
            if req.method=="PUT":
                self.assertEqual(path,"/wp-json/wc/v3/products/77")
                self.assertEqual(json.loads(req.content),{"status":"publish"})
                body.update(status="publish",permalink=self.site+"/san-pham/hop/")
            if req.method=="POST":
                self.assertEqual(path,"/wp-json/wp/v2/product/77")
                change=json.loads(req.content)
                self.assertEqual(set(change),{"status","date_gmt"})
                self.assertIn(change["status"],("draft","future"))
                body.update(change)
                if self.lost:raise httpx.ReadTimeout("lost",request=req)
        return httpx.Response(200,json=body)

    def test_plan(self):
        monday=datetime(2030,1,7,8,tzinfo=VN)
        self.assertEqual(utc_string(monday),"2030-01-07T01:00:00")
        plan=slots(5,monday,time(9),30,2,{0,2})
        self.assertEqual([(x.day,x.minute) for x in plan],[(7,0),(7,30),(9,0),(9,30),(14,0)])
        self.assertEqual(slots(2,monday,time(9),30,3,{0},[time(17),time(8)])[1].hour,17)
        with self.assertRaises(ValueError):slots(2,monday,time(9),30,3,set())
        with self.assertRaises(ValueError):slots(2,monday,time(9),30,3,{0},[time(8)]*2)

    def test_draft_schedule_move_cancel_and_resume(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.json"
            (path.parent/"a.png").write_bytes(b"image")
            product={"Tên sản phẩm":"Hộp","Mã sản phẩm":"003","Ảnh":"a.png",
                     "Giá quy đổi (VND)":{"Giá bán lẻ đề xuất":45000}}
            sidecar(path).write_text(json.dumps(dict(source=digest(product),content=example())))
            self.shop.draft(path,product)
            with self.assertRaises(ValueError):self.shop.draft(path,product)
            self.assertEqual(len(self.remote),1)
            self.assertEqual(self.remote[0]["regular_price"],"45000")
            self.lost=True
            self.shop.schedule("003",77,self.when,"draft")
            self.assertEqual(self.reg.remote()["003"],(77,"future",self.when.isoformat()))
            self.assertEqual(self.calls.count(("POST","/wp-json/wp/v2/product/77")),1)
            self.lost=False
            self.shop.schedule("003",77,self.when+timedelta(hours=1),"future",self.when.isoformat())
            with self.assertRaises(ValueError):self.shop.schedule("003",77,None,"future",self.when.isoformat())
            self.shop.schedule("003",77,None,"future")
            self.assertEqual(self.reg.remote()["003"],(77,"draft",""))

    def test_publish_local_approved_through_mock_transport(self):
        from auto_upload.ui.desktop_worker import Jobs
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"test.json"
            (path.parent/"a.png").write_bytes(b"image")
            product={"Tên sản phẩm":"Hộp","Mã sản phẩm":"003","Ảnh":"a.png",
                     "Giá quy đổi (VND)":{"Giá bán lẻ đề xuất":45000}}
            path.write_text(json.dumps(product),"utf8")
            article=dict(source=digest(product),content=example())
            sidecar(path).write_text(json.dumps(article),"utf8")
            self.reg.approve(path,article)
            worker=Jobs("Đăng ngay",[],self.site,"test","test")
            worker.shop=self.shop
            worker.store=self.reg
            row=dict(pid=None,path=path,source=digest(product),sku="003",price=45000)
            worker.process(row)
            self.assertEqual(self.reg.remote()["003"],(77,"publish",""))
            self.assertEqual(self.reg.product_links()[0][-1],self.site+"/san-pham/hop/")
            with self.assertRaises(ValueError):
                worker.process(row)
            self.assertEqual(self.calls.count(("POST","/wp-json/wc/v3/products")),1)
            self.assertEqual(self.calls.count(("PUT","/wp-json/wc/v3/products/77")),1)

    def test_no_immediate_publish_or_wrong_sku(self):
        self.remote.append(dict(id=77,type="product",sku="003",status="publish"))
        for pid,sku,t in [(77,"003",self.when),(78,"003",self.when),(77,"xyz",self.when),(77,"003",now())]:
            with self.assertRaises(ValueError):self.shop.schedule(sku,pid,t,"draft")
        self.assertFalse(any(m=="POST" for m,p in self.calls))

    def test_persistence(self):
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"desktop.sqlite"
            reg=Registry(self.site,db)
            reg.remember(dict(id=77,sku="003",status="future",date_gmt=utc_string(self.when)))
            reg.close()
            reg=Registry(self.site,db)
            self.assertEqual(reg.remote()["003"],(77,"future",self.when.isoformat()))
            reg.close()

