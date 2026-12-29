import base64
import logging
import struct
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Response
from PIL import Image
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models import TodoImage


MAX_IMAGE_PIXELS = 16_000_000
# Pillow stops checking PNG checksums at IEND, before reading its CRC.
PNG_END = bytes.fromhex("00000000 49454e44 ae426082")
IMAGE_DIR = Path("data/images")
EXTENSIONS = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp"}
logger = logging.getLogger(__name__)


def _cleanup(paths: list[Path]) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("Failed to remove todo image %s", path)


@event.listens_for(Session, "after_commit")
def _commit_files(db: Session) -> None:
    if not db.in_nested_transaction():
        db.info.pop("new_images", None)
        _cleanup(db.info.pop("removed_images", []))


@event.listens_for(Session, "after_transaction_end")
def _discard_uncommitted_files(db: Session, transaction) -> None:
    # Closing a failed request can end the session without an explicit rollback.
    if transaction.parent is None:
        db.info.pop("removed_images", None)
        _cleanup(db.info.pop("new_images", []))


def _validate_image(data: bytes, media_type: str) -> None:
    # Decode in the synchronous route, outside FastAPI's event-loop body validation.
    if media_type == "image/png" and not data.endswith(PNG_END):
        raise HTTPException(422, "Missing or damaged PNG end chunk")
    formats = (media_type.split("/")[1].upper(),)
    try:
        with Image.open(BytesIO(data), formats=formats) as image:
            frames = getattr(image, "n_frames", 1)
            if image.width * image.height * frames > MAX_IMAGE_PIXELS:
                raise HTTPException(422, "Image exceeds 16 million pixels across all frames")
            image.verify()  # Check container integrity, including PNG chunk checksums.

        # verify() consumes the stream and does not decode the pixel data.
        with Image.open(BytesIO(data), formats=formats) as image:
            for index in range(frames):
                image.seek(index)
                image.load()
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError, EOFError, OverflowError, struct.error) as exc:
        raise HTTPException(422, "Invalid or damaged image") from exc


def store_image(db: Session, data_url: str) -> TodoImage:
    header, encoded = data_url.split(",", 1)
    media_type = header.removeprefix("data:").removesuffix(";base64")
    data = base64.b64decode(encoded, validate=True)
    _validate_image(data, media_type)
    filename = uuid4().hex + EXTENSIONS[media_type]
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)
    path = IMAGE_DIR / filename
    with path.open("xb") as stream:
        db.info.setdefault("new_images", []).append(path)
        stream.write(data)
    return TodoImage(filename=filename, media_type=media_type, size_bytes=len(data))


def remove_image(db: Session, image: TodoImage) -> None:
    db.info.setdefault("removed_images", []).append(IMAGE_DIR / image.filename)


def image_response(image: TodoImage) -> Response:
    try:
        data = (IMAGE_DIR / image.filename).read_bytes()
    except FileNotFoundError as exc:
        raise HTTPException(404, "Image file not found") from exc
    return Response(data, media_type=image.media_type, headers={
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })
