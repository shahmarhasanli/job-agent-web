"""Errors the pages can translate: a stable code instead of a sentence."""

from fastapi import HTTPException


class AppError(HTTPException):
    def __init__(self, status: int, code: str, headers: dict[str, str] | None = None):
        super().__init__(status, {"code": code}, headers)
        self.code = code
