from typing import Any
import jwt
import time
import os
from dataclasses import dataclass
from auth import JWT_ALGO

DOWNLOAD_JWT_AUDIENCE = "urn:rdfm:api:localstorage:download"


@dataclass
class DownloadToken:
    """Data stored inside tokens attached to download URLs"""
    object_id: str
    iat: int
    exp: int
    aud: str

    def to_dict(self) -> dict[str, Any]:
        return vars(self)

    @staticmethod
    def from_dict(dict: dict[str, Any]) -> "DownloadToken":
        return DownloadToken(**dict)


def acquire_token(object_id: str, expiry: int) -> str:
    """Generate a new token for the object with a given expiration time"""
    token_data = DownloadToken(object_id, int(time.time()),
                               int(time.time() + expiry),
                               DOWNLOAD_JWT_AUDIENCE)
    token = jwt.encode(token_data.to_dict(),
                       os.environ["JWT_SECRET"],
                       algorithm=JWT_ALGO)
    return token


def decode_and_verify_token(token: str) -> DownloadToken | None:
    """Verify token encoded as str. Returns decoded token on success, None on failure."""
    try:
        token_data = jwt.decode(token,
                                os.environ["JWT_SECRET"],
                                algorithms=JWT_ALGO,
                                audience=DOWNLOAD_JWT_AUDIENCE)
    except:  # noqa: E722
        return None
    token_obj = DownloadToken.from_dict(token_data)
    return token_obj
