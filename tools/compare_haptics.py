"""Compare embedded PC PCM and PS5 ATRAC9 vibration assets without writing audio."""

import argparse
from array import array
import ctypes as c
import io
import json
import math
from pathlib import Path
import struct
import sys
import wave

from inventory import PC_ARCHIVE, PS5_ARCHIVE, WORKSPACE, load_config
from inspect_resources import decode_entry, riff_chunks, wave_metadata
from pak_index import read_archive


class Atrac9Info(c.Structure):
    _fields_ = [(name, c.c_int) for name in ("channels", "sample_rate", "superframe_size",
                                           "frames_per_superframe", "frame_samples", "dmc_mode")]


MAX_FRAMES = 48000 * 10


def atrac9_pcm(payload, wav_offset, library):
    meta = wave_metadata(payload, wav_offset) or {}
    if meta.get("encoding") != "ATRAC9" or meta.get("atrac9_block_config") != 7:
        raise ValueError("expected an ATRAC9 dual-mono vibration WAVE")
    chunks = dict(riff_chunks(payload, wav_offset))
    fact = chunks.get(b"fact", b"")
    if len(fact) < 12:
        raise ValueError("missing ATRAC9 duration or encoder delay")
    frames, _, delay = struct.unpack_from("<III", fact)
    if not 0 < frames <= MAX_FRAMES:
        raise ValueError("ATRAC9 frame count outside probe limit")
    config = chunks[b"fmt "][44:48]
    stream = chunks.get(b"data", b"")

    lib = c.CDLL(str(library.resolve(strict=True)))
    lib.atrac9_init.argtypes = [c.c_char_p]
    lib.atrac9_init.restype = c.c_void_p
    lib.atrac9_free.argtypes = [c.c_void_p]
    lib.atrac9_free.restype = None
    lib.atrac9_get_info.argtypes = [c.c_void_p, c.POINTER(Atrac9Info)]
    lib.atrac9_get_info.restype = c.c_int
    lib.atrac9_decode_superframe_pcm16.argtypes = [
        c.c_void_p, c.c_char_p, c.c_int, c.POINTER(c.c_int16)]
    lib.atrac9_decode_superframe_pcm16.restype = c.c_int

    decoder = lib.atrac9_init(config)
    if not decoder:
        raise ValueError("ATRAC9 decoder rejected the stream configuration")
    try:
        info = Atrac9Info()
        if lib.atrac9_get_info(decoder, c.byref(info)) != 0:
            raise ValueError("ATRAC9 decoder could not report stream geometry")
        packet_bytes = info.superframe_size
        block_frames = info.frames_per_superframe * info.frame_samples
        if (info.channels, info.sample_rate) != (2, 48000) or not (
                0 < packet_bytes <= 2048 and 0 < block_frames <= 1024 and len(stream) % packet_bytes == 0):
            raise ValueError("unexpected ATRAC9 packet or sample layout")
        total_frames = len(stream) // packet_bytes * block_frames
        if not delay + frames <= total_frames <= MAX_FRAMES + 2048:
            raise ValueError("ATRAC9 frame or encoder-delay accounting mismatch")
        block = (c.c_int16 * (block_frames * info.channels))()
        pcm = array("h")
        for start in range(0, len(stream), packet_bytes):
            packet = stream[start:start + packet_bytes]
            if lib.atrac9_decode_superframe_pcm16(decoder, packet, len(packet), block) != block_frames:
                raise ValueError(f"ATRAC9 decoding failed at byte {start}")
            pcm.extend(block)
        return pcm[delay * 2:(delay + frames) * 2], delay
    finally:
        lib.atrac9_free(decoder)


def read_payload(root, ref, pattern, reader):
    relative = ref["archive"]
    path = (root / relative).resolve(strict=True)
    if not pattern.fullmatch(relative) or not path.is_relative_to(root):
        raise ValueError(f"invalid archive path: {relative}")
    entries, _ = read_archive(path, reader)
    matches = [entry for entry in entries if entry.combined_hash == int(ref["entry_hash"], 16)]
    if len(matches) != 1:
        raise ValueError("target entry is missing or ambiguous in its archive")
    with path.open("rb") as source:
        return decode_entry(source, matches[0])


