"""Portable project bundles. Archive names are never used as extraction paths."""
import json
import re
import tempfile
from pathlib import Path
from datetime import datetime
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image
from auto_upload.automation import read, sidecar, digest, audit, valid_url
from auto_upload.catalogue_jobs import article_for
from auto_upload.content.gemini_content import validate, PRIVATE, MONEY
from auto_upload.content.seo_checks import require_length
from auto_upload.pdf.layouts import private
from auto_upload.pdf.product_json import write_record
from auto_upload.photo_store import copy_item, inspect_file
from auto_upload.projects import identity, fingerprint

FORMAT = "catalogue-zip-1"
MAX_JSON = 96 << 20
MAX_TOTAL = 8 << 30
RETAIL = "Giá bán lẻ đề xuất"


def public_product(p, group):
    fields = ("STT", "Mã sản phẩm", "Tên sản phẩm", "Nhóm hàng", "Danh mục hàng",
              "DANH MỤC", "Quy cách đóng gói", "Nguồn gốc SP", "Mô tả sản phẩm",
              "Thông tin từ mô tả", "Nguồn ảnh", "Nghiên cứu ảnh", RETAIL)
    result = {k: p[k] for k in fields if k in p}
    result["Thông tin từ mô tả"] = {
        k: [v for v in (values or []) if not PRIVATE.search(v) and not MONEY.search(v)]
        for k,values in p.get("Thông tin từ mô tả",{}).items() if not private(k)
    }
    result["Giá quy đổi (VND)"] = {RETAIL: p.get("Giá quy đổi (VND)", {}).get(RETAIL)}
    title = p.get("Tiêu đề bảng") or ""
    result["Tiêu đề bảng"] = f"Nhóm {group}" if private(title) or re.search(
        r"\b(KM|CTKM|giảm giá|khuyến mãi|khuyến mại)\b", title, re.I) else title
    if p.get("Dữ liệu cột"):
        result["Dữ liệu cột"] = [dict(label=c["label"], value=c["value"], role="detail")
            for c in p["Dữ liệu cột"] if c["role"] == "detail" and not private(c["label"]) and not PRIVATE.search(c["value"] or "")]
    for key in ("Mô tả sản phẩm", "Nhóm hàng", "Danh mục hàng", "DANH MỤC"):
        if result.get(key):
            result[key] = "\n".join(line for line in result[key].splitlines()
                                    if not PRIVATE.search(line) and not MONEY.search(line))
    return result


def original_pdf(project):
    if project["kind"] != "pdf":
        return None
    root = Path(project["index"]).parent
    for name in ("source.pdf", "original.pdf"):
        if (root/name).is_file():
            return root/name
    rows = read(root/"metadata.json")
    if rows:
        record = local(root, rows[0]["json_path"])
        name = read(record).get("Nguồn", {}).get("PDF")
        if name and Path(name).name == name and name.lower().endswith(".pdf"):
            path = root.parent.parent/name
            if path.is_file() and fingerprint(path)[:12] == root.name:
                return path


def local(root, rel):
    path = (root/rel).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Tệp thiếu hoặc nằm ngoài dự án: {Path(rel).name}")
    return path


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def summary(data):
    rows = data["rows"]
    return dict(products=len(rows), articles=sum("article" in row for row in rows),
                approved=sum(bool(row.get("approval")) for row in rows),
                photos=len(data["photos"]), links=len(data.get("links", [])))


