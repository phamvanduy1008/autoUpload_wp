"""Managed photo projects. Never move or delete an original selected by the user."""
from pathlib import Path
from hashlib import sha256
from datetime import datetime, timezone
import os
import shutil
import tempfile
from PIL import Image, ImageOps
from auto_upload.pdf.product_json import write_record

EXT={".jpg",".jpeg",".png",".webp"}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def paths_from(sources,recursive=False):
    for src in sources:
        p=Path(src)
        if p.is_file():
            yield p
        elif p.is_dir():
            for f in sorted(p.rglob("*") if recursive else p.iterdir(),key=lambda x:str(x).casefold()):
                if f.suffix.lower() in EXT and f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(p.resolve()):
                    yield f


def active(data):
    return {n:e for n,e in data.get("files",{}).items() if not e.get("trashed")}


def internet(e):
    r=e.get("report") or {}
    warning=r.get("warning","")
    if r.get("search_error") or "429" in warning:
        return str(r.get("search_code") or next((k for k in ("429","503","504") if k in warning),"Gián đoạn"))
    if r.get("sources"):return f'{len(r["sources"])} nguồn'
    if r.get("queries") or "trích dẫn" in warning:return "Chưa khớp"
    return "Chưa tìm"


def status(e):
    if e.get("trashed"):return "Thùng rác"
    if e.get("missing"):return "Thiếu ảnh"
    if e.get("record") and not e.get("automatic"):return "Đã xác nhận"
    r=e.get("report") or {}
    label=r.get("label") or {}
    if not r:return "Lỗi xử lý" if e.get("error") else "Chưa tìm"
    if not label.get("name","").strip():
        if e.get("error") or r.get("search_error"):return "Lỗi xử lý"
        return "Chưa nhận diện"
    if label.get("suggested") or label.get("uncertainty") or r.get("conflicts") or e.get("save_error"):
        return "Cần xác nhận"
    if r.get("sources") and r.get("verified"):return "Đủ thông tin"
    return "Đã nhận diện"


def retryable(e):
    r=e.get("report") or {}
    return bool(e.get("error") or r.get("partial") or r.get("search_error") or
                "429" in r.get("warning","") or status(e) in ("Lỗi xử lý","Chưa nhận diện"))


def number_files(data):
    last=max((v.get("id",0) for v in data["files"].values()),default=0)
    for e in data["files"].values():
        if not e.get("id"):
            last+=1
            e["id"]=last
    return last


def image_path(root,key):
    if len(key)!=64 or any(c not in "0123456789abcdef" for c in key):
        raise ValueError("Mã ảnh không hợp lệ")
    folder=root/"images"/key
    if not folder.resolve().is_relative_to(root.resolve()):raise ValueError("Đường dẫn không hợp lệ")
    return folder


def inspect_file(file):
    with Image.open(file) as im:
        if im.format not in {"JPEG","PNG","WEBP"} or im.width*im.height>40_000_000:
            raise ValueError("Ảnh không hợp lệ hoặc vượt 40 MP")
        fmt=im.format.lower()
        # Compare decoded pixels, never small previews of similar packaging.
        pixels=sha256(str((im.mode,im.size)).encode())
        for y in range(0,im.height,256):
            pixels.update(im.crop((0,y,im.width,min(im.height,y+256))).convert("RGBA").tobytes())
        im.thumbnail((384,384))
        thumb=ImageOps.exif_transpose(im).convert("RGBA")
        pixels=pixels.hexdigest()
    with file.open("rb") as stream:
        import hashlib
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    return digest,fmt,thumb,pixels


def copy_item(root,paths,first):
    keys=[]
    for j,p in enumerate(paths):
        digest,fmt,thumb,pixels=inspect_file(p) if j else first
        folder=image_path(root,digest)
        folder.mkdir(parents=True,exist_ok=True)
        dest=folder/("original."+fmt)
        if not dest.exists():
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
                tmp=Path(f.name)
            try:
                shutil.copyfile(p,tmp)
                from auto_upload.projects import fingerprint
                if fingerprint(tmp)!=digest:raise ValueError("Ảnh đã thay đổi trong khi sao chép")
                os.replace(tmp,dest)
            finally:
                tmp.unlink(missing_ok=True)
        if not (folder/"thumb.webp").exists():thumb.save(folder/"thumb.webp","WEBP",quality=84)
        keys.append((digest,fmt,pixels))
    return keys


def upload(projects,project,sources,recursive=False,group=False,notify=lambda *a:None,stop=lambda:False,adopt=False):
    path=projects.progress_path(project)
    data=projects.progress(project)
    files=data["files"]
    last=number_files(data)
    if adopt:
        batches=[(name,[Path(project["folder"])/name]) for name,e in files.items()
                 if not e.get("assets") and not e.get("inbox") and not e.get("missing")]
    else:
        paths=list(paths_from(sources,recursive))
        if not paths:raise ValueError("Không có ảnh JPG, PNG, WebP.")
        if group and len(paths)>6:raise ValueError("Mỗi sản phẩm tối đa 6 góc chụp.")
        batches=[(paths[0].name,paths)] if group else [(p.name,[p]) for p in paths]
    hashes={e.get("sha256") for e in files.values()}
    pixels={e.get("pixel_key") for e in files.values()}
    added,skipped,issues=[],[],[]
    for k,(name,paths) in enumerate(batches,1):
        if stop():break
        try:
            first=inspect_file(paths[0])
            digest,_,_,pixel=first
            if not adopt and (digest in hashes or pixel in pixels):
                skipped.append(name)
                continue
            if adopt and files[name].get("sha256")!=digest:
                raise ValueError("Ảnh gốc đã thay đổi")
            keys=copy_item(path.parent,paths,first)
            if keys[0][0]!=digest:raise ValueError("Ảnh đã thay đổi")
            if not adopt:
                base=Path(name)
                i=1
                while name in files:
                    i+=1
                    name=f"{base.stem} ({i}){base.suffix}"
                last+=1
                files[name]=dict(id=last,sha256=digest,research="Chưa tìm",missing=False,
                                 written=False,created=timestamp(),original=paths[0].name)
            files[name].update(assets=[[h,fmt] for h,fmt,_ in keys],pixel_key=pixel)
            hashes.add(digest)
            pixels.add(pixel)
            added.append(name)
        except (OSError,ValueError,Image.DecompressionBombError) as exc:
            issues.append(f"{name} · {exc}")
        finally:
            notify(k,len(batches),name)
        if k%25==0:write_record(path,data)
    data["updated"]=timestamp()
    if all(e.get("assets") or e.get("inbox") or e.get("record") for e in files.values()):
        data["managed"]=True
    write_record(path,data)
    return added,skipped,issues
