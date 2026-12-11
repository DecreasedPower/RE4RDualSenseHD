"""Build a local PS5 waveform bank from matching PC and PS5 weapon event tables."""

import argparse
from collections import defaultdict
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import struct
import sys
import wave

from compare_haptics import atrac9_pcm
from inspect_resources import decode_entry
from inventory import PC_ARCHIVE, PS5_ARCHIVE, WORKSPACE, load_config, output_dir, write_report
from pak_index import read_archive


TABLE = re.compile(r"(_[^/]+/haptics/weapon/(wp\d{4})/\2soundvibrationdefineinfolistdata\.user\.2)")
STREAM = re.compile(r"streaming/_[^/]+/haptics/weapon/[^/]+/[a-z0-9_]+\.vsrc\.17")
ROW_TYPE = (0xea76e433, 0x2b8d2416)
LIST_TYPE = (0x0e00ff0c, 0x89d0af5c)


def parse_table(data):
    base = data.index(b"RSZ\0")
    _, objects, instances = struct.unpack_from("<III", data, base + 4)
    if objects != 1 or not 3 <= instances <= 128:
        raise ValueError("unexpected vibration table object count")
    types_offset, payload_offset = struct.unpack_from("<QQ", data, base + 24)
    types = struct.unpack_from("<" + "II" * instances, data, base + types_offset)
    count = instances - 2
    expected_types = (0, 0) + ROW_TYPE * count + LIST_TYPE
    if types != expected_types or struct.unpack_from("<I", data, base + 48)[0] != instances - 1:
        raise ValueError("unexpected vibration table RSZ types, CRCs or root object")
    rows = []
    offset = base + payload_offset
    for _ in range(count):
        ignore = data[offset]
        offset = (offset + 4) & ~3
        event, chars = struct.unpack_from("<II", data, offset)
        if ignore > 1 or chars > 512:
            raise ValueError("invalid vibration table row")
        start = offset + 8
        end = start + chars * 2
        source = data[start:end].decode("utf-16-le")
        if chars and (not source.endswith("\0") or "\0" in source[:-1]):
            raise ValueError("invalid vibration resource path")
        offset = (end + 3) & ~3
        volume, mask, motor0, motor1, duration_hd, duration_legacy = struct.unpack_from("<fIffff", data, offset)
        offset += 24
        rows.append((event, source.rstrip("\0").lower(), volume, mask, motor0, motor1,
                     duration_hd, duration_legacy, bool(ignore)))
    size, = struct.unpack_from("<I", data, offset)
    if size != count or len(data) - offset != (count + 1) * 4:
        raise ValueError("invalid vibration table object list length")
    order = struct.unpack_from("<" + "I" * count, data, offset + 4)
    if sorted(order) != list(range(1, count + 1)):
        raise ValueError("unexpected vibration table object references")
    return [rows[index - 1] for index in order]


class ArchiveAssets:
    def __init__(self, path, root, archive_pattern, reader):
        self.payloads = {}
        self.ambiguous = set()
        by_archive = defaultdict(list)
        with path.open(newline="", encoding="utf-8") as source:
            for row in csv.DictReader(source):
                logical = row["path"].split("/", 2)[-1].lower()
                if TABLE.fullmatch(logical) or STREAM.fullmatch(logical):
                    by_archive[row["archive"]].append((logical, int(row["entry_hash"], 16)))
        for archive, references in by_archive.items():
            path = (root / archive).resolve(strict=True)
            if not archive_pattern.fullmatch(archive) or not path.is_relative_to(root):
                raise ValueError(f"invalid archive path: {archive}")
            wanted = dict(references)
            hashes = set(wanted.values())
            entries, _ = read_archive(path, reader)
            selected = {entry.combined_hash: entry for entry in entries if entry.combined_hash in hashes}
            with path.open("rb") as source:
                for logical, entry in wanted.items():
                    payload = decode_entry(source, selected[entry])
                    previous = self.payloads.setdefault(logical, payload)
                    if previous != payload and not same_stream(logical, previous, payload):
                        self.ambiguous.add(logical)

    def get(self, name):
        if name in self.ambiguous:
            raise ValueError(f"conflicting archive copies: {name}")
        return self.payloads[name]


