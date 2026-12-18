"""Catalogue desktop jobs. WordPress owns the publication clock."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

import httpx

from auto_upload.automation import (FAST_VERSION, writer_key, HOME, Publisher, digest, optimized, prepare, read,
                        reuse, save, secret, sidecar, valid_url, write_record)
from auto_upload.content.gemini_content import validate
from auto_upload.content.product_assets import photo_path
from auto_upload.content.seo_checks import require_length, editorial_issues, audit
import json

VN = timezone(timedelta(hours=7))
UTC = timezone.utc
STAMP = "%Y-%m-%dT%H:%M:%S"
MIN_LEAD = timedelta(minutes=5)


def now():
    return datetime.now(VN)


def utc_string(dt):
    if dt.tzinfo is None:
        raise ValueError("Thiếu múi giờ")
    return dt.astimezone(UTC).strftime(STAMP)


def from_server(text):
    dt = datetime.fromisoformat(text.replace("Z","+00:00"))
    return (dt if dt.tzinfo else dt.replace(tzinfo=UTC)).astimezone(VN)


def slots(count,start,end,gap,limit,days,fixed=()):
    """First date is inclusive. Absolute times in the fixed list override the interval."""
    if not days or not set(days)<=set(range(7)) or limit<1 or gap<1 or start.tzinfo is None:
        raise ValueError("Kiểm tra thứ trong tuần, khoảng cách và số bài.")
    if not fixed and start.time()>end:
        raise ValueError("Giờ kết thúc phải sau giờ bắt đầu.")
    if len(set(fixed))!=len(fixed):
        raise ValueError("Trùng khung giờ.")
    dates=[]
    day=start
    while len(dates)<count:
        if day.weekday() in days:
            if fixed:
                choices=[datetime.combine(day.date(),t,VN) for t in sorted(fixed)]
            else:
                t=day
                choices=[]
                while t.date()==day.date() and t.time()<=end and len(choices)<limit:
                    choices.append(t)
                    t+=timedelta(minutes=gap)
            dates.extend(choices[:limit])
        day+=timedelta(days=1)
    return dates[:count]


class Registry:
    def __init__(self,site,path=None):
        self.site=site
        self.project_id=""
        HOME.mkdir(exist_ok=True)
        self.db=sqlite3.connect(path or HOME/'desktop.sqlite',timeout=12)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS remote(site TEXT,sku TEXT,pid INTEGER,status TEXT,due TEXT,
          PRIMARY KEY(site,sku));
        CREATE TABLE IF NOT EXISTS product_links(
          site TEXT,sku TEXT,pid INTEGER,status TEXT,url TEXT,changed TEXT,PRIMARY KEY(site,sku));
        CREATE TABLE IF NOT EXISTS approvals(site TEXT,path TEXT,hash TEXT,PRIMARY KEY(site,path));
        CREATE TABLE IF NOT EXISTS titles(site TEXT,sku TEXT,name TEXT,PRIMARY KEY(site,sku));
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at TEXT,site TEXT,sku TEXT,job TEXT,message TEXT);
        CREATE TABLE IF NOT EXISTS event_projects(event_id INTEGER PRIMARY KEY,project TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS prices(site TEXT,sku TEXT,price INTEGER,PRIMARY KEY(site,sku));
        CREATE TABLE IF NOT EXISTS price_history(id INTEGER PRIMARY KEY,site TEXT,sku TEXT,price INTEGER,at TEXT);
        CREATE TABLE IF NOT EXISTS category_map(site TEXT,group_name TEXT,term_id INTEGER,
          PRIMARY KEY(site,group_name));
        CREATE TABLE IF NOT EXISTS source_cache(path TEXT PRIMARY KEY,mtime INTEGER,size INTEGER,data TEXT);
        """)

    def remember(self,obj):
        due=from_server(obj["date_gmt"]).isoformat() if obj["status"]=="future" else ""
        with self.db:
            if obj.get("name"):
                self.db.execute("INSERT OR REPLACE INTO titles VALUES(?,?,?)",(self.site,obj["sku"],obj["name"]))
            self.db.execute("INSERT OR REPLACE INTO remote VALUES(?,?,?,?,?)",
                            (self.site,obj["sku"],int(obj["id"]),obj["status"],due))

            self.db.execute("""
                INSERT INTO product_links(site,sku,pid,status,url,changed) VALUES(?,?,?,?,?,?)
                ON CONFLICT(site,sku) DO UPDATE SET
                    url=excluded.url, pid=excluded.pid, status=excluded.status,
                    changed=CASE WHEN pid=excluded.pid AND status=excluded.status
                                 THEN changed ELSE excluded.changed END
                """,(self.site,obj["sku"],int(obj["id"]),obj["status"],
                     obj.get("permalink") or obj.get("link") or "",now().isoformat()))

    def product_links(self):
        return self.db.execute("""
            SELECT r.sku,r.pid,r.status,t.name,l.url
            FROM remote r LEFT JOIN titles t ON t.site=r.site AND t.sku=r.sku
            LEFT JOIN product_links l ON l.site=r.site AND l.sku=r.sku
                AND l.pid=r.pid AND l.status=r.status
            WHERE r.site=? AND r.status IN ('publish','draft','future') AND r.pid>0
            ORDER BY l.changed DESC,r.rowid DESC
            """,(self.site,)).fetchall()

    def remote(self):
        return {sku:(pid,status,due) for sku,pid,status,due in self.db.execute(
            "SELECT sku,pid,status,due FROM remote WHERE site=?",(self.site,))}

    def approve(self,path,article):
        require_length(article["content"])
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO approvals VALUES(?,?,?)",
                            (self.site,str(path),digest(article["content"])))

    def approved(self):
        return dict(self.db.execute("SELECT path,hash FROM approvals WHERE site=?",(self.site,)))

    def log(self,sku,job,message):
        with self.db:
            event=self.db.execute("INSERT INTO events(at,site,sku,job,message) VALUES(?,?,?,?,?)",
                            (now().strftime("%d/%m %H:%M:%S"),self.site,sku,job,message))

            if self.project_id:
                self.db.execute("INSERT INTO event_projects VALUES(?,?)",(event.lastrowid,self.project_id))

    def project_events(self,skus,limit=500,writing=False):
        # Older events only carry the site and SKU.
        if not self.project_id:return []
        known=set(skus)-{""}
        rows=self.db.execute("""SELECT at,sku,job,message,p.project FROM events e
            LEFT JOIN event_projects p ON p.event_id=e.id
            WHERE site=? AND (p.project=? OR p.project IS NULL)
            AND (?=0 OR job LIKE 'Viết%') ORDER BY e.id DESC""",(self.site,self.project_id,int(writing)))
        result=[]
        for at,sku,job,message,project in rows:
            if project or sku in known:
                result.append((at,sku,job,message))
                if len(result)>=limit:break
        return result

    def prices(self):
        return dict(self.db.execute("SELECT sku,price FROM prices WHERE site=?",(self.site,)))

    def indexed_products(self,index,loader=None):
        from auto_upload.automation import records
        prefix=str(index.resolve().parent)+str(Path("/"))
        cache={path:(mtime,size,data) for path,mtime,size,data in self.db.execute(
            "SELECT path,mtime,size,data FROM source_cache WHERE substr(path,1,?)=?",
            (len(prefix),prefix))}
        refreshed=[]
        def indexed_read(path):
            stat=path.stat()
            signature=(stat.st_mtime_ns,stat.st_size)
            key=str(path)
            cached=cache.pop(key,None)
            if cached and cached[:2]==signature:
                return json.loads(cached[2])
            product=read(path)
            refreshed.append((key,*signature,json.dumps(product,ensure_ascii=False)))
            return product
        with self.db:
            yield from (loader or records)(index,None,reader=indexed_read)
            self.db.executemany("INSERT OR REPLACE INTO source_cache VALUES(?,?,?,?)",refreshed)
            self.db.executemany("DELETE FROM source_cache WHERE path=?",((path,) for path in cache))

    def set_prices(self, prices):
        if any(not sku or (price is not None and (type(price) is not int or price<=0))
               for sku,price in prices.items()):
            raise ValueError("Giá bán lẻ phải là số nguyên VND lớn hơn 0.")
        with self.db:
            for sku,price in prices.items():
                if price is None:
                    self.db.execute("DELETE FROM prices WHERE site=? AND sku=?",(self.site,sku))
                else:
                    self.db.execute("INSERT OR REPLACE INTO prices VALUES(?,?,?)",(self.site,sku,price))
                self.db.execute("INSERT INTO price_history(site,sku,price,at) VALUES(?,?,?,?)",
                                (self.site,sku,price,now().isoformat()))

    def category_for(self,product):
        for name in (product.get("Nhóm hàng"),product.get("Tiêu đề bảng")):
            if name:
                found=self.db.execute("SELECT term_id FROM category_map WHERE site=? AND group_name=?",
                                      (self.site,name)).fetchone()
                if found:return found[0]
        return None

    def set_category(self,group,term_id):
        with self.db:
            if term_id:
                self.db.execute("INSERT OR REPLACE INTO category_map VALUES(?,?,?)",(self.site,group,term_id))
            else:
                self.db.execute("DELETE FROM category_map WHERE site=? AND group_name=?",(self.site,group))

    def close(self):
        self.db.close()