def export_zip(projects, project, store, target, *, articles=True, approvals=True,
               history=False, wholesale=False, pdf=False):
    if pdf and project["kind"]!="pdf":
        raise ValueError("Dự án ảnh không có PDF gốc.")
    if pdf and not wholesale:
        raise ValueError("PDF gốc có thể chứa giá sỉ. Hãy xác nhận chia sẻ dữ liệu nội bộ.")
    root = Path(project["index"]).parent
    progress = projects.progress(project)["files"] if project["kind"] != "pdf" else {}
    approved, prices = store.approved(), store.prices()
    data = dict(format=FORMAT, name=project["name"], kind=project["kind"],
                rows=[], photos=[], wholesale=wholesale)
    groups, skus, seen = {}, set(), set()
    target = Path(target)
    if target.suffix.lower() != ".zip" or target.exists():
        raise ValueError("Chọn tên ZIP mới để tránh ghi đè.")
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp = Path(work)/"bundle.zip"
        with ZipFile(tmp, "w") as z:
            def blob(path):
                key = fingerprint(path)
                if key not in seen:
                    z.write(path, "files/"+key)
                    seen.add(key)
                return key

            for name, entry in progress.items():
                if entry.get("trashed"):
                    continue
                paths = projects.paths(project, name, entry)
                if not paths or not all(p.is_file() for p in paths):
                    raise ValueError(f"Thiếu ảnh: {name}")
                if not entry.get("assets") and not entry.get("inbox"):
                    paths = [local(Path(project["folder"]), name)]
                elif not all(p.resolve().is_relative_to(projects.progress_path(project).parent.resolve()) for p in paths):
                    raise ValueError("Ảnh nằm ngoài dự án.")
                item = {k:entry[k] for k in ("id","report","research","automatic","created") if k in entry}
                for image in paths:
                    with Image.open(image) as im:
                        if im.format not in ("JPEG","PNG","WEBP"):
                            raise ValueError("Ảnh không hợp lệ.")
                item.update(name=name, images=[blob(p) for p in paths])
                data["photos"].append(item)
            for row in read(root/"metadata.json"):
                if row.get("json_status") != "done":
                    raise ValueError("Còn dòng chưa xuất JSON. Hãy hoàn tất cắt trước khi chuyển.")
                path = local(root, row["json_path"])
                p = read(path)
                origin = (p.get("Nguồn ảnh") or {}).get("file")
                if progress.get(origin, {}).get("trashed"):
                    continue
                group = groups.setdefault(p.get("Tiêu đề bảng"), len(groups)+1)
                product = dict(p) if wholesale else public_product(p, group)
                sku = str(p.get("Mã sản phẩm") or "")
                skus.add(sku)
                if sku in prices:
                    product["Giá quy đổi (VND)"] = {**product.get("Giá quy đổi (VND)",{}), RETAIL:prices[sku]}
                    product[RETAIL] = str(prices[sku] or "")
                item = dict(product=product, page=row.get("page"), group=group)
                if row.get("signature"):
                    item["signature"] = row["signature"]
                if p.get("Ảnh"):
                    item["image"] = blob(local(path.parent,p["Ảnh"]))
                replacement = path.with_name(path.stem+"_photo.png")
                if replacement.exists():
                    item["replacement"] = blob(local(path.parent,replacement.name))
                item["extra"] = [blob(local(path.parent,x)) for x in p.get("Ảnh bổ sung",[])]
                if wholesale and p.get("Ảnh toàn dòng"):
                    item["row"] = blob(local(path.parent,p["Ảnh toàn dòng"]))
                for k in ("Ảnh", "Ảnh bổ sung", "Ảnh toàn dòng"):
                    product.pop(k, None)
                if articles and sidecar(path).is_file():
                    local(root,sidecar(path))
                    a = article_for(path,p)
                    item["article"] = dict(content=a["content"], model=a.get("model") or "AI")
                    if approvals and approved.get(str(path)) == digest(a["content"]):
                        require_length(a["content"])
                        item["approval"] = digest(a["content"])
                data["rows"].append(item)
            if history:
                data["site"] = valid_url(store.site)
                urls={sku:url for sku,_,_,_,url in store.product_links() if url and
                      url.startswith(data["site"]+"/") and not any(c in url for c in "?#")}
                data["links"] = [dict(sku=sku,id=pid,status=status,due=due,url=urls.get(sku,""))
                    for sku,(pid,status,due) in store.remote().items()
                    if sku in skus and sku and status in ("draft","publish","future") and pid]
            if pdf:
                source = original_pdf(project)
                if not source:
                    raise ValueError("Không tìm thấy PDF gốc khớp với dự án.")
                data["pdf"] = blob(source)
            raw = encode(data)
            if len(raw)>MAX_JSON:
                raise ValueError("Dữ liệu dự án vượt giới hạn ZIP.")
            z.writestr("manifest.json",raw,compress_type=ZIP_DEFLATED)
        with ZipFile(tmp) as check:
            manifest(check)
            if check.testzip():
                raise ValueError("Lỗi kiểm tra ZIP.")
        tmp.rename(target)
    return summary(data)


def manifest(z):
    files = z.infolist()
    if len(files)>50000 or len(set(z.namelist()))!=len(files) or sum(i.file_size for i in files)>MAX_TOTAL:
        raise ValueError("ZIP trùng tệp hoặc vượt giới hạn.")
    for i in files:
        if i.filename=="manifest.json":
            if i.file_size>MAX_JSON:
                raise ValueError("Danh mục trong ZIP quá lớn.")
        elif not re.fullmatch(r"files/[a-f0-9]{64}",i.filename) or i.file_size>512<<20:
            raise ValueError("Tệp không hợp lệ trong ZIP.")
    data = json.loads(z.read("manifest.json"))
    if data.get("format")!=FORMAT or data.get("kind") not in ("folder","library","pdf"):
        raise ValueError("Cần ZIP được xuất từ Catalogue Studio.")
    if not isinstance(data["rows"],list) or not isinstance(data["photos"],list):
        raise ValueError("Danh sách dữ liệu không hợp lệ.")
    if len(data["rows"])+len(data["photos"])>30000:
        raise ValueError("Quá nhiều sản phẩm hoặc ảnh.")
    return data


