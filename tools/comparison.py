"""Build a local side-by-side report from measured API usage."""
from html import escape
import json


def compare(root):
    entries = [json.loads(path.read_text("utf8")) for path in sorted(root.glob("*_metrics.json"))]
    cards = []
    for row in entries:
        title = row["model"].replace("gemini-","Gemini ").replace("-"," ").title()
        title += " · " + ("Gọn" if row["mode"]=="compact" else "Hai bước")
        data = row.get("audit",{})
        tests = data.get("checks",{})
        ok = sum(v is True for v in tests.values())
        usage = row.get("usage",{})
        filename = row["model"]+"_"+row["mode"]+".html"
        link = f'<a href="{filename}">Xem bài viết →</a>' if tests else escape(row.get("error",""))
        count = f'{ok} / 19' if tests else "—"
        cards.append(f'<section><h2>{escape(title)}</h2><strong>{count}</strong> đạt<p>{row["seconds"]:.2f} giây · {usage.get("total","—")} token · {data.get("main_words","—")} từ</p>{link}<p>{escape(data.get("review",""))}</p></section>')
    def line(label,values):
        return "<tr><th>"+escape(label)+"</th>"+"".join("<td>"+v+"</td>" for v in values)+"</tr>"
    table = line("Cấu hình",[escape(i["model"].replace("gemini-","")+" / "+i["mode"]) for i in entries])
    for field,label in [("input","Token đầu vào"),("output","Token đầu ra"),("thinking","Token suy luận"),("total","Tổng token")]:
        table+=line(label,[str(i.get("usage",{}).get(field,"—")) for i in entries])
    table+=line("Lượt gọi gồm thử lại",[str(len(i["calls"])) for i in entries])
    table+=line("Giây tới văn bản đầu tiên",[str(next((c["first_text_s"] for c in i["calls"] if "first_text_s" in c),"—")) for i in entries])
    for field,label in [("main_words","Số từ nội dung chính"),("keyword_count","Số lần dùng cụm chính"),("meta_chars","Ký tự mô tả meta")]:
        table+=line(label,[str(i.get("audit",{}).get(field,"—")) for i in entries])
    marks={True:'<b>✓ Đạt</b>',False:'<em>✕ Cần sửa</em>',None:'<small>Chờ Yoast</small>'}
    for label in next((i["audit"]["checks"] for i in entries if i.get("audit")),{}):
        table+=line(label,[marks[i["audit"]["checks"][label]] if i.get("audit") else "—" for i in entries])
    html = """<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Nakaya 800ml · So sánh Gemini</title><style>
    body{font:16px/1.55 Segoe UI,Arial,sans-serif;color:#24374a;background:#f2f6f6;margin:4% auto;padding:0 20px;max-width:1160px}
    main{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}
    section,div{background:white;padding:22px;border:1px solid #dae3e5;border-radius:14px}h2{font-size:18px;margin-top:0}a,b,strong{color:#006a59}strong{font-size:32px}
    small{color:#926300;font-size:15px}em{color:#ae342b;font-style:normal}table{width:100%;border-collapse:collapse}
    div{margin-top:20px;overflow:auto}td,th{text-align:left;padding:10px;border-bottom:1px solid #e2ebef;min-width:135px}
    tr:first-child{background:#e9f5f2;font-weight:600}th{font-weight:500}
    </style><h1>Nakaya 800ml · So sánh Gemini</h1>
    <p>SKU 4955959149408 · Mỗi cấu hình chạy một lần trên cùng ảnh và dữ liệu. Điểm kiểm tra tại máy, trước khi sửa bài.</p>
    <main>"""+''.join(cards)+"</main><div><table>"+table+"</table></div><p>Thời gian gồm cả chờ và thử lại. Token tính theo phản hồi API có báo cáo sử dụng. Ba mục màu vàng cần xác nhận trên website.</p></html>"
    (root/"comparison.html").write_text(html,"utf8")
