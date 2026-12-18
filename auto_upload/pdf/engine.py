import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from auto_upload.pdf.detect import pdf, detect, headings
from auto_upload.pdf.merged import update_cells, compose
from auto_upload.pdf.product_images import ImagePage, product_path
from auto_upload.pdf.product_json import export_json


def folder(source):
    with open(source,"rb") as f:
        key = hashlib.file_digest(f,"sha256").hexdigest()
    path=Path(source).resolve()
    marker=path.parent/"project.json"
    if path.name=="source.pdf" and marker.is_file():
        spec=json.loads(marker.read_text("utf8"))
        if isinstance(spec,dict) and spec.get("format")=="catalogue-v1" and spec.get("kind")=="pdf":
            if spec.get("sha256")!=key:
                raise ValueError("PDF không khớp với dự án. Dừng cắt để bảo vệ dữ liệu.")
            return path.parent
    return path.parent/"output"/key[:12]


def connect(root):
    root.mkdir(parents=True,exist_ok=True)
    db = sqlite3.connect(root/"progress.sqlite",timeout=30)
    db.row_factory = sqlite3.Row
    db.executescript("""
    CREATE TABLE IF NOT EXISTS pages(page INTEGER PRIMARY KEY, issues TEXT);
    CREATE TABLE IF NOT EXISTS rows(id INTEGER PRIMARY KEY, page INTEGER, section TEXT,
        title TEXT, stt INTEGER, sku TEXT, box TEXT, columns TEXT, method TEXT,
        flags TEXT, path TEXT UNIQUE, status TEXT DEFAULT 'pending', error TEXT DEFAULT '');
    """)
    existing = {r[1] for r in db.execute("PRAGMA table_info(rows)")}
    with db:
        for name,default in [("layout",""),("image_status","pending"),("image_error",""),("image_info","{}"),
                             ("json_status","pending"),("json_error","")]:
            if name not in existing:
                db.execute(f"ALTER TABLE rows ADD COLUMN {name} TEXT DEFAULT '{default}'")
    return db


