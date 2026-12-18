"""Move configured credentials into the Windows vault."""
import os
from io import StringIO
from tempfile import NamedTemporaryFile
from pathlib import Path

from dotenv.parser import parse_stream
from auto_upload.automation import SERVICE
from auto_upload.publishing.wordpress_client import valid_url


def move_credentials(path, vault, site, user):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        raw = stream.read()
    entries = list(parse_stream(StringIO(raw)))
    if any(entry.error for entry in entries):
        raise ValueError("Có dòng .env chưa đọc được. Hãy sửa cú pháp trước.")
    names = {"GEMINI_API_KEY": "gemini"}
    has_woo = any(entry.key in {"CATALOGUE_WP_PASSWORD","CATALOGUE_WOO_KEY","CATALOGUE_WOO_SECRET"}
                  and entry.value for entry in entries)
    if has_woo:
        url = valid_url(site)
        if any(entry.key=="CATALOGUE_WP_PASSWORD" and entry.value for entry in entries) and not user:
            raise ValueError("Cần tên đăng nhập WordPress để lưu mật khẩu.")
        names.update(CATALOGUE_WP_PASSWORD=f"wp:{url}:{user}",
                     CATALOGUE_WOO_KEY=f"woo-key:{url}", CATALOGUE_WOO_SECRET=f"woo-secret:{url}")
    pairs = {entry.key:entry.value for entry in entries if entry.key in names and entry.value}
    if not pairs:
        return 0
    for key, value in pairs.items():
        name = names[key]
        vault.set_password(SERVICE, name, value)
        if vault.get_password(SERVICE, name) != value:
            raise ValueError("Windows chưa xác nhận thông tin xác thực.")
    updated = "".join(entry.original.string for entry in entries if entry.key not in pairs)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        scratch = Path(stream.name)
        stream.write(updated.encode("utf-8"))
    try:
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)
    for key, value in pairs.items():
        if os.getenv(key) == value:
            os.environ.pop(key, None)
    return len(pairs)
