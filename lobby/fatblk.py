"""Pure-Python LZ4 block codec + Dagor FatBLK v1 reader/editor/serializer.

Zero external dependencies so lobby/ runs on standard Python 3.10+.
Supports the ``0x4C`` ('L') + big-endian uint32 raw length + LZ4 block framing
used by War Thunder 2.61 ``/char`` endpoints.
"""
from __future__ import annotations

import bz2
import copy
import struct
import zlib
from collections import deque
from dataclasses import dataclass, field
from typing import Any

# Dagor FatBLK v1 parameter type IDs
TYPE_STRING = 1
TYPE_INT = 2
TYPE_REAL = 3
TYPE_POINT2 = 4
TYPE_POINT3 = 5
TYPE_POINT4 = 6
TYPE_IPOINT2 = 7
TYPE_IPOINT3 = 8
TYPE_BOOL = 9
TYPE_E3DCOLOR = 10
TYPE_TMATRIX = 11
TYPE_INT64 = 12

_INLINE_TYPES = frozenset({TYPE_INT, TYPE_REAL, TYPE_BOOL, TYPE_E3DCOLOR})
_DATA_FIXED_SIZES: dict[int, int] = {
    TYPE_POINT2: 8,
    TYPE_POINT3: 12,
    TYPE_POINT4: 16,
    TYPE_IPOINT2: 8,
    TYPE_IPOINT3: 12,
    TYPE_TMATRIX: 48,
    TYPE_INT64: 8,
}

_NAME_REF_FLAG = 0x80000000
_MIN_MATCH = 4
_HASH_BITS = 14
_HASH_MASK = (1 << _HASH_BITS) - 1


