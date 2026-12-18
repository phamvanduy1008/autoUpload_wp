"""Export catalogue cells in source order, including inherited two-level headers."""
import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path
from auto_upload.pdf.detect import pdf, vector
from auto_upload.pdf.product_images import product_path
from auto_upload.pdf.description_fields import extract_details


def text_in(words, box, multiline=False):
    a,t,b,z = box
    lines = defaultdict(list)
    for x,y,s,block,line in words:
        if a<=x<b and t<=y<z:
            lines[block,line].append(s)
    sep = "\n" if multiline else " "
    return sep.join(" ".join(line) for line in lines.values()) or None


def read_header(page, words, cols):
    """Locate the SKU label and the horizontal separator above the subcolumns."""
    if len(cols)!=16:
        return None
    a,b = cols[2:4]
    for x,y,s,_,_ in words:
        if not (a<x<b and s.casefold()=="mã"):
            continue
        if "mã sản phẩm" not in (text_in(words,(a,y-6,b,y+6)) or "").casefold():
            continue
        rules = [r for r in vector(page) if r.height<1.5 and r.width>2]
        top = max((r.y0 for r in rules if r.x0<a<r.x1 and r.y0<y),default=0)
        levels = sorted(set(round(r.y0,1) for r in rules
                             if r.x0<cols[10]<r.x1 and r.y0>y+.5))
        if len(levels)<2:
            continue
        mid,end = levels[:2]
        labels = []
        for i,(l,r) in enumerate(zip(cols,cols[1:])):
            if 9<=i<=12:
                j = 9 if i<11 else 11
                parent = text_in(words,(cols[j],top,cols[j+2],mid))
                child = text_in(words,(l,mid,r,end))
            elif i==13:
                parent = text_in(words,(l,top,r,mid))
                child = text_in(words,(l,mid,r,end))
            else:
                parent = text_in(words,(l,top,r,end))
                child = None
            labels.append([s for s in (parent,child) if s])
        if labels[4]==["Tên sản phẩm"] and labels[5]==["Mô tả sản phẩm"]:
            return dict(page=page.number+1,top=top,labels=labels,
                        ratios=[(c-cols[0])/(cols[-1]-cols[0]) for c in cols])
    return None


def price(value):
    if value and re.fullmatch(r"(?:\d{1,3}(?:[,.]\d{3})+|\d+)",value):
        return int(re.sub("[,.]","",value))
    return None


def mapped_record(source,row,layout,words,subtitle,note):
    from auto_upload.pdf.layouts import ROLES,validate_roles
    labels,roles=layout["labels"],layout["roles"]
    validate_roles(labels,roles)
    path=Path(row["path"])
    box,cols,shared=(json.loads(row[k]) for k in ("box","columns","cells"))
    warnings=[]
    record={"Tiêu đề bảng":row["title"],"Nhóm hàng":subtitle,"Ghi chú của bảng":note,
            "STT":row["stt"],"Mã sản phẩm":row["sku"],
            "Ảnh":product_path(path).name if row["image_status"]=="done" else None,
            "Ảnh toàn dòng":path.name if row["status"]=="done" else None,
            "Tiêu đề cột gốc":[[s] for s in labels],"Dữ liệu cột":[],"Giá quy đổi (VND)":{},
            "Nguồn":{"PDF":source.name,"Trang":row["page"],"Trang tiêu đề":layout["page"],
                    "Vùng dòng":box,"Ranh giới cột":cols,"Ô dùng chung":shared},
            "Cần kiểm tra":warnings}
    details=[]
    for i,(label,role) in enumerate(zip(labels,roles)):
        cell=next((c["box"] for c in shared if c["column"]==i),[cols[i],box[1],cols[i+1],box[3]])
        value=text_in(words,cell,multiline=role=="description")
        record["Dữ liệu cột"].append({"label":label,"role":role,"value":value,"box":cell})
        if role=="sku" and value!=row["sku"]:
            raise ValueError("SKU_COLUMN_MISMATCH")
        if role=="number" and (row["stt"] is None or str(row["stt"])!=value):
            warnings.append("Kiểm tra STT gốc")
        if role in ("sku","name") and not value:
            warnings.append("Thiếu "+ROLES[role])
        if role=="detail" and value:
            details.append((label or f"Cột {i+1}",value))
        if role not in {"local","number","image","sku","detail"}:
            record[ROLES[role]]=value
        if role=="retail":
            amount=price(re.sub(r"\s*(?:đ|₫|vnd)\s*$","",value or "",flags=re.I))
            record["Giá quy đổi (VND)"][ROLES[role]]=amount
            if amount is None:warnings.append("Kiểm tra giá bán lẻ")
    if not record["Ảnh"]:warnings.append("Chưa có ảnh sản phẩm")
    if shared:warnings.append("Có ô dùng chung, cần đối chiếu dòng.")
    info=extract_details(record.get("Mô tả sản phẩm"))
    for label,value in details:
        if not info.get(label):info[label]=[]
        if value not in info[label]:info[label].append(value)
    record["Thông tin từ mô tả"]=info
    return record