def article_for(path,product):
    a=read(sidecar(path))
    if a.get("source")!=digest(product):
        raise ValueError("Dữ liệu nguồn đã thay đổi, cần viết lại.")
    validate(json.dumps(a["content"]))
    return a


def generate(path,product,model,client,rate,force,notify=None,fallback=None,distinct=False,feedback="",repairs=2,task_id=None):
    settings={}
    if repairs!=2:settings["repairs"]=max(0,min(2,int(repairs)))
    if distinct:
        settings["distinct"]=True
        previous=article_for(path,product)["content"]
        settings["default"]=(
            "Viết lại với góc tiếp cận khác. Chọn chi tiết phân biệt có trong nguồn làm chủ đề mới. "
            "Không lặp tiêu đề và từ khóa cũ sau đây. Chỉ dùng dữ liệu sản phẩm để kiểm chứng nội dung. "
            +json.dumps({key:previous[key] for key in ("title","focus_keyword")},ensure_ascii=False))
    if feedback:
        previous=article_for(path,product)["content"]
        settings["revision"]={
            "feedback":feedback,
            "previous":{key:previous[key] for key in
                        ("title","focus_keyword","seo_title","meta_description","short_description","content_html")},
        }
    from auto_upload.content.template_prompt import ensure,instructions
    template=ensure(product,client,rate,model,fallback,notify)
    if template:
        settings["default"]=settings.get("default","")+instructions(template)
    key,parts,_=prepare(path,product,model,settings,True)
    key=writer_key(key if repairs==2 else digest([key,settings["repairs"]]))
    cache=HOME/"cache"
    if reuse(path,product,cache,key,force):
        return "Đã dùng bài có sẵn"
    from auto_upload.content.batch_rate import BatchRate
    if isinstance(rate,BatchRate):
        settings["repairs"]=0 if task_id else repairs
    result=optimized(client,rate,model,key,parts,FAST_VERSION,product,"fast",settings,fallback,notify=notify)
    if isinstance(rate,BatchRate):
        result["writing_task"]=task_id
        result["write_seconds"]=round(rate.spent(),3)
        if not repairs:result.pop("repair_body",None)
    if template:
        result["template"]={k:template[k] for k in ("prompt","version","model")}
    if feedback:
        result["review_feedback"]=feedback
    problems=editorial_issues(product,result)
    if problems:
        # Never replace the last usable article or populate the finished cache.
        result["source"]=digest(product)
        report=result["seo_preflight"]=audit(product,result["content"])
        write_record(HOME/"pending_editor"/(digest(str(path.resolve()))+".json"),result)
        score=sum(v is True for v in report["checks"].values())
        return (f'Chờ bổ sung · {report["main_words"]} từ · SEO {score}/19 · '
                +", ".join(problems[:3])+" · chưa thay bản trên máy"
                +(" · "+result["rewrite_error"] if result.get("rewrite_error") else ""))
    require_length(result["content"])
    if notify:notify("Đang lưu","Lưu nội dung và bản xem trước")
    save(path,product,result)
    if not result.get("repair_body"):
        write_record(cache/(key+".json"),result)
    return f'Đã viết · {result["model"]} · {result["usage"]["total"]} token'