def inspect_zip(path):
    with ZipFile(path) as z:
        d = manifest(z)
        return dict(summary(d),name=d["name"],site=d.get("site"),wholesale=d["wholesale"],
                    pdf=bool(d.get("pdf")),checksum=digest(d))

def restore(z,data,root):
    """Only write generated names into the private staging directory."""
    total = 0
    def unpack(key,path,pdf=False):
        nonlocal total
        if not re.fullmatch(r"[a-f0-9]{64}",key):
            raise ValueError("Mã tệp không hợp lệ.")
        info = z.getinfo("files/"+key)
        total += info.file_size
        if total>MAX_TOTAL:
            raise ValueError("Dữ liệu giải nén quá lớn.")
        with z.open(info) as src, path.open("xb") as dest:
            while chunk := src.read(1024*1024):
                dest.write(chunk)
        if fingerprint(path)!=key:
            raise ValueError("Tệp không khớp mã kiểm tra.")
        if pdf:
            with path.open("rb") as f:
                if f.read(5)!=b"%PDF-":
                    raise ValueError("PDF không hợp lệ.")
        else:
            with Image.open(path) as im:
                if im.format not in ("JPEG","PNG","WEBP") or im.width*im.height>50000000:
                    raise ValueError("Ảnh không hợp lệ.")
                im.verify()
        return path

    if data.get("pdf"):
        unpack(data["pdf"],root/"original.pdf",True)
    files = {}
    for i,item in enumerate(data["photos"],1):
        name = item["name"]
        if not isinstance(name,str) or name in files or not name or not 1<=len(item["images"])<=6:
            raise ValueError("Ảnh trùng tên hoặc số góc chụp không hợp lệ.")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            paths = [unpack(key,Path(tmp)/str(j)) for j,key in enumerate(item["images"])]
            keys = copy_item(root,paths,inspect_file(paths[0]))
        entry = {k:item[k] for k in ("report","research","automatic","created") if k in item}
        entry.update(id=i,assets=[[h,fmt] for h,fmt,_ in keys],sha256=keys[0][0],
                     pixel_key=keys[0][2],missing=False,written=False)
        entry.setdefault("research","Chưa tìm")
        files[name] = entry

    rows, approvals, skus = [], {}, set()
    for i,item in enumerate(data["rows"],1):
        p = dict(item["product"])
        for field in ("Ảnh", "Ảnh toàn dòng", "Ảnh bổ sung"):
            p.pop(field,None)
        group = item["group"]
        if not isinstance(p.get("Tên sản phẩm") or "",str) or not isinstance(p.get("Tiêu đề bảng") or "",str):
            raise ValueError("Tên sản phẩm hoặc nhóm không hợp lệ.")
        if type(group)!=int or not 1<=group<=30000:
            raise ValueError("Nhóm sản phẩm không hợp lệ.")
        folder = root/(f"{group:03} San pham" if data["kind"]=="pdf" else "001 Ảnh sản phẩm")
        folder.mkdir(exist_ok=True)
        base = f"{i:04}"
        path = folder/(base+".json")
        sku = str(p.get("Mã sản phẩm") or "")
        skus.add(sku)
        p["Ảnh"] = unpack(item["image"],folder/(base+"_img.png")).name if item.get("image") else None
        if item.get("replacement"):
            unpack(item["replacement"],folder/(base+"_photo.png"))
        p["Ảnh bổ sung"] = [unpack(k,folder/f"{base}_extra{j}.png").name for j,k in enumerate(item["extra"],1)]
        p["Ảnh toàn dòng"] = unpack(item["row"],folder/(base+".png")).name if item.get("row") else None
        for field in ("Ảnh","Ảnh toàn dòng"):
            if p[field] is None:
                p.pop(field)
        if not p.get("Ảnh bổ sung"):
            p.pop("Ảnh bổ sung")
        if "Giá quy đổi (VND)" in p and not isinstance(p["Giá quy đổi (VND)"],dict):
            raise ValueError("Dữ liệu giá không hợp lệ.")
        origin = p.get("Nguồn ảnh") or {}
        entry = files.get(origin.get("file"))
        if data["kind"]!="pdf" and not entry and p.get("Ảnh"):
            name=f"{base}_img.png"
            while name in files:
                name="photo_"+name
            images=[folder/p["Ảnh"],*(folder/x for x in p.get("Ảnh bổ sung",[]))]
            keys=copy_item(root,images,inspect_file(images[0]))
            entry=dict(id=len(files)+1,assets=[[h,f] for h,f,_ in keys],sha256=keys[0][0],
                       pixel_key=keys[0][2],research="Đã xác nhận",written=False,missing=False)
            files[name]=entry
            origin=p["Nguồn ảnh"]=dict(file=name,sha256=entry["sha256"])
        if entry:
            if origin.get("sha256")!=entry["sha256"]:
                raise ValueError("Ảnh nguồn không khớp sản phẩm.")
            entry.update(record=path.name,sku=sku)
        write_record(path,p)
        rel = path.relative_to(root).as_posix()
        image = (folder/p["Ảnh"]).relative_to(root).as_posix() if p.get("Ảnh") else ""
        line = (folder/p["Ảnh toàn dòng"]).relative_to(root).as_posix() if p.get("Ảnh toàn dòng") else ""
        row = dict(id=i,sku=sku,stt=p.get("STT"),page=item["page"],name=p.get("Tên sản phẩm",""),
                   title=p.get("Tiêu đề bảng",""),json_status="done",status="done",json_path=rel,
                   image_path=image,image_status="done" if image else "skipped",path=line)
        if "signature" in item:
            row["signature"]=item["signature"]
            row["path"]=image
        rows.append(row)
        if "article" in item:
            a = item["article"]
            content = validate(json.dumps(a["content"]))
            if item.get("approval"):
                if digest(a["content"])!=item["approval"] or digest(content)!=item["approval"]:
                    raise ValueError(f"Bài đã duyệt của {sku} bị thay đổi.")
                require_length(content)
                approvals[rel]=digest(content)
            write_record(sidecar(path),dict(content=content,source=digest(p),model=str(a["model"]),
                         key="import-"+digest(content),seo_preflight=audit(p,content)))
            if entry:
                entry["written"]=True
        elif item.get("approval"):
            raise ValueError("Thiếu bài đã duyệt.")
    write_record(root/"metadata.json",rows)
    write_record(root/"progress.json",dict(version=2,managed=True,files=files))
    write_record(root/"project.json",dict(format="catalogue-v1",kind="pdf" if data["kind"]=="pdf" else "folder",imported=True))
    return approvals,skus


