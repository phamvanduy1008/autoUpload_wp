"""Conservative preflight of generated claims against one public catalogue row."""
import re
import unicodedata
from html import unescape
from decimal import Decimal


def normal(value):
    text=unicodedata.normalize("NFKC",value).casefold()
    text=re.sub(r"(?<=\d),(?=\d)",".",text)
    text=re.sub(r"(?<=\d)\s*hcm"," cm",text)
    text=re.sub(r"(?<=\d)\s*[-~–—]\s*(?=-?\d)"," đến ",text)
    text=re.sub(r"(?<=\d)\s*(?:độ\s*c|°\s*c)", "°c",text)
    return " ".join(text.replace("−","-").split())


NUM=r"-?\d+(?:\.\d+)?"
UNIT=r"(?:ml|lít|l|mm|cm|kg|mg|g|°c|%|w|v|mah|wh|kw|kwh|lm|lux|hz|k|db|pa|mpa|rpm)"
MEASURE=re.compile(rf"({NUM})\s*({UNIT})(?!\w)")
GROUP=re.compile(rf"({NUM})\s*(?:x|×|đến)\s*(?:(?:rộng|sâu|cao|dài)\s*)?({NUM})(?:\s*(?:x|×)\s*(?:cao\s*)?({NUM}))?\s*({UNIT})(?!\w)")


def measures(text):
    def pair(value,unit):
        factor,unit={"l":(1000,"ml"),"lít":(1000,"ml"),"cm":(10,"mm"),"kg":(1000,"g")}.get(unit,(1,unit))
        return Decimal(value)*factor,unit
    found={pair(n,u) for n,u in MEASURE.findall(text)}
    for a,b,c,u in GROUP.findall(text):
        found.update(pair(n,u) for n in (a,b,c) if n)
    return found


CLAIM_PATTERNS = (
    r"tiết kiệm (?:điện|năng lượng)|bảo vệ mắt|chống (?:chói|mỏi mắt)|không nhấp nháy|ánh sáng ổn định",
    r"phù hợp (?:cho|với) (?:nhiều|mọi)|tăng độ bền|tuổi thọ cao|hiệu suất cao",
    r"bền bỉ|nguồn sáng ổn định|thông số kỹ thuật ổn định|ánh sáng đơn sắc|luồng sáng đơn sắc",
    r"thiết kế tinh tế|thiết kế tối ưu hóa|toàn bộ (?:phần )?thân|vỏ ngoài|mọi không gian|đảm bảo mức tiêu thụ|xuyên suốt trong toàn bộ|chắc chắn hơn",
    r"nhà sản xuất (?:đã )?(?:nghiên cứu|lựa chọn|cam kết|kiểm định|khẳng định)",
    r"(?:đúng|đạt|theo) (?:tiêu )?chuẩn|quy trình sản xuất|nhà máy|kiểm soát chất lượng",
    r"đảm bảo (?:tính đồng bộ|chất lượng|độ bền)|thương hiệu uy tín",
    r"mặt sau|(?:mọi|bất kỳ) (?:bề mặt|kim loại)|kim loại bất kỳ",
    r"không (?:bị )?rách|chống rách|không gây kích ứng|không để lại xơ|không để lại vệt",
    r"nam châm|khóa zip|tái sử dụng|chống lóa|không cồn|không chứa cồn",
)


FEATURES=("rượu thuốc","vài tuần","đạt độ chín","hạn dùng","đánh giá chi tiết từ người dùng",
          "sự quan tâm","chính sách bảo hành","hàng giả","không bị rò","không bị đổ",
          "chất lượng tốt nhất","được yêu thích","sức khỏe","vượt trội","quy chuẩn hãng",
          "quai gắn liền","vòng silicone","vòng đệm","gioăng","vòng cao su","gắn nắp","một tuần dùng","giải phóng êm ái",
          "không lo tràn","chống rò rỉ","không bị trào","an toàn tuyệt đối","chính hãng","nhẵn bóng","trọng lượng nhẹ","in đầy đủ trên bao bì","cao cấp",
          "không bị dây nước","nhựa đồng nhất","chống vỡ","chống rỉ","mua ngay","kháng khuẩn","không chứa bpa","không bpa","bpa free","chịu sốc nhiệt","chịu lực",
          "chống rò","chống tràn","kín khí","kín nước","không rò","kín tuyệt đối","không bám mùi",
          "lò vi sóng","máy rửa","tủ đông","tủ lạnh","ngăn đá","đun sôi","nước sôi","chống xước",
          "inox","thủy tinh borosilicate","silicone","không độc hại","an toàn thực phẩm","tiệt trùng",
          "chống va đập","không ám mùi","bảo hành","chống oxy hóa","không bị oxy hóa","chống ẩm",
          "chống bụi","chống trượt","không bị biến dạng","dễ vệ sinh","không bám bẩn","giữ nhiệt")
COLOR=r"(?:trắng|đen|đỏ|vàng|xanh|nâu|hồng|cam|tím|xám)"
LID=re.compile(rf"\bnắp(?: đậy| bình)?(?: màu)? ({COLOR})\b")
COUNTRY=re.compile(r"(?:sản xuất (?:trực tiếp )?(?:tại|ở)(?: nhà máy)?|gia công tại|xuất xứ(?: từ| tại)?|sản xuất tại nước|made in)\s*:?\s*(nhật(?: bản)?|trung quốc|hàn quốc|việt nam|thái lan|japan|china)\b")


