"""Hypothesis codec for the WT mgate TCP framing.

Public 2021 notes (client 2.7.0.25) describe:

    int encryptedLength
    int decompressedLength
    int decompressedLength
    int decompressedLength
    encryptedData[encryptedLength]

This module only implements the framing hypothesis.  Encryption (AES-128-CBC),
compression (LZ4) and the login/key exchange are intentionally NOT implemented
until the 2.59 client traffic is captured and verified.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass

HEADER_SIZE = 16
MAX_FRAME = 16 * 1024 * 1024


class FrameError(ValueError):
    pass


@dataclass(frozen=True)
class FrameHeader:
    encrypted_length: int
    decompressed_lengths: tuple[int, int, int]

    @property
    def total_size(self) -> int:
        return HEADER_SIZE + self.encrypted_length


def parse_header(data: bytes) -> FrameHeader:
    if len(data) != HEADER_SIZE:
        raise FrameError(f"header must be {HEADER_SIZE} bytes, got {len(data)}")
    enc_len, d0, d1, d2 = struct.unpack("<4I", data)
    if enc_len == 0 or enc_len > MAX_FRAME:
        raise FrameError(f"invalid encryptedLength {enc_len}")
    for value in (d0, d1, d2):
        if value > MAX_FRAME:
            raise FrameError(f"invalid decompressedLength {value}")
    return FrameHeader(enc_len, (d0, d1, d2))


def build_header(header: FrameHeader) -> bytes:
    if not 0 < header.encrypted_length <= MAX_FRAME:
        raise FrameError("encrypted_length out of range")
    return struct.pack("<4I", header.encrypted_length, *header.decompressed_lengths)


def encode_frame(payload: bytes, decompressed_lengths: tuple[int, int, int] | None = None) -> bytes:
    """Build a frame with a plaintext payload (test/placeholder only).

    Real mgate frames are encrypted; this helper exists so the transport can be
    tested before AES/LZ4 are wired in.
    """
    if decompressed_lengths is None:
        decompressed_lengths = (len(payload), 0, 0)
    header = FrameHeader(len(payload), decompressed_lengths)
    return build_header(header) + payload