def _read_uleb128(buf: bytes, pos: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        if not (b & 0x80):
            return value, pos
        shift += 7


def _write_uleb128(value: int, out: bytearray) -> None:
    if value < 0:
        raise ValueError(f"ULEB128 cannot encode negative value: {value}")
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return


def _write_lz4_length(extra: int, out: bytearray) -> None:
    while extra >= 255:
        out.append(255)
        extra -= 255
    out.append(extra)


def lz4_block_decompress(src: bytes, raw_len: int) -> bytes:
    """Decompress a raw LZ4 block into exactly ``raw_len`` bytes."""
    if raw_len == 0:
        return b""
    out = bytearray()
    i = 0
    n = len(src)
    while i < n:
        token = src[i]
        i += 1
        lit_len = token >> 4
        if lit_len == 15:
            while i < n:
                b = src[i]
                i += 1
                lit_len += b
                if b != 255:
                    break
        if lit_len:
            end = i + lit_len
            if end > n:
                raise ValueError("LZ4 literal extends past end of input")
            out.extend(src[i:end])
            i = end
        if i >= n:
            break
        if i + 2 > n:
            raise ValueError("LZ4 match offset truncated")
        offset = src[i] | (src[i + 1] << 8)
        i += 2
        if offset == 0 or offset > len(out):
            raise ValueError(f"LZ4 invalid match offset {offset} at out_len={len(out)}")
        match_len = (token & 0x0F) + _MIN_MATCH
        if (token & 0x0F) == 15:
            while i < n:
                b = src[i]
                i += 1
                match_len += b
                if b != 255:
                    break
        start = len(out) - offset
        if offset >= match_len:
            out.extend(out[start : start + match_len])
        else:
            for k in range(match_len):
                out.append(out[start + k])
    if len(out) != raw_len:
        raise ValueError(f"LZ4 decompressed length mismatch: got {len(out)}, expected {raw_len}")
    return bytes(out)


def lz4_block_compress(raw: bytes) -> bytes:
    """Compress bytes into a standard raw LZ4 block (pure Python, fast hash table)."""
    n = len(raw)
    if n == 0:
        return b""
    out = bytearray()
    if n < 13:
        lit_tok = min(n, 15) << 4
        out.append(lit_tok)
        if n >= 15:
            _write_lz4_length(n - 15, out)
        out.extend(raw)
        return bytes(out)

    htable = [-1] * (1 << _HASH_BITS)
    anchor = 0
    ip = 0
    match_limit = n - 5
    mf_limit = n - 12

    while ip <= mf_limit:
        key = struct.unpack_from("<I", raw, ip)[0]
        h = ((key * 2654435761) & 0xFFFFFFFF) >> (32 - _HASH_BITS)
        ref = htable[h]
        htable[h] = ip

        if ref >= 0 and (ip - ref) <= 65535 and raw[ref : ref + 4] == raw[ip : ip + 4]:
            # Found a >= 4 byte match
            match_end = ip + _MIN_MATCH
            ref_end = ref + _MIN_MATCH
            while match_end < match_limit and raw[match_end] == raw[ref_end]:
                match_end += 1
                ref_end += 1

            lit_len = ip - anchor
            match_len = match_end - ip
            ml_code = match_len - _MIN_MATCH

            tok_lit = min(lit_len, 15)
            tok_ml = min(ml_code, 15)
            out.append((tok_lit << 4) | tok_ml)
            if lit_len >= 15:
                _write_lz4_length(lit_len - 15, out)
            if lit_len:
                out.extend(raw[anchor:ip])

            offset = ip - ref
            out.append(offset & 0xFF)
            out.append((offset >> 8) & 0xFF)
            if ml_code >= 15:
                _write_lz4_length(ml_code - 15, out)

            ip = match_end
            anchor = ip
            if ip > mf_limit:
                break
            k_prev = struct.unpack_from("<I", raw, ip - 2)[0]
            h_prev = ((k_prev * 2654435761) & 0xFFFFFFFF) >> (32 - _HASH_BITS)
            htable[h_prev] = ip - 2
            continue
        ip += 1

    # Emit trailing literals
    lit_len = n - anchor
    tok_lit = min(lit_len, 15)
    out.append(tok_lit << 4)
    if lit_len >= 15:
        _write_lz4_length(lit_len - 15, out)
    out.extend(raw[anchor:n])
    return bytes(out)


def unpack_char_blk(blob: bytes, compr: str = "") -> bytes:
    """Unpack a ``/char`` payload into raw FatBLK v1 bytes."""
    if not blob:
        raise ValueError("empty char BLK payload")
    if blob[0] == 0x4C:  # 'L' + u32_be(raw_len) + lz4 block
        if len(blob) < 5:
            raise ValueError("truncated 0x4C LZ4 header")
        raw_len = struct.unpack_from(">I", blob, 1)[0]
        return lz4_block_decompress(blob[5:], raw_len)
    if blob[0] == 0x01:
        return blob
    # WT 2.61 client /char POST uploads prepend a 4-byte BE raw length before the compressed/raw body.
    if len(blob) > 4:
        raw_len = struct.unpack_from(">I", blob, 0)[0]
        payload = blob[4:]
        compr_l = (compr or "").strip().lower()
        if compr_l == "bzip2" or payload[:3] == b"BZh":
            return bz2.decompress(payload)
        if compr_l in ("gzip", "zlib") or payload[:2] == b"\x1f\x8b":
            return zlib.decompress(payload, wbits=zlib.MAX_WBITS | 32)
        if payload[0] == 0x01 and raw_len == len(payload):
            return payload
        if compr_l in ("", "lz4", "lz4hc") and 0 < raw_len <= 64 * 1024 * 1024:
            try:
                raw = lz4_block_decompress(payload, raw_len)
                if raw and raw[0] == 0x01:
                    return raw
            except ValueError:
                pass
        if len(blob) > 5 and blob[4] == 0x01:
            return payload
    raise ValueError(f"unsupported char BLK framing magic=0x{blob[0]:02x} len={len(blob)}")


def pack_char_blk(raw_fatblk: bytes) -> bytes:
    """Pack raw FatBLK v1 bytes into ``0x4C`` + u32_be(raw_len) + LZ4 block."""
    if not raw_fatblk or raw_fatblk[0] != 0x01:
        raise ValueError("expected raw FatBLK v1 starting with 0x01")
    compressed = lz4_block_compress(raw_fatblk)
    return b"\x4c" + struct.pack(">I", len(raw_fatblk)) + compressed


@dataclass
class BlkParam:
    name: str
    ptype: int
    value: Any

    def clone(self) -> "BlkParam":
        return BlkParam(name=self.name, ptype=self.ptype, value=copy.deepcopy(self.value))


@dataclass
class BlkNode:
    name: str = ""
    params: list[BlkParam] = field(default_factory=list)
    blocks: list["BlkNode"] = field(default_factory=list)

    def clone(self) -> "BlkNode":
        return BlkNode(
            name=self.name,
            params=[p.clone() for p in self.params],
            blocks=[b.clone() for b in self.blocks],
        )

    def get_param(self, name: str, default: Any = None) -> Any:
        for p in self.params:
            if p.name == name:
                return p.value
        return default

    def has_param(self, name: str) -> bool:
        return any(p.name == name for p in self.params)

    def set_param(self, name: str, ptype: int, value: Any) -> None:
        for p in self.params:
            if p.name == name:
                p.ptype = ptype
                p.value = value
                return
        self.params.append(BlkParam(name=name, ptype=ptype, value=value))

    def remove_param(self, name: str) -> bool:
        before = len(self.params)
        self.params = [p for p in self.params if p.name != name]
        return len(self.params) != before

    def get_block(self, name: str) -> "BlkNode | None":
        for b in self.blocks:
            if b.name == name:
                return b
        return None

    def ensure_block(self, name: str) -> "BlkNode":
        found = self.get_block(name)
        if found is None:
            found = BlkNode(name=name)
            self.blocks.append(found)
        return found

    def remove_block(self, name: str) -> bool:
        before = len(self.blocks)
        self.blocks = [b for b in self.blocks if b.name != name]
        return len(self.blocks) != before

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "params": [(p.name, p.ptype, p.value) for p in self.params],
            "blocks": [b.to_summary_dict() for b in self.blocks],
        }


