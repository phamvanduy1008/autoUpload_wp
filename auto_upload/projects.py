"""Catalogue registry and per-project progress, independent of the original images."""
import hashlib
import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from auto_upload.pdf.product_json import write_record


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def identity(path):
    return hashlib.sha256(os.path.normcase(str(path.resolve())).encode()).hexdigest()[:24]


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def store_pdf(root,source):
    """Bind one validated PDF to a project before the extraction worker starts."""
    marker=root/"project.json"
    spec=read(marker)
    if spec.get("format")!="catalogue-v1" or spec.get("kind")!="pdf":
        raise ValueError("Hãy chọn dự án PDF.")
    if spec.get("imported"):
        raise ValueError("Tạo dự án mới để cắt PDF khác. Dữ liệu đã nhập sẽ được giữ nguyên.")
    target=root/"source.pdf"
    digest=fingerprint(source)
    if spec.get("sha256") and spec["sha256"]!=digest:
        raise ValueError("Dự án đã có PDF khác. Hãy tạo dự án mới để tránh trộn dữ liệu.")
    if target.is_symlink() or (target.exists() and target!=source and fingerprint(target)!=digest):
        raise ValueError("File source.pdf đã thay đổi. Hãy kiểm tra lại thư mục dự án.")
    if not target.exists():
        with tempfile.NamedTemporaryFile(dir=root,delete=False) as stream:
            tmp=Path(stream.name)
        try:
            shutil.copyfile(source,tmp)
            if fingerprint(tmp)!=digest:raise ValueError("File PDF đã thay đổi trong lúc sao chép.")
            tmp.rename(target)
        finally:
            tmp.unlink(missing_ok=True)
    if not spec.get("sha256"):
        write_record(marker,dict(spec,sha256=digest,filename=source.name))
    return target