def import_zip(projects,store,path,name,*,approvals=True,history=False,checksum=None):
    dest = projects.destination(name)
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as work:
        root = Path(work)/"staging"
        root.mkdir()
        with ZipFile(path) as z:
            data=manifest(z)
            if checksum and digest(data)!=checksum:
                raise ValueError("ZIP đã thay đổi. Hãy chọn lại.")
            if history and valid_url(store.site)!=data.get("site"):
                raise ValueError("Chỉ nhập lịch sử khi kênh hiện tại trùng website gốc.")
            hashes,skus=restore(z,data,root)
        index=dest/"metadata.json"
        key=identity(index)
        if key in projects.entries or dest.exists():
            raise ValueError("Dự án đã tồn tại. Chọn tên khác.")
        count=0
        if not approvals:
            hashes.clear()
        try:
            with store.db:
                store.db.executemany("INSERT INTO approvals VALUES(?,?,?)",
                    [(store.site,str(dest/rel),h) for rel,h in hashes.items()])
                if history:
                    for link in data["links"]:
                        sku,pid,state,due=(link[k] for k in ("sku","id","status","due"))
                        if not sku or sku not in skus or type(pid)!=int or pid<=0 or state not in ("draft","publish","future"):
                            raise ValueError("Liên kết website không hợp lệ.")
                        if state=="future":
                            datetime.fromisoformat(due)
                        added=store.db.execute("INSERT OR IGNORE INTO remote VALUES(?,?,?,?,?)",
                            (store.site,sku,pid,state,due)).rowcount
                        if added:
                            url=link.get("url","")
                            if not url.startswith(store.site+"/") or any(c in url for c in "?#"):
                                url=""
                            store.db.execute("INSERT OR IGNORE INTO product_links VALUES(?,?,?,?,?,?)",
                                             (store.site,sku,pid,state,url,""))
                            count+=1
                root.rename(dest)
                try:
                    project=projects.register(index)
                except Exception:
                    dest.rename(root)
                    raise
        except Exception:
            if projects.entries.pop(key,None):
                write_record(projects.registry,projects.entries)
                if dest.exists():
                    dest.rename(root)
            raise
    return project,dict(summary(data),approved=len(hashes),links=count)
