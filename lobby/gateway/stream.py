"""Real 2.59/2.61 mgate stream framing and AES-128-CBC + LZ4 codec.

Client's first packet (plaintext):

    u8  type
    u32 totalLength       (includes the 9-byte header)
    u32 decompressedLength
    LZ4 block, length = totalLength - 9

After that, each direction uses:

    u32 encryptedLength
    u8[12] iv / nonce
    u8[encryptedLength] ciphertext

AES-128-CBC decrypt/encrypt uses ``b"\\x00\\x00\\x00\\x00" + iv`` as the 16-byte
IV (verified in ``aces.exe`` at ``0x539b4a5`` and ``0x539cb8a``).  The
decrypted payload is an inner 9-byte packet whose decompressed body begins with
a 1-byte channel prefix (``0x1A`` for requests/notifications, ``0x1B`` for RPC
responses, verified at ``0x43c24a1`` and ``0x43c6b40``) followed by UTF-8 JSON.
"""
from __future__ import annotations

import json
import os
import struct
from dataclasses import dataclass

from .crypto import (
    CodecError,
    aes128_cbc_decrypt,
    aes128_cbc_encrypt,
    lz4_block_compress_literal,
    lz4_block_decompress,
)

LOGIN_HEADER = 9
ENCRYPTED_HEADER = 16
MAX_FRAME = 16 * 1024 * 1024
PREFIX_EVENT = 0x1A
PREFIX_RESPONSE = 0x1B


@dataclass(frozen=True)
class LoginFrame:
    type: int
    total_length: int
    decompressed_length: int
    payload: bytes

    @property
    def json_text(self) -> str:
        return self.payload.decode("utf-8")


@dataclass(frozen=True)
class EncryptedFrame:
    length: int
    iv: bytes
    ciphertext: bytes


@dataclass(frozen=True)
class DecryptedPacket:
    inner_type: int
    payload: bytes
    iv: bytes

    @property
    def prefix(self) -> int:
        return self.payload[0] if self.payload else 0

    @property
    def json_text(self) -> str:
        return self.payload[1:].decode("utf-8", errors="replace")


def iv16_from_wire(iv12: bytes) -> bytes:
    """Expand the 12-byte wire IV into the 16-byte AES-CBC IV (0x00000000 + iv12)."""
    if len(iv12) != 12:
        raise CodecError("wire iv must be 12 bytes")
    return b"\x00\x00\x00\x00" + iv12


def parse_login_frame(data: bytes) -> LoginFrame:
    if len(data) < LOGIN_HEADER:
        raise CodecError("login frame too short")
    msg_type = data[0]
    total, decomp = struct.unpack_from("<2I", data, 1)
    if total < LOGIN_HEADER or total > len(data):
        raise CodecError("invalid login totalLength")
    compressed = data[LOGIN_HEADER:total]
    payload = lz4_block_decompress(compressed, decomp)
    return LoginFrame(msg_type, total, decomp, payload)


def build_login_frame(msg_type: int, payload: bytes) -> bytes:
    compressed = lz4_block_compress_literal(payload)
    total = LOGIN_HEADER + len(compressed)
    return bytes([msg_type]) + struct.pack("<2I", total, len(payload)) + compressed


def parse_encrypted_frame(data: bytes, offset: int = 0) -> EncryptedFrame:
    if offset + ENCRYPTED_HEADER > len(data):
        raise CodecError("encrypted frame header truncated")
    length = struct.unpack_from("<I", data, offset)[0]
    if length == 0 or length > MAX_FRAME or offset + ENCRYPTED_HEADER + length > len(data):
        raise CodecError("invalid encrypted frame length")
    iv = data[offset + 4 : offset + 16]
    ciphertext = data[offset + 16 : offset + 16 + length]
    return EncryptedFrame(length, iv, ciphertext)


def parse_encrypted_frames(data: bytes, offset: int = 0):
    while offset + ENCRYPTED_HEADER <= len(data):
        frame = parse_encrypted_frame(data, offset)
        yield frame
        offset += ENCRYPTED_HEADER + frame.length


def build_encrypted_frame(iv: bytes, ciphertext: bytes) -> bytes:
    if len(iv) != 12:
        raise CodecError("iv must be 12 bytes")
    return struct.pack("<I", len(ciphertext)) + iv + ciphertext


def decrypt_encrypted_frame(frame: EncryptedFrame, key: bytes) -> DecryptedPacket:
    """Decrypt and LZ4-decompress a captured or live 2.59/2.61 encrypted frame."""
    if len(key) != 16:
        raise CodecError("AES-128 session key must be 16 bytes")
    plain = aes128_cbc_decrypt(key, iv16_from_wire(frame.iv), frame.ciphertext)
    if len(plain) < LOGIN_HEADER:
        raise CodecError("decrypted inner packet too short")
    inner_type = plain[0]
    total, decomp = struct.unpack_from("<2I", plain, 1)
    if total < LOGIN_HEADER or total > len(plain):
        raise CodecError("decrypted inner totalLength out of range")
    payload = lz4_block_decompress(plain[LOGIN_HEADER:total], decomp)
    return DecryptedPacket(inner_type=inner_type, payload=payload, iv=frame.iv)


def encrypt_payload_frame(
    payload: bytes,
    key: bytes,
    *,
    inner_type: int = 1,
    iv: bytes | None = None,
) -> bytes:
    """LZ4-compress, AES-128-CBC encrypt, and wrap a payload in stream framing."""
    if not 0 <= inner_type <= 255:
        raise CodecError("inner_type out of range")
    if len(key) != 16:
        raise CodecError("AES-128 session key must be 16 bytes")
    wire_iv = os.urandom(12) if iv is None else iv
    if len(wire_iv) != 12:
        raise CodecError("wire iv must be 12 bytes")
    compressed = lz4_block_compress_literal(payload)
    inner = bytes([inner_type]) + struct.pack("<2I", LOGIN_HEADER + len(compressed), len(payload)) + compressed
    ciphertext = aes128_cbc_encrypt(key, iv16_from_wire(wire_iv), inner)
    return build_encrypted_frame(wire_iv, ciphertext)


def encode_rpc_message(obj: dict, *, prefix: int = PREFIX_RESPONSE) -> bytes:
    """Serialize a matching JSON-RPC envelope with its 1-byte channel prefix."""
    if not 0 <= prefix <= 255:
        raise CodecError("prefix out of range")
    body = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return bytes([prefix]) + body


def decode_rpc_message(payload: bytes) -> tuple[int, dict]:
    """Parse ``(prefix, json_obj)`` from a decompressed mgate payload."""
    if not payload:
        raise CodecError("empty payload")
    prefix = payload[0]
    text = payload[1:].decode("utf-8", errors="replace")
    start = text.find("{")
    if start < 0:
        raise CodecError("no JSON object in payload")
    obj = json.loads(text[start:])
    if not isinstance(obj, dict):
        raise CodecError("RPC payload JSON must be an object")
    return prefix, obj