def _decode_param_value(ptype: int, val_bytes: bytes, data_buf: bytes, names: list[str]) -> Any:
    u = struct.unpack("<I", val_bytes)[0]
    if ptype == TYPE_STRING:
        if u & _NAME_REF_FLAG:
            idx = u & 0x7FFFFFFF
            if idx >= len(names):
                raise ValueError(f"FatBLK string name ref out of range: {idx} >= {len(names)}")
            return names[idx]
        end = data_buf.find(b"\x00", u)
        if end < 0:
            raise ValueError(f"FatBLK unterminated string at offset {u}")
        return data_buf[u:end].decode("utf-8", "replace")
    if ptype == TYPE_INT:
        return struct.unpack("<i", val_bytes)[0]
    if ptype == TYPE_REAL:
        return struct.unpack("<f", val_bytes)[0]
    if ptype == TYPE_BOOL:
        return bool(u)
    if ptype == TYPE_E3DCOLOR:
        return u
    if ptype == TYPE_INT64:
        return struct.unpack_from("<q", data_buf, u)[0]
    if ptype == TYPE_POINT2:
        return struct.unpack_from("<2f", data_buf, u)
    if ptype == TYPE_POINT3:
        return struct.unpack_from("<3f", data_buf, u)
    if ptype == TYPE_POINT4:
        return struct.unpack_from("<4f", data_buf, u)
    if ptype == TYPE_IPOINT2:
        return struct.unpack_from("<2i", data_buf, u)
    if ptype == TYPE_IPOINT3:
        return struct.unpack_from("<3i", data_buf, u)
    if ptype == TYPE_TMATRIX:
        return struct.unpack_from("<12f", data_buf, u)
    raise ValueError(f"unsupported FatBLK parameter type: {ptype}")


