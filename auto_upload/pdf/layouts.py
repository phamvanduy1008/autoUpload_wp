"""Column roles from table headers. Only explicitly public fields reach the writer."""
import hashlib
import json
import re
import unicodedata
from auto_upload import HOME

ROLES={"local":"Chỉ lưu trên máy","sku":"Mã sản phẩm","name":"Tên sản phẩm","number":"STT",
       "image":"Ảnh","description":"Mô tả sản phẩm","origin":"Nguồn gốc SP",
       "category":"Danh mục hàng","pack":"Quy cách đóng gói","retail":"Giá bán lẻ đề xuất",
       "detail":"Thông tin công khai cho Gemini"}
ALIASES={
    "number":"stt|no|number|so thu tu|tt|s tt",
    "sku":"sku|ma san pham|ma sp|ma hang|ma hang hoa|ma|item code|code|barcode|ma vach|product code|item no|model no",
    "name":"ten san pham|ten sp|ten hang|ten hang hoa|mat hang|san pham|ten|product|product name|item name|name|ten vat tu",
    "image":"anh|anh san pham|anh minh hoa|hinh|hinh anh|hinh anh san pham|hinh minh hoa|image|picture|photo|product image",
    "description":"mo ta|mo ta sp|mo ta san pham|noi dung|description|thong tin san pham|product description",
    "origin":"nguon goc sp|nguon goc|xuat xu|origin|made in|country of origin|noi san xuat",
    "category":"nhom hang|danh muc|danh muc hang|loai san pham|category|nhom san pham|nganh hang",
    "pack":"quy cach dong goi|dong goi|packaging",
    "retail":"gia ban le de xuat|gia le|gia ban le|retail price|gia niem yet|gia ban le vnd|gia ban le d",
    "detail":"vat lieu|anh sang|dung tich|kich thuoc|chat lieu|thanh phan|cong dung|huong dan su dung|bao quan|trong luong|khoi luong|mau sac|mau|thuong hieu|nhan hieu|thong so ky thuat|thong so|tinh nang|cong suat|dien ap|size|brand|material|color|dimensions|capacity|weight|volume|quy cach|don vi tinh|dvt"
}
LOOKUP={k:role for role,keys in ALIASES.items() for k in keys.split("|")}


def norm(text):
    text=unicodedata.normalize("NFD",text.casefold().replace("đ","d"))
    return " ".join(re.findall("[a-z0-9]+","".join(c for c in text if not unicodedata.combining(c))))


def private(label):
    return bool(re.search(r"\b(gia si|ban si|gia von|gia nhap|gia dai ly|gia mua|gia goc|noi bo|ck|chiet khau|thuong|loi nhuan|wholesale|discount|cost|commission|doanh so|supplier price|gia buon)\b",norm(label).replace("thuong hieu","")))


