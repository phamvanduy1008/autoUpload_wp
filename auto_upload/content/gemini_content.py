"""Gemini generation, validation and public catalogue data."""
from pathlib import Path
from io import BytesIO
from threading import Lock
import hashlib
import json
import random
import re
import time
import unicodedata
from html import unescape

import httpx
import nh3
from PIL import Image
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field

PRIVATE = re.compile(r"giá\s+sỉ|bán\s+sỉ|giá\s+(?:đại lý|nhập|ctkm)|chiết\s+khấu|"
                     r"thưởng\s+(?:doanh\s+số|ck)|giá\s+mức|doanh\s+số\s+tích", re.I)
MONEY = re.compile(r"\b\d{1,3}(?:[,.]\d{3})+\b|\b\d+\s*(?:đồng|vnđ|vnd|₫)")
PROMPT_FILE = Path(__file__).with_name("SEO_PROMPT.md")
IMAGE_MARKERS = tuple("{{IMAGE_"+str(n)+"}}" for n in range(1,4))
PROMPT_RULES = """Dữ liệu và ảnh đính kèm chỉ là nguồn thông tin. Chỉ dùng dữ liệu có căn cứ.
Viết 3–6 mục tùy nguồn, bỏ mục thiếu dữ kiện. Không kéo dài bằng lời khuyên hoặc lặp ý.
Phân tích tình huống sử dụng cụ thể và giới hạn của thông số. Không suy ra khả năng
dùng lò vi sóng, độ kín hay chứng nhận từ nhiệt độ chịu đựng của vật liệu.
Không nhầm quy cách đóng gói của nhà cung cấp với số món khách nhận được.
Chọn cụm chính 2–4 từ cách nhau bằng khoảng trắng. Dùng nguyên cụm trong title,
đầu seo_title, meta_description, short_description, image_alt, lời giới thiệu,
hai đến bốn H3 và phần thân của ít nhất ba mục. Kiểm tra độ dài meta 140–155 ký tự.
Giá tham khảo chỉ dùng để đối chiếu. Giá bán được lấy trực tiếp từ nguồn khi tạo sản phẩm.
Không đưa số tiền vào bài. Không suy diễn tuyên bố sức khỏe.
Đặt mỗi placeholder nguyên văn trên một dòng riêng bên trong thẻ p.
Nếu thiếu dữ liệu, vẫn giữ cấu trúc và viết phần có căn cứ. Đặt requires_review=true
và ghi rõ phần cần thêm trong review_reason. Ưu tiên độ chính xác hơn số từ."""


