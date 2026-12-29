"""Reads the vendor presets of OrcaSlicer 2.5 and later, which ship as binary <Vendor>.opc files instead of JSON.

  presets(FILE.opc) -> {"process": [preset, ...], "filament": [...], "machine": [...]}
Each preset is the dict its JSON profile would be: only its own settings, with "inherits" and "include" naming the rest.

Layout (OrcaSlicer 2.5.5, src/libslic3r/PresetCacheFormat.cpp and Config.hpp): a 20-byte header (magic, version, size, CRC),
then little-endian cereal data: a table of setting names and types, the vendor's printer models, and the presets.
A file of another version, or one that doesn't read to its last byte, is refused rather than guessed at.
"""
from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

VERSION = 2
VECTOR = 0x4000                     # added to a type number when the setting holds a list
ENUM, INT_NIL, BOOL_NIL = 9, 2**31 - 1, 255


class _Reader:
    def __init__(self, data: bytes):
        self.b, self.at = data, 0

    def raw(self, fmt: str):
        v = struct.unpack_from("<" + fmt, self.b, self.at)
        self.at += struct.calcsize("<" + fmt)
        return v if len(v) > 1 else v[0]

    def count(self) -> int:
        n = self.raw("Q")
        if n > len(self.b) - self.at:
            raise ValueError("impossible length")
        return n

    def text(self) -> str:
        n = self.count()
        self.at += n
        return self.b[self.at - n:self.at].decode("utf-8")

    def texts(self) -> list:
        return [self.text() for _ in range(self.count())]

    def value(self, kind: int) -> str:
        """One value, written the way a JSON profile writes it."""
        if kind == 1:
            return _num(self.raw("d"))
        if kind == 2:
            v = self.raw("i")
            return "nil" if v == INT_NIL else str(v)
        if kind == 3:
            return self.text()
        if kind == 4:
            v = _num(self.raw("d"))
            return v if v == "nil" else v + "%"
        if kind == 5:
            v, percent = self.raw("d?")
            return _num(v) + ("%" if percent and not math.isnan(v) else "")
        if kind == 6:
            return "x".join(map(_num, self.raw("dd")))
        if kind == 7:
            return ",".join(map(_num, self.raw("ddd")))
        if kind == 8:
            v = self.raw("B")
            return "nil" if v == BOOL_NIL else str(v)
        if kind == 10:                                                              # groups of points, of ints
            return ",".join(self.value(6) for _ in range(self.count()))
        if kind == 11:
            return ",".join(self.value(2) for _ in range(self.count()))
        raise ValueError(f"unknown setting type {kind}")


def _num(v: float) -> str:
    return "nil" if math.isnan(v) else format(v, ".15g")


def _config(r: _Reader, keys, types, enums) -> dict:
    out = {}
    for _ in range(r.raw("I")):
        i = r.raw("H")
        kind, many = types[i] & ~VECTOR, bool(types[i] & VECTOR)
        if kind == ENUM:
            vals = []
            for _ in range(r.raw("I")):
                e = r.raw("H")
                raw = r.raw("i") if e == 0 else None                                # 0 = a value without a name
                vals.append(enums[e] if e else "nil" if raw == INT_NIL else str(raw))
        else:
            vals = [r.value(kind) for _ in range(r.count() if many else 1)]
        out[keys[i]] = vals if many else vals[0]
    return out


def _skip_vendors(r: _Reader):
    for _ in range(r.count()):
        for _ in range(6):                                                          # key, name, id, version, two URLs
            r.text()
        for _ in range(r.count()):                                                  # printer models
            r.text(), r.text(), r.text(), r.raw("B"), r.text()
            r.texts(), r.texts(), r.texts()                                         # variants, materials, bed types
            for _ in range(9):
                r.text()
        r.texts(), r.texts()


def presets(path) -> dict:
    data = Path(path).read_bytes()
    magic, version, size, crc = struct.unpack_from("<4sIQI", data)
    if magic != b"ZCRO" or version != VERSION:
        raise ValueError(f"{path}: preset file version {version}, this reader knows {VERSION}")
    body = data[20:]
    if len(body) != size or zlib.crc32(body) != crc:
        raise ValueError(f"{path}: damaged preset file")
    r = _Reader(body)
    try:
        r.raw("I"), r.text(), r.text()                                              # version again, vendor, vendor version
        keys, types, enums = r.texts(), [r.raw("H") for _ in range(r.count())], r.texts()
        _skip_vendors(r)
        out = {}
        for kind in ("process", "filament", "machine"):
            out[kind] = []
            for _ in range(r.raw("I")):
                name, _path = r.text(), r.text()
                cfg = _config(r, keys, types, enums)
                inherits, include, _about, inst, setting, filament, _renamed = r.text(), r.texts(), r.text(), r.text(), r.text(), r.text(), r.texts()
                out[kind].append({"type": kind, "name": name, "from": "system", "instantiation": inst or "true",
                                  **({"inherits": inherits} if inherits else {}), **({"include": include} if include else {}),
                                  **({"setting_id": setting} if setting else {}), **({"filament_id": filament} if filament else {}), **cfg})
        r.raw("Q")                                                                  # how many errors Orca counted
        for _ in range(r.count() if r.at < len(body) else 0):                       # default bed types, in newer files
            r.text(), r.text()
    except (struct.error, IndexError, UnicodeDecodeError, ValueError) as e:
        raise ValueError(f"{path}: not laid out as expected ({e})") from e
    if r.at != len(body):
        raise ValueError(f"{path}: {len(body) - r.at} bytes left over")
    return out
