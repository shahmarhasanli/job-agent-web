"""Files people upload, in Cloudflare R2. Development uses the folder `.files` instead.

A file is deleted through the table `file_deletions`, so nothing is forgotten when R2 can't be reached. The database
itself adds a file to it when its row in `cv_files` disappears, whatever the reason (migration 0006).
"""

import logging
import uuid
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import String, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core import alerts, db
from app.core.config import ROOT, get_settings

log = logging.getLogger(__name__)
UPLOAD_LIMIT = timedelta(hours=1)  # much longer than an upload takes; then a file without an owner is deleted
AGAIN = timedelta(minutes=5)


class FileDeletion(db.Base):
    """A file to delete. Shared, because its owner may be gone. The name is random and says nothing about anyone."""

    __tablename__ = "file_deletions"

    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    due_at: Mapped[datetime] = mapped_column(index=True)


class Unavailable(Exception):
    """The storage can't be reached, or none is set."""


class Storage(Protocol):
    def put(self, name: str, data: bytes) -> None: ...
    def get(self, name: str) -> bytes | None: ...
    def delete(self, name: str) -> None: ...  # a file that is already gone is no error


class R2:
    def __init__(self, account: str, bucket: str, key_id: str, secret: str):
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{account}.eu.r2.cloudflarestorage.com",
            region_name="auto",
            aws_access_key_id=key_id,
            aws_secret_access_key=secret,
            config=Config(
                connect_timeout=5,
                read_timeout=15,
                retries={"total_max_attempts": 2},
                # Only the checksums that S3 itself requires, because not every other storage knows the newer ones.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    def put(self, name: str, data: bytes) -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=name, Body=data, ContentType="application/octet-stream")
        except (BotoCoreError, ClientError) as e:
            raise Unavailable from e

    def get(self, name: str) -> bytes | None:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=name)["Body"].read()
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") == "NoSuchKey":
                return None
            raise Unavailable from e
        except BotoCoreError as e:
            raise Unavailable from e

    def delete(self, name: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=name)
        except (BotoCoreError, ClientError) as e:
            raise Unavailable from e


class Folder:
    """For development only."""

    def __init__(self, path: Path):
        self.path = path

    def put(self, name: str, data: bytes) -> None:
        self.path.mkdir(exist_ok=True)
        (self.path / name).write_bytes(data)

    def get(self, name: str) -> bytes | None:
        file = self.path / name
        return file.read_bytes() if file.exists() else None

    def delete(self, name: str) -> None:
        (self.path / name).unlink(missing_ok=True)


@cache
def storage() -> Storage | None:
    """None in production without R2's settings: files are read but not kept."""
    s = get_settings()
    if s.r2:
        return R2(s.r2_account_id, s.r2_bucket, s.r2_access_key_id, s.r2_secret_access_key.get_secret_value())
    return None if s.production else Folder(ROOT / ".files")


def _storage() -> Storage:
    if (found := storage()) is None:
        raise Unavailable
    return found


def put(data: bytes) -> str:
    """Store a file and return its random name. It is deleted again unless `keep` is called within an hour."""
    store, name = _storage(), uuid.uuid4().hex
    with db.session() as s:
        s.add(FileDeletion(name=name, due_at=db.now() + UPLOAD_LIMIT))
    store.put(name, data)
    return name


def keep(s: Session, name: str) -> None:
    """Call it in the transaction that saves the file's owner."""
    if not s.execute(delete(FileDeletion).where(FileDeletion.name == name)).rowcount:
        raise Unavailable  # it took so long that the file was deleted


def get(name: str) -> bytes | None:
    """None when the file is gone."""
    return _storage().get(name)


def _delete_next() -> bool:
    """False when nothing is due, or the storage can't be reached."""
    # The database's clock, because its trigger sets the time too.
    due = select(FileDeletion).where(FileDeletion.due_at <= func.now()).order_by(FileDeletion.due_at).limit(1)
    with db.session() as s:
        row = s.scalars(due.with_for_update(skip_locked=True)).first()
        if row is None:
            return False
        try:
            _storage().delete(row.name)
        except Unavailable:
            row.due_at = db.now() + AGAIN
        else:
            s.delete(row)
            return True
    alerts.tell("Files can't be deleted", "The file storage didn't delete a file. It is tried again every few minutes.")
    return False


def delete_due() -> bool:
    """Delete the files that nobody owns any more. Returns False: the worker needn't run it again at once."""
    while _delete_next():
        pass
    return False