class Evidence:
    def __init__(self,source):
        self.source=normal(source)
        self.values=measures(self.source)
        self.sizes=set(re.findall(r"\bsize\s*(xxl|xl|xs|s|m|l)\b",self.source))
        self.no_lcd="trừ màn hình lcd" in self.source
        self.conflicts=[]
        self.weight_conflict=(len({v for v,u in self.values if u=="g"})>1 and
            bool(re.search(r"(?:trọng lượng|khối lượng)(?: tịnh)?\s*:",self.source)))
        if self.weight_conflict:
            self.conflicts.append("Nguồn có nhiều mức khối lượng. Xác nhận trên nhãn trước khi đăng.")
        if len(self.sizes)>1:
            self.conflicts.append("Nguồn ghi nhiều size ("+", ".join(sorted(s.upper() for s in self.sizes))+"). Cần xác nhận trước khi đăng.")
        self.ambiguous_brand = set()
        brand = re.search(r"thương hiệu\s*:\s*([a-z]{5,})\b",self.source)
        if brand:
            from difflib import SequenceMatcher
            for token in re.findall(r"\b[a-z]{5,}\b",self.source.split("thương hiệu:")[0]):
                if token!=brand[1] and SequenceMatcher(None,token,brand[1]).ratio()>=0.9:
                    self.ambiguous_brand.update((token,brand[1]))
            if self.ambiguous_brand:
                self.conflicts.append("Xác minh tên hãng "+" / ".join(sorted(self.ambiguous_brand)))
        self.lids=set(LID.findall(self.source))
        self.countries=self.origins(self.source)
        self.temps={}
        for part,details in re.findall(r"(thân|lọc|nắp)\b([^.!?]{0,50}?°c)(?!\s*đến)",self.source):
            values={n for n,u in measures(details) if u=="°c"}
            if values:self.temps[part]=values
        if "lọc" in self.temps and "nắp" not in self.temps and "lọc, nắp" in self.source:
            self.temps["nắp"]=self.temps["lọc"]

    @staticmethod
    def origins(text):
        return {{"nhật bản":"nhật","japan":"nhật","china":"trung quốc"}.get(x,x)
                for x in COUNTRY.findall(text)}

    def issues(self,text):
        value=normal(text)
        problems=[]
        if self.weight_conflict and any(unit=="g" for _,unit in measures(value)):
            problems.append("Bỏ khối lượng chưa xác minh")
        if re.search(r"\ban toàn\b",value) and "an toàn" not in self.source:
            problems.append("Khẳng định an toàn thiếu nguồn")
        if any(re.search(r"\b"+word+r"\b",value) for word in self.ambiguous_brand):
            problems.append("Tên hãng chưa thống nhất, bỏ tên hãng")
        if self.sizes and set(re.findall(r"\bsize\s*(xxl|xl|xs|s|m|l)\b",value))-self.sizes:
            problems.append("Sai size so với dữ liệu nguồn")
        if len(self.sizes)>1 and re.search(r"\b(?:size|cỡ)\s*(?:xxl|xl|xs|s|m|l)\b|bàn tay.{0,20}\d",value):
            problems.append("Bỏ kích cỡ chưa xác minh vì nguồn mâu thuẫn")
        for pattern in CLAIM_PATTERNS:
            for claim in re.findall(pattern,value):
                if claim not in self.source:
                    problems.append("Chưa có nguồn cho "+claim)
        if self.no_lcd and any("lcd" in part and not re.search(r"(trừ|không dùng|không sử dụng|tránh|ngoại trừ|không áp dụng|không phù hợp|không nên dùng)[^.!?]{0,46}lcd",part)
                               for part in re.split(r"[.!?;]",value)):
            problems.append("Không dùng cho màn hình LCD")
        extra=measures(value)-self.values
        if "cốc 200 ml" in value:extra.discard((Decimal(200),"ml"))
        for n,u in sorted(extra):
            problems.append(f"Số đo thiếu nguồn ({n} {u})")
        if self.countries and self.origins(value)-self.countries:
            problems.append("Nhầm nơi sản xuất với thương hiệu")
        if self.lids and set(LID.findall(value))-self.lids:
            problems.append("Sai màu nắp của SKU")
        for appliance in ("lò vi sóng","máy rửa chén","máy rửa bát","tủ đông","lò nướng"):
            denial=r"(?:không|tránh|cấm) (?:được |thể |nên )?(?:sử dụng|dùng|đặt|cho)[^.!?;]{0,24}"+appliance
            if appliance in value and re.search(denial,self.source) and not re.search(denial,value):
                problems.append("Mâu thuẫn với cảnh báo về "+appliance)
        for term in FEATURES:
            if term in value and term not in self.source:
                problems.append("Chưa có căn cứ cho "+term)
        for material in re.findall(r"\b(?:pp|pe|abs|pet|pvc|tritan|polypropylene|polyethylene)\b",value):
            canonical={"pp":"polypropylene","pe":"polyethylene"}
            if not re.search(r"\b(?:"+material+"|"+canonical.get(material,material)+r")\b",self.source):
                problems.append("Vật liệu thiếu nguồn "+material)
        for sentence in re.split(r"(?<=[.!?;])\s+|,\s*(?=(?:còn |trong khi )?(?:thân|lọc|nắp))",value):
            if "°c" not in sentence:continue
            parts=re.findall(r"\b(thân|lọc|nắp)\b",sentence)
            if parts and parts[0] in self.temps:
                temps={n for n,u in measures(sentence) if u=="°c"}
                if temps-self.temps[parts[0]]:problems.append("Sai giới hạn nhiệt của "+parts[0])
        if self.countries and "nhật" not in self.countries and re.search(r"(?:nhập khẩu|nhập trực tiếp) từ nhật",value) and "nhập trực tiếp từ nhật" not in self.source:
            problems.append("Thiếu nguồn về đường nhập hàng")
        return list(dict.fromkeys(problems))

    def field_issues(self,key,text):
        issues=self.issues(text)
        value=normal(text)
        if self.no_lcd and "màn hình" in value and "lcd" not in value:
            issues.append("Nêu rõ ngoại lệ LCD khi nhắc màn hình")
        if key in {"title","seo_title","image_alt","image_caption","meta_description","short_description"}:
            if self.countries and "nhật" not in self.countries and re.search(r"\bnhật(?: bản)?\b",value) and not re.search(r"(?:thương hiệu|hãng) [^.,]{0,25}nhật",value):
                issues.append("Bỏ tên quốc gia dễ gây nhầm với nơi sản xuất")
        return issues

    def inspect(self,content):
        result={}
        for key in ("title","focus_keyword","seo_title","short_description","meta_description",
                    "image_alt","image_caption","suggested_category","keywords_csv","content_html"):
            raw=content.get(key,"")
            if key=="content_html":
                raw=re.sub(r"<table.*?</table>","",raw,flags=re.S)
            text=unescape(re.sub(r"<[^>]*>",". ",raw))
            issues=self.field_issues(key,text)
            if issues:result[key]=issues
        if self.conflicts:result["source"]=self.conflicts
        if self.no_lcd and "lcd" not in normal(re.sub(r"<table.*?</table>","",content.get("content_html",""),flags=re.S)):
            result.setdefault("content_html",[]).append("Thiếu lưu ý loại trừ màn hình LCD")
        return result


