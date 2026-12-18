"""Verify existing catalogue rows against text in clipped PDF cells."""
import json
import sys
from pathlib import Path
from PIL import Image, ImageChops
from math import floor
from auto_upload.pdf.engine import folder,pdf


def check_cells(page,row,target):
    """Compare every cell interior to its own source region, excluding grid strokes."""
    with Image.open(target) as png:
        image = png.convert("RGB")
    origin = floor(row["box"][0]*300/72)
    cells = {c["column"]:c["box"] for c in row.get("cells",[])}
    cols = row["columns"]
    cache = {}
    for i,(a,b) in enumerate(zip(cols,cols[1:])):
        box = tuple(cells.get(i,row["box"]))
        if box not in cache:
            pix = page.get_pixmap(clip=box,dpi=300)
            cache[box] = Image.frombytes("RGB",(pix.width,pix.height),pix.samples),pix.x
        src,x = cache[box]
        top = (image.height-src.height)//2
        left,right = round(a*300/72)+2,round(b*300/72)-2
        expected = src.crop((left-x,2,right-x,src.height-2))
        actual = image.crop((left-origin,top+2,right-origin,top+src.height-2))
        assert not ImageChops.difference(expected,actual).getbbox(),(row["path"],i)


def check(source):
    root = folder(source)
    rows = json.loads((root/"metadata.json").read_text("utf8"))
    assert len(rows)==len({r["path"] for r in rows})
    bad = []
    with pdf.open(source) as doc:
        for p in doc:
            if p.rotation:
                p.set_rotation(0)
            current = [r for r in rows if r["page"]==p.number+1]
            for r in current:
                x,y,u,v = r["box"]
                cols = r["columns"]
                def read(a,b):
                    return "".join(p.get_text(clip=(a,y,b,v)).split())
                stt = read(x,cols[1])
                sku = read(cols[2],cols[3])
                if stt!=str(r["stt"] if r["stt"] is not None else "") or sku!="".join((r["sku"] or "").split()):
                    bad.append((r["id"],stt,sku,r["sku"]))
                with Image.open(root/r["path"]) as im:
                    assert im.format=="PNG" and abs(im.info["dpi"][0]-300)<1
                    height = max([v-y]+[c["box"][3]-c["box"][1] for c in r.get("cells",[])])
                    assert abs(im.width-(u-x)*300/72)<2 and abs(im.height-height*300/72)<2
                    im.verify()
                if "PARTIAL_BORDER" in r["flags"]:
                    check_cells(p,r,root/r["path"])
    print(len(rows),"images checked.",len(bad),"cell mismatches",bad[:10])
    return bad


if __name__=="__main__":
    sys.exit(bool(check(Path(sys.argv[1]))))

