"""JPEG recompression comparison used by the legacy image-upload API."""

from io import BytesIO

from PIL import Image, ImageChops, ImageEnhance, ImageStat


def compute_ela(data: bytes, quality: int = 90) -> tuple[bytes, float]:
    """Return a JPEG comparison preview and its mean channel difference."""
    with Image.open(BytesIO(data)) as image:
        original = image.convert("RGB")
    recompressed = BytesIO()
    original.save(recompressed, "JPEG", quality=quality)
    recompressed.seek(0)
    with Image.open(recompressed) as image:
        difference = ImageChops.difference(original, image)

    mean = sum(ImageStat.Stat(difference).mean) / 3
    score = round(min(100, max(0, (mean - 1) * 20)), 2)
    peak = max(channel_max for _, channel_max in difference.getextrema())
    preview = BytesIO()
    ImageEnhance.Brightness(difference).enhance(255 / max(1, peak)).save(preview, "JPEG", quality=90)
    return preview.getvalue(), score
