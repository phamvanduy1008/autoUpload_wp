import unittest
from unittest.mock import patch, AsyncMock
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image

from auto_upload.projects import Projects,read
from auto_upload.photo_store import upload,status
from auto_upload.content.photo_import import Label,conflicts
from auto_upload.ui.photo_tasks import PhotoTask


class ManagedPhotos(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base=Path(tmp.name)
        self.manager=Projects(base/"state")
        self.project=self.manager.create("A")
        self.path=self.manager.progress_path(self.project)
        self.folder=base/"Source"
        self.folder.mkdir()
        for i,color in enumerate(["red","blue","green"]):
            Image.new("RGB",(40,30),color).save(self.folder/f"{i}.png")

    def test_copy_and_append(self):
        duplicate=self.folder/"dup.png"
        duplicate.write_bytes((self.folder/"0.png").read_bytes())
        (self.folder/"broken.png").write_bytes(b"broken")
        added,skipped,errors=upload(self.manager,self.project,[self.folder])
        self.assertEqual((len(added),len(skipped),len(errors)),(3,1,1))
        old=self.manager.progress(self.project)["files"]
        self.folder.rename(self.folder.with_name("Elsewhere"))
        self.folder.mkdir()
        Image.new("RGB",(40,30),"pink").save(self.folder/"1.png")
        upload(self.manager,self.project,[self.folder])
        files=self.manager.progress(self.project,scan=True)["files"]
        self.assertEqual(len(files),4)
        for n,e in old.items():
            self.assertEqual(e,files[n])
            self.assertTrue(self.manager.paths(self.project,n,e)[0].is_file())

    def test_angles_and_conflicts(self):
        upload(self.manager,self.project,[self.folder],group=True)
        entries=self.manager.progress(self.project)["files"]
        self.assertEqual(len(entries),1)
        n,e=next(iter(entries.items()))
        self.assertEqual(len(self.manager.paths(self.project,n,e)),3)
        l=Label(name="Đèn LED",code="",uncertainty="",facts=["5W","0,8 l"])
        self.assertTrue(conflicts(l,"Công suất 10 W"))
        self.assertFalse(conflicts(l,"800ml"))

    @patch("auto_upload.catalogue_jobs.secret",return_value="fake")
    @patch("google.genai.Client")
    @patch("auto_upload.ui.photo_tasks.research")
    def test_order_retry_and_resume(self,call,client,secret):
        client.return_value.aio.aclose=AsyncMock()
        names,_,_=upload(self.manager,self.project,[self.folder])
        def run(selected):
            task=PhotoTask(self.manager,self.project,names=selected,config=("fake",""))
            task.run()
            self.assertFalse(task.error)
            return read(self.path)["files"]
        label=dict(name="Test",code="",uncertainty="",facts=["5 W"])
        ok=dict(label=label,sources=[dict(text="5 W",links=[])],warning="")
        call.side_effect=[ok,dict(ok,warning="429",search_error=True),ValueError("Error")]
        files=run(names)
        self.assertEqual([status(files[n]) for n in names],["Đã nhận diện","Đã nhận diện","Lỗi xử lý"])
        self.assertTrue(files[names[1]]["sku"].startswith("IMG-"))
        self.assertTrue(files[names[1]]["record"])
        self.assertFalse(files[names[1]]["error"])
        call.side_effect=[ok,ok]
        files=run(names)
        self.assertEqual(call.call_count,5)
        self.assertEqual(call.call_args_list[3].kwargs["cached"],label)
        self.assertIsNone(call.call_args_list[4].kwargs["cached"])
        task=PhotoTask(self.manager,self.project,names=names,config=("fake",""),force=True)
        def stop_after_first(*args,**kw):
            task.stop.set()
            return ok
        call.side_effect=stop_after_first
        task.run()
        self.assertEqual(read(self.path.parent/"research"/"queue.json")["position"],1)
