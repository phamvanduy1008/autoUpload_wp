import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from PySide6.QtWidgets import QApplication
from google.genai import types

from auto_upload.content.photo_import import citations,images,save_photo,research,Label
from auto_upload.content.gemini_content import prepare
from auto_upload.content.batch_rate import BatchRate
from auto_upload.automation import records
from auto_upload.ui.import_pane import PhotoPane


def response():
    return types.GenerateContentResponse.model_validate({"candidates":[{"groundingMetadata":{
        "groundingChunks":[{"web":{"uri":"https://example.org/lamp","title":"Hãng"}},
                           {"web":{"uri":"file:///bad","title":"Bad"}}],
        "groundingSupports":[
            {"segment":{"text":"Công suất 5 W"},"groundingChunkIndices":[0,1]},
            {"segment":{"text":"Chưa xác minh"},"groundingChunkIndices":[1,3]},
            {"segment":{"text":"Giá sỉ 120000"},"groundingChunkIndices":[0]}
        ]}}]})


class PhotoTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.file=self.root/"input.jpg"
        Image.new("RGB",(300,200),"blue").save(self.file)

    def test_search(self):
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        label=Label(name="Đèn",code="ABC",facts=["Đèn bàn"],uncertainty="")
        with patch("auto_upload.content.optimized_writer.stream",return_value=label), \
             patch.object(rate,"request",return_value=[response()]) as api:
            report=research(None,rate,"model","",images([self.file]),"",lambda *args:None)
        self.assertEqual(report["sources"],[{"text":"Công suất 5 W","links":[{"url":"https://example.org/lamp","title":"Hãng"}]}])
        self.assertTrue(all(isinstance(x,str) for x in api.call_args.args[2]))
        self.assertIsNotNone(api.call_args.args[3].tools[0].google_search)
        self.assertFalse(citations(types.GenerateContentResponse()))

    def test_visual_without_text(self):
        from auto_upload.photo_store import status
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        blank=Label(name="",code="",facts=[],uncertainty="")
        visual=blank.model_copy(update={"visual":["Hộp","đỏ","có nắp"],"english_query":"red box"})
        with patch("auto_upload.content.optimized_writer.stream",side_effect=[blank,visual]) as vision, patch.object(rate,"wait"), patch.object(rate,"request",return_value=[types.GenerateContentResponse()]) as api:
            report=research(None,rate,"model","",images([self.file]),"",lambda *a:None)
        self.assertEqual(vision.call_count,2)
        self.assertGreaterEqual(api.call_count,2)
        self.assertEqual(status({"report":report}),"Cần xác nhận")
        self.assertTrue(report["label"]["suggested"])
        self.assertEqual(status({"report":{"label":blank.model_dump()}}),"Chưa nhận diện")

    def test_cached_translated_name_and_timeout(self):
        from auto_upload.photo_store import status,internet
        from auto_upload.content.photo_import import Translation
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        cached=Label(name="Khăn ướt",code="",facts=["10包入"],uncertainty="").model_dump()
        with patch("auto_upload.content.optimized_writer.stream",return_value=Translation(facts=["10 gói"])) as translate, patch.object(rate.models,"run",side_effect=TimeoutError()):
            report=research(None,rate,"model","",[],"",lambda *a:None,cached=cached)
        self.assertEqual(translate.call_count,1)
        self.assertIsInstance(translate.call_args.args[2][0],str)
        self.assertEqual(report["label"]["original_facts"],["10包入"])
        self.assertEqual(report["label"]["facts"],["10 gói"])
        self.assertEqual(status({"report":report}),"Đã nhận diện")
        self.assertEqual(internet({"report":report}),"Timeout")

    def test_conflicting_source(self):
        from auto_upload.photo_store import status
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        label=Label(name="Đèn 9 W",code="ABC123",facts=[],uncertainty="")
        with patch("auto_upload.content.optimized_writer.stream") as vision, patch.object(rate,"wait"), patch.object(rate,"request",return_value=[response()]):
            report=research(None,rate,"model","",[],"",lambda *a:None,cached=label.model_dump())
        vision.assert_not_called()
        self.assertEqual(report["sources"],[])
        self.assertEqual(len(report["conflicts"]),1)
        self.assertEqual(status({"report":report}),"Cần xác nhận")

    def test_name_only_and_duplicate(self):
        import json
        photos=images([self.file])
        def create(folder):
            path=save_photo(folder,photos,"Đèn","","","",{},[])
            return json.loads(path.read_text("utf8"))[0]["sku"]
        code=create(self.root)
        self.assertTrue(code.startswith("IMG-"))
        self.assertEqual(create(self.root/"second"),code)
        with self.assertRaises(ValueError):
            create(self.root)

    def test_feedback_reads_photo_again_and_skips_search(self):
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        previous=Label(name="Nồi",code="",facts=[],uncertainty="").model_dump()
        revision=dict(previous=previous,feedback="Đây là hộp, xem lại nắp",search=False)
        corrected=Label(name="Hộp màu đỏ",code="",facts=[],uncertainty="",suggested=True)
        with patch("auto_upload.content.optimized_writer.stream",return_value=corrected) as vision, patch.object(rate,"request") as search:
            result=research(None,rate,"test","",images([self.file]),"",lambda *a:None,cached=previous,revision=revision)
        parts=vision.call_args.args[2]
        self.assertTrue(parts[0].inline_data.data)
        self.assertIn(revision["feedback"],parts[-1].text)
        self.assertIn("Nồi",parts[-1].text)
        self.assertEqual(result["label"]["name"],"Hộp màu đỏ")
        self.assertFalse(result["queries"])
        search.assert_not_called()

    def test_feedback_search_only_uses_new_label(self):
        rate=BatchRate()
        self.addCleanup(rate.close,None)
        revision=dict(previous={"name":"Nồi"},feedback="Bỏ chữ nồi",search=True)
        corrected=Label(name="Hộp",code="",facts=[],uncertainty="",suggested=True)
        with patch("auto_upload.content.optimized_writer.stream",return_value=corrected), patch.object(rate,"wait"), patch.object(rate,"request",return_value=[types.GenerateContentResponse()]) as request:
            result=research(None,rate,"test","",images([self.file]),"",lambda *a:None,revision=revision)
        self.assertTrue(result["queries"])
        for call in request.call_args_list:
            query=call.args[2][0]
            self.assertIn("Hộp",query)
            self.assertNotIn("nồi",query.lower())

    def test_feedback_preserves_identity_and_manual_notes(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        photo=PhotoPane(lambda:("test",""),self.root)
        photo.load([self.file])
        photo.record=self.root/"test.json"
        photo.sku.setText("MY-ID")
        photo.price.setText("50000")
        photo.notes.setPlainText("Mô tả cũ")
        photo.set_saved(True)
        changed=Label(name="Hộp",code="AI-ID",facts=["Màu đỏ"],uncertainty="")
        photo.stage_revision(dict(label=changed.model_dump(),sources=[],warning=""),True)
        self.assertEqual(photo.sku.text(),"MY-ID")
        self.assertEqual(photo.name.text(),"Hộp")
        self.assertEqual(photo.notes.toPlainText(),"Mô tả cũ")
        self.assertEqual(photo.price.text(),"50000")
        self.assertFalse(photo.save.isEnabled())
        self.assertFalse(photo.record.exists())
        self.assertTrue(photo.dirty())
        photo.close()
        app.processEvents()

    def test_save_and_review(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        app=QApplication.instance() or QApplication([])
        w=PhotoPane(lambda:("model",""),self.root)
        w.load([self.file,self.file])
        saved=[]
        w.saved.connect(saved.append)
        sources=citations(response())+[{"text":"Chưa duyệt","links":[]}]
        w.show_result(dict(label=dict(name="Đèn",code="ABC",facts=["Màu đỏ"],uncertainty=""),
                           sources=sources,warning=""))
        self.assertFalse(w.save.isEnabled())
        w.confirm.click()
        w.checks[0].click()
        self.assertFalse(w.save.isEnabled())
        w.confirm.click()
        w.save.click()
        [(path,p)]=list(records(saved[0],[]))
        self.assertEqual(p["Mô tả sản phẩm"],"Màu đỏ\nCông suất 5 W")
        self.assertTrue((path.parent/p["Ảnh"]).exists())
        self.assertTrue((path.parent/p["Ảnh bổ sung"][0]).exists())
        _,parts,_=prepare(path,p,"model",{},True)
        self.assertEqual(len(parts[0].parts),1)
        self.assertNotIn("Chưa duyệt",parts[0].parts[0].text)
        self.assertNotIn("https://example.org",parts[0].parts[0].text)
        with self.assertRaises(ValueError):
            save_photo(self.root,images([self.file]),"Đèn","ABC","Màu đỏ","",{},[])
        self.assertEqual(len(list(records(saved[0],[]))),1)
        w.close()
        app.processEvents()
