"""Streaming SNGPKG v1 writer; see mdsitton/SngFileFormat.

Metadata belongs in the metadata section, not a bundled song.ini. File offsets
are absolute, and each file restarts the position-dependent XOR mask at zero.
"""
import os
from pathlib import Path
import struct

CHUNK_SIZE = 1024 * 1024  # Multiple of the mask's 256-byte period.


def _string(value: str) -> bytes:
    data = value.encode("utf-8")
    return struct.pack("<i", len(data)) + data


def _mask(data: bytes, mask: bytes, offset: int = 0) -> bytes:
    pattern = bytes(mask[i % 16] ^ (i & 255) for i in range(offset, offset + 256))
    key = (pattern * ((len(data) + 255) // 256))[:len(data)]
    return (int.from_bytes(data, "little") ^ int.from_bytes(key, "little")).to_bytes(len(data), "little")


def write_sng(output: Path, metadata: dict[str, str], files: dict[str, Path]) -> None:
    mask = os.urandom(16)
    meta = struct.pack("<Q", len(metadata)) + b"".join(_string(k) + _string(v) for k, v in metadata.items())
    entries = []
    for name, path in files.items():
        encoded = name.encode("utf-8")
        if not encoded or len(encoded) > 255 or any(c in name for c in '/\\\x00'):
            raise ValueError("SNG entries must have simple filenames of 1–255 UTF-8 bytes.")
        entries.append((encoded, path, path.stat().st_size))
    index_length = 8 + sum(1 + len(name) + 16 for name, _, _ in entries)
    offset = 26 + 8 + len(meta) + 8 + index_length + 8
    index = bytearray(struct.pack("<Q", len(entries)))
    for name, _, length in entries:
        index.extend(bytes([len(name)]) + name + struct.pack("<QQ", length, offset))
        offset += length
    # Exclusive creation guarantees existing packages are never overwritten.
    created = False
    try:
        with output.open("xb") as stream:
            created = True
            stream.write(b"SNGPKG" + struct.pack("<I", 1) + mask)
            stream.write(struct.pack("<Q", len(meta)) + meta)
            stream.write(struct.pack("<Q", len(index)) + index)
            stream.write(struct.pack("<Q", sum(length for _, _, length in entries)))
            for _, path, expected_length in entries:
                read_length = 0
                with path.open("rb") as source:
                    while data := source.read(CHUNK_SIZE):
                        stream.write(_mask(data, mask, read_length))
                        read_length += len(data)
                if read_length != expected_length:
                    raise ValueError(f"File changed while packaging: {path.name}")
    except BaseException:
        if created:
            output.unlink(missing_ok=True)
        raise
