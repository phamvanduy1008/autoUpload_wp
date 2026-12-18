import re

LABELS = {
    "Dung tích": ("dung tích", "thể tích", "thể tích thực"),
    "Kích thước": ("kích thước", "size"),
    "Chất liệu": ("chất liệu", "vật liệu"),
    "Thành phần": ("thành phần",),
    "Công dụng": ("công dụng", "tác dụng", "tính năng"),
    "Hướng dẫn sử dụng": ("hướng dẫn sử dụng", "cách sử dụng", "hdsd"),
    "Công dụng và hướng dẫn sử dụng": ("công dụng/hdsd", "công dụng/hướng dẫn sử dụng"),
    "Bảo quản": ("bảo quản", "cách bảo quản"),
    "Lưu ý": ("lưu ý", "cảnh báo", "chú ý", "thận trọng"),
    "Trọng lượng": ("trọng lượng", "khối lượng", "khối lượng tịnh", "trọng lượng tịnh"),
    "Mùi hương": ("mùi hương", "hương thơm"),
    "Màu sắc": ("màu sắc",),
    "Thương hiệu": ("thương hiệu", "nhãn hiệu"),
    "Xuất xứ trong mô tả": ("xuất xứ",),
    "Hạn sử dụng": ("hạn sử dụng", "hsd"),
}
NAMES = {alias: key for key, aliases in LABELS.items() for alias in aliases}
MARKER = re.compile(
    r"(?im)(?:^|(?<=\s)[–—-]\s*)(?:[^\w\n]*?)("
    + "|".join(re.escape(alias) for alias in sorted(NAMES, key=len, reverse=True))
    + r")[ \t]*(?::|\s+[–—-](?=\s))"
)


def extract_details(description):
    result = {}
    matches = list(MARKER.finditer(description or ""))
    for index, match in enumerate(matches):
        end = matches[index+1].start() if index+1 < len(matches) else len(description)
        value = description[match.end():end].strip()
        if value:
            result.setdefault(NAMES[match[1].casefold()], []).append(value)
    return {key: result.get(key) for key in LABELS}

