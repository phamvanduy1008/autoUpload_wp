"""Local image comparison. Results never enter Gemini input or product records."""
from pathlib import Path
import cv2
import numpy as np
from PySide6.QtCore import QThread
from auto_upload.projects import read


def feature(path):
    raw=cv2.imdecode(np.fromfile(str(path),np.uint8),cv2.IMREAD_REDUCED_COLOR_2)
    if raw is None:return None
    x,y,w,h=cv2.boundingRect((raw.min(axis=2)<195).astype(np.uint8))
    return cv2.resize(raw[y:y+h,x:x+w] if w and h else raw,(48,48),interpolation=cv2.INTER_AREA)


class ReferenceTask(QThread):
    def __init__(self,photo,entries,cache=None,stop=None):
        super().__init__()
        self.photo=photo
        self.cache=cache if cache is not None else {}
        self.stop=stop
        self.entries=entries
        self.results=[]
        self.checked=0
        self.error=""

    def run(self):
        try:
            target=feature(self.photo)
            if target is None:raise ValueError("Không đọc được ảnh.")
            for project in self.entries:
                root=Path(project["index"]).parent
                try:rows=read(Path(project["index"]))
                except (ValueError,OSError):continue
                for row in rows:
                    if self.isInterruptionRequested() or (self.stop and self.stop()):return
                    try:
                        path=(root/row["image_path"]).resolve()
                        if not path.is_relative_to(root) or not path.is_file():continue
                        if path not in self.cache:self.cache[path]=feature(path)
                        image=self.cache[path]
                        if image is None:continue
                        self.checked+=1
                        distance=float(cv2.absdiff(image,target).mean())
                        if distance>32:continue
                        title=row.get("name")
                        if not title:
                            info=(root/row["json_path"]).resolve()
                            if info.is_relative_to(root):title=read(info).get("Tên sản phẩm")
                        self.results.append((distance,project["name"],title or path.name,str(row.get("sku") or "")))
                        self.results.sort()
                        del self.results[3:]
                    except (OSError,cv2.error,ValueError,KeyError,TypeError):continue
        except Exception as exc:self.error=str(exc)[:160]
