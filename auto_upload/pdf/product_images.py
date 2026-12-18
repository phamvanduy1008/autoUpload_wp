"""Product PNGs from the image column of the catalogue."""
from pathlib import Path
import os
import tempfile
from PIL import Image
from auto_upload.pdf.detect import pdf, vector


def product_path(row_path):
    path = Path(row_path)
    return path.with_name(path.stem+"_img.png")


class ImagePage:
    def __init__(self, page):
        self.page = page
        self.images = page.get_image_info(xrefs=True)
        self.masks = {item[0]:item[1] for item in page.get_images()}
        self.lines = [s for s in vector(page) if s.width<1.5 and s.height>2]
        self.words = page.get_text("words")

    def region(self, box, columns, cells, idx=None):
        # The sample uses STT / category / SKU / photo. Prefer explicit header.
        if idx is None:
            idx = next((i for i,(a,b) in enumerate(zip(columns,columns[1:]))
                    if any(a<(w[0]+w[2])/2<b and w[4].casefold() in ("ảnh","image")
                           and w[3]<box[1] and any(abs(v[1]-w[1])<15 and
                           v[4].casefold() in ("mã","sku","stt") for v in self.words)
                           for w in self.words)),3)
        if len(columns)<=idx+1:
            raise ValueError("NO_IMAGE_COLUMN")
        for cell in cells:
            if cell["column"]==idx:
                return cell["box"]
        left,top,bottom = columns[idx],box[1],box[3]
        # Short decorative paths inside photos can appear as extra columns.
        def strength(x):
            return sum(max(0,min(bottom,s.y1)-max(top,s.y0)) for s in self.lines
                       if abs(s.x0-x)<1.5)
        right = columns[idx+1]
        if strength(left)>.8*(bottom-top):
            right = next((x for x in columns[idx+1:] if strength(x)>.8*(bottom-top)),right)
        return [left,top,right,bottom]

    def extract(self, box, columns, cells, idx=None):
        a,t,b,z = self.region(box,columns,cells,idx)
        hits = [i for i in self.images if a<(i["bbox"][0]+i["bbox"][2])/2<b
                and t<(i["bbox"][1]+i["bbox"][3])/2<z
                and pdf.Rect(i["bbox"]).get_area() < (b-a)*(z-t)*1.5]
        cell = pdf.Rect(a+.5,t+.5,b-.5,z-.5)
        method = "cell"
        clip = cell
        pix = None
        if not hits and any(a<(w[0]+w[2])/2<b and t<(w[1]+w[3])/2<z for w in self.words):
            raise ValueError("NO_PRODUCT_IMAGE")
        if hits:
            bounds = pdf.Rect(hits[0]["bbox"])
            for hit in hits[1:]:
                bounds |= pdf.Rect(hit["bbox"])
            clip = bounds & cell
            method = "render"
            i = hits[0]
            w,skew,tilt,h,_,_ = i["transform"]
            if (len(hits)==1 and i["xref"] and not self.masks.get(i["xref"])
                    and w>0 and h>0 and not skew and not tilt
                    and pdf.Rect(a-.2,t-.2,b+.2,z+.2).contains(bounds)):
                raw = pdf.Pixmap(self.page.parent,i["xref"])
                if raw.colorspace and not raw.alpha and raw.colorspace.n in (1,3):
                    pix = raw
                    clip = bounds
                    method = "embedded"
        if pix is None:
            pix = self.page.get_pixmap(clip=clip,dpi=300,alpha=False)
        if pix.width<3 or pix.height<3:
            raise ValueError("EMPTY_IMAGE")
        image = Image.frombytes("L" if pix.n==1 else "RGB",(pix.width,pix.height),pix.samples)
        lo,hi = image.convert("L").getextrema()
        if hi-lo<3:
            raise ValueError("BLANK_IMAGE")
        return image,dict(method=method,box=list(clip),count=len(hits),size=image.size,
                          xrefs=[h["xref"] for h in hits])

    def save(self,box,columns,cells,target,idx=None):
        image,info = self.extract(box,columns,cells,idx)
        target.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix=".tmp") as f:
            temp = Path(f.name)
        try:
            image.save(temp,format="PNG")
            os.replace(temp,target)
        finally:
            temp.unlink(missing_ok=True)
        return info