def repair_saved(row,store,client,rate,model,fallback,notify):
    """Patch only the recorded draft, keeping a better prior version if the edit regresses."""
    from auto_upload.content.optimized_writer import CallLog,fast_article,RULES
    path=row["path"]
    product=read(path)
    original=article_for(path,product)
    def current():
        return (digest(read(path))==row["source"] and digest(read(sidecar(path)))==row["repair_hash"]
                and store.approved().get(str(path))!=digest(original["content"]))
    if not current():return "Bỏ qua sửa · bài đã duyệt hoặc đã thay đổi"
    from auto_upload.content.template_prompt import instructions
    log=CallLog(fallback,notify)
    try:
        candidate=fast_article(client,rate,model,original["key"],None,FAST_VERSION,product,log,
                               RULES+instructions(original.get("template")),row.get("repairs",2),saved=original["repair_body"],
                               notify=notify,distinct=row.get("distinct",False),
                               revision={"feedback":row["review_feedback"]} if row.get("review_feedback") else None)
    except Exception as exc:
        candidate=None
        reason=friendly(exc)
    else:
        reason=candidate.get("rewrite_error","")
    def rank(data):
        check=audit(product,data["content"])
        return (-sum(len(v) for v in data.get("fact_check",{}).values()),
                not data["content"]["requires_review"],sum(x is True for x in check["checks"].values()),
                -len(data["attempts"][-1]["issues"]),-abs(check["main_words"]-1100))
    keep=bool(candidate and not editorial_issues(product,candidate) and rank(candidate)>rank(original))
    result=dict(original)
    if keep:
        for k in ("content","fact_check"):result[k]=candidate[k]
    result.pop("repair_body",None)
    result["calls"]=original["calls"]+list(log)
    result["attempts"]=original["attempts"]+(candidate["attempts"] if candidate else [])
    result["usage"]={k:sum(x.get("usage",{}).get(k) or 0 for x in result["calls"])
                     for k in ("input","output","thinking","total")}
    result["repair_seconds"]=round(rate.spent()-row["spent"],3)
    result["repair_status"]=reason or ("improved" if keep else "kept")
    if not current():return "Bỏ qua sửa · bài đã duyệt hoặc đã thay đổi"
    save(path,product,result)
    if len(result["key"])==64 and all(c in "0123456789abcdef" for c in result["key"]):
        write_record(HOME/"cache"/(result["key"]+".json"),result)
    detail="Đã sửa" if keep else "Giữ bản đã lưu"
    return f'{detail} · {result["usage"]["total"]} token'+(f" · {reason}" if reason else "")


