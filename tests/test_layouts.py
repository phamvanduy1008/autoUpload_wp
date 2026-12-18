from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,Mock

from PIL import Image
from auto_upload.pdf.engine import pdf,run,folder
from auto_upload.pdf import layouts
from auto_upload.content import template_prompt as prompts
from auto_upload.content.gemini_content import prepare,public_data
from auto_upload.pdf.product_json import write_record


def sample(path,headers):
    with pdf.open() as doc:
        for n in range(2):
            width=110
            page=doc.new_page(width=width*len(headers)+20,height=180)
            rows=[headers] if n==0 else []
            rows.append(["Lamp "+str(n),"","LED",f"B-0{n}","PRIVATE",str(n+7),"95000","5 W"][:len(headers)])
            for i in range(len(headers)+1):
                page.draw_line((10+i*width,10),(10+i*width,10+len(rows)*55))
            for j in range(len(rows)+1):
                page.draw_line((10,10+55*j),(10+len(headers)*width,10+55*j))
            for j,row in enumerate(rows):
                for i,text in enumerate(row):
                    if text:
                        page.insert_text((15+i*width,40+55*j),text,fontsize=10)
                    elif i==1:
                        img=Image.new("RGB",(28,28),"green" if n else "red")
                        img.putpixel((1,1),(255,255,255))
                        buf=BytesIO()
                        img.save(buf,format="PNG")
                        page.insert_image((134,20+55*j,162,48+55*j),stream=buf.getvalue())
        doc.save(path)


class LayoutTest(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        for module in (layouts,prompts):
            p=patch.object(module,"HOME",self.home)
            p.start()
            self.addCleanup(p.stop)

    def test_columns_and_prompt(self):
        path=self.home/"lamps.pdf"
        labels=["Product name","Photo","Lamp type","Code","Wholesale","STT","Retail price","Power"]
        sample(path,labels)
        with pdf.open(path) as doc:
            header,example=layouts.preview(doc)
        self.assertEqual(example[3],"B-00")
        self.assertEqual(header["roles"][2],"local")
        header["roles"][2]=header["roles"][7]="detail"
        write_record(layouts.mapping_path(labels),header)
        run(path)
        root=folder(path)
        records=json.loads((root/"metadata.json").read_text("utf8"))
        self.assertEqual([r["sku"] for r in records],["B-00","B-01"])
        self.assertEqual([r["stt"] for r in records],[7,8])
        docs=[]
        for i,row in enumerate(records):
            self.assertEqual(row["image_status"],"done",row)
            with Image.open(root/row["image_path"]) as im:
                self.assertEqual(im.getpixel((0,0)),(0,128,0) if i else (255,0,0))
            record=root/row["json_path"]
            p=json.loads(record.read_text("utf8"))
            docs.append(p)
            self.assertEqual(p["Tên sản phẩm"],"Lamp "+str(i))
            self.assertEqual(p["Giá quy đổi (VND)"]["Giá bán lẻ đề xuất"],95000)
            self.assertEqual(p["Dữ liệu cột"][4]["value"],"PRIVATE")
            key,parts,_=prepare(record,p,"test",{},True)
            self.assertNotIn("PRIVATE",parts[0].parts[0].text)
            self.assertIn("Power: 5 W",public_data(p)["Mô tả gốc"])
            from auto_upload.content.product_summary import summary
            rendered=summary(public_data(p))
            self.assertIn("5 W",rendered)
            self.assertNotIn("PRIVATE",rendered)
            with self.assertRaises(ValueError):
                prepare(record,p,"test",{},True,True)
        instruction="Nêu loại đèn và công suất có trong bảng."
        with patch("auto_upload.content.optimized_writer.stream",return_value=prompts.Template(prompt=instruction)) as api:
            for p in docs:
                self.assertEqual(prompts.ensure(p,None,None,"mock")["prompt"],instruction)
            api.assert_called_once()
            self.assertNotIn("PRIVATE",str(api.call_args))
            self.assertNotIn("Wholesale",str(api.call_args))
            self.assertNotIn("Lamp 0",str(api.call_args))
        with patch("auto_upload.catalogue_jobs.optimized",side_effect=RuntimeError("stop")) as writer:
            from auto_upload.catalogue_jobs import generate
            with self.assertRaisesRegex(RuntimeError,"stop"):
                generate(record,p,"mock",None,None,True)
            self.assertIn(instruction,writer.call_args.args[8]["default"])
        prompts.save_template(p,"Viết rõ loại nguồn sáng và các giới hạn kỹ thuật.","manual")
        self.assertTrue(list((self.home/"template_prompts/history").glob("*.json")))
        p["Dữ liệu cột"][2]["label"]="Bulb"
        self.assertIsNone(prompts.load(p))

    def test_custom_headers_and_no_image(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from PySide6.QtWidgets import QApplication
        from auto_upload.ui.column_dialog import ColumnDialog
        app=QApplication.instance() or QApplication([])
        labels=["Designation","Sketch","Series","Reference","Cost"]
        path=self.home/"other.pdf"
        sample(path,labels)
        with pdf.open(path) as doc:
            header,example=layouts.preview(doc)
        dlg=ColumnDialog(header,example)
        self.assertFalse(dlg.boxes[4].isEnabled())
        for i,role in ((0,"name"),(3,"sku")):
            box=dlg.boxes[i]
            box.setCurrentIndex(box.findData(role))
        dlg.confirm()
        self.assertTrue(dlg.result())
        run(path)
        meta=json.loads((folder(path)/"metadata.json").read_text("utf8"))
        self.assertEqual([r["sku"] for r in meta],["B-00","B-01"])
        self.assertTrue(all(r["image_status"]=="skipped" and r["stt"] is None for r in meta))
        self.assertEqual(len({r["path"] for r in meta}),2)
        app.processEvents()

    def test_custom_claims(self):
        from auto_upload.content.fact_guard import Evidence
        evidence=Evidence("Đèn bàn LED 5 W, vật liệu nhựa ABS, ánh sáng trắng")
        self.assertFalse(evidence.issues("Đèn bàn LED 5 W, nhựa ABS"))
        for text in ("nhựa ABS bền bỉ","luồng ánh sáng đơn sắc","nguồn sáng ổn định","công suất 6 W","Toàn bộ phần thân làm từ nhựa ABS","vỏ ngoài bằng nhựa ABS"):
            self.assertTrue(evidence.issues(text))

    def test_private(self):
        for key in ("Giá sỉ","Chiết khấu","Đơn giá nhập","Giá nội bộ","Thưởng doanh số","Wholesale"):
            with self.assertRaises(ValueError):
                layouts.validate_roles(["Code","Name",key],["sku","name","detail"])