class Projects:
    def __init__(self,home,output=None):
        self.root=home/"projects"
        self.output=(output or home.parent/"output").resolve()
        self.registry=self.root/"projects.json"
        self.entries=read(self.registry) if self.registry.is_file() else {}

    def remember(self,index,name,kind,folder=None,*,managed=False):
        index=index.resolve()
        key=identity(index)
        if key not in self.entries:
            self.entries[key]=dict(index=str(index),name=name,kind=kind,folder=str(folder or index.parent))
            if managed:self.entries[key]["managed"]=True
            write_record(self.registry,self.entries)
        return self.entries[key]

    def destination(self,name):
        name=name.strip()
        if not name or name.endswith(".") or re.search(r'[<>:"/\\|?*\x00-\x1f]',name) or Path(name).is_reserved():
            raise ValueError("Nhập tên thư mục hợp lệ trên Windows.")
        root=self.output/name
        if root.resolve().parent!=self.output or root.exists() or root.is_symlink() or name.casefold()=="photo-library":
            raise ValueError("Thư mục đã tồn tại hoặc được dành riêng. Hãy chọn tên khác.")
        if any(e["name"].casefold()==name.casefold() for e in self.entries.values()):
            raise ValueError("Tên dự án đã tồn tại. Hãy chọn tên khác.")
        return root

    def create(self,name,kind="folder"):
        from auto_upload.photo_store import timestamp
        if kind not in ("folder","pdf"):raise ValueError("Loại dự án không hợp lệ.")
        root=self.destination(name)
        root.mkdir(parents=True)
        index=root/"metadata.json"
        try:
            write_record(root/"project.json",dict(format="catalogue-v1",kind=kind))
            write_record(root/"progress.json",dict(version=2,managed=True,files={},created=timestamp()))
            write_record(index,[])
            return self.remember(index,root.name,kind,root,managed=True)
        except Exception:
            self.entries.pop(identity(index),None)
            for path in (index,root/"progress.json",root/"project.json"):
                path.unlink(missing_ok=True)
            root.rmdir()
            raise

    def register(self,index):
        index=index.resolve()
        existing=self.entries.get(identity(index))
        if existing:return existing
        rows=read(index)
        marker=index.parent/"project.json"
        if marker.is_file() and isinstance(rows,list):
            spec=read(marker)
            if isinstance(spec,dict) and spec.get("format")=="catalogue-v1" and spec.get("kind") in ("folder","pdf"):
                return self.remember(index,index.parent.name,spec["kind"],managed=True)
        if not isinstance(rows,list) or not rows or not isinstance(rows[0],dict) or "json_path" not in rows[0]:
            raise ValueError("Thư mục chưa có danh sách sản phẩm hợp lệ.")
        photo="signature" in rows[0] or index.parent.name=="photo-library"
        name="Thư viện ảnh" if photo else index.parent.name
        if not photo:
            record=(index.parent/rows[0]["json_path"]).resolve()
            if record.is_relative_to(index.parent) and record.is_file():
                source=read(record).get("Nguồn",{}).get("PDF")
                if source:name=Path(source).stem
        return self.remember(index,name,"library" if photo else "pdf")

    def add(self,folder):
        folder=folder.resolve()
        if not folder.is_dir():raise ValueError("Không tìm thấy thư mục.")
        for parent in (folder,folder.parent):
            index=parent/"metadata.json"
            if index.is_file():
                if parent==folder or any((parent/r["json_path"]).resolve().parent==folder for r in read(index)):
                    return self.register(index)
        if not any(self.photos(folder)):
            raise ValueError("Chọn thư mục chứa metadata.json hoặc ảnh JPG, PNG, WebP.")
        index=self.root/identity(folder)/"metadata.json"
        if not index.exists():write_record(index,[])
        return self.remember(index,folder.name,"folder",folder)

    @staticmethod
    def photos(folder):
        return (p for p in folder.iterdir() if p.suffix.lower() in {".jpg",".jpeg",".webp",".png"}
                and p.is_file() and not p.is_symlink() and p.resolve().parent==folder)

    def progress_path(self,project):
        index=Path(project["index"])
        if project["kind"]=="folder" or project.get("managed"):return index.parent/"progress.json"
        return self.root/identity(index)/"progress.json"

    def progress(self,project,scan=False):
        path=self.progress_path(project)
        data=read(path) if path.exists() else {"version":1,"folder":project["folder"],"files":{}}
        if scan and project["kind"]=="folder" and not data.get("managed"):
            folder=Path(project["folder"])
            files=data["files"]
            for entry in files.values():
                if not entry.get("inbox"):entry["missing"]=True
            if folder.is_dir():
                for file in sorted(self.photos(folder),key=lambda p:p.name.casefold()):
                    stat=file.stat()
                    stamp=[stat.st_size,stat.st_mtime_ns]
                    entry=files.get(file.name,{})
                    if entry.get("stamp")!=stamp:
                        sha=fingerprint(file)
                        if entry.get("sha256")!=sha:
                            entry={"sha256":sha,"research":"Chưa tìm","written":False}
                        entry["stamp"]=stamp
                    entry["missing"]=False
                    files[file.name]=entry
            write_record(path,data)
        if scan:
            queue=path.parent/"research"/"queue.json"
            if queue.exists():
                task=read(queue)
                for name in task["names"][task.get("committed",0):task["position"]+1]:
                    e=data["files"].get(name)
                    if not e or not e.get("id"):continue
                    side=queue.parent/f'{e["id"]:06}.json'
                    if not side.is_file():continue
                    checkpoint=read(side)
                    if checkpoint.get("name")!=name or checkpoint.get("sha256")!=e.get("sha256"):continue
                    report=checkpoint["report"]
                    if report.get("partial") and e.get("report") and not e["report"].get("search_error"):continue
                    e.update(report=report,research="Đã có nguồn" if report["sources"] else "Đã đọc nhãn")
            for name,e in data["files"].items():
                if project["kind"]=="pdf":break
                if e.get("assets") or e.get("inbox"):
                    e["missing"]=not all(p.is_file() for p in self.paths(project,name,e))
        return data

    def stage(self,project,photos,filename):
        """Keep manually selected angles together, outside the user's source folder."""
        data=self.progress(project)
        files=data["files"]
        key=hashlib.sha256(b"".join(photos)).hexdigest()
        name=next((n for n,e in files.items() if e.get("inbox")==key),None)
        if not name:
            name=filename
            if name in files:name=f"{Path(filename).stem} ({key[:10]}).png"
        directory=self.progress_path(project).parent/"inbox"/key
        directory.mkdir(parents=True,exist_ok=True)
        for i,raw in enumerate(photos):
            path=directory/f"{i}.png"
            if not path.exists():path.write_bytes(raw)
            elif path.read_bytes()!=raw:raise ValueError("Ảnh đã lưu không khớp dữ liệu.")
        files.setdefault(name,dict(inbox=key,angles=len(photos),sha256=hashlib.sha256(photos[0]).hexdigest(),
                                   missing=False,research="Chưa tìm",written=False))
        if project["kind"]!="pdf":
            from auto_upload.photo_store import number_files
            number_files(data)
        write_record(self.progress_path(project),data)
        return name

    def paths(self,project,name,entry):
        if entry.get("assets"):
            from auto_upload.photo_store import image_path
            root=self.progress_path(project).parent
            return [image_path(root,h)/("original."+fmt) for h,fmt in entry["assets"] if fmt in ("png","jpeg","webp")]
        if entry.get("inbox"):
            root=self.progress_path(project).parent/"inbox"
            folder=(root/entry["inbox"]).resolve()
            if folder.parent!=root.resolve():raise ValueError("Đường dẫn ảnh không hợp lệ.")
            return [folder/f"{i}.png" for i in range(entry["angles"])]
        return [Path(project["folder"])/name]

    def sync(self,project,items,data):
        files=data["files"]
        folder=project["kind"]=="folder"
        mapped={r["path"].name:r for r in items}
        if folder:
            for entry in files.values():
                if not entry.get("trashed") and entry.get("record") and entry["record"] not in mapped:
                    entry.pop("record",None)
                    entry["written"]=False
        else:
            for name in list(files):
                if project["kind"]=="pdf":del files[name]
        index=Path(project["index"])
        for r in items:
            info=r.get("photo_source") or {}
            if folder or info.get("file") in files:
                entry=files.get(info.get("file"))
                if not entry or entry["sha256"]!=info.get("sha256"):continue
                entry["record"]=r["path"].name
                entry["missing"]=not self.paths(project,info["file"],entry)[0].is_file()
            else:
                entry=files.setdefault(r["photo"].relative_to(index.parent).as_posix(),{})
                entry["record"]=r["path"].relative_to(index.parent).as_posix()
                if project["kind"]=="library":
                    entry["missing"]=not r["photo"].is_file()
            research=entry.get("research") if entry.get("report") else r["research"]
            entry.update(sku=r["sku"],written=r["valid"],approved=r["ok"],article=r["state"],
                         seo=r["score"],research=research,web=r["remote"])
        if project["kind"]!="pdf":
            from auto_upload.photo_store import number_files
            number_files(data)
        write_record(self.progress_path(project),data)
