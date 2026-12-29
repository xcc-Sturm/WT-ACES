"""Older synthetic frame codec (16-byte header + AES-128-CBC + LZ4).

The real 2.61 capture showed a different layout: a plaintext 9-byte login
frame, then 4-byte length + 12-byte IV + ciphertext.  Use ``stream.py`` for
captured streams; this module remains only for synthetic codec tests.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

from .crypto import (
    CodecError,
    aes128_cbc_decrypt,
    aes128_cbc_encrypt,
    iv_from_lengths,
    lz4_block_compress_literal,
    lz4_block_decompress,
)
from .protocol import FrameHeader, build_header, parse_header


@dataclass(frozen=True)
class DecodedFrame:
    unknown: int
    payload: bytes
    header: FrameHeader


def decode_frame(header_bytes: bytes, ciphertext: bytes, key: bytes) -> DecodedFrame:
    header = parse_header(header_bytes)
    if len(ciphertext) != header.encrypted_length:
        raise CodecError("ciphertext length does not match header")
    iv = iv_from_lengths(header.decompressed_lengths)
    plain = aes128_cbc_decrypt(key, iv, ciphertext)
    if len(plain) < 9:
        raise CodecError("decrypted payload too short")
    unknown = plain[0]
    total_len, decompressed_len = struct.unpack("<2I", plain[1:9])
    if total_len < 9 or total_len > len(plain):
        raise CodecError("packet total length out of range")
    compressed = plain[9:total_len]
    payload = lz4_block_decompress(compressed, decompressed_len)
    return DecodedFrame(unknown, payload, header)


def encode_frame(payload: bytes, key: bytes, unknown: int = 0) -> bytes:
    if not 0 <= unknown <= 255:
        raise CodecError("unknown byte out of range")
    compressed = lz4_block_compress_literal(payload)
    total_len = 9 + len(compressed)
    plain = bytes([unknown]) + struct.pack("<2I", total_len, len(payload)) + compressed
    lengths = (len(payload), len(payload), len(payload))
    iv = iv_from_lengths(lengths)
    ciphertext = aes128_cbc_encrypt(key, iv, plain)
    header = FrameHeader(len(ciphertext), lengths)
    return build_header(header) + ciphertext