def same_stream(name, first, second):
    if not STREAM.fullmatch(name):
        return False
    a, b = first.find(b"RIFF"), second.find(b"RIFF")
    return a >= 0 and b >= 0 and first[a:] == second[b:]


def export_wave(payload, library, destination):
    pcm, _ = atrac9_pcm(payload, payload.index(b"RIFF"), library)
    if sys.byteorder == "big":
        pcm.byteswap()
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        audio.writeframes(pcm.tobytes())
    wav = stream.getvalue()
    digest = hashlib.sha256(wav).hexdigest()
    filename = f"{digest}.wav"
    target = destination / filename
    if not target.exists():
        with target.open("xb") as file:
            file.write(wav)
    elif target.read_bytes() != wav:
        raise ValueError(f"existing local waveform differs: {target}")
    return {"file": filename, "frames": len(pcm) // 2, "sha256": digest}


def collect(pc, ps5, library, destination):
    bank, sources, skipped = {}, {}, []
    for table in sorted(ps5.payloads):
        match = TABLE.fullmatch(table)
        if not match or match[2] in {"wp4000", "wp5000"}:
            continue
        try:
            rows = parse_table(ps5.get(table))
            if rows != parse_table(pc.get(table)):
                raise ValueError("PC and PS5 event rows differ")
            grouped = defaultdict(list)
            for event, path, volume, mask, motor0, motor1, hd_duration, legacy_duration, ignore in rows:
                if ignore or not path:
                    continue
                if re.search(r"_(?:no_trigger|trigger_pull|trigger_release)\.vsrc$", path):
                    continue
                if not math.isfinite(volume) or not -96 <= volume <= 12 or mask != 0xffffffff or any(
                        (motor0, motor1, hd_duration, legacy_duration)):
                    raise ValueError(f"unsupported event parameters for {event:08x}")
                grouped[event].append((path, volume))
            for event, clips in sorted(grouped.items()):
                key = f"{match[2]}-{event:08x}"
                try:
                    decoded = []
                    for path, volume in clips:
                        asset = f"streaming/{path}.17"
                        if asset not in sources:
                            sources[asset] = export_wave(ps5.get(asset), library, destination)
                        decoded.append({**sources[asset], "decibels": volume})
                    stems = [path.rsplit("/", 1)[-1] for path, _ in clips]
                    shot = any(re.search(r"_shot\d*\.vsrc$", name) for name in stems)
                    effect = {"command": key, "shot": shot, "clips": decoded, "sources": stems}
                    if key in bank and bank[key] != effect:
                        raise RuntimeError(f"conflicting weapon event: {key}")
                    bank[key] = effect
                except (KeyError, ValueError) as error:
                    skipped.append({"event": key, "reason": str(error)})
        except (KeyError, ValueError, struct.error) as error:
            skipped.append({"table": table, "reason": str(error)})
    return list(bank.values()), skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ps5-library", type=Path, required=True)
    args = parser.parse_args()

    config, roots = load_config(WORKSPACE / "config.local.json")
    tools = WORKSPACE / config.get("toolsRoot", "local/tools")
    sys.path[:0] = [str(tools / "reasy"), str(tools / "python")]
    from pakfile import PakFile

    destination = output_dir("weapon-haptics")
    pc = ArchiveAssets(WORKSPACE / "artifacts/pak/candidates.csv", roots["pc"], PC_ARCHIVE, PakFile)
    ps5 = ArchiveAssets(WORKSPACE / "artifacts/pak-ps5/candidates.csv", roots["ps5"], PS5_ARCHIVE, PakFile)
    events, skipped = collect(pc, ps5, args.ps5_library, destination)
    if not events:
        parser.exit(2, "No verified weapon events found.\n")
    write_report(destination, "weapon-haptics.json", lambda f: json.dump({"events": events}, f, indent=2))
    write_report(destination, "coverage.json", lambda f: json.dump(skipped, f, indent=2))
    print(f"{len(events)} events in {destination}; {len(skipped)} skipped entries")


if __name__ == "__main__":
    main()
