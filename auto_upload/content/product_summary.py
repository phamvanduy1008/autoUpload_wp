"""Build the catalogue facts separately from model-provided HTML."""
import re
from html import escape

HEADER = "<h3>Thông tin sản phẩm</h3>"


def tidy(value):
    if isinstance(value,list):
        value = "; ".join(value)
    text = re.sub(r"-\s*\n\s*(?=\d)", "-", str(value or ""))
    return " ".join(text.split())


def rows(public):
    details = public["Thông số"]
    from auto_upload.content.fact_guard import Evidence
    name = tidy(public["Tên sản phẩm"])
    evidence = Evidence(name+" "+tidy(public.get("Mô tả gốc")))
    if evidence.weight_conflict:
        name=re.sub(r"\d+(?:[.,]\d+)?\s*(?:kg|g)\b","",name,flags=re.I).strip(" -,")
    if len(evidence.sizes)>1:
        name = re.sub(r"\bsize\s*(xxl|xl|xs|s|m|l)\b","",name,flags=re.I).strip(" -,")
    for word in evidence.ambiguous_brand:
        name = re.sub(r"\b"+word+r"\b","",name,flags=re.I).strip(" -,")
    yield "Tên sản phẩm", name
    yield "Mã sản phẩm", tidy(public["SKU"])
    brand=re.split(r"\s+-\s+Hàng\b",tidy(public["Thương hiệu"]),maxsplit=1)[0]
    yield "Thương hiệu", "" if evidence.ambiguous_brand else brand
    yield "Xuất xứ", tidy(public["Nguồn gốc"])
    volume = tidy(details.get("Dung tích"))
    size = tidy(details.get("Kích thước"))
    if not size and ". KT:" in volume:
        volume,size=volume.split(". KT:",1)
        size=size.strip()
    if not volume:
        maximum=re.search(r"\btới\s+(\d+(?:[.,]\d+)?)\s*[lL]\b",public.get("Mô tả gốc",""))
        if maximum:volume=f"Tới {maximum[1]} L"
    yield "Dung tích", re.sub(r"^(\d+(?:[.,]\d+)?)(ml|l)$",r"\1 \2",volume,flags=re.I)
    size=re.sub(r"(\d+(?:[.,]\d+)?)\s*Hcm\b",r"cao \1 cm",size)
    if len(evidence.sizes)>1:size=""
    yield "Kích thước", re.sub(r"^(\d+)\s*[x×]\s*(\d+)\s*[x×]\s*(?:cao\s*)?(\d+)\s*mm$",
                               r"\1 × \2 × \3 mm",size,flags=re.I)
    material = tidy(details.get("Chất liệu"))
    if len(evidence.sizes)>1:
        material = re.split(r"\s*-\s*Kích cỡ:",material,flags=re.I)[0]
    if " - Khả năng chịu nhiệt:" in material:
        material,heat=material.split(" - Khả năng chịu nhiệt:",1)
        yield "Khả năng chịu nhiệt", heat.strip()
    match = re.fullmatch(
        r"Thân bằng nhựa Polypropylene \(PP\) cao cấp kháng khuẩn an toàn, không chứa BPA, "
        r"khả năng chịu được nhiệt từ (-?\d+)°C\s*~\s*(-?\d+)°C\. "
        r"Nắp bằng nhựa PE mềm dẻo, khả năng chịu được nhiệt từ (-?\d+)(?:°C)?\s*~\s*(-?\d+)°C\.?",
        material,re.I)
    if match:
        yield "Thân hộp", "Nhựa PP kháng khuẩn, không chứa BPA"
        yield "Nắp hộp", "Nhựa PE mềm dẻo"
        yield "Nhiệt độ thân", f"{match[1]}°C đến {match[2]}°C"
        yield "Nhiệt độ nắp", f"{match[3]}°C đến {match[4]}°C"
    else:
        yield "Chất liệu", material
    for key in ("Màu sắc","Thành phần"):
        yield key,tidy(details.get(key))
    yield "Quy cách đóng gói",tidy(public["Quy cách đóng gói"])
    shown={"Dung tích","Kích thước","Chất liệu","Màu sắc","Thành phần","Thương hiệu"}
    for field in dict.fromkeys(public.get("Trường riêng",[])):
        if field and field not in shown and not (evidence.weight_conflict and field.casefold() in ("khối lượng","trọng lượng")):
            yield field,tidy(details.get(field))


def summary(public, styled=False):
    from auto_upload.content.gemini_content import check_public
    def style(css):
        return f' style="{css}"' if styled else ""
    table = style("width:100%;border-collapse:collapse;table-layout:fixed;margin:0 0 18px;"
                  "border:1px solid #d8e4e6;background:#fff")
    cell = ("text-align:left;vertical-align:top;padding:8px 10px;line-height:1.5;"
            "font-size:15px;letter-spacing:normal;text-transform:none;overflow-wrap:anywhere;"
            "border:1px solid #d8e4e6;")
    label = style(cell+"width:34%;color:#145461;background:#eff6f6;font-weight:600")
    value = style(cell+"color:#243943;background:#fff;font-weight:400")
    lines = []
    for key,text in rows(public):
        if text:
            check_public(text)
            lines.append(f'<tr><th scope="row"{label}>{escape(key)}</th><td{value}>{escape(text)}</td></tr>')
    return HEADER+f"<table{table}><tbody>"+"".join(lines)+"</tbody></table>"


def replace_summary(body,public,marker,styled=False):
    first,sep,rest = body.partition(marker)
    if not sep or not first.startswith(HEADER) or first.count("<h3>")!=1:
        return body
    return summary(public,styled)+sep+rest


def center_figure(figure):
    """Apply the same responsive layout to new and previously formatted figures."""
    styles = {
        "figure": "width:100%;margin:22px auto;text-align:center;float:none",
        "img": "display:block;width:240px;max-width:100%;height:auto;margin:0 auto;float:none",
        "figcaption": "text-align:center;font-size:14px;line-height:1.5;color:#455f65;margin-top:8px",
    }
    def format_tag(match):
        tag, attrs = match.groups()
        attrs = re.sub(r"""\s+style=(?:"[^"]*"|'[^']*')""","",attrs)
        return f'<{tag} style="{styles[tag]}"{attrs}>'
    figure = re.sub(r"<(figure|img|figcaption)\b([^>]*)>",format_tag,figure)
    if '<p align="center" style="text-align:center;margin:0">' not in figure:
        figure = re.sub(r"(<img\b[^>]*>)",r'<p align="center" style="text-align:center;margin:0">\1</p>',figure)
    return figure
