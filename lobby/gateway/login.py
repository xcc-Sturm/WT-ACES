"""Decode the plaintext `mlogin.login` frame and RSA-encrypted key field."""
from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .crypto import CodecError


@dataclass(frozen=True)
class LoginRequest:
    message_name: str
    message_type: int
    protocol: int
    user_id: str
    login_value: str
    auth_jwt_enc: str
    raw: dict


@dataclass(frozen=True)
class LoginKeyBlob:
    session_key: bytes
    chard_token: str | None = None
    raw: dict | None = None


def parse_login_json(payload: bytes) -> LoginRequest:
    text = payload.decode("utf-8", errors="replace")
    # The LZ4-decompressed payload starts with a one-byte prefix (0x1A in the
    # captured session) before the JSON object.
    start = text.find("{")
    if start < 0:
        raise CodecError("no JSON object in login payload")
    obj = json.loads(text[start:])
    data = obj.get("data", {})
    inner = data.get("data", {})
    return LoginRequest(
        message_name=str(data.get("name", "")),
        message_type=int(obj.get("type", 0)),
        protocol=int(inner.get("protocol", 0)),
        user_id=str(inner.get("user_id", "")),
        login_value=str(inner.get("login", "")),
        auth_jwt_enc=str(inner.get("auth_jwt_enc", "")),
        raw=obj,
    )


def decrypt_login_key(private_pem: bytes, login_value: str) -> bytes:
    ciphertext = base64.b64decode(login_value)
    key = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise CodecError("not an RSA private key")
    for padding_mode in (
        padding.PKCS1v15(),
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA1()), algorithm=hashes.SHA1(), label=None),
    ):
        try:
            return key.decrypt(ciphertext, padding_mode)
        except Exception:
            continue
    raise CodecError("cannot decrypt login key with PKCS#1 v1.5 or OAEP-SHA1")


def parse_login_key_blob(decrypted: bytes) -> LoginKeyBlob:
    """Extract the 16-byte AES session key from a decrypted login blob.

    Supports both a raw 16-byte key and the 2.59/2.61 JSON wrapper containing
    ``session_key_evp`` (base64) and ``chard_token``.
    """
    if len(decrypted) == 16:
        return LoginKeyBlob(session_key=decrypted)
    try:
        obj = json.loads(decrypted.decode("utf-8"))
    except Exception as exc:
        raise CodecError("decrypted login key is neither 16 bytes nor valid JSON") from exc
    if not isinstance(obj, dict) or "session_key_evp" not in obj:
        raise CodecError("login key JSON missing session_key_evp")
    try:
        session_key = base64.b64decode(obj["session_key_evp"], validate=True)
    except Exception as exc:
        raise CodecError("invalid base64 in session_key_evp") from exc
    if len(session_key) != 16:
        raise CodecError(f"session_key_evp must decode to 16 bytes, got {len(session_key)}")
    chard_token = obj.get("chard_token")
    return LoginKeyBlob(
        session_key=session_key,
        chard_token=str(chard_token) if chard_token is not None else None,
        raw=obj,
    )


def extract_session_key(private_pem: bytes, login_value: str) -> LoginKeyBlob:
    """RSA-decrypt ``data.data.login`` and extract the 16-byte AES session key."""
    return parse_login_key_blob(decrypt_login_key(private_pem, login_value))
