import json
import tempfile
import unittest
from PIL import Image
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from auto_upload.pdf.engine import pdf,run,folder,connect
from auto_upload.pdf.detect import detect


def draw(p, ids, top=True, bottom=True):
    xs = [10,50,110,210,p.rect.width-10]
    y = 20
    for i,n in enumerate(ids):
        if i or top:
            p.draw_line((xs[0],y),(xs[-1],y))
        for x,t in zip(xs,[str(n),"CAT",f"SKU-{n}","Text"]):
            p.insert_text((x+8,y+23),t)
        y += 38+i*5
    if bottom:
        p.draw_line((xs[0],y),(xs[-1],y))
    for x in xs:
        p.draw_line((x,20),(x,y))


class Tests(unittest.TestCase):
    def test_product_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"photos.pdf"
            with pdf.open() as doc:
                p = doc.new_page(width=400,height=200)
                draw(p,[1,3])
                for y,color in [(25,"red"),(64,"green")]:
                    buf = BytesIO()
                    photo = Image.new("RGB",(24,24),color)
                    photo.putpixel((1,1),(255,255,255))
                    photo.save(buf,format="PNG")
                    p.insert_image((260,y,284,y+24),stream=buf.getvalue())
                doc.save(src)
            run(src)
            root = folder(src)
            rows = json.loads((root/"metadata.json").read_text("utf8"))
            row = root/rows[0]["path"]
            first,other = [root/r["image_path"] for r in rows]
            self.assertEqual(first.name,"0001_img.png")
            self.assertEqual(other.name,"0003_img.png")
            stamps = [p.stat().st_mtime_ns for p in (row,other)]
            first.unlink()
            run(src,"images")
            with Image.open(first) as restored:
                self.assertEqual(restored.getpixel((5,5)),(255,0,0))
            self.assertEqual(stamps,[p.stat().st_mtime_ns for p in (row,other)])

    def test_scanned_grid(self):
        doc = pdf.open()
        p = doc.new_page(width=400,height=200)
        draw(p,[1,3])
        image = p.get_pixmap(dpi=200).tobytes()
        q = doc.new_page(width=400,height=200)
        q.insert_image(q.rect,stream=image)
        rows,_ = detect(q)
        self.assertEqual([r["method"] for r in rows],["opencv","opencv"])
        self.assertEqual([r["stt"] for r in rows],[1,3])

    def test_progress(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/"test.pdf"
            with pdf.open() as doc:
                draw(doc.new_page(width=400,height=200),[1,3,3],bottom=False)
                draw(doc.new_page(width=600,height=300),[4],top=False)
                doc.save(src)
            root = folder(src)
            with patch("auto_upload.pdf.detect.ocr",side_effect=AssertionError):
                run(src)
            def read():
                return json.loads((root/"metadata.json").read_text("utf8"))
            rows = read()
            self.assertEqual(len(rows),4)
            self.assertIn("POSSIBLE_SPLIT",rows[-1]["flags"])
            self.assertIn("duplicates",rows[2]["path"])
            report = json.loads((root/"report.json").read_text("utf8"))
            self.assertEqual(next(iter(report["groups"].values()))["missing_ranges"],[[2,2]])
            first = root/rows[0]["path"]
            other = root/rows[1]["path"]
            stamp = first.stat().st_mtime_ns
            other.unlink()
            run(src)
            self.assertTrue(other.exists())
            self.assertEqual(stamp,first.stat().st_mtime_ns)
            db = connect(root)
            with db:
                db.execute("UPDATE rows SET status='error' WHERE id=2")
            db.close()
            run(src,"retry")
            self.assertEqual(read()[1]["status"],"done")
            self.assertEqual(stamp,first.stat().st_mtime_ns)


if __name__=="__main__":
    unittest.main()

