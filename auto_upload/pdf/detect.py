"""All coordinates are PDF points, measured from top left."""
import re
import subprocess
import pymupdf as pdf


def cluster(values, tolerance=1.3):
    groups = []
    for v in sorted(values):
        if not groups or v - groups[-1][0] > tolerance:
            groups.append([])
        groups[-1].append(v)
    return [round(sum(g)/len(g), 3) for g in groups]


def vector(page):
    segments = []
    for obj in page.get_drawings():
        for item in obj["items"]:
            if item[0] == "l":
                segments.append(pdf.Rect(item[1], item[2]).normalize())
            elif item[0] == "re":
                r = item[1]
                if min(r.width, r.height) < 1.5:
                    segments.append(r)
                elif "s" in obj["type"]:
                    for a,b in [(r.tl,r.tr),(r.bl,r.br),(r.tl,r.bl),(r.tr,r.br)]:
                        segments.append(pdf.Rect(a,b))
    return segments


def raster(page):
    import cv2
    import numpy as np
    cv2.setNumThreads(1)
    scale = min(3, 3000/max(page.rect.width,page.rect.height))
    pix = page.get_pixmap(matrix=pdf.Matrix(scale,scale), colorspace=pdf.csGRAY)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height,pix.width)
    mask = cv2.adaptiveThreshold(img,255,cv2.ADAPTIVE_THRESH_MEAN_C,cv2.THRESH_BINARY_INV,21,7)
    segments = []
    for kernel in [(max(12,pix.width//15),1),(1,max(12,round(scale*15),pix.height//35))]:
        lines = cv2.morphologyEx(mask,cv2.MORPH_OPEN,cv2.getStructuringElement(cv2.MORPH_RECT,kernel))
        for c in cv2.findContours(lines,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]:
            x,y,w,h = cv2.boundingRect(c)
            if min(w,h) <= 5*scale:
                if w>h:
                    y += h/2
                    h = 0
                else:
                    x += w/2
                    w = 0
                segments.append(pdf.Rect(x/scale,y/scale,(x+w)/scale,(y+h)/scale))
    return segments


def grid(page, segments):
    W,H = page.rect.width,page.rect.height
    v = [r for r in segments if r.width<1.5 and r.height>H*.018]
    xs = cluster((r.x0+r.x1)/2 for r in v)
    if len(xs)<3:
        return [],[],[]
    # Join fragmented horizontal borders, including rows sharing description cells.
    h = [r for r in segments if r.height<1.5 and r.width>W*.012]
    ys = cluster((r.y0+r.y1)/2 for r in h if r.x0<=xs[0]+2 and r.x1>=xs[1]-2)
    ends = cluster(t for r in v for t in (r.y0,r.y1))
    edges = [y for y in ends if sum(abs(r.y0-y)<2 or abs(r.y1-y)<2 for r in v)>=4]
    cuts = cluster(ys + ([min(edges),max(edges)] if edges else []))
    return xs,cuts,ys


def ocr(page, box):
    pix = page.get_pixmap(clip=box,dpi=500,colorspace=pdf.csGRAY)
    try:
        result = subprocess.run(["tesseract","stdin","stdout","--psm","7","-c",
                                 "tessedit_char_whitelist=0123456789"],
                                input=pix.tobytes(),capture_output=True,timeout=8,
                                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        value = result.stdout.decode().strip()
        if re.fullmatch(r"[0-9]{1,7}",value):
            return int(value)
    except (OSError,subprocess.TimeoutExpired):
        pass
    return None


def headings(page):
    blocks = page.get_text("blocks")
    for obj in page.get_drawings():
        r = obj["rect"]
        if not obj["fill"] or r.width < .75*page.rect.width or r.height < 4:
            continue
        lines = [b[4].strip() for b in sorted(blocks,key=lambda b:b[1])
                 if r.y0 < (b[1]+b[3])/2 < r.y1 and b[4].strip().isupper()
                 and len(b[4].strip())>10 and b[0]>r.x0+3]
        if lines:
            yield r.y0,r.y1," ".join(" ".join(lines).split())


def detect(page,previous=None):
    if page.rotation:
        page.set_rotation(0)
    words = [((a+c)/2,(b+d)/2,t) for a,b,c,d,t,*_ in page.get_text("words")]
    segments = vector(page)
    xs,cuts,closed = grid(page,segments)
    method = "vector"
    from auto_upload.pdf.layouts import mapped_rows,table_columns
    if len(cuts)>=2:
        mapped=mapped_rows(page,words,table_columns(xs,cuts,segments),cuts,method,previous)
        if mapped is not None:return mapped
    if len(cuts)<2 or any(sum(xs[0]<x<xs[1] and a<y<b and t.isdigit()
                             for x,y,t in words)>1 for a,b in zip(cuts,cuts[1:])):
        segments = raster(page)
        xs,cuts,closed = grid(page,segments)
        method = "opencv"
    rows = []
    issues = []
    if len(cuts)<2:
        return [],["NO_GRID"]
    if method=="opencv":
        mapped=mapped_rows(page,words,table_columns(xs,cuts,segments),cuts,method,previous)
        if mapped is not None:return mapped
    stt_col = next((i for i,(l,r) in enumerate(zip(xs,xs[1:]))
                    if any(l<x<r and t.upper()=="STT" for x,y,t in words)),0)
    if stt_col+3>=len(xs):
        return [],["NO_COLUMNS"]
    l,r = xs[stt_col:stt_col+2]
    sku_col = next((i for i,(a,b) in enumerate(zip(xs,xs[1:]))
                    if any(a<x<b and t.upper() in ("SKU","MÃ") and
                           any(a<xx<b and abs(yy-y)<12 and tt.lower()=="phẩm"
                               for xx,yy,tt in words) for x,y,t in words)),stt_col+2)
    titles = list(headings(page))
    for idx,(top,bottom) in enumerate(zip(cuts,cuts[1:])):
        if any(a-1 < (top+bottom)/2 < b+1 for a,b,_ in titles):
            continue
        cells = [(x,t) for x,y,t in words if top<y<bottom]
        ids = [t for x,t in cells if l<x<r]
        skus = [t for x,t in cells if xs[sku_col]<x<xs[sku_col+1]]
        sku = " ".join(skus) or None
        numbers = [int(t) for t in ids if re.fullmatch("[0-9]{1,7}",t)]
        if any(t.upper()=="STT" for t in ids) or (sku and "mã sản phẩm" in sku.lower()):
            continue
        flags = []
        for edge in (top,bottom):
            borders = [s for s in segments if s.height<1.5 and abs(s.y0-edge)<2]
            if borders and any(not any(s.x0<x<s.x1 for s in borders)
                               for x in [(a+b)/2 for a,b in zip(xs,xs[1:])]):
                flags.append("PARTIAL_BORDER")
                break
        if len(numbers)>1:
            flags.append("MULTIPLE_STT")
        stt = numbers[0] if len(numbers)==1 else None
        if stt is None and words and not any(re.search(r"\d",t) for t in skus):
            if len(cells)<4 or not any(x>xs[len(xs)//2] for x,t in cells) or ids:
                continue
            if not sku and not any(x<xs[3] for x,t in cells):
                if (idx==0 and page.number>0 or idx==len(cuts)-2) and not titles:
                    issues.append(f"POSSIBLE_CONTINUATION {top}-{bottom}")
                continue
            if not any(re.search(r"\d",t) for x,t in cells):
                continue
        if stt is None and not numbers and bottom-top>3:
            stt = ocr(page,(l+1,top+1,r-1,bottom-1))
            flags.append("OCR_VERIFY" if stt is not None else "NO_STT")
        if not sku:
            flags.append("NO_SKU")
        if idx==0 and not any(abs(top-y)<2 for y in closed):
            flags.append("OPEN_TOP")
        if idx==len(cuts)-2 and not any(abs(bottom-y)<2 for y in closed):
            flags.append("OPEN_BOTTOM")
        rows.append(dict(page=page.number+1,stt=stt,sku=sku,box=[xs[0],top,xs[-1],bottom],
                         columns=xs,method=method,flags=flags))
    return rows,issues or ([] if rows else ["NO_ROWS"])