def metrics(pc, ps5, lag=0, step=1):
    pc_start = max(0, -lag)
    ps5_start = max(0, lag)
    overlap = max(0, min(len(pc) - pc_start, len(ps5) - ps5_start))
    a = pc[pc_start:pc_start + overlap:step]
    b = ps5[ps5_start:ps5_start + overlap:step]
    aa = sum(x * x for x in a)
    bb = sum(y * y for y in b)
    ab = sum(x * y for x, y in zip(a, b))
    return {
        "compared_frames": len(a),
        "cosine_similarity": ab / math.sqrt(aa * bb) if aa and bb else None,
        "ps5_to_pc_rms_ratio": math.sqrt(bb / aa) if aa else None,
        "equal_samples": sum(x == y for x, y in zip(a, b)),
    }


def compare_channel(pc, ps5):
    def score(lag, step):
        similarity = metrics(pc, ps5, lag, step)["cosine_similarity"]
        return similarity if similarity is not None else -2

    # Cap alignment to one half of the shorter signal; avoid comparing tiny overlaps.
    max_lag = min(512, (min(len(pc), len(ps5)) // 2 // 8) * 8)
    coarse = max(range(-max_lag, max_lag + 1, 8), key=lambda lag: (score(lag, 16), -abs(lag)))
    best = max(range(max(-max_lag, coarse - 8), min(max_lag, coarse + 8) + 1),
               key=lambda lag: (score(lag, 1), -abs(lag)))
    return {"without_alignment": metrics(pc, ps5), "best_lag_frames": best,
            "at_best_lag": metrics(pc, ps5, best)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=WORKSPACE / "config.local.json")
    parser.add_argument("--library", type=Path, required=True, help="local vgmstream ATRAC9 shared library")
    parser.add_argument("suffix", nargs="+", help="resource suffixes in artifacts/diff/resources.jsonl")
    args = parser.parse_args()
    try:
        config, roots = load_config(args.config)
        tools_root = (args.config.absolute().parent / config.get("toolsRoot", "local/tools")).resolve()
        sys.path[:0] = [str(tools_root / "reasy"), str(tools_root / "python")]
        from pakfile import PakFile

        with (WORKSPACE / "artifacts/diff/resources.jsonl").open(encoding="utf-8") as source:
            rows = [json.loads(line) for line in source]
        for suffix in args.suffix:
            selected = [row for row in rows if row["logical_path"].endswith(suffix)
                        and row["logical_path"].startswith("streaming/")]
            if len(selected) != 1 or any(len(selected[0][platform]) != 1 for platform in ("pc", "ps5")):
                raise ValueError(f"expected a unique streaming pair: {suffix}")
            row = selected[0]
            pc = read_payload(roots["pc"], row["pc"][0], PC_ARCHIVE, PakFile)
            ps5 = read_payload(roots["ps5"], row["ps5"][0], PS5_ARCHIVE, PakFile)
            offset = pc.find(b"RIFF")
            if offset < 0:
                raise ValueError("PC payload does not contain a WAVE")
            with wave.open(io.BytesIO(pc[offset:]), "rb") as audio:
                if (audio.getnchannels(), audio.getframerate(), audio.getsampwidth()) != (2, 48000, 2):
                    raise ValueError("expected a PC stereo PCM16 WAVE at 48 kHz")
                pc_pcm = array("h")
                pc_pcm.frombytes(audio.readframes(MAX_FRAMES + 1))
                if len(pc_pcm) // 2 != audio.getnframes() or audio.getnframes() > MAX_FRAMES:
                    raise ValueError("PC frame count is outside probe limits or file is truncated")
                if sys.byteorder == "big":
                    pc_pcm.byteswap()
            ps5_pcm, delay = atrac9_pcm(ps5, ps5.find(b"RIFF"), args.library)
            print(json.dumps({"logical_path": row["logical_path"], "sample_rate_hz": 48000,
                              "pc_frames": len(pc_pcm) // 2, "ps5_frames": len(ps5_pcm) // 2,
                              "ps5_encoder_delay_removed": delay,
                              "channels": [compare_channel(pc_pcm[i::2], ps5_pcm[i::2]) for i in range(2)]}))
    except (OSError, KeyError, ValueError, ImportError, wave.Error) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
