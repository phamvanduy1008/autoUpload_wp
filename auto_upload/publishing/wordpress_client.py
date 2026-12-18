"""Publish catalogue records through WordPress and WooCommerce REST."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit
import hashlib
import json
import sqlite3

import httpx
from auto_upload.content.gemini_content import IMAGE_MARKERS, Rate, check_public, slugify, validate, public_data
from auto_upload.content.product_summary import replace_summary,center_figure
from auto_upload.content.contact_footer import append_contact_footer
from auto_upload.content.seo_checks import YOAST, gtin


def valid_url(url):
    parsed = urlsplit(url)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Website phải dùng URL HTTPS và không chứa thông tin đăng nhập")
    return url.rstrip("/")


class Publisher:
    def __init__(self, profile, password, woo_secret, state, transport=None):
        self.url = valid_url(profile["url"])
        self.profile = profile
        self.woo = profile.get("mode")=="woo"
        self.wp_auth = (profile["user"],password)
        self.wc_auth = (profile.get("consumer_key",""),woo_secret)
        self.client = httpx.Client(timeout=30,follow_redirects=False,transport=transport)
        self.rate = Rate(profile.get("rpm",30))
        self.db = sqlite3.connect(state,timeout=30)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS objects(
          site TEXT, route TEXT, identity TEXT, object_id INTEGER, url TEXT,
          PRIMARY KEY(site,route,identity));
        CREATE TABLE IF NOT EXISTS attempts(
          time TEXT, site TEXT, method TEXT, route TEXT, status INTEGER);
        """)
        self.route = "wc/v3/products" if self.woo else "wp/v2/posts"

    def close(self):
        self.db.close()
        self.client.close()

    def request(self,method,route,*,with_headers=False,**kwargs):
        self.rate.wait()
        code = 0
        try:
            auth = self.wc_auth if route.startswith("wc/") else self.wp_auth
            response = self.client.request(method,f"{self.url}/wp-json/{route}",auth=auth,**kwargs)
            code = response.status_code
            response.raise_for_status()
            data=response.json()
            return (data,response.headers) if with_headers else data
        finally:
            with self.db:
                self.db.execute("INSERT INTO attempts VALUES (?,?,?,?,?)",
                                (datetime.now(timezone.utc).isoformat(),self.url,method,route,code))

    def check(self):
        self.request("GET","wp/v2/users/me")
        self.request("GET",self.route,params={"per_page":1,"context":"edit"})

    def find(self,route,query):
        params = {"per_page":100,**query}
        if route=="wp/v2/posts":
            params.update(context="edit",status="draft,publish,pending,future,private,trash")
        found = self.request("GET",route,params=params)
        if len(found)>1:
            raise ValueError(f"Có nhiều mục trùng định danh trên {route}")
        return found[0] if found else None

    def remember(self,route,identity,remote):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO objects VALUES (?,?,?,?,?)",
                            (self.url,route,identity,remote["id"],remote.get("link") or remote.get("permalink") or remote.get("source_url")))
        return remote

    def ensure(self,route,identity,query,create,require_match=False):
        row = self.db.execute("SELECT object_id FROM objects WHERE site=? AND route=? AND identity=?",
                              (self.url,route,identity)).fetchone()
        if row and row[0]:
            return self.request("GET",f"{route}/{row[0]}"),False
        remote = self.find(route,query)
        if remote:
            return self.remember(route,identity,remote),False
        if require_match:
            raise ValueError(f"Không tìm thấy mục trên {route}")
        # The claim survives crashes. A missing remote after an ambiguous POST needs review.
        with self.db:
            claim = self.db.execute("INSERT OR IGNORE INTO objects VALUES (?,?,?,NULL,NULL)",
                                    (self.url,route,identity))
        if not claim.rowcount:
            raise ValueError(f"Yêu cầu tạo trước đó chưa xác nhận trên {route} ({identity})")
        try:
            remote = create()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (400,401,403,404,405,413,415,422):
                with self.db:
                    self.db.execute("DELETE FROM objects WHERE site=? AND route=? AND identity=? AND object_id IS NULL",
                                    (self.url,route,identity))
            raise
        return self.remember(route,identity,remote),True

    def terms(self,route,names):
        if self.profile.get("existing_terms_only"):
            slugs=[slugify(n) for n in names if slugify(n)]
            if route.endswith("/categories") and self.profile.get("fallback_category"):
                slugs.append(self.profile["fallback_category"])
            if not slugs:
                return []
            found=self.request("GET",route,params={"slug":",".join(slugs),"per_page":100,"_fields":"id,slug"})
            by_slug={t["slug"]:t["id"] for t in found}
            ids=[by_slug[s] for s in slugs if s in by_slug]
            return ids[:1] if route.endswith("/categories") else ids
        ids = []
        for name in dict.fromkeys(names):
            slug = slugify(name)
            if slug:
                obj,_ = self.ensure(route,slug,{"slug":slug},
                                    lambda:self.request("POST",route,json={"name":name,"slug":slug}))
                ids.append(obj["id"])
        return ids

    def media(self,path,alt,title):
        data = path.read_bytes()
        slug = "catalogue-"+hashlib.sha256(data).hexdigest()
        route = "wp/v2/media"
        def create():
            return self.request("POST",route,
                                data={"slug":slug,"alt_text":alt,"title":title},
                                files={"file":(slug+".png",data,"image/png")})
        obj,_ = self.ensure(route,slug,{"slug":slug},create)
        return obj

    def payload(self, product, ai, status, date):
        sku = product.get("Mã sản phẩm")
        if not sku:
            raise ValueError("Thiếu SKU")
        content = validate(json.dumps(ai))
        name = product.get("Tên sản phẩm")
        if not name:
            raise ValueError("Thiếu tên sản phẩm")
        check_public(name)
        origin = product.get("Nguồn gốc SP")
        if origin:
            check_public(origin)
        # Use source facts for identifiers and price. AI cannot override these fields.
        body = replace_summary(content["content_html"],public_data(product),"<p>"+IMAGE_MARKERS[0]+"</p>",styled=True)
        body = append_contact_footer(body)
        slug = content["slug"]
        # The post identity must remain stable after a product rename.
        if not self.woo:
            slug = "sp-"+(slugify(sku)[:45] or "sku")+"-"+hashlib.sha256(sku.encode()).hexdigest()[:16]
        price = product.get("Giá quy đổi (VND)",{}).get("Giá bán lẻ đề xuất")
        if status=="future" and self.woo:
            raise ValueError("Hẹn giờ chỉ hỗ trợ bài WordPress")
        scheduled = datetime.fromisoformat(date) if date else None
        if status=="future" and (not scheduled or scheduled.utcoffset() is None
                                 or scheduled<=datetime.now(timezone.utc)):
            raise ValueError("Hẹn giờ cần --date ISO 8601 trong tương lai kèm múi giờ")
        if self.woo:
            payload = dict(name=content["title"],slug=slug,sku=sku,description=body,
                           short_description=content["short_description"],status=status)
            if self.profile.get("yoast",True):
                payload["meta_data"] = [{"key":key,"value":content[field]}
                                        for field,key in YOAST.items() if content[field].strip()]
            identifier = gtin(product)
            if identifier:
                payload["global_unique_id"] = identifier
            if type(price) is int and price>=0:
                payload["regular_price"] = str(price)
            payload["attributes"] = [{"name":label,"visible":True,"variation":False,"options":values}
                                     for label,values in product.get("Thông tin từ mô tả",{}).items()
                                     if label in {"Dung tích","Kích thước","Chất liệu","Màu sắc","Thương hiệu","Trọng lượng"}
                                     and values]
            for attr in payload["attributes"]:
                for value in attr["options"]:
                    check_public(value)
            # Some storefronts repeat every custom attribute above and below the cart.
            # Omit attributes on new products; never clear existing ones during a sync.
            if self.profile.get("description_only_specs",False) and "<table" in body:
                payload.pop("attributes")
        else:
            payload = dict(title=content["title"],slug=slug,content=body,
                           excerpt=content["short_description"],status=status)
            if status=="future":
                payload["date_gmt"] = scheduled.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
        return payload,content

    def verify_seo(self,saved,payload):
        expected = payload.get("meta_data")
        if not expected:
            return saved
        remote = self.request("GET",f"{self.route}/{saved['id']}",params={"context":"edit"})
        values = {item["key"]:item["value"] for item in remote.get("meta_data",[])}
        missing = [item["key"] for item in expected if values.get(item["key"])!=item["value"]]
        saved["yoast_check"] = {"unverified":missing,"slug":remote.get("slug")}
        return saved

    def publish(self,path,product,ai,status="draft",date=None,update=False,preview=True,reviewed=False,
                category_id=None,create_only=False):
        payload,content = self.payload(product,ai,status,date)
        if category_id and self.woo:
            payload["categories"]=[{"id":category_id}]
        if preview:
            return payload
        from auto_upload.content.seo_checks import require_length
        require_length(content)
        if status!="draft" and content["requires_review"] and not reviewed:
            raise ValueError("Bài viết cần được duyệt: "+content["review_reason"])
        sku = product["Mã sản phẩm"]
        query = {"sku":sku} if self.woo else {"slug":payload["slug"]}
        route = self.route
        mapping = self.db.execute("SELECT object_id FROM objects WHERE site=? AND route=? AND identity=?",
                                  (self.url,route,sku)).fetchone()
        mapped_id = mapping[0] if mapping and mapping[0] else None
        if not mapped_id and not self.woo:
            mapped_id = self.profile.get("post_ids",{}).get(sku)
        remote = (self.request("GET",f"{route}/{int(mapped_id)}") if mapped_id
                  else self.find(route,query))
        if create_only and remote:
            raise ValueError("SKU đã tồn tại trên web. Hãy đồng bộ và kiểm tra.")
        if remote and not update:
            return self.verify_seo(self.remember(route,sku,remote),payload)
        if remote and remote.get("slug"):
            payload.pop("slug",None)
        image_names = list(dict.fromkeys(name for name in
                           [product.get("Ảnh")]+self.profile.get("gallery",{}).get(sku,[]) if name))
        image_paths = [path.parent/Path(name).name for name in image_names]
        if not image_paths:
            raise ValueError("Cần ảnh sản phẩm để điền ba vị trí ảnh")
        missing = [image.name for image in image_paths if not image.is_file()]
        if missing:
            raise ValueError("Thiếu file ảnh: "+", ".join(missing))
        category = content["suggested_category"]
        tags = content["keywords"]
        prefix = "wc/v3/products/" if self.woo else "wp/v2/"
        if category_id and self.woo:
            self.request("GET",prefix+f"categories/{category_id}",params={"_fields":"id"})
        elif category and not (remote and self.profile.get("existing_terms_only")):
            payload["categories"] = self.terms(prefix+"categories",[category])
        if tags and not (remote and self.profile.get("existing_terms_only")):
            payload["tags"] = self.terms(prefix+"tags",tags)
        images = [self.media(image,content["image_alt"],content["image_title"]) for image in image_paths]
        if self.woo:
            payload["images"] = [{"id":i,"alt":content["image_alt"]}
                                 for i in dict.fromkeys(image["id"] for image in images)]
        else:
            payload["featured_media"] = images[0]["id"]
        field = "description" if self.woo else "content"
        for i,marker in enumerate(IMAGE_MARKERS):
            media = images[i] if i<len(images) else images[0]
            url = valid_url(media["source_url"])
            alt = escape(content["image_alt"],quote=True)
            title = escape(content["image_title"],quote=True)
            tag = f'<img src="{escape(url,quote=True)}" alt="{alt}" title="{title}" class="wp-image-{int(media["id"])}" />'
            caption = escape(content["image_caption"])
            figure = f"<figure>{tag}<figcaption>{caption}</figcaption></figure>" if caption else f"<figure>{tag}</figure>"
            figure = center_figure(figure)
            body = payload[field]
            paragraph = "<p>"+marker+"</p>"
            centered = '<span style="display:block;text-align:center">' + tag + '</span>'
            payload[field] = body.replace(paragraph,figure) if paragraph in body else body.replace(marker,centered)
        # Only write explicitly configured keys that the actual endpoint exposes.
        if not self.woo and self.profile.get("seo_meta"):
            schema = self.request("OPTIONS",route).get("schema",{}).get("properties",{})
            allowed = schema.get("meta",{}).get("properties",{})
            values = {}
            for field,key in self.profile["seo_meta"].items():
                if field not in {"seo_title","meta_description","focus_keyword"} or key not in allowed:
                    raise ValueError("Website chưa công bố trường SEO qua REST: "+key)
                values[key] = content[field]
            payload["meta"] = values
        if self.woo:
            for name in ("categories","tags"):
                if name in payload and not (name=="categories" and category_id):
                    payload[name] = [{"id":i} for i in payload[name]]
        if remote:
            method = "PUT" if self.woo else "POST"
            saved = self.request(method,f"{route}/{remote['id']}",json=payload)
            return self.verify_seo(self.remember(route,sku,saved),payload)
        def create():
            return self.request("POST",route,json=payload)
        saved,created = self.ensure(route,sku,query,create)
        if create_only and not created:
            raise ValueError("Đã có sản phẩm cùng SKU. Đã dừng để tránh đăng sai bài.")
        return self.verify_seo(saved,payload)

