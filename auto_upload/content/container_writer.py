"""Fast food-container article. Use only when separate PP/PE specifications are explicit."""
import re

from pydantic import BaseModel, Field


class Tip(BaseModel):
    situation: str
    action: str
    example: str
    advice: str


class Examples(BaseModel):
    tips: list[Tip] = Field(min_length=8, max_length=8)


TASK = """Viết 8 đoạn gợi ý thực hành độc lập cho người chọn hộp đựng thực phẩm, xưng bạn.
Mỗi trường viết một câu hoàn chỉnh 12–16 từ, kết thúc bằng dấu chấm.
Nêu tình huống, việc cần làm, ví dụ cụ thể rồi đưa lời khuyên.
Mỗi đoạn giải quyết một vấn đề khác nhau theo thứ tự:
(1) đo kệ bằng thước khi bị vướng bản lề, (2) chừa chỗ mở cửa tủ cạnh tường,
(3) cách hỏi người bán khi chưa rõ thông số nhiệt, (4) chia đồ khô từ túi lớn,
(5) dán nhãn để tránh nhầm bột mì với bột năng, (6) chuẩn bị hạt tiêu cho hai món khác nhau,
(7) đặt đồ hay dùng ngang tầm tay, (8) thử đong khẩu phần yến mạch trước khi chọn hộp.
Các câu trong một đoạn nối tiếp nhau, không lặp ý. Không yêu cầu câu nào cũng nhắc đồ ăn.
Chỉ đưa gợi ý cụ thể, không nêu tên, số liệu, tính năng, độ bền hay hiệu quả sản phẩm. Không tiêu đề.
Viết tự nhiên. Tránh mở câu bằng Bạn, Khi bạn hoặc Bạn hãy. Câu cuối nêu một lưu ý cụ thể.
Không giả định có ký hiệu trên bao bì, ngăn chia, vạch đo hoặc phụ kiện.
Câu đầu là câu hỏi ngắn cho người đọc, kết thúc bằng dấu hỏi. Câu thứ hai trả lời trực tiếp câu hỏi.
Câu ví dụ là gợi ý bắt đầu bằng "Thử", không kể chuyện đã xảy ra. Tránh lời khuyên chung chung."""


def profile(public, focus, meta):
    if not focus or not meta:
        return
    desc = " ".join(public["Mô tả gốc"].replace("-\n","-").split())
    size = re.search(r"Kích thước:\s*(\d+)\s*x\s*(\d+)\s*x\s*cao\s*(\d+)mm",desc,re.I)
    ranges = re.findall(r"(-?\d+)\s*(?:°C)?\s*~\s*(-?\d+)°C",desc)
    origin = public["Nguồn gốc"]
    if not (size and len(ranges)==2 and origin and f"sản xuất tại {origin}" in meta
            and re.search(r"Thân bằng nhựa Polypropylene \(PP\).*?không chứa BPA.*?°C\. Nắp bằng nhựa PE mềm dẻo",desc,re.I)
            and all(v in desc for v in ("kín khít","có tay cầm","gia đình","nhà hàng"))
            and "nắp dẻo" in public["Tên sản phẩm"].lower()
            and f"Dung tích: {focus.split()[-1]}" in desc):
        return
    (low,high),(lid_low,lid_high) = ranges
    if not (int(low)<int(high) and int(lid_low)<int(lid_high)<int(high)):
        return
    return (*size.groups(),low,high,lid_low,lid_high,origin)