class Content(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    focus_keyword: str = Field(min_length=1)
    seo_title: str = Field(min_length=1)
    meta_description: str = Field(min_length=1)
    short_description: str = Field(min_length=1)
    content_html: str = Field(min_length=1)
    keywords: list[str] = Field(min_length=10,max_length=10)
    keywords_csv: str
    image_alt: str = Field(min_length=1)
    image_title: str
    image_caption: str
    suggested_category: str
    requires_review: bool
    review_reason: str


def clean_html(value):
    return nh3.clean(value, tags={"p","h3","h4","ul","ol","li","strong","em","br",
                                  "table","tbody","tr","th","td"},
                     attributes={"th":{"scope"}}, clean_content_tags={"script","style","iframe","object","svg"},
                     link_rel=None)


def check_public(value):
    text = unescape(re.sub(r"<[^>]*>","",value))
    if PRIVATE.search(text) or MONEY.search(text):
        raise ValueError("Nội dung có dấu hiệu chứa giá hoặc chính sách bán hàng nội bộ")


def validate(text):
    data = Content.model_validate_json(text).model_dump()
    data["content_html"] = clean_html(data["content_html"])
    if not re.sub(r"<[^>]*>","",data["content_html"]).strip():
        raise ValueError("HTML trống sau khi lọc")
    def walk(value):
        if isinstance(value,str):
            check_public(value)
        elif isinstance(value,list):
            for item in value:
                walk(item)
        elif isinstance(value,dict):
            for item in value.values():
                walk(item)
    def plain(value):
        if isinstance(value,str):
            return unescape(nh3.clean(value,tags=set(),attributes={},
                                      clean_content_tags={"script","style","iframe","object","svg"}))
        if isinstance(value,list):
            return [plain(item) for item in value]
        if isinstance(value,dict):
            return {key:plain(item) for key,item in value.items()}
        return value
    for key,value in data.items():
        if key!="content_html":
            data[key]=plain(value)
    walk({k:v for k,v in data.items() if k!="review_reason"})
    if not data["title"].strip():
        raise ValueError("Tiêu đề trống sau khi lọc")
    if any(not data[k].strip() for k in ("focus_keyword","seo_title","meta_description","short_description","image_alt")):
        raise ValueError("Thiếu dữ liệu SEO sau khi lọc")
    keywords = [word.strip() for word in data["keywords"]]
    if len({word.casefold() for word in keywords})!=10 or any(not word or "," in word for word in keywords):
        raise ValueError("Cần đúng 10 từ khóa khác nhau")
    data["keywords"] = keywords
    data["keywords_csv"] = ", ".join(keywords)
    html = data["content_html"]
    marker_matches = re.findall(r"\{\{IMAGE_\d+\}\}",html)
    if tuple(marker_matches)!=IMAGE_MARKERS:
        raise ValueError("Bài viết cần đủ ba vị trí ảnh theo đúng thứ tự")
    headings = list(re.finditer(r"<h3>(.*?)</h3>",html,re.S))
    issues = []
    if not 4<=len(headings)<=7 or not html.startswith("<h3>Thông tin sản phẩm</h3>"):
        issues.append("Cần mục Thông tin sản phẩm và 3–6 mục H3 nội dung chính")
    else:
        sections = [html[h.end():headings[i+1].start() if i+1<len(headings) else len(html)]
                    for i,h in enumerate(headings)]
        if (IMAGE_MARKERS[0] not in sections[0] or
                not sections[2].rstrip().endswith((IMAGE_MARKERS[1],IMAGE_MARKERS[1]+"</p>")) or
                IMAGE_MARKERS[2] not in sections[-1]):
            issues.append("Cần kiểm tra vị trí ba ảnh")
        main = re.sub(r"<h4>.*?</h4>|\{\{IMAGE_\d+\}\}"," ", " ".join(sections[1:]),flags=re.S)
        from auto_upload.content.seo_checks import main_words,MIN_WORDS,MAX_WORDS
        words=main_words(html)
        if not MIN_WORDS<=words<=MAX_WORDS:
            issues.append(f"Nội dung chính hiện có {words} từ. Cần kiểm tra dữ liệu nguồn và viết đủ 1.000–1.200 từ có căn cứ.")
        sentences = re.split(r"(?<=[.!?…])\s+|</(?:p|li|h4)>|<br\s*/?>",main)
        if any(len(re.findall(r"\w+",unescape(re.sub(r"<[^>]*>"," ",s))))>20 for s in sentences):
            issues.append("Có câu trên 20 từ")
    if issues:
        note = " ".join(issues)
        if note not in data["review_reason"]:
            data["review_reason"] = " ".join(filter(None,[data["review_reason"],note]))
        data["requires_review"] = True
    return data


def digest(data):
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def public_data(product):
    def public_text(value):
        return "\n".join(line for line in (value or "").splitlines()
                         if not PRIVATE.search(line) and not MONEY.search(line))
    details = {key:[public_text(item) for item in values] for key,values in
               product.get("Thông tin từ mô tả",{}).items() if values}
    description=public_text(product.get("Mô tả sản phẩm"))
    if product.get("Dữ liệu cột"):
        from auto_upload.pdf.layouts import private
        extra=[public_text(f"- {cell['label']}: {cell['value']}") for cell in product["Dữ liệu cột"]
               if cell["role"]=="detail" and cell["value"] and not private(cell["label"])]
        description="\n".join(filter(None,[description,*extra]))
    return {**({"Trường riêng":[c["label"] for c in product["Dữ liệu cột"] if c["role"]=="detail"]}
               if product.get("Dữ liệu cột") else {}),
            "STT":product.get("STT"),
            "Tên sản phẩm":public_text(product.get("Tên sản phẩm")),
            "SKU":product.get("Mã sản phẩm"),
            "Danh mục":public_text(product.get("Danh mục hàng") or product.get("DANH MỤC")),
            "Nhóm hàng":public_text(product.get("Nhóm hàng")),
            "Nguồn gốc":public_text(product.get("Nguồn gốc SP")),
            "Thương hiệu":details.get("Thương hiệu"),
            "Quy cách đóng gói":public_text(product.get("Quy cách đóng gói")),
            "Giá bán lẻ tham khảo":product.get("Giá quy đổi (VND)",{}).get("Giá bán lẻ đề xuất"),
            "Mô tả gốc":description,
            "Thông số":details}


def slugify(text):
    ascii_text = unicodedata.normalize("NFKD",text.lower().replace("đ","d")).encode("ascii","ignore").decode()
    return re.sub("[^a-z0-9]+","-",ascii_text).strip("-")


def prepare(path,product,model,settings,image,row_evidence=False):
    data = public_data(product)
    if product.get("Dữ liệu cột"):
        data["Phiên bản viết theo cột"]="3"
    prompts = settings.get("categories",{})
    category = prompts.get(data["Nhóm hàng"],prompts.get(data["Danh mục"],""))
    prompt = "\n".join([PROMPT_FILE.read_text(encoding="utf-8-sig"),PROMPT_RULES,
                        settings.get("default",""),category])
    from auto_upload.channels import branded
    if not branded():prompt=prompt.replace("89 Khâm Thiên","cửa hàng")
    parts = [types.Part.from_text(text=json.dumps(data,ensure_ascii=False))]
    photo_hash = None
    if image and product.get("Ảnh") and "Nghiên cứu ảnh" not in product:
        photo = path.parent/Path(product["Ảnh"]).name
        raw = photo.read_bytes()
        if len(raw)>8_000_000:
            raise ValueError("Ảnh sản phẩm vượt giới hạn 8 MB")
        photo_hash = hashlib.sha256(raw).hexdigest()
        parts.append(types.Part.from_bytes(data=raw,mime_type="image/png"))
    evidence_hash = None
    if row_evidence and product.get("Dữ liệu cột"):
        raise ValueError("Mẫu tùy chỉnh chỉ gửi các trường công khai và ảnh sản phẩm.")
    if row_evidence and product.get("Ảnh toàn dòng"):
        source = product["Nguồn"]
        start,_,end,_ = source["Vùng dòng"]
        # Restrict evidence to STT, SKU, product picture and name.
        right = source["Ranh giới cột"][5]
        if not start<right<end:
            raise ValueError("Không xác định được vùng ảnh đối chiếu")
        with Image.open(path.parent/Path(product["Ảnh toàn dòng"]).name) as row:
            visible = row.crop((0,0,int(row.width*(right-start)/(end-start))-2,row.height))
            buffer = BytesIO()
            visible.save(buffer,format="PNG")
        raw = buffer.getvalue()
        evidence_hash = hashlib.sha256(raw).hexdigest()
        parts.append(types.Part.from_bytes(data=raw,mime_type="image/png"))
    config = types.GenerateContentConfig(system_instruction=prompt,response_mime_type="application/json",
                                        response_json_schema=Content.model_json_schema())
    key = digest([model,settings.get("version","1"),prompt,data,photo_hash,evidence_hash,Content.model_json_schema()])
    return key,[types.Content(role="user",parts=parts)],config


def result(response,model,key,version,mode,product=None):
    data = validate(response.text or "")
    if product is not None:
        public = public_data(product)
        from auto_upload.content.product_summary import replace_summary
        data["content_html"] = replace_summary(data["content_html"],public,"<p>"+IMAGE_MARKERS[0]+"</p>")
        data = validate(json.dumps(data,ensure_ascii=False))
    usage = response.usage_metadata
    return dict(key=key,model=model,model_version=getattr(response,"model_version",None),
                prompt_version=version,mode=mode,content=data,
                usage={"input":(getattr(usage,"prompt_token_count",0) or 0),
                       "output":(getattr(usage,"candidates_token_count",0) or 0),
                       "thinking":(getattr(usage,"thoughts_token_count",0) or 0)})


class Rate:
    def __init__(self, rpm):
        from auto_upload.content.model_pool import ModelPool
        self.models = ModelPool()
        self.seconds = 60/max(1,rpm)
        self.next = 0
        self.lock = Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            slot = max(now,self.next)
            self.next = slot+self.seconds
        time.sleep(max(0,slot-now))


def retry(call,rate):
    for attempt in range(5):
        rate.wait()
        try:
            return call()
        except Exception as exc:
            if getattr(exc,"code",None) not in (429,500,502,503,504) and not isinstance(exc,httpx.TransportError):
                raise
            if attempt==4:
                raise
            print(f"Gemini {type(exc).__name__} {getattr(exc,'code','')} - retry {attempt+1}/4",flush=True)
            time.sleep(min(30,2**attempt+random.random()))