def parse_fatblk(raw: bytes) -> BlkNode:
    """Parse raw FatBLK v1 bytes (magic ``0x01``) into a ``BlkNode`` tree."""
    if not raw or raw[0] != 0x01:
        raise ValueError(f"invalid FatBLK magic: {raw[0] if raw else None!r}")
    pos = 1
    names_cnt, pos = _read_uleb128(raw, pos)
    names_sz, pos = _read_uleb128(raw, pos)
    names_blob = raw[pos : pos + names_sz]
    pos += names_sz
    if names_cnt == 0:
        names: list[str] = []
    else:
        parts = names_blob.split(b"\x00")
        if parts and parts[-1] == b"":
            parts = parts[:-1]
        if len(parts) != names_cnt:
            raise ValueError(f"FatBLK names count mismatch: {len(parts)} != {names_cnt}")
        names = [p.decode("utf-8", "replace") for p in parts]

    blocks_cnt, pos = _read_uleb128(raw, pos)
    params_cnt, pos = _read_uleb128(raw, pos)
    data_sz, pos = _read_uleb128(raw, pos)
    data_buf = raw[pos : pos + data_sz]
    pos += data_sz

    raw_params: list[tuple[int, int, bytes]] = []
    for _ in range(params_cnt):
        info = struct.unpack_from("<I", raw, pos)[0]
        val_bytes = raw[pos + 4 : pos + 8]
        pos += 8
        raw_params.append((info & 0x00FFFFFF, info >> 24, val_bytes))

    block_meta: list[tuple[int, int, int, int, int]] = []
    p_cursor = 0
    for _ in range(blocks_cnt):
        nid_plus_1, pos = _read_uleb128(raw, pos)
        p_cnt, pos = _read_uleb128(raw, pos)
        b_cnt, pos = _read_uleb128(raw, pos)
        first_b = 0
        if b_cnt > 0:
            first_b, pos = _read_uleb128(raw, pos)
        block_meta.append((nid_plus_1, p_cursor, p_cnt, b_cnt, first_b))
        p_cursor += p_cnt

    if blocks_cnt == 0:
        return BlkNode()

    nodes: list[BlkNode] = []
    for nid_plus_1, p_start, p_cnt, _b_cnt, _first_b in block_meta:
        bname = "" if nid_plus_1 == 0 else names[nid_plus_1 - 1]
        params = [
            BlkParam(
                name=names[raw_params[i][0]],
                ptype=raw_params[i][1],
                value=_decode_param_value(raw_params[i][1], raw_params[i][2], data_buf, names),
            )
            for i in range(p_start, p_start + p_cnt)
        ]
        nodes.append(BlkNode(name=bname, params=params))

    for idx, (_nid_plus_1, _p_start, _p_cnt, b_cnt, first_b) in enumerate(block_meta):
        if b_cnt > 0:
            nodes[idx].blocks = [nodes[ci] for ci in range(first_b, first_b + b_cnt)]

    return nodes[0]