def make_record(source,row,header,words,subtitle,note):
    if "layout" in row.keys() and row["layout"]:
        return mapped_record(source,row,json.loads(row["layout"]),words,subtitle,note)
    x,y,u,v = json.loads(row["box"])
    cols = json.loads(row["columns"])
    shared = json.loads(row["cells"])
    if header and len(cols)!=len(header["ratios"]):
        # Short lines inside the product picture can create false dividers.
        cols = [min(cols,key=lambda c:abs(c-(x+ratio*(u-x)))) for ratio in header["ratios"]]
        if any(b<=a for a,b in zip(cols,cols[1:])):
            raise ValueError("AMBIGUOUS_COLUMNS")
    labels = header["labels"] if header else [[] for _ in cols[1:]]
    values = []
    warnings = []
    if not header:
        warnings.append("Không tìm được tiêu đề bảng. Cần kiểm tra các cột.")
    for i,(left,right) in enumerate(zip(cols,cols[1:])):
        box = next((c["box"] for c in shared if c["column"]==i),[left,y,right,v])
        values.append(text_in(words,box,multiline=i==5))
    if not row["stt"] or str(row["stt"])!=values[0]:
        warnings.append("STT trống hoặc cần đối chiếu")
    if row["sku"]!=values[2]:
        warnings.append("Kiểm tra mã sản phẩm")
    if shared:
        warnings.append("Có ô dùng chung với sản phẩm khác. Xem tọa độ và STT trong nguồn.")
    if row["image_status"]!="done":
        warnings.append("Chưa xuất được ảnh sản phẩm")
    if header:
        for i in (1,4,5,6,7,8,14):
            if not values[i]:
                warnings.append("Ô trống trong PDF: "+" / ".join(labels[i]))
    for i,value in enumerate(values):
        if value and value.strip() in ("#VALUE!","#REF!","#N/A","#DIV/0!"):
            warnings.append(f"Lỗi từ bảng gốc ở cột {i+1}: {value}")
    path = Path(row["path"])
    record = {"Tiêu đề bảng":row["title"],"Nhóm hàng":subtitle,"Ghi chú của bảng":note,
              "STT":row["stt"],"Mã sản phẩm":row["sku"],
              "Ảnh":product_path(path).name if row["image_status"]=="done" else None,
              "Ảnh toàn dòng":path.name if row["status"]=="done" else None}
    amounts = {}
    for i,(parts,value) in enumerate(zip(labels,values)):
        if i==0 or i==2:
            continue
        if i==3:
            if value:
                record["Chú thích trong ô ảnh"] = value
            continue
        key = " / ".join(parts) or f"Cột {i+1} (không có tiêu đề)"
        if key in record:
            key += f" (cột {i+1})"
        record[key] = value
        if header and i in (7,8,10,12,13) and parts and "giá" in parts[-1].casefold():
            amounts[key] = price(value)
    record["Giá quy đổi (VND)"] = amounts
    record["Thông tin từ mô tả"] = extract_details(record.get("Mô tả sản phẩm"))
    record["Tiêu đề cột gốc"] = labels
    record["Nguồn"] = {"PDF":source.name,"Trang":row["page"],
                       "Trang tiêu đề":header["page"] if header else None,
                       "Vùng dòng": [x,y,u,v],"Ranh giới cột":cols,"Ô dùng chung":shared}
    record["Cần kiểm tra"] = warnings
    return record


def write_record(target,record):
    data = (json.dumps(record,ensure_ascii=False,indent=2)+"\n").encode("utf8")
    if target.is_file() and target.read_bytes()==data:
        return
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        os.replace(tmp,target)
    finally:
        tmp.unlink(missing_ok=True)


def export_json(source,root,db,row_id=None):
    pages = defaultdict(list)
    for row in db.execute("SELECT * FROM rows ORDER BY page,id"):
        pages[row["page"]].append(row)
    headers,notes = {},{}
    subtitle = None
    section = None
    with pdf.open(source) as doc:
        for p in doc:
            num = p.number+1
            if num%10==0:
                print(f"JSON {num}/{len(doc)}",flush=True)
            if p.rotation:
                p.set_rotation(0)
            words = [((a+c)/2,(b+d)/2,t,block,line) for a,b,c,d,t,block,line,_ in p.get_text("words")]
            blocks = sorted(p.get_text("blocks"),key=lambda b:b[1])
            events = [(b[1]," ".join(b[4].split())) for b in blocks
                      if re.match(r"^\d+\.\d+\.?\s+[A-ZÀ-Ỹ]",b[4].strip()) and b[0]<p.rect.width*.12]
            header=None
            if pages[num] and not pages[num][0]["layout"]:
                cols = json.loads(pages[num][0]["columns"])
                if len(cols)>16 and section in headers:
                    ref = headers[section]["ratios"]
                    cols = [min(cols,key=lambda c:abs(c-(cols[0]+r*(cols[-1]-cols[0])))) for r in ref]
                header = read_header(p,words,cols)
            with db:
                for row in pages[num]:
                    y = json.loads(row["box"])[1]
                    if row["section"]!=section:
                        section,subtitle = row["section"],None
                    if header and header["top"]<y:
                        headers.setdefault(section,header)
                        for b in blocks:
                            if b[1]<header["top"] and b[4].strip().lower().startswith("ghi chú"):
                                notes[section] = b[4].strip()
                    while events and events[0][0]<y:
                        subtitle = events.pop(0)[1]
                    if row_id is not None and row["id"]!=row_id:
                        continue
                    try:
                        record = make_record(source,row,headers.get(section),words,subtitle,notes.get(section))
                        write_record((root/row["path"]).with_suffix(".json"),record)
                        status,error = "done",""
                    except Exception as exc:
                        status,error = "error",str(exc)
                    db.execute("UPDATE rows SET json_status=?,json_error=? WHERE id=?",(status,error,row["id"]))
            if events:
                subtitle = events[-1][1]