def identity(labels):
    raw=json.dumps([" ".join(s.casefold().split()) for s in labels],ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def mapping_path(labels):
    return HOME/"column_maps"/(identity(labels)+".json")


def validate_roles(labels,roles):
    if len(labels)!=len(roles) or any(role not in ROLES for role in roles):
        raise ValueError("Bản ghép cột không khớp tiêu đề.")
    for role in ("sku","name"):
        if roles.count(role)!=1:
            raise ValueError("Chọn đúng một cột "+ROLES[role]+".")
    for role in set(roles)-{"local","detail"}:
        if roles.count(role)>1:
            raise ValueError("Chọn tối đa một cột "+ROLES[role]+".")
    if any(private(label) and role!="local" for label,role in zip(labels,roles)):
        raise ValueError("Cột nội bộ chỉ được lưu trên máy.")


def bands(words,xs,cuts):
    for top,bottom in zip(cuts,cuts[1:]):
        cells=[[] for _ in xs[1:]]
        for x,y,t in words:
            if top<y<bottom:
                for i,(l,r) in enumerate(zip(xs,xs[1:])):
                    if l<=x<r:
                        cells[i].append(t)
                        break
        yield top,bottom,[" ".join(cell) for cell in cells]


def is_original(labels):
    keys=[norm(s) for s in labels[2:] if s]
    return len(labels)>=15 and keys[:7]==["ma san pham","anh","ten san pham","mo ta san pham",
                                         "quy cach dong goi","gia ban le de xuat","don gia si"]


def find_header(words,xs,cuts,*,suggest=False):
    for top,bottom,labels in bands(words,xs,cuts):
        if is_original(labels):
            return None
        roles=[LOOKUP.get(norm(s),"local") for s in labels]
        known="sku" in roles and "name" in roles
        possible=(sum(bool(s) for s in labels)>=max(2,len(labels)//2)
                  and not any(re.fullmatch(r"\d+",s) for s in labels)
                  and not any(len(s)>100 for s in labels))
        if not known and not possible:
            continue
        path=mapping_path(labels)
        saved=path.is_file()
        if saved:
            roles=json.loads(path.read_text("utf8"))["roles"]
        if not saved and not known and not suggest:
            continue
        if not suggest or saved:
            validate_roles(labels,roles)
        return dict(labels=labels,roles=roles,top=top,bottom=bottom,
                    ratios=[(x-xs[0])/(xs[-1]-xs[0]) for x in xs])


def table_columns(xs,cuts,segments):
    # A drawing inside a photo cell can create short vertical edges of its own.
    top,bottom=cuts[0],cuts[-1]
    lines=[r for r in segments if r.width<1.5 and r.height>1.5]
    def coverage(x):
        intervals=sorted((max(top,r.y0),min(bottom,r.y1)) for r in lines if abs(r.x0-x)<1.5)
        length=0
        end=top
        for a,b in intervals:
            length+=max(0,b-max(a,end))
            end=max(end,b)
        return length
    strong=[x for x in xs if coverage(x)>=(bottom-top)*.55]
    return strong if len(strong)>=3 and strong[0]==xs[0] and strong[-1]==xs[-1] else xs


def preview(doc):
    from auto_upload.pdf.detect import grid,vector,raster
    for page in doc:
        if page.rotation:page.set_rotation(0)
        segments=vector(page)
        xs,cuts,_=grid(page,segments)
        if len(cuts)<2:
            segments=raster(page)
            xs,cuts,_=grid(page,segments)
        if len(cuts)<2:continue
        words=[((a+c)/2,(b+d)/2,t) for a,b,c,d,t,*_ in page.get_text("words")]
        xs=table_columns(xs,cuts,segments)
        options=list(bands(words,xs,cuts))
        if any(is_original(labels) for _,_,labels in options):
            return None
        # Prefer an identifiable header over a supplier banner in the first band.
        for top,bottom,labels in options:
            roles={LOOKUP.get(norm(s)) for s in labels}
            if {"sku","name"}<=roles or mapping_path(labels).is_file():
                cuts=[c for c in cuts if c>=top]
                break
        header=find_header(words,xs,cuts,suggest=True)
        if header:
            example=next((cells for y,_,cells in options if y>=header["bottom"]),[])
            return header,example
    return None


def mapped_rows(page,words,xs,cuts,method,previous):
    from auto_upload.pdf.detect import ocr
    header=find_header(words,xs,cuts)
    if header:
        header["page"]=page.number+1
    elif previous:
        ratios=[(x-xs[0])/(xs[-1]-xs[0]) for x in xs]
        if len(previous["ratios"])!=len(xs) or any(abs(a-b)>.025 for a,b in zip(previous["ratios"],ratios)):
            return [],["CHECK_COLUMN_LAYOUT"]
        header=previous
    else:
        return None
    roles=header["roles"]
    number=roles.index("number") if "number" in roles else None
    rows=[]
    for top,bottom,values in bands(words,xs,cuts):
        if header["page"]==page.number+1 and top<header["bottom"]:continue
        if values==header["labels"]:continue
        sku=values[roles.index("sku")].strip()
        name=values[roles.index("name")].strip()
        if not sku and not name:continue
        flags=[]
        stt=None
        if number is not None:
            raw=values[number]
            if re.fullmatch(r"[0-9]{1,7}",raw):
                stt=int(raw)
            elif not raw and sku and name and bottom-top>3:
                stt=ocr(page,(xs[number]+1,top+1,xs[number+1]-1,bottom-1))
                if stt is not None:flags.append("OCR_VERIFY")
            if stt is None:flags.append("NO_STT")
        if not sku:flags.append("NO_SKU")
        if not name:flags.append("NO_NAME")
        if not (sku and name) and stt is None:continue
        if norm(sku) in ("tong","tong cong","total","subtotal","grand total") and stt is None:continue
        rows.append(dict(page=page.number+1,stt=stt,sku=sku or None,box=[xs[0],top,xs[-1],bottom],
                         columns=xs,method=method,flags=flags,layout=header))
    return rows,[] if rows else ["NO_ROWS"]