def compose(public, focus, meta, facts, examples, unsafe):
    a,b,h,low,high,lid_low,lid_high,origin = facts
    headings = [f"{focus} có vừa chỗ trống trên kệ?",
                "Thân nhựa PP và nắp PE chịu nhiệt khác nhau thế nào?",
                f"Đựng gì trong {focus}?",
                "Chia nguyên liệu trước khi nấu",
                f"Cách dùng và cất {focus}",
                "Chọn dung tích theo phần ăn hay theo gói hàng?"]
    paragraphs = [
        [f"{focus} có kích thước {a} × {b} mm và cao {h} mm. "
         "Trước khi chọn chỗ đặt, bạn hãy đo phần kệ thực sự còn trống. "
         "Nếu kệ có gờ, hãy đo từ mép trong của gờ đến vách sau.",
         "Số đo của kệ và khoảng trống để lấy hộp ra là hai điều cần xem riêng. "
         "Thử đưa tay vào khoảng trống mà bạn định dành cho hộp. "
         "Nếu phải nhấc cả hàng phía trước, có lẽ bạn nên đổi vị trí."],
        [f"Thân {focus} làm bằng nhựa polypropylene (PP). "
         "Theo catalogue, phần thân không chứa BPA. "
         f"Khoảng nhiệt độ chịu được của thân hộp là từ {low}°C đến {high}°C.",
         f"Nắp bằng nhựa PE mềm dẻo, chịu nhiệt từ {lid_low}°C đến {lid_high}°C. "
         f"Vì vậy, mức {high}°C ghi cho thân hộp không áp dụng cho nắp. "
         "Khi dùng cả hai phần cùng lúc, hãy chú ý giới hạn thấp hơn của nắp.",
         "Khoảng chịu nhiệt của vật liệu chỉ trả lời một phần câu hỏi về cách dùng. "
         "Nếu dự định hâm thức ăn, bạn cần kiểm tra thêm hướng dẫn dành cho thiết bị định dùng. "
         "Hãy tìm chỉ dẫn riêng cho cả thân và nắp trước khi quyết định."],
        [f"Bạn có thể dùng {focus} để đựng thức ăn, gia vị hoặc đồ khô. "
         "Khi chọn hộp cho tủ gia vị, hãy nghĩ đến cả dụng cụ bạn thường dùng để lấy nguyên liệu. "
         "Chẳng hạn, bạn có dùng thìa nhỏ hay cốc đong?",
         "Nếu dùng cốc đong, hãy so chiều rộng của cốc với miệng hộp khi xem hàng. "
         "Số đo tổng thể chưa cho biết chính xác khoảng trống bên trong. "
         "Bạn cũng có thể thử thao tác múc với chiếc hộp đang dùng để chọn cỡ phù hợp."],
        ["Trong bếp gia đình, bạn có thể chia riêng nguyên liệu cho từng công đoạn. "
         "Chẳng hạn, khi làm bánh, hãy tách phần bột dùng để áo khuôn khỏi phần trộn vào bánh. "
         "Bằng cách này, bạn biết phần nào đã được tính vào công thức.",
         "Ở bếp nhà hàng, nhiều người có thể cùng chuẩn bị một món. "
         "Nếu chia gia vị từ trước, hãy ghi tên món và công đoạn lên nhãn. "
         "Dòng chữ ngắn như “ướp trước” hay “nêm sau” giúp người tiếp theo biết phần nào cần dùng."],
        [f"{focus} có tay cầm và nắp dẻo kín khít. "
         "Trước khi đậy, bạn nên nhìn quanh miệng hộp và gạt đi những hạt gia vị còn vương lại. "
         "Sau đó kiểm tra xem nắp đã khớp đều quanh mép chưa.",
         "Khi đổi từ loại gia vị này sang loại khác, bạn nên rửa sạch cả thân và nắp. "
         "Hãy chú ý phần mép tiếp xúc giữa hai bộ phận. "
         "Nếu định đựng đồ khô, chờ cho cả hai ráo nước rồi mới cho nguyên liệu vào."],
        ["Nếu bạn thường mua đồ khô theo cân, hãy thử đong bằng ca có vạch chia. "
         "Một gói hạt và một gói bột cùng khối lượng có thể chiếm thể tích khác nhau. "
         "Chỉ nhìn số gam trên bao bì sẽ khó biết gói nào vừa hộp.",
         f"Bạn có thể ghi lại kích thước {a} × {b} × {h} mm bên cạnh số đo của kệ. "
         "Khi xem hàng, hãy kiểm tra thêm miệng hộp và khoảng trống cần để mở nắp. "
         "Đó là những chi tiết đáng xem nếu bạn lấy nguyên liệu nhiều lần trong ngày."]]
    def count():
        return sum(len(re.findall(r"\w+",p)) for group in paragraphs for p in group)
    accepted = 0
    seen = set()
    for i,item in zip((0,0,1,2,3,3,4,5),examples.tips):
        tip = " ".join(t.strip().rstrip(".?")+("?" if k=="situation" else ".")
                       for k,t in item.model_dump().items() if t.strip())
        sentences = []
        for sentence in re.split(r"(?<=[.!?])\s+",tip.strip()):
            if (not 6<=len(re.findall(r"\w+",sentence))<=20 or sentence.casefold() in seen
                    or re.search(r"\d|[<>]|luôn luôn|chắc chắn|không bao giờ|sản phẩm này|tay cầm|giữ nguyên|kệ cao"
                                 r"|biểu tượng|bao bì|ngăn chia|chia ngăn|các ngăn|vạch đo|phụ kiện|nước sốt|mã vạch"
                                 r"|hộp có|hộp được|nắp|nhựa|chất liệu này|được in|in trên|chất lỏng"
                                 r"|nhà sản xuất|nhãn trên|^Trường hợp|^Ví dụ như|^Chẳng hạn khu vực"
                                 r"|nhân viên|sẽ cung cấp|rơi vãi ra|đều cần dùng|^(?:Nếu|Khi) [^,]+[.?]$",sentence,re.I)
                    or unsafe(sentence,public["Mô tả gốc"])):
                continue
            seen.add(sentence.casefold())
            sentences.append(re.sub(r"^Bạn hãy ", "Hãy ", sentence))
        if len(sentences)>=2 and count()<1120:
            paragraphs[i].append(" ".join(sentences[:4]))
            accepted += 1
    return dict(focus_keyword=focus,title=f"{focus} nắp dẻo có tay cầm, sản xuất tại {origin}",
                seo_title=f"{focus} nắp dẻo có tay cầm, sản xuất tại {origin}",
                introduction=f"{focus} dùng để đựng thức ăn, gia vị và đồ khô. "
                             "Ngoài dung tích, bạn nên xem kích thước và giới hạn nhiệt của từng bộ phận.",
                short_description=f"{focus} sản xuất tại {origin}, có thân nhựa PP không chứa BPA và nắp PE mềm dẻo. "
                                  "Hộp có tay cầm, dùng đựng thức ăn, gia vị và đồ khô.",
                meta_description=meta,image_alt=focus+" nắp dẻo có tay cầm",
                image_caption=public["Tên sản phẩm"],suggested_category=public["Danh mục"],
                keywords=[focus,"hộp đựng thực phẩm","hộp có tay cầm","hộp nắp dẻo",
                          "hộp đựng gia vị","hộp đựng đồ khô","hộp nhựa PP","nắp nhựa PE",
                          "hộp đựng thức ăn","đồ gia dụng "+origin],
                review_reason="",sections=[dict(heading=k,paragraphs=v) for k,v in zip(headings,paragraphs)]),accepted