def focus_hint(name):
    if re.search(r"găng tay cao su",name,re.I):return "Găng tay cao su"
    if re.search(r"khăn lau kính mắt",name,re.I):return "Khăn lau kính mắt"
    bag=re.search(r"\btúi (nylong|zip)\b.*?\bsize\s*([SML]|XL)\b",name,re.I)
    if bag:return f"Túi {bag[1].lower()} size {bag[2].upper()}"
    lid=LID.search(normal(name))
    if lid and re.match(r"bình ngâm\b",name,re.I):
        return "Bình ngâm nắp "+lid[1]
    size=re.search(r"(\d+)\s*cm\b",name,re.I)
    if size and "chậu rổ vuông" in name.casefold():
        return "Chậu rổ vuông "+size[1]+"cm"
    return ""


def verified_snippet(public):
    """Deterministic snippets only when all named facts match this variant."""
    name=public["Tên sản phẩm"]
    source=normal(public["Mô tả gốc"])
    focus=focus_hint(name)
    if not focus:return None
    brand=re.search(r"thương hiệu:\s*([\w-]+)",public["Mô tả gốc"],re.I)
    if not brand or brand[1].casefold() not in name.casefold():return None
    lead=focus+" "+brand[1]
    if LID.search(normal(name)):
        capacity=re.search(r"(\d+(?:\.\d+)?)\s*l\b",normal(name))
        opening=re.search(r"(?:đk|đường kính) miệng\s*~\s*(\d+(?:\.\d+)?)\s*cm",source)
        if not capacity or not opening or not all(x in source for x in (
                "van thoát khí tự động","thủy tinh trong","miệng rộng","múc","tay cầm")):return None
        lead+=" "+capacity[1].replace(".",",")+" lít"
        title=lead+" có van thoát khí"
        description=(lead+" có thân thủy tinh trong và quai xách. Bình có van thoát khí tự động. "
                     f"Miệng bình rộng khoảng {opening[1].replace('.',',')} cm, tiện múc đồ uống.")
        if "quai xách" not in name.casefold() or not re.search(r"\b"+re.escape(capacity[1])+r"\s*l\b",source):return None
    elif all(x in source for x in ("nhựa pp","trái cây","rau củ","để ráo")):
        if all(x in source for x in ("1 chậu + 2 rổ + 1 nắp","vo gạo","so le")):
            title=lead+" kèm nắp, một chậu và hai rổ"
            description=(lead+" gồm một chậu, hai rổ và một nắp đậy. "
                         "Dùng để rửa rau củ hoặc vo gạo. Có thể xếp hai rổ so le cho thực phẩm ráo nước.")
        elif "1 chậu + 1 rổ" in source and "xếp chồng" in source and (cap:=re.search(r"tới (\d+(?:\.\d+)?)\s*l\b",source)):
            size=cap[1].replace(".",",")+" lít"
            title=lead+" bằng nhựa PP, tới "+size
            description=(lead+" gồm một chậu và một rổ bằng nhựa PP, dung tích tới "+size+
                         ". Dùng để rửa rau củ, để ráo trái cây và xếp chồng khi cất.")
        else:return None
    else:return None
    if 140<=len(description)<=155 and 50<=len(title)<=60 and not Evidence(name+" "+source).issues(description+" "+title):
        return focus,title,description