def serialize_fatblk(root: BlkNode) -> bytes:
    """Serialize a ``BlkNode`` tree into raw Dagor FatBLK v1 bytes (BFS block layout)."""
    # Build BFS order so every parent's child blocks occupy contiguous indices.
    order: list[BlkNode] = []
    child_start: dict[int, int] = {}
    q: deque[BlkNode] = deque([root])
    while q:
        node = q.popleft()
        idx = len(order)
        order.append(node)
        if node.blocks:
            child_start[idx] = idx + len(q) + 1
            for child in node.blocks:
                q.append(child)

    name_to_id: dict[str, int] = {}
    names: list[str] = []

    def intern_name(s: str) -> int:
        nid = name_to_id.get(s)
        if nid is None:
            nid = len(names)
            name_to_id[s] = nid
            names.append(s)
        return nid

    data_buf = bytearray()
    data_dedup: dict[bytes, int] = {}

    def put_data(blob: bytes) -> int:
        off = data_dedup.get(blob)
        if off is not None:
            return off
        off = len(data_buf)
        data_buf.extend(blob)
        data_dedup[blob] = off
        return off

    params_out = bytearray()
    params_cnt = 0
    block_entries: list[tuple[int, int, int, int]] = []

    for idx, node in enumerate(order):
        nid_plus_1 = 0 if idx == 0 else (intern_name(node.name) + 1)
        for p in node.params:
            pnid = intern_name(p.name)
            info = ((p.ptype & 0xFF) << 24) | (pnid & 0x00FFFFFF)
            if p.ptype == TYPE_STRING:
                sval = str(p.value)
                encoded = sval.encode("utf-8") + b"\x00"
                # Store non-empty short strings in data_buf (100% compatible with Dagor FatBLK v1).
                val_u32 = put_data(encoded)
                val_bytes = struct.pack("<I", val_u32)
            elif p.ptype == TYPE_INT:
                val_bytes = struct.pack("<i", int(p.value))
            elif p.ptype == TYPE_REAL:
                val_bytes = struct.pack("<f", float(p.value))
            elif p.ptype == TYPE_BOOL:
                val_bytes = struct.pack("<I", 1 if p.value else 0)
            elif p.ptype == TYPE_E3DCOLOR:
                val_bytes = struct.pack("<I", int(p.value) & 0xFFFFFFFF)
            elif p.ptype == TYPE_INT64:
                val_bytes = struct.pack("<I", put_data(struct.pack("<q", int(p.value))))
            elif p.ptype == TYPE_POINT2:
                val_bytes = struct.pack("<I", put_data(struct.pack("<2f", *p.value)))
            elif p.ptype == TYPE_POINT3:
                val_bytes = struct.pack("<I", put_data(struct.pack("<3f", *p.value)))
            elif p.ptype == TYPE_POINT4:
                val_bytes = struct.pack("<I", put_data(struct.pack("<4f", *p.value)))
            elif p.ptype == TYPE_IPOINT2:
                val_bytes = struct.pack("<I", put_data(struct.pack("<2i", *p.value)))
            elif p.ptype == TYPE_IPOINT3:
                val_bytes = struct.pack("<I", put_data(struct.pack("<3i", *p.value)))
            elif p.ptype == TYPE_TMATRIX:
                val_bytes = struct.pack("<I", put_data(struct.pack("<12f", *p.value)))
            else:
                raise ValueError(f"unsupported FatBLK parameter type: {p.ptype}")
            params_out.extend(struct.pack("<I", info))
            params_out.extend(val_bytes)
            params_cnt += 1

        b_cnt = len(node.blocks)
        first_b = child_start.get(idx, 0) if b_cnt > 0 else 0
        block_entries.append((nid_plus_1, len(node.params), b_cnt, first_b))

    names_blob = b"".join(n.encode("utf-8") + b"\x00" for n in names)
    out = bytearray([0x01])
    _write_uleb128(len(names), out)
    _write_uleb128(len(names_blob), out)
    out.extend(names_blob)
    _write_uleb128(len(order), out)
    _write_uleb128(params_cnt, out)
    _write_uleb128(len(data_buf), out)
    out.extend(data_buf)
    out.extend(params_out)
    for nid_plus_1, p_cnt, b_cnt, first_b in block_entries:
        _write_uleb128(nid_plus_1, out)
        _write_uleb128(p_cnt, out)
        _write_uleb128(b_cnt, out)
        if b_cnt > 0:
            _write_uleb128(first_b, out)
    return bytes(out)


def load_char_blk(blob: bytes, compr: str = "") -> BlkNode:
    return parse_fatblk(unpack_char_blk(blob, compr=compr))


def dump_char_blk(root: BlkNode) -> bytes:
    return pack_char_blk(serialize_fatblk(root))
