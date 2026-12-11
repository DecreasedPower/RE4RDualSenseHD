"""Fingerprint selected, small unencrypted Steam archive entries in memory."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import sys
from uuid import UUID
import wave
import zlib

from inventory import PC_ARCHIVE, WORKSPACE, load_config
from pak_index import read_archive


MAX_BYTES = 2 * 1024 * 1024


def decode_entry(source, entry):
    if entry.encryption or entry.compression not in (0, 1, 2):
        raise ValueError(f"{entry.combined_hash:016x}: unsupported or encrypted payload")
    if max(entry.compressed_size, entry.decompressed_size) > MAX_BYTES:
        raise ValueError(f"{entry.combined_hash:016x}: payload exceeds the 2 MiB probe limit")
    source.seek(entry.offset)
    packed = source.read(entry.compressed_size)
    if len(packed) != entry.compressed_size:
        raise ValueError("short payload")
    if entry.compression == 0:
        payload = packed
    elif entry.compression == 2:
        import zstandard

        try:
            size = zstandard.frame_content_size(packed)
            if size != zstandard.CONTENTSIZE_UNKNOWN and size != entry.decompressed_size:
                raise ValueError("Zstandard frame length differs from the index")
            decoder = zstandard.ZstdDecompressor(max_window_size=MAX_BYTES)
            payload = decoder.decompress(packed, max_output_size=entry.decompressed_size + 1,
                                         allow_extra_data=False)
        except zstandard.ZstdError as error:
            raise ValueError("invalid or oversized Zstandard payload") from error
    else:
        for window_bits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                decoder = zlib.decompressobj(window_bits)
                payload = decoder.decompress(packed, entry.decompressed_size + 1)
            except zlib.error:
                continue
            if decoder.eof and len(payload) == entry.decompressed_size:
                return payload
        raise ValueError("invalid or oversized DEFLATE payload")
    if len(payload) != entry.decompressed_size:
        raise ValueError("uncompressed payload length differs from the index")
    return payload


def riff_chunks(payload, offset):
    if offset < 0 or payload[offset:offset + 4] != b"RIFF" or payload[offset + 8:offset + 12] != b"WAVE":
        return
    limit = min(len(payload), offset + 8 + struct.unpack_from("<I", payload, offset + 4)[0])
    position = offset + 12
    while position + 8 <= limit:
        tag, size = struct.unpack_from("<4sI", payload, position)
        begin = position + 8
        if begin + size > limit:
            break
        yield tag, payload[begin:begin + size]
        position = begin + size + size % 2


def wave_metadata(payload, offset):
    if offset < 0 or payload[offset + 8:offset + 12] != b"WAVE":
        return None
    try:
        with wave.open(io.BytesIO(payload[offset:]), "rb") as audio:
            return {"channels": audio.getnchannels(), "sample_rate_hz": audio.getframerate(),
                    "sample_width_bytes": audio.getsampwidth(), "frames": audio.getnframes(),
                    "encoding": audio.getcomptype()}
    except (wave.Error, EOFError) as error:
        chunks = dict(riff_chunks(payload, offset))
        fmt = chunks.get(b"fmt ", b"")
        if len(fmt) < 40 or fmt[:2] != b"\xfe\xff":
            return {"error": str(error)}
        channels, sample_rate = struct.unpack_from("<HI", fmt, 2)
        subtype = UUID(bytes_le=fmt[24:40])
        fact = chunks.get(b"fact", b"")
        atrac9 = str(subtype) == "47e142d2-36ba-4d8d-88fc-61654f8c836c"
        return {"channels": channels, "sample_rate_hz": sample_rate,
                "frames": struct.unpack_from("<I", fact)[0] if len(fact) >= 4 else None,
                "encoding": "ATRAC9" if atrac9 else "EXTENSIBLE", "subformat": str(subtype),
                "atrac9_block_config": (fmt[45] >> 1) & 7 if atrac9 and len(fmt) >= 46 else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=WORKSPACE / "config.local.json")
    parser.add_argument("archive", help="relative path to an official Steam PAK")
    parser.add_argument("hashes", nargs="+", help="16-digit hexadecimal entry hashes from pak-index.jsonl")
    args = parser.parse_args()
    try:
        if not PC_ARCHIVE.fullmatch(args.archive) or not all(re.fullmatch(r"[a-fA-F0-9]{16}", h) for h in args.hashes):
            raise ValueError("expected an official Steam archive path and 16-digit entry hashes")
        config, roots = load_config(args.config)
        if "pc" not in roots:
            raise ValueError("configure pcRoot before probing Steam resources")
        tools_root = (args.config.absolute().parent / config.get("toolsRoot", "local/tools")).resolve()
        sys.path[:0] = [str(tools_root / "reasy"), str(tools_root / "python")]
        from pakfile import PakFile

        archive = (roots["pc"] / args.archive).resolve(strict=True)
        if not archive.is_relative_to(roots["pc"]):
            raise ValueError("archive resolves outside pcRoot")
        entries, _ = read_archive(archive, PakFile)
        requested = {int(h, 16): [] for h in args.hashes}
        for entry in entries:
            if entry.combined_hash in requested:
                requested[entry.combined_hash].append(entry)
        with archive.open("rb") as source:
            for entry_hash, matches in requested.items():
                if len(matches) != 1:
                    raise ValueError(f"{entry_hash:016x}: expected one entry, found {len(matches)}")
                payload = decode_entry(source, matches[0])
                print(json.dumps({
                    "archive": args.archive, "entry_hash": f"{entry_hash:016x}",
                    "decoded_size": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
                    "prefix_hex": payload[:32].hex(),
                    "embedded_signatures": {tag.decode(): payload.find(tag) for tag in (b"RSZ", b"RIFF", b"BKHD", b"OggS")
                                            if tag in payload},
                    "wave": wave_metadata(payload, payload.find(b"RIFF")),
                }))
    except (OSError, ValueError, TypeError, ImportError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