def publisher(url,user):
    from auto_upload import channels
    url=valid_url(url)
    if channels.active and channels.active.get("id") and (url,user)!=(channels.active["url"],channels.active["user"]):
        raise ValueError("Kênh đã thay đổi. Kiểm tra lại website.")
    if channels.active and channels.active["mode"]=="wp" and url==channels.active["url"]:
        return Publisher(dict(url=url,user=user,mode="wp",rpm=15),
                         secret("wp:"+url+":"+user,"CATALOGUE_WP_PASSWORD"),"",HOME/"wordpress.sqlite")
    if not user:
        raise ValueError("Thiếu tài khoản WordPress trong .env")
    site=dict(url=url,user=user,mode="woo",rpm=15,consumer_key=secret("woo-key:"+url,"CATALOGUE_WOO_KEY"),
              existing_terms_only=True,fallback_category="san-pham-khac" if url=="https://bia89khamthien.com" else "",
              description_only_specs=url=="https://bia89khamthien.com")
    return Publisher(site,secret("wp:"+url+":"+user,"CATALOGUE_WP_PASSWORD"),
                     secret("woo-secret:"+url,"CATALOGUE_WOO_SECRET"),HOME/"wordpress.sqlite")


class Shop:
    def __init__(self,pub,store):
        self.pub,self.store=pub,store

    def sync(self,sku):
        p=self.pub
        result=p.request("GET",p.route,params={"sku":sku,"status":"any","context":"edit",
                         "per_page":10,"_fields":"id,sku,status,date_gmt,name,regular_price,images,permalink,description"})
        if len(result)!=1 or result[0]["sku"]!=sku:
            raise ValueError("Không tìm thấy đúng một sản phẩm theo SKU. Kiểm tra trên web.")
        row=result[0]
        self.store.remember(row)
        return row

    def draft(self,path,product,replace=False,*,expected_content=None,expected_price=None):
        sku=product["Mã sản phẩm"]
        article=article_for(path,product)
        override=self.store.prices().get(sku)
        photo=photo_path(path,product)
        product=dict(product)
        if photo.is_file():
            product["Ảnh"]=photo.name
        if override is not None:
            product["Giá quy đổi (VND)"]={**product.get("Giá quy đổi (VND)",{}),"Giá bán lẻ đề xuất":override}
        p=self.pub
        found=p.request("GET",p.route,params={"sku":sku,"status":"any","context":"edit","per_page":10})
        if found:
            if len(found)!=1 or found[0]["sku"]!=sku:
                raise ValueError("Trùng SKU trên web")
            row=found[0]
            self.store.remember(row)
            if row["status"]!="draft" or not replace:
                raise ValueError(f'Đã có #{row["id"]} ({row["status"]}). Không ghi đè.')
            p.remember(p.route,sku,row)
        elif replace:
            raise ValueError("Không tìm thấy bản nháp để cập nhật")
        else:
            mapping=p.db.execute("SELECT object_id FROM objects WHERE site=? AND route=? AND identity=?",
                                 (p.url,p.route,sku)).fetchone()
            if mapping:
                raise ValueError("Có yêu cầu cũ chưa đối chiếu được. Kiểm tra trên web trước.")
        if not product.get("Giá quy đổi (VND)",{}).get("Giá bán lẻ đề xuất"):
            raise ValueError("Thiếu giá bán lẻ")
        if expected_content and (digest(article["content"])!=expected_content or
                                 product["Giá quy đổi (VND)"]["Giá bán lẻ đề xuất"]!=expected_price):
            raise ValueError("Bài hoặc giá vừa thay đổi. Hãy kiểm tra lại.")
        saved=p.publish(path,product,article["content"],status="draft",preview=False,update=replace,
                        category_id=self.store.category_for(product),create_only=not replace)
        if saved.get("sku")!=sku or saved.get("status")!="draft":
            raise ValueError("Cần đối chiếu trạng thái trên web")
        self.store.remember(saved)
        if saved.get("yoast_check",{}).get("unverified"):
            return f'Nháp #{saved["id"]} · Cần kiểm tra Yoast'
        return f'Đã lưu nháp #{saved["id"]}'

    def schedule(self,sku,pid,when,expected,previous_due=None):
        if expected not in ("draft","future") or (when is None and expected!="future"):
            raise ValueError("Chỉ đặt lịch cho bản nháp hoặc sửa lịch đã có")
        p=self.pub
        if when and when<now()+MIN_LEAD:
            raise ValueError("Giờ đăng phải cách hiện tại ít nhất 5 phút.")
        row=self.sync(sku)
        if row["id"]!=pid or row["status"]!=expected:
            raise ValueError("Trạng thái trên web đã thay đổi. Đã dừng để tránh ghi đè.")
        if when:require_length({"content_html":row.get("description")})
        if previous_due and from_server(row["date_gmt"])!=from_server(previous_due):
            raise ValueError("Giờ đăng đã thay đổi trên web. Đã đồng bộ, hãy kiểm tra lại.")
        route=f"wp/v2/product/{int(pid)}"
        fields={"context":"edit","_fields":"id,status,type,date_gmt,modified_gmt,link"}
        before=p.request("GET",route,params=fields)
        if (before.get("type")!="product" or before["id"]!=pid or before["status"]!=expected
            or (expected=="future" and from_server(before["date_gmt"])<=now()+timedelta(minutes=1))):
            raise ValueError("Sản phẩm đã thay đổi hoặc quá sát giờ đăng.")
        if when and when<now()+MIN_LEAD:
            raise ValueError("Không đủ thời gian đặt lịch. Hãy chọn giờ muộn hơn.")
        target="future" if when else "draft"
        change={"status":target,"date_gmt":utc_string(when or now())}
        try:
            p.request("POST",route,json=change,params=fields)
        except httpx.TransportError:
            # A lost response can still mean a committed schedule. Never repeat the POST.
            pass
        after=p.request("GET",route,params=fields)
        if after.get("id")==pid and after.get("status") in ("future","draft","publish"):
            self.store.remember(dict(after,sku=sku))
        if after["id"]!=pid or after["status"]!=target or (
            when and from_server(after["date_gmt"])!=when.replace(microsecond=0)):
            raise ValueError("Máy chủ chưa xác nhận đúng lịch. Cần đồng bộ lại.")
        return "Đã hủy lịch, về nháp" if not when else "Web xác nhận "+when.strftime("%d/%m/%Y %H:%M")

    def publish_now(self,sku,pid,*,expected_price=None):
        row=self.sync(sku)
        if row["id"]!=pid or row["status"]!="draft":
            raise ValueError("Chỉ xuất bản bản nháp đã đối chiếu.")
        require_length({"content_html":row.get("description")})
        from decimal import Decimal
        if (not row.get("images") or not row.get("regular_price")
                or Decimal(row["regular_price"])<=0
                or (expected_price is not None and Decimal(row["regular_price"])!=Decimal(str(expected_price)))):
            raise ValueError(f"Nháp #{pid} cần kiểm tra ảnh và giá trước khi đăng.")
        try:
            self.pub.request("PUT",f"{self.pub.route}/{pid}",json={"status":"publish"})
        except httpx.TransportError:
            # Never repeat an uncertain publication. Re-read the server state.
            pass
        checked=self.sync(sku)
        if checked["id"]!=pid or checked["status"]!="publish":
            raise ValueError("Chưa xác nhận được trạng thái xuất bản.")
        return f"Đã xuất bản #{pid}"


def friendly(exc):
    from auto_upload.content.batch_rate import BudgetExpired
    if isinstance(exc,BudgetExpired):return str(exc)
    if getattr(exc,"code",None)==503:
        if "high demand" in str(getattr(exc,"message","")).lower():
            return "503 · Gemini đang quá tải. Hãy thử lại sau."
        return "503 · Dịch vụ tạm thời không sẵn sàng."
    if isinstance(exc,httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code} · Kiểm tra quyền hoặc trạng thái website"
    if isinstance(exc,httpx.TransportError):
        return "Mất kết nối · đồng bộ lại trước khi thử tiếp"
    if type(exc) is ValueError:
        return str(exc)[:175]
    return type(exc).__name__+" "+str(getattr(exc,"code",""))

