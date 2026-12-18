"""Review generated articles and compare catalogue snapshots locally."""
import hashlib
import re
from collections import Counter
from pathlib import Path

from auto_upload.automation import records
from auto_upload.content.seo_checks import plain

RETAIL = "Giá bán lẻ đề xuất"


class ArticleReview:
    def __init__(self):
        self.fields = {}
        self.articles = []

    def add(self, sku, content):
        warnings = []
        for key, label in (("title", "tiêu đề"), ("focus_keyword", "từ khóa chính"),
                           ("meta_description", "mô tả meta")):
            value = plain(content.get(key, ""))
            if not value:
                continue
            other = self.fields.setdefault((key, value), sku)
            if other != sku:
                warnings.append(f"Trùng {label} với SKU {other}.")
        html = re.sub(r"<table\b.*?</table>", "", content.get("content_html", ""), flags=re.S)
        words = plain(html).split()
        if len(words) >= 100:
            counts = Counter(zip(words, words[1:], words[2:], words[3:], words[4:]))
            fingerprint = {gram for gram, _ in counts.most_common(350)}
            for other, sample in self.articles:
                overlap = len(fingerprint & sample) / max(len(fingerprint), len(sample))
                if sku != other and overlap >= .55:
                    warnings.append(f"Nội dung tương tự SKU {other} ({overlap:.0%}).")
                    break
            self.articles.append((sku, fingerprint))
        return warnings


def compare_catalogues(old, new):
    def snapshot(index):
        products = {}
        ambiguous = set()
        for path, data in records(index, None):
            sku = data.get("Mã sản phẩm")
            if not sku or sku in products:
                if sku: ambiguous.add(sku)
                continue
            image = path.parent / Path(data.get("Ảnh") or "missing").name
            products[sku] = (data.get("Tên sản phẩm"), data.get(RETAIL),
                             data.get("Mô tả sản phẩm"),
                             hashlib.sha256(image.read_bytes()).hexdigest() if image.is_file() else None)
        return products, ambiguous
    before, old_duplicates = snapshot(old)
    after, new_duplicates = snapshot(new)
    changes = []
    for sku in sorted(before.keys() | after.keys()):
        if sku in old_duplicates or sku in new_duplicates:
            detail = "Trùng SKU"
        elif sku not in before:
            detail = "Sản phẩm mới"
        elif sku not in after:
            detail = "Vắng trong catalogue mới"
        else:
            detail = ", ".join(label for label, a, b in zip(
                ("Tên", "Giá lẻ", "Mô tả", "Ảnh"), before[sku], after[sku]) if a != b)
        if detail:
            changes.append((sku, (after.get(sku) or before[sku])[0] or "", detail))
    return changes
