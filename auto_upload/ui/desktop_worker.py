import os
from threading import Event
from PySide6.QtCore import QThread, Signal
from auto_upload.automation import types, genai
from auto_upload.content.batch_rate import BatchRate
from auto_upload.content.product_assets import photo_path
from auto_upload.job_queue import WritingQueue, AUTO_WRITE
from auto_upload.content.model_pool import model_order, transient
from auto_upload.catalogue_jobs import (Registry, Shop, generate, repair_saved, publisher, friendly, now, MIN_LEAD, secret,
                            article_for, digest, read, sidecar, httpx)


class Jobs(QThread):
    progress=Signal(int,str,str)
    writing=Signal(str,str,str)
    categories=Signal(list)
    def __init__(self,job,rows,site,user,model,parent=None,fallback=None):
        super().__init__(parent)
        self.project_id=getattr(getattr(parent,"store",None),"project_id","")
        self.fallback=fallback
        self.complex_model=os.getenv("GEMINI_COMPLEX_MODEL","").strip()
        self.job,self.rows,self.site,self.user,self.model=job,rows,site,user,model
        self.stop=Event()
        self.paused=Event()
        self.completed_skus=[]
        self.failures=0
        self.done=0
        self.repairs_total=self.repairs_done=0

    def process(self,row):
        job=self.job
        sku=row["sku"]
        if job=="Kết nối":
            self.shop.pub.check()
            return "WordPress và WooCommerce đã kết nối" if self.shop.pub.woo else "WordPress đã kết nối"
        if job=="Tải danh mục":
            entries=[]
            for page in range(1,1001):
                batch,headers=self.shop.pub.request("GET","wc/v3/products/categories",with_headers=True,
                    params={"page":page,"per_page":100,"_fields":"id,name,parent"})
                entries.extend(batch)
                total=headers.get("X-WP-TotalPages","")
                if len(batch)<100 or (total.isdecimal() and page>=int(total)):
                    self.categories.emit(entries)
                    return f"Đã đọc {len(entries)} danh mục"
            raise ValueError("Danh mục vượt giới hạn một lượt tải.")
        if job=="Đồng bộ":
            z=self.shop.sync(sku)
            return f'#{z["id"]} · {z["status"]}'
        if job=="Hủy lịch":
            return self.shop.schedule(sku,row["pid"],None,"future",row["due"])
        if job=="Đăng ngay" and row["pid"]:
            return self.shop.publish_now(sku,row["pid"])
        if job=="Hẹn giờ" and row["pid"]:
            return self.shop.schedule(sku,row["pid"],row["when"],row["remote"],row["due"])
        path=row["path"]
        product=read(path)
        if product.get("Mã sản phẩm")!=sku or digest(product)!=row["source"]:
            raise ValueError("Dữ liệu PDF đã thay đổi. Hãy tải lại.")
        if job in ("Viết AI","Viết lại",AUTO_WRITE):
            article=sidecar(path)
            force=job=="Viết lại"
            if article.is_file():
                try:
                    existing=article_for(path,product)
                except (KeyError,ValueError,TypeError,AttributeError):
                    existing=None
                if existing:
                    newer=article.stat().st_mtime_ns!=row.get("before")
                    if newer and "before" in row:
                        return "Đã khôi phục bài lưu trước khi gián đoạn"
                    if job=="Viết AI":
                        return "Đã có nội dung"
                    if job==AUTO_WRITE:
                        approved=self.store.approved().get(str(path))==digest(existing["content"])
                        if approved or not row.get("retry_article") or newer:
                            return "Đã có nội dung"
                        force=True
            model=self.model
            fallback=self.fallback if row.get("use_fallback",True) else ""
            description=(product.get("Mô tả sản phẩm") or "").split()
            if row.get("use_fallback",True) and self.complex_model and (len(description)>=180 or
                                       len(product.get("Thông tin từ mô tả") or {})>=8):
                model=self.complex_model
                fallback=",".join(model_order(model,",".join(filter(None,(self.model,fallback))))[1:])
                self.writing.emit(sku,"Chọn model",f"{model} · sản phẩm nhiều thông tin")
            return generate(path,product,model,self.client,self.rate,force,
                            notify=lambda stage,detail:self.writing.emit(sku,stage,detail),fallback=fallback,
                            distinct=row.get("distinct",False),feedback=row.get("review_feedback",""),
                            repairs=row.get("repairs",2),task_id=row.get("queue_id"))
        if job=="Đăng ngay":
            content=article_for(path,product)["content"]
            if self.store.approved().get(str(path))!=digest(content):
                raise ValueError("Nội dung đã thay đổi. Hãy duyệt lại bài.")
            price=self.store.prices().get(sku,product.get("Giá quy đổi (VND)",{}).get("Giá bán lẻ đề xuất"))
            if not price or price!=row["price"] or not photo_path(path,product).is_file():
                raise ValueError("Thiếu ảnh hoặc giá đã thay đổi. Hãy kiểm tra lại.")
            self.shop.draft(path,product,expected_content=digest(content),expected_price=price)
            pid=self.store.remote()[sku][0]
            return self.shop.publish_now(sku,pid,expected_price=price)
        if job=="Hẹn giờ":
            if row["when"]<now()+MIN_LEAD:
                raise ValueError("Giờ đăng quá gần.")
            approved=self.store.approved().get(str(path))
            if approved!=digest(article_for(path,product)["content"]):
                raise ValueError("Bài chưa được duyệt hoặc vừa thay đổi")
            self.shop.draft(path,product,expected_content=approved,expected_price=row["price"])
            pid=self.store.remote()[sku][0]
            return self.shop.schedule(sku,pid,row["when"],"draft")
        return self.shop.draft(path,product,replace=job=="Cập nhật nháp")

    def ready(self):
        while self.paused.is_set() and not self.stop.wait(.25):pass
        return not self.stop.is_set()

    def run_writing(self,queue):
        drafts=[r for r in self.rows if not r.get("repair_hash")]
        repairs=[r for r in self.rows if r.get("repair_hash")]
        self.done=len(repairs)
        self.repairs_total=len(repairs)
        for row in drafts:
            if not self.ready():return
            self.rate.begin()
            sku=row["sku"]
            task=row.get("queue_id")
            if task:queue.transition(task,"running")
            self.progress.emit(self.done,sku,"Đang xử lý…")
            halt=False
            state="done"
            try:
                if self.fallback and row.get("use_fallback",True):
                    delay=self.rate.models.wait_seconds(self.model,self.fallback)
                    if delay:
                        self.writing.emit(sku,"Chờ model",f"Tất cả model đang tạm nghỉ · {delay:.0f}s")
                        self.rate.sleep(delay)
                message=self.process(row)
                if task and message.startswith("Đã viết") and row.get("repairs",2):
                    article=read(sidecar(row["path"]))
                    if article.get("repair_body"):
                        repairs.append(queue.defer(row,article,self.rate.spent()))
                        self.repairs_total=len(repairs)
                        state="repair_pending"
                        message+=" · đã lưu, chờ sửa"
            except Exception as exc:
                self.failures+=1
                state="failed"
                message="Lỗi · "+friendly(exc)
                code=getattr(exc,"code",None) or getattr(getattr(exc,"response",None),"status_code",None)
                halt=code in (401,403,429) and not transient(exc)
            self.done+=1
            if task and state!="repair_pending":queue.transition(task,state,message)
            self.store.log(sku,self.job,message)
            self.progress.emit(self.done,sku,message)
            if halt:return
        for index,row in enumerate(repairs,1):
            if not self.ready():return
            sku=row["sku"]
            task=row["queue_id"]
            self.rate.begin(row["spent"])
            queue.transition(task,"repair_running")
            self.writing.emit(sku,"Hàng sửa",f'{index}/{len(repairs)} · còn {max(0,120-row["spent"]):.0f}s')
            try:
                self.rate.remaining()
                message=repair_saved(row,self.store,self.client,self.rate,self.model,
                    self.fallback if row.get("use_fallback",True) else "",
                    lambda stage,detail:self.writing.emit(sku,stage,detail))
            except Exception as exc:
                message="Cần kiểm tra · giữ bản ban đầu · "+friendly(exc)
            queue.transition(task,"done",message)
            self.store.log(sku,"Viết · sửa",message)
            self.repairs_done=index
            self.writing.emit(sku,"Kết quả sửa",message)

    def run(self):
        self.store=Registry(self.site)
        self.store.project_id=self.project_id
        queue=WritingQueue(self.store.db) if self.job.startswith("Viết") else None
        self.shop=self.client=None
        try:
            if self.job.startswith("Viết"):
                self.rate=BatchRate()
                opts=types.HttpOptions(timeout=45000,retry_options=types.HttpRetryOptions(attempts=1))
                self.client=genai.Client(api_key=secret("gemini","GEMINI_API_KEY"),http_options=opts)
                self.run_writing(queue)
                return
            self.shop=Shop(publisher(self.site,self.user),self.store)
            for i,row in enumerate(self.rows):
                if not self.ready():break
                sku=row["sku"]
                self.progress.emit(i,sku,"Đang xử lý…")
                halt=False
                try:
                    message=self.process(row)
                    self.completed_skus.append(sku)
                except Exception as exc:
                    self.failures+=1
                    message="Lỗi · "+friendly(exc)
                    halt=(isinstance(exc,httpx.TransportError) or
                          getattr(getattr(exc,"response",None),"status_code",0) in (401,403,429,500,502,503,504)
                          or getattr(exc,"code",0)==429)
                self.done=i+1
                self.store.log(sku,self.job,message)
                self.progress.emit(self.done,sku,message)
                if halt:break
        except Exception as exc:
            self.failures+=1
            msg="Lỗi · "+friendly(exc)
            self.store.log("",self.job,msg)
            self.progress.emit(self.done,"",msg)
        finally:
            if self.shop:self.shop.pub.close()
            try:
                if isinstance(getattr(self,"rate",None),BatchRate):
                    self.rate.close(self.client)
            finally:
                if self.client:self.client.close()
                self.store.close()

