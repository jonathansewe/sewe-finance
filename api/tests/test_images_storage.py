"""Receipt photos are cleaned (no GPS, upright, ≤ 2,000 px) and stored in R2.

R2 speaks S3, so moto's fake S3 stands in for it: no network, no account.
"""

import io
import uuid

import boto3
import pytest
from botocore.config import Config
from moto import mock_aws
from PIL import Image

from app.errors import ApiError
from app.services.images import clean_receipt_image
from app.services.storage import MemoryStore, R2Store, receipt_key, user_prefix


def photo(width: int = 3000, height: int = 2000, fmt: str = "JPEG", gps: bool = True) -> bytes:
    img = Image.new("RGB", (width, height), "white")
    exif = img.getexif()
    exif[0x0110] = "PhoneCam 12"  # camera model
    exif[0x0112] = 6  # orientation: rotate 90° to show upright
    if gps:
        exif[0x8825] = {1: "N", 2: (40.0, 44.0, 0.0), 3: "W", 4: (73.0, 59.0, 0.0)}
    out = io.BytesIO()
    img.save(out, format=fmt, exif=exif)
    return out.getvalue()


def test_metadata_is_stripped_and_photo_is_upright_and_smaller() -> None:
    original = photo()
    assert b"PhoneCam" in original
    cleaned = clean_receipt_image(original)
    with Image.open(io.BytesIO(cleaned)) as img:
        assert img.format == "JPEG"
        assert dict(img.getexif()) == {}  # no GPS, no camera, nothing
        assert img.size == (1333, 2000)  # rotated upright, then fit in 2,000 px
    assert b"PhoneCam" not in cleaned


def test_png_and_webp_are_accepted() -> None:
    for fmt in ("PNG", "WEBP"):
        out = io.BytesIO()
        Image.new("RGB", (100, 100), "white").save(out, format=fmt)
        assert clean_receipt_image(out.getvalue()).startswith(b"\xff\xd8")  # JPEG


@pytest.mark.parametrize("data", [b"not an image", b"%PDF-1.7", b""])
def test_non_images_are_refused(data: bytes) -> None:
    with pytest.raises(ApiError) as err:
        clean_receipt_image(data)
    assert err.value.status_code == 415


def test_gif_is_refused() -> None:
    out = io.BytesIO()
    Image.new("RGB", (10, 10)).save(out, format="GIF")
    with pytest.raises(ApiError):
        clean_receipt_image(out.getvalue())


def test_decompression_bomb_is_refused() -> None:
    out = io.BytesIO()
    Image.new("1", (10_000, 10_000)).save(out, format="PNG")  # 100 MP, tiny file
    with pytest.raises(ApiError) as err:
        clean_receipt_image(out.getvalue())
    assert err.value.code == "image_type_unsupported"


def test_memory_store_round_trip() -> None:
    store = MemoryStore()
    user = uuid.uuid4()
    key = receipt_key(user)
    assert key.startswith(user_prefix(user)) and key.endswith(".jpg")
    store.put(key, b"jpeg", "image/jpeg")
    assert store.get(key) == b"jpeg"
    assert store.signed_url(key).startswith("data:image/jpeg;base64,")
    assert store.delete_prefix(user_prefix(user)) == 1 and store.objects == {}


@mock_aws
def test_r2_store_with_s3_api() -> None:
    client = boto3.client("s3", region_name="us-east-1", config=Config(signature_version="s3v4"))
    client.create_bucket(Bucket="sewe-receipts")
    store = R2Store("acct", "key", "secret", "sewe-receipts", client=client)
    alice, bob = uuid.uuid4(), uuid.uuid4()
    keys = [receipt_key(alice) for _ in range(3)]
    for key in keys:
        store.put(key, b"jpeg", "image/jpeg")
    store.put(receipt_key(bob), b"bob", "image/jpeg")
    assert store.get(keys[0]) == b"jpeg"
    url = store.signed_url(keys[0])
    assert "X-Amz-Algorithm=AWS4-HMAC-SHA256" in url  # SigV4, as R2 requires
    assert "X-Amz-Expires=300" in url and "X-Amz-Signature=" in url  # private, 5 minutes
    store.delete(keys[0])
    # Account deletion: everything under Alice's prefix, nothing of Bob's.
    assert store.delete_prefix(user_prefix(alice)) == 2
    remaining = client.list_objects_v2(Bucket="sewe-receipts").get("Contents", [])
    assert len(remaining) == 1 and remaining[0]["Key"].startswith(user_prefix(bob))


def test_store_choice_follows_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import get_settings
    from app.services.storage import get_store

    get_settings.cache_clear()
    assert isinstance(get_store(), MemoryStore)  # no R2 credentials
    for name, value in {
        "R2_ACCOUNT_ID": "acct",
        "R2_ACCESS_KEY_ID": "key",
        "R2_SECRET_ACCESS_KEY": "secret",
        "R2_BUCKET": "sewe-receipts",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    store = get_store()
    assert isinstance(store, R2Store)
    assert store.client.meta.endpoint_url == "https://acct.r2.cloudflarestorage.com"
    assert store.client.meta.config.signature_version == "s3v4"
    get_settings.cache_clear()
