from copy import deepcopy
from threading import Event
from time import monotonic
from PySide6.QtCore import QThread,Signal
from auto_upload.photo_store import upload, timestamp
from auto_upload.content.photo_import import Label,conflicts,images,research,usable_label,prepare_recognized
from auto_upload.pdf.product_json import write_record
from auto_upload.projects import read


class PhotoTask(QThread):
    progress=Signal(int,int,str,str)
    result=Signal(str,object)

    def __init__(self,projects,project,*,sources=None,options=None,names=None,config=None,force=False):
        super().__init__()
        self.projects,self.project=projects,project
        self.sources,self.options=sources,options or {}
        self.names,self.config,self.force=names,config,force
        self.stop=Event()
        self.gate=Event()
        self.gate.set()
        self.error=""
        self.summary=None

    def run(self):
        from auto_upload.catalogue_jobs import friendly
        try:
            if self.sources is not None:
                self.summary=upload(self.projects,self.project,self.sources,**self.options,
                    notify=lambda i,n,name:self.progress.emit(i,n,name,"Đang nhập"),
                    stop=self.stop.is_set)
            else:self.process()
        except Exception as exc:
            self.error=friendly(exc)

    def process(self):
        from auto_upload.catalogue_jobs import secret,friendly
        from auto_upload.content.batch_rate import BatchRate
        from google import genai
        from google.genai import types
        model,fallback=self.config
        opts=types.HttpOptions(timeout=45000,retry_options=types.HttpRetryOptions(attempts=1))
        client=genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=opts)
        rate=BatchRate()
        try:
            path=self.projects.progress_path(self.project)
            data=self.projects.progress(self.project,scan=True)
            queue=path.parent/"research"/"queue.json"
            task=dict(names=self.names,force=self.force,position=0)
            write_record(queue,task)
            from auto_upload.ui.photo_reference import ReferenceTask
            from auto_upload.photo_store import status
            refs=[p for p in self.projects.entries.values() if p["index"]!=self.project["index"] and not p.get("archived")]
            features={}
            for i,name in enumerate(self.names):
                self.gate.wait()
                if self.stop.is_set():break
                e=data["files"][name]
                if e.get("trashed") or e.get("missing"):continue
                start=monotonic()
                rate.begin()
                side=queue.parent/f'{int(e["id"]):06}.json'
                def notify(*parts):
                    self.progress.emit(i+1,len(self.names),name," · ".join(parts))
                def checkpoint(report):
                    write_record(side,dict(report=report,sha256=e.get("sha256"),name=name))
                notify("Nhận diện")
                previous=e.get("report") or {}
                if side.exists() and (not previous or previous.get("partial")):
                    saved=read(side)
                    if saved["name"]==name and saved.get("sha256")==e.get("sha256"):
                        previous=saved["report"]
                raw=None
                try:
                    if usable_label(previous) and not self.force and not (previous.get("search_error") or previous.get("partial")
                                                            or e.get("error") or "429" in previous.get("warning","")):
                        report=previous
                    else:
                        cached=usable_label(previous)
                        paths=self.projects.paths(self.project,name,e)
                        raw=[] if cached else images(paths)
                        if refs and "local_matches" not in e:
                            notify("Đối chiếu ảnh nội bộ")
                            match=ReferenceTask(paths[0],refs,features,self.stop.is_set)
                            match.run()
                            if self.stop.is_set():break
                            if not match.error:
                                e["local_matches"]=[dict(project=p,name=title,sku=sku) for _,p,title,sku in match.results]
                            notify(match.error or f"{len(match.results)} ứng viên · {match.checked} ảnh đã so")
                        report=research(client,rate,model,fallback,raw,e.get("hint",""),notify,
                                        cached=cached,checkpoint=checkpoint)
                        if previous.get("sources"):
                            known={s["text"] for s in report["sources"]+report.get("conflicts",[])}
                            identity=Label.model_validate(report["label"])
                            for source in previous["sources"]:
                                if source["text"] in known:continue
                                if conflicts(identity,source["text"]):continue
                                report["sources"].append(source)
                            if previous.get("verified") and cached and report["sources"]:report["verified"]=True
                        report["seconds"]=round(monotonic()-start,1)
                        report["at"]=timestamp()
                        checkpoint(report)
                    e["report"]=report
                    e["error"]=report["warning"] if report.get("search_error") and not usable_label(report) else ""
                    prepare_recognized(self.projects,self.project,name,e,raw)
                    e["research"]=status(e)
                except Exception as exc:
                    e["error"]=friendly(exc)
                    e["research"]=status(e)
                    write_record(path,data)
                self.result.emit(name,deepcopy(e))
                if i%15==14 or i==len(self.names)-1:
                    write_record(path,data)
                    task["committed"]=i+1
                task["position"]=i+1
                write_record(queue,task)
            write_record(path,data)
            task["committed"]=task["position"]
            write_record(queue,task)
        finally:
            rate.close(client)
            client.close()
