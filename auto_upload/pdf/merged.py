"""Preserve shared cells without pulling adjacent SKUs or prices into a row."""
import json
from itertools import groupby
from PIL import Image, ImageDraw
from auto_upload.pdf.detect import pdf, vector, raster


def find_cells(page, rows):
    """A missing rule alone is insufficient: require ink crossing a row boundary."""
    if page.rotation:
        page.set_rotation(0)
    segments = raster(page) if rows[0]["method"]=="opencv" else vector(page)
    rules = [s for s in segments if s.height<1.5]
    ink = [w[:4] for w in page.get_text("words")]
    ink += [i["bbox"] for i in page.get_image_info()]
    cols = json.loads(rows[0]["columns"])
    boxes = [json.loads(r["box"]) for r in rows]
    result = {r["id"]:[] for r in rows}
    for col,(left,right) in enumerate(zip(cols,cols[1:])):
        if col==0 or right-left<3:
            continue
        start = 0
        crossed = False
        for i,box in enumerate(boxes):
            y = box[3]
            linked = (i+1<len(rows) and abs(y-boxes[i+1][1])<.3
                      and rows[i]["section"]==rows[i+1]["section"]
                      and rows[i]["columns"]==rows[i+1]["columns"]
                      and not any(abs(s.y0-y)<1.5 and s.x0<(left+right)/2<s.x1 for s in rules))
            if linked:
                crossed |= any(left<(x+u)/2<right and a+.1<y<b-.1 for x,a,u,b in ink)
                continue
            if crossed:
                cell = dict(column=col,box=[left,boxes[start][1],right,y],
                            shared_stt=[r["stt"] for r in rows[start:i+1]])
                for r in rows[start:i+1]:
                    result[r["id"]].append(cell)
            start,crossed = i+1,False
    return result


def update_cells(source,db):
    with db:
        if "cells" not in [r[1] for r in db.execute("PRAGMA table_info(rows)")]:
            db.execute("ALTER TABLE rows ADD COLUMN cells TEXT DEFAULT '[]'")
        db.execute("CREATE TABLE IF NOT EXISTS checked(page INTEGER PRIMARY KEY)")
    todo = db.execute("""SELECT * FROM rows WHERE page NOT IN (SELECT page FROM checked)
        AND page IN (SELECT page FROM rows WHERE flags LIKE '%PARTIAL_BORDER%')
        ORDER BY page,id""").fetchall()
    if not todo:
        return
    with pdf.open(source) as doc:
        for num,group in groupby(todo,key=lambda r:r["page"]):
            cells = find_cells(doc[num-1],list(group))
            with db:
                for key,data in cells.items():
                    if data:
                        db.execute("UPDATE rows SET cells=?,status='pending',image_status='pending' WHERE id=?",
                                   (json.dumps(data),key))
                db.execute("INSERT INTO checked VALUES (?)",(num,))


def clip_image(page,box):
    pix = page.get_pixmap(clip=pdf.Rect(box),dpi=300,alpha=False)
    return Image.frombytes("RGB",(pix.width,pix.height),pix.samples),pix.x,pix.y


def compose(page,box,columns,cells):
    base,x0,_ = clip_image(page,box)
    shared = {c["column"]:clip_image(page,c["box"]) for c in cells}
    height = max([base.height]+[im.height for im,_,_ in shared.values()])
    out = Image.new("RGB",(base.width,height),"white")
    edges = [0]+[round(x*300/72)-x0 for x in columns[1:-1]]+[base.width]
    for i,(left,right) in enumerate(zip(edges,edges[1:])):
        im,offset,_ = shared.get(i,(base,x0,0))
        strip = im.crop((left+x0-offset,0,right+x0-offset,im.height))
        if strip.height==height:
            out.paste(strip,(left,0))
            continue
        # Pad, never rescale. Copy only the original cell's interior and extend its fill.
        fill = max(strip.getcolors(strip.width*strip.height))[1]
        out.paste(fill,(left,0,right,height))
        inside = strip.crop((0,2,strip.width,strip.height-2))
        out.paste(inside,(left,(height-inside.height)//2))
    draw = ImageDraw.Draw(out)
    for x in edges:
        draw.line((min(x,out.width-1),0,min(x,out.width-1),height-1),fill="black")
    draw.rectangle((0,0,out.width-1,out.height-1),outline="black")
    return out