def scan(source,db):
    last = db.execute("SELECT * FROM rows ORDER BY id DESC LIMIT 1").fetchone()
    group,title = (int(last["section"][:3]),last["title"]) if last else (0,"")
    seen = defaultdict(int)
    for g,n in db.execute("SELECT section,stt FROM rows"):
        seen[g,n]+=1
    with pdf.open(source) as doc:
        for p in doc:
            num = p.number+1
            if db.execute("SELECT 1 FROM pages WHERE page=?",(num,)).fetchone():
                continue
            previous=json.loads(last["layout"]) if last and last["layout"] else None
            rows,issues = detect(p,previous)
            titles = sorted(headings(p))
            with db:
                for pos,r in enumerate(rows):
                    while titles and titles[0][0]<r["box"][1]:
                        new = titles.pop(0)[2]
                        if new!=title:
                            group,title = group+1,new
                    if not group:
                        group,title = 1,"Catalogue"
                    section = f"{group:03} "+re.sub(r'[<>:"/\\|?*\x00-\x1f]',"-",title)[:100].rstrip(". ")
                    n = r["stt"]
                    seen[section,n]+=1
                    path = f"{section}/{n:04}.png" if n is not None else f"{section}/review/p{num:04}_r{pos+1:03}.png"
                    if n is not None and seen[section,n]>1:
                        path = f"{section}/duplicates/{n:04}_p{num:04}_r{pos+1:03}.png"
                        r["flags"].append("DUPLICATE")
                    if pos==0 and last and last["page"]==num-1 and (
                        "OPEN_BOTTOM" in last["flags"] or "OPEN_TOP" in r["flags"]
                        or (last["sku"] and last["sku"]==r["sku"] and last["stt"]==n)
                        or (not r.get("layout") and (n is None or last["stt"] is None))):
                        r["flags"].append("POSSIBLE_SPLIT")
                        issues.append(f"CHECK_PAGES {num-1}-{num}")
                    db.execute("""INSERT INTO rows(page,section,title,stt,sku,box,columns,method,flags,path,layout)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",(num,section,title,n,r["sku"],json.dumps(r["box"]),
                       json.dumps(r["columns"]),r["method"],",".join(r["flags"]),path,
                       json.dumps(r["layout"],ensure_ascii=False) if r.get("layout") else ""))
                db.execute("INSERT INTO pages VALUES (?,?)",(num,json.dumps(issues)))
                last = db.execute("SELECT * FROM rows ORDER BY id DESC LIMIT 1").fetchone()
            print(f"Scan {num}/{len(doc)}",flush=True)


def report(root,db):
    rows = [dict(r) for r in db.execute("SELECT * FROM rows ORDER BY id")]
    groups = defaultdict(lambda:defaultdict(list))
    for r in rows:
        r.pop("layout",None)
        r.setdefault("cells","[]")
        r["image_path"] = product_path(r["path"]).as_posix()
        r["json_path"] = Path(r["path"]).with_suffix(".json").as_posix()
        for k in ("box","columns","cells","image_info"):
            r[k] = json.loads(r[k])
        groups[r["section"]][r["stt"]].append(r["id"])
    summary = {}
    for name,ids in groups.items():
        nums = sorted(n for n in ids if n is not None)
        gaps = [(a+1,b-1) for a,b in zip([0]+nums,nums) if b>a+1]
        summary[name] = dict(count=sum(map(len,ids.values())),last=max(nums,default=None),
            missing_ranges=gaps,missing_count=sum(b-a+1 for a,b in gaps),
            duplicate_ids={n:ids[n] for n in nums if len(ids[n])>1},unknown_ids=ids.get(None,[]))
    info = dict(total=len(rows),done=sum(r["status"]=="done" for r in rows),groups=summary,
        pages={p:json.loads(i) for p,i in db.execute("SELECT * FROM pages") if i!="[]"},
        review=[r for r in rows if r["flags"] or r["status"]=="error"])
    info["images_done"] = sum(r["image_status"]=="done" for r in rows)
    info["json_done"] = sum(r["json_status"]=="done" for r in rows)
    info["json_errors"] = [r for r in rows if r["json_status"]=="error"]
    info["image_errors"] = [r for r in rows if r["image_status"]=="error"]
    for name,obj in [("report",info),("metadata",rows)]:
        (root/f"{name}.json").write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf8")
    print(f'{info["done"]}/{len(rows)} rows | {info["images_done"]} product PNG | {info["json_done"]} JSON',flush=True)


def overlay(p,rows,target):
    if p.rotation:
        p.set_rotation(0)
    for r in rows:
        rect = pdf.Rect(json.loads(r["box"]))
        color = (1,.2,0) if r["flags"] else (0,.55,.85)
        p.draw_rect(rect,color=color,width=.8)
        for x in json.loads(r["columns"]):
            p.draw_line((x,rect.y0),(x,rect.y1),color=color,width=.3)
        p.insert_text((rect.x0+1,rect.y0+7),str(r["stt"] or "?"),fontsize=7,color=color)
    p.get_pixmap(dpi=130).save(str(target))


def init_worker(path):
    global document, image_page
    image_page = None
    document = pdf.open(path)


def render(job):
    global image_page
    page,box,path,columns,cells,image_column,kind = job
    target = Path(path)
    target.parent.mkdir(exist_ok=True,parents=True)
    p = document[page-1]
    if p.rotation:
        p.set_rotation(0)
    if kind=="image":
        if image_page is None or image_page.page.number!=page-1:
            image_page = ImagePage(p)
        return image_page.save(box,columns,cells,target,image_column)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False,suffix=".tmp") as f:
        temp = Path(f.name)
    try:
        if cells:
            compose(p,box,columns,cells).save(temp,format="PNG",dpi=(300,300))
        else:
            p.get_pixmap(clip=pdf.Rect(box),dpi=300,alpha=False).save(str(temp),output="png")
        os.replace(temp,target)
    finally:
        temp.unlink(missing_ok=True)


def run(source,mode="all",row_id=None,workers=2,debug=False):
    root = folder(source)
    db = connect(root)
    try:
        scan(source,db)
        update_cells(source,db)
        if debug:
            (root/"debug").mkdir(exist_ok=True)
            with pdf.open(source) as doc:
                for page in doc:
                    num = page.number+1
                    overlay(page,db.execute("SELECT * FROM rows WHERE page=?",(num,)),
                            root/"debug"/f"{num:04}.png")
        if mode=="scan":
            return
        if mode=="json":
            export_json(source,root,db,row_id)
            return
        jobs = []
        for r in db.execute("SELECT * FROM rows ORDER BY id"):
            if row_id is not None and r["id"]!=row_id:
                continue
            roles=json.loads(r["layout"])["roles"] if r["layout"] else []
            image_column=roles.index("image") if "image" in roles else None
            for kind in ("row","image"):
                if kind=="image" and roles and image_column is None:
                    with db:
                        db.execute("UPDATE rows SET image_status='skipped' WHERE id=?",(r["id"],))
                    continue
                if mode=="images" and kind=="row":
                    continue
                status = r["image_status" if kind=="image" else "status"]
                if mode=="retry" and status!="error":
                    continue
                target = root/r["path"]
                if kind=="image":
                    target = product_path(target)
                if row_id is None and status=="done" and target.is_file() and target.stat().st_size:
                    continue
                jobs.append((r["id"],(r["page"],json.loads(r["box"]),str(target),
                                      json.loads(r["columns"]),json.loads(r["cells"]),image_column,kind)))
        size = min(4,max(1,workers),os.cpu_count() or 1)
        with ProcessPoolExecutor(size,initializer=init_worker,initargs=(source,)) as pool:
            for start in range(0,len(jobs),size*3):
                batch = [(i,j[-1],pool.submit(render,j)) for i,j in jobs[start:start+size*3]]
                for i,kind,future in batch:
                    details = {}
                    try:
                        details = future.result()
                        status,error = "done",""
                    except Exception as exc:
                        status,error = "error",str(exc)
                    with db:
                        if kind=="image":
                            db.execute("UPDATE rows SET image_status=?,image_error=?,image_info=? WHERE id=?",
                                       (status,error,json.dumps(details),i))
                        else:
                            db.execute("UPDATE rows SET status=?,error=? WHERE id=?",(status,error,i))
                print(f"PNG {start+len(batch)}/{len(jobs)}",flush=True)
        export_json(source,root,db,row_id)
    finally:
        report(root,db)
        db.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("--mode",choices=["all","scan","retry","images","json"],default="all")
    parser.add_argument("--id",type=int,dest="row_id")
    parser.add_argument("--workers",type=int,default=2)
    parser.add_argument("--debug",action="store_true")
    run(**vars(parser.parse_args()))


if __name__=="__main__":
    main()

