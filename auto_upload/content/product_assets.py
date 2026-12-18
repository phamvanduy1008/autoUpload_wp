"""Prepare an explicitly chosen product photo beside its catalogue record."""
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image, ImageChops, ImageOps


def photo_path(record, product):
    replacement = record.with_name(record.stem + "_photo.png")
    return replacement if replacement.is_file() else record.parent / Path(product.get("Ảnh") or "missing").name


def match_photos(folder, skus):
    """Use a supplied image library. Ambiguous exact matches need manual selection."""
    index = {}
    for file in Path(folder).iterdir():
        if file.is_file() and file.suffix.lower() in {".png",".jpg",".jpeg",".webp"}:
            index.setdefault(file.stem.casefold(), []).append(file)
    return {sku: index[sku.casefold()][0] for sku in skus if len(index.get(sku.casefold(),[]))==1}


def prepare_photo(record, source):
    with Image.open(source) as original:
        if original.width * original.height > 50_000_000:
            raise ValueError("Ảnh vượt 50 megapixel.")
        layer = ImageOps.exif_transpose(original).convert("RGBA")
    image = Image.new("RGB", layer.size, "white")
    image.paste(layer, mask=layer.getchannel("A"))
    tones = ImageChops.difference(image, Image.new("RGB", image.size, "white"))
    box = ImageOps.grayscale(tones).point(lambda value: 255 if value > 18 else 0).getbbox()
    if not box:
        raise ValueError("Ảnh chỉ có nền trắng hoặc trong suốt.")
    image = image.crop(box)
    image.thumbnail((900, 900), Image.Resampling.LANCZOS)
    width = max(image.size)
    margin = max(1, width // 18)
    side = width + 2 * margin
    canvas = Image.new("RGB", (side, side), "white")
    canvas.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    target = record.with_name(record.stem + "_photo.png")
    with NamedTemporaryFile(dir=target.parent, suffix=".png", delete=False) as stream:
        scratch = Path(stream.name)
    try:
        canvas.save(scratch, "PNG")
        scratch.replace(target)
    finally:
        scratch.unlink(missing_ok=True)
    return target
