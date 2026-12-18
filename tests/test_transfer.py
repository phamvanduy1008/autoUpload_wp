import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from auto_upload.automation import records, sidecar, digest, read
from auto_upload.catalogue_jobs import Registry,article_for
from auto_upload.content.photo_import import images,save_photo
from auto_upload.content.gemini_content import validate
from auto_upload.pdf.product_json import write_record
from auto_upload.photo_store import upload
from auto_upload.projects import Projects
from auto_upload.transfer import export_zip,import_zip,inspect_zip
from tests.test_automation import full_example


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=Projects(self.base/"sender"/"automation_data")
        self.dst=Projects(self.base/"receiver"/"automation_data")
        self.project=self.src.create("Ảnh gốc")
        self.root=Path(self.project["index"]).parent
        self.bundle=self.base/"demo.zip"
        self.site="https://test.example"
        with patch("auto_upload.catalogue_jobs.HOME",self.base):
            self.sender=Registry(self.site,self.base/"sender.db")
            self.receiver=Registry("",self.base/"receiver.db")
        self.addCleanup(self.sender.close)
        self.addCleanup(self.receiver.close)
        pic=self.base/"test.png"
        Image.new("RGB",(12,15),"blue").save(pic)
        upload(self.src,self.project,[pic])
        data=self.src.progress(self.project)["files"][pic.name]
        index=save_photo(self.root,images([pic]),"Hộp","abc","Hộp có nắp","1000",{},[],
                         dict(file=pic.name,sha256=data["sha256"]))
        self.record,p=next(records(index,None))
        p["Đơn giá sỉ"]="PRIVATE123"
        p["Tiêu đề bảng"]="Giá sỉ"
        p["Giá quy đổi (VND)"]["Đơn giá sỉ"]=110
        write_record(self.record,p)
        article=dict(model="demo",content=validate(json.dumps(full_example())),source=digest(p))
        write_record(sidecar(self.record),article)
        self.sender.approve(self.record,article)
        self.sender.remember(dict(sku="abc",id=11,status="publish",permalink=self.site+"/item/"))
        (self.root/".env").write_text("DO_NOT_EXPORT")
        (self.root/"channels.json").write_text("DO_NOT_EXPORT")

    def test_portable(self):
        export_zip(self.src,self.project,self.sender,self.bundle)
        with ZipFile(self.bundle) as z:
            text=z.read("manifest.json").decode()
            for secret in ("PRIVATE123","giá sỉ","DO_NOT_EXPORT",self.site,str(self.base)):
                self.assertNotIn(secret,text)
            self.assertTrue(all(n=="manifest.json" or n.startswith("files/") for n in z.namelist()))
        project,stats=import_zip(self.dst,self.receiver,self.bundle,"Khách")
        self.assertEqual(stats,dict(products=1,photos=1,articles=1,approved=1,links=0))
        record,p=next(records(Path(project["index"]),None))
        self.assertEqual(self.receiver.approved()[str(record)],digest(article_for(record,p)["content"]))
        self.assertEqual(p["Giá quy đổi (VND)"],{"Giá bán lẻ đề xuất":1000})
        data=self.dst.progress(project,scan=True)["files"]["test.png"]
        self.assertFalse(data["missing"])
        self.assertEqual(data["record"],record.name)
        with self.assertRaises(ValueError):import_zip(self.dst,self.receiver,self.bundle,"Khách")
        self.assertTrue(record.exists())

    def test_options_and_sites(self):
        export_zip(self.src,self.project,self.sender,self.bundle,articles=False,history=True)
        self.assertEqual(inspect_zip(self.bundle)["approved"],0)
        self.receiver.site="https://other.example"
        with self.assertRaises(ValueError):import_zip(self.dst,self.receiver,self.bundle,"A",history=True)
        self.receiver.site=self.site
        _,counts=import_zip(self.dst,self.receiver,self.bundle,"B",history=True)
        self.assertEqual(counts["articles"],0)
        self.assertEqual(self.receiver.remote()["abc"][0],11)
        self.assertEqual(self.receiver.product_links()[0][-1],self.site+"/item/")
        self.receiver.remember(dict(sku="abc",id=42,status="draft"))
        import_zip(self.dst,self.receiver,self.bundle,"C",history=True)
        self.assertEqual(self.receiver.remote()["abc"][0],42)

    def test_broken_bundle_and_traversal(self):
        export_zip(self.src,self.project,self.sender,self.bundle)
        with ZipFile(self.bundle) as z:
            files={k:z.read(k) for k in z.namelist()}
        for name in ("../unsafe",next(k for k in files if k.startswith("files/"))):
            with ZipFile(self.bundle,"w") as z:
                for key,raw in {**files,name:b"broken"}.items():z.writestr(key,raw)
            with self.assertRaises(ValueError):import_zip(self.dst,self.receiver,self.bundle,"Bad")
            self.assertFalse((self.dst.output/"Bad").exists())
            self.assertFalse(self.receiver.approved())
            self.assertFalse(self.dst.entries)

    def test_approvals_optional_and_rollback(self):
        export_zip(self.src,self.project,self.sender,self.bundle)
        with patch.object(self.dst,"register",side_effect=OSError("write failed")):
            with self.assertRaises(OSError):import_zip(self.dst,self.receiver,self.bundle,"Bad")
        self.assertFalse((self.dst.output/"Bad").exists())
        self.assertFalse(self.receiver.approved())
        _,stats=import_zip(self.dst,self.receiver,self.bundle,"B",approvals=False)
        self.assertEqual((stats["approved"],stats["articles"]),(0,1))
        self.assertFalse(self.receiver.approved())

    def test_pdf_privacy(self):
        project=self.src.create("Giá","pdf")
        root=Path(project["index"]).parent
        pdf=Path("docs/examples/den-led.pdf")
        (root/"source.pdf").write_bytes(pdf.read_bytes())
        with self.assertRaises(ValueError):
            export_zip(self.src,project,self.sender,self.bundle,pdf=True)
        export_zip(self.src,project,self.sender,self.bundle,pdf=True,wholesale=True)
        restored,_=import_zip(self.dst,self.receiver,self.bundle,"D")
        self.assertEqual((Path(restored["index"]).parent/"original.pdf").read_bytes(),pdf.read_bytes())
