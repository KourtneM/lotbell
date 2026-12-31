import io
import os
import uuid
from pathlib import Path

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}


def sanitize_image_bytes(raw_bytes: bytes, max_dim: int = 1600, quality: int = 82) -> tuple[bytes, str]:
    if not raw_bytes or len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError("Image must be non-empty and under 8 MB.")
    with Image.open(io.BytesIO(raw_bytes)) as img:
        if img.format not in ALLOWED_FORMATS:
            raise ValueError(f"Unsupported image format: {img.format}")
        fixed = ImageOps.exif_transpose(img).convert("RGB")
        fixed.thumbnail((max_dim, max_dim))
        out = io.BytesIO()
        fixed.save(out, format="JPEG", quality=quality, optimize=True)
        return out.getvalue(), "image/jpeg"


def save_proof_photo(raw_bytes: bytes, household_id: int, match_id: int) -> str:
    clean_bytes, content_type = sanitize_image_bytes(raw_bytes)
    object_key = f"households/{household_id}/matches/{match_id}/{uuid.uuid4().hex}.jpg"
    backend = os.getenv("STORAGE_BACKEND", "local").lower()
    if backend == "r2":
        import boto3
        s3 = boto3.client(
            "s3",
            endpoint_url=os.environ["R2_ENDPOINT_URL"],
            aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
            region_name="auto",
        )
        s3.put_object(Bucket=os.environ["R2_BUCKET_NAME"], Key=object_key, Body=clean_bytes, ContentType=content_type)
        return object_key

    upload_root = Path(os.getenv("LOCAL_UPLOAD_DIR", "data/uploads"))
    target = upload_root / object_key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(clean_bytes)
    return object_key
