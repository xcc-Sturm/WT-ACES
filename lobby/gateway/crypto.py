"""LZ4 block codec, AES-128-CBC and RSA helpers for the mgate hypothesis.

The framing/encryption layout is still unverified for 2.59.0.92.  These helpers
exist so that once a real frame is captured, the codec can be tested and
adjusted without rewriting the transport.
"""
from __future__ import annotations

import struct
from typing import Optional

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


class CodecError(ValueError):
    pass


# -- LZ4 block -------------------------------------------------------------
def lz4_block_compress_literal(data: bytes) -> bytes:
    """Emit a valid LZ4 block containing only literals (no matches)."""
    out = bytearray()
    length = len(data)
    token = (15 if length >= 15 else length) << 4
    out.append(token)
    if length >= 15:
        remaining = length - 15
        while remaining >= 255:
            out.append(255)
            remaining -= 255
        out.append(remaining)
    out.extend(data)
    return bytes(out)


def lz4_block_decompress(data: bytes, expected_size: Optional[int] = None) -> bytes:
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        token = data[i]
        i += 1
        literal_len = token >> 4
        if literal_len == 15:
            while i < n:
                extra = data[i]
                i += 1
                literal_len += extra
                if extra != 255:
                    break
        if i + literal_len > n:
            raise CodecError("truncated LZ4 literals")
        out.extend(data[i : i + literal_len])
        i += literal_len
        if i >= n:
            break
        if i + 2 > n:
            raise CodecError("truncated LZ4 offset")
        offset = data[i] | (data[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise CodecError("invalid LZ4 offset")
        match_len = token & 0x0F
        if match_len == 15:
            while i < n:
                extra = data[i]
                i += 1
                match_len += extra
                if extra != 255:
                    break
        match_len += 4
        start = len(out) - offset
        for j in range(match_len):
            out.append(out[start + j])
    if expected_size is not None and len(out) != expected_size:
        raise CodecError(f"LZ4 size mismatch: {len(out)} != {expected_size}")
    return bytes(out)


# -- AES-128-CBC -----------------------------------------------------------
def aes128_cbc_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16:
        raise CodecError("AES-128 requires 16-byte key and IV")
    pad = 16 - (len(plaintext) % 16)
    plaintext = plaintext + bytes([pad]) * pad
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    encryptor = cipher.encryptor()
    return encryptor.update(plaintext) + encryptor.finalize()


def aes128_cbc_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16:
        raise CodecError("AES-128 requires 16-byte key and IV")
    if not ciphertext or len(ciphertext) % 16:
        raise CodecError("ciphertext must be a non-empty multiple of 16")
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    decryptor = cipher.decryptor()
    plaintext = decryptor.update(ciphertext) + decryptor.finalize()
    pad = plaintext[-1]
    if not 1 <= pad <= 16 or plaintext[-pad:] != bytes([pad]) * pad:
        raise CodecError("invalid PKCS#7 padding")
    return plaintext[:-pad]


def iv_from_lengths(decompressed_lengths: tuple[int, int, int]) -> bytes:
    """Public-note IV: int[]{0, dLen, dLen, dLen}."""
    return struct.pack("<4I", 0, *decompressed_lengths)


# -- RSA -------------------------------------------------------------------
def rsa_generate_keypair(bits: int = 2048) -> tuple[bytes, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=bits)
    private_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_pem = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


def rsa_decrypt_pkcs1v15(private_pem: bytes, ciphertext: bytes) -> bytes:
    key = serialization.load_pem_private_key(private_pem, password=None)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise CodecError("not an RSA private key")
    return key.decrypt(ciphertext, padding.PKCS1v15())


def rsa_encrypt_pkcs1v15(public_pem: bytes, plaintext: bytes) -> bytes:
    key = serialization.load_pem_public_key(public_pem)
    if not isinstance(key, rsa.RSAPublicKey):
        raise CodecError("not an RSA public key")
    return key.encrypt(plaintext, padding.PKCS1v15())
