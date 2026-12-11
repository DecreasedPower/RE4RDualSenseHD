"""Build a metadata-only index of local RE4 PAKs with pinned REasy."""

import argparse
from collections import Counter
import csv
import json
import os
from pathlib import Path
import re
import struct
import sys

from inventory import (PC_ARCHIVE, PS5_ARCHIVE, WORKSPACE, load_config, output_dir,
                       pc_build, ps5_build, selected_files, write_report)


HEADER = struct.Struct("<4sBBHII")
ENTRY_SIZE = 48
MAX_ENTRIES = 1_000_000
PATCH = re.compile(r"\.patch_(\d+)\.pak$", re.I)
CANDIDATE = re.compile(
    r"haptic|vibrat|rumble|dualsense|dualshock|gamepad|lightbar|"
    r"adaptive.?(?:trigger|feedback|fbsetting)|trigger.?effect|force.?feedback|"
    r"(?:^|[/_.])(?:input|controller|speaker)(?:[/_.]|$)",
    re.I,
)
REASY_COMMIT = "ebfbacb861cf94bbe12a960be873986b0f1c48df"
PATH_HASH_SEED = 0xFFFFFFFF


def path_hash(path, hash32):
    lower = hash32(path.lower().encode("utf-16le"), seed=PATH_HASH_SEED, signed=False)
    upper = hash32(path.upper().encode("utf-16le"), seed=PATH_HASH_SEED, signed=False)
    return upper << 32 | lower


def load_names(path, hash32, platform):
    names = {}
    with path.open(encoding="utf-8-sig") as source:
        for line in source:
            original = line.strip()
            normalized = re.sub(r"/+", "/", original.replace("\\", "/"))
            if not normalized.lower().startswith("natives/stm/"):
                continue
            if platform == "ps5":
                normalized = "natives/ps5/" + normalized[len("natives/stm/"):]
                original = normalized
            names.setdefault(path_hash(normalized, hash32), set()).add(original)
    return names


def read_archive(path, reader):
    with path.open("rb") as source:
        raw = source.read(HEADER.size)
        if len(raw) != HEADER.size:
            raise ValueError("truncated KPKA header")
        magic, major, minor, flags, count, fingerprint = HEADER.unpack(raw)
        if magic != b"KPKA" or (major, minor) != (4, 0) or flags not in (0, 8):
            raise ValueError(f"unverified KPKA format {magic!r} {major}.{minor} flags={flags:#06x}")
        file_size = os.fstat(source.fileno()).st_size
        table_end = HEADER.size + count * ENTRY_SIZE + (128 if flags else 0)
        if count > MAX_ENTRIES or table_end > file_size:
            raise ValueError("entry table exceeds size limit or end of file")
        source.seek(0)
        pak = reader()
        pak.filepath = path.name
        pak.read_contents(source)
        if len(pak.entries) != count:
            raise ValueError("parsed entry count differs from header")
        for entry in pak.entries:
            if not (table_end <= entry.offset <= file_size and
                    0 <= entry.compressed_size <= file_size - entry.offset and entry.decompressed_size >= 0):
                raise ValueError(f"entry {entry.combined_hash:016x} has invalid payload bounds")
    return pak.entries, {
        "format": "KPKA", "version": f"{major}.{minor}", "features": f"{flags:#06x}",
        "fingerprint": f"{fingerprint:08x}", "bytes": file_size, "entries": count,
    }


def index_archives(archives, reader, names, platform, build, handle):
    summary = {}
    effective = {}
    for path, relative in archives:
        try:
            entries, metadata = read_archive(path, reader)
        except (OSError, ValueError, struct.error) as error:
            summary[relative] = {"status": "unreadable", "error": str(error)}
            continue
        patch = PATCH.search(relative)
        # DLCs are separate: only infer precedence in a named base/patch chain.
        chain = PATCH.sub("", relative) if patch else relative.removesuffix(".pak")
        order = int(patch[1]) if patch else 0
        counts = Counter()
        duplicates = Counter(entry.combined_hash for entry in entries)
        for entry in entries:
            aliases = sorted(names.get(entry.combined_hash, ()))
            resolved = aliases[0] if len(aliases) == 1 else None
            status = "resolved" if resolved else ("ambiguous" if aliases else "unresolved")
            counts[status] += 1
            row = {
                "platform": platform, "build": build, "archive": relative,
                "entry_hash": f"{entry.combined_hash:016x}", "path": resolved,
                "normalized_path": resolved.replace("\\", "/").lower() if resolved else None,
                "offset": entry.offset, "compressed_size": entry.compressed_size,
                "uncompressed_size": entry.decompressed_size, "flags": f"{entry.attributes & ((1 << 64) - 1):016x}",
                "compression": entry.compression, "encryption": entry.encryption,
                "content_sha256": None, "patch_order": order, "status": status, "aliases": aliases,
                "tool_version": f"REasy:{REASY_COMMIT}",
            }
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            keyword_match = next((match for alias in aliases if (match := CANDIDATE.search(alias))), None)
            key = chain, entry.combined_hash
            if keyword_match:
                row["keyword"] = keyword_match[0]
                row["overlay_status"] = ("ambiguous_duplicate" if duplicates[entry.combined_hash] > 1
                                         else "filename_order_unverified")
                previous = effective.get(key)
                if previous is None or order > previous["patch_order"]:
                    effective[key] = row
                elif order == previous["patch_order"]:
                    previous["overlay_status"] = "ambiguous_duplicate"
        summary[relative] = {"status": "indexed", **metadata, "patch_order": order, **counts}
    return summary, sorted(effective.values(), key=lambda row: (row["normalized_path"] or "", row["archive"], row["entry_hash"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=WORKSPACE / "config.local.json")
    parser.add_argument("--platform", choices=("pc", "ps5"), default="pc")
    parser.add_argument("--sample", help="index only this relative archive path, in separate reports")
    args = parser.parse_args()
    try:
        config, roots = load_config(args.config)
        platform = args.platform
        if platform not in roots:
            raise ValueError(f"configure {platform}Root before indexing archives")
        root = roots[platform]
        tools_root = (args.config.absolute().parent / config.get("toolsRoot", "local/tools")).resolve()
        sys.path[:0] = [str(tools_root / "reasy"), str(tools_root / "python")]
        from mmh3 import hash as murmur3
        from pakfile import PakFile

        errors = []
        archive_pattern = PC_ARCHIVE if platform == "pc" else PS5_ARCHIVE
        archives = [(path, relative) for path, relative, _ in selected_files(root, platform, errors)
                    if archive_pattern.fullmatch(relative) and (not args.sample or args.sample == relative)]
        if not archives:
            raise ValueError(f"no matching {platform} archives (sample paths are relative to {platform}Root)")
        if platform == "pc":
            manifest = config.get("pcSteamManifest")
            text = (args.config.absolute().parent / manifest).read_text(encoding="utf-8-sig") if manifest else ""
            build = pc_build(root, text)["steam_build_id"]
        else:
            build = ps5_build(root).get("contentVersion")
        names = load_names(tools_root / "reasy" / "RE4_STM.list", murmur3, platform)
        directory = "pak" if platform == "pc" else "pak-ps5"
        output = output_dir(f"{directory}-sample/{args.sample}" if args.sample else directory)
        summary, candidates = {}, []

        def save_index(handle):
            nonlocal summary, candidates
            summary, candidates = index_archives(archives, PakFile, names, platform, build, handle)

        def save_candidates(handle):
            writer = csv.DictWriter(handle, ["path", "entry_hash", "archive", "keyword",
                                            "status", "patch_order", "overlay_status"], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(candidates)

        write_report(output, "pak-index.jsonl", save_index)
        write_report(output, "candidates.csv", save_candidates)
        write_report(output, "summary.json", lambda handle: json.dump(
            {"platform": platform, "build": build, "archives": summary, "candidates": len(candidates),
             "access_errors": errors}, handle, indent=2))
        indexed = sum(value["status"] == "indexed" for value in summary.values())
        print(f"{indexed}/{len(archives)} archives indexed; {len(candidates)} filename candidates; {output}")
        return int(indexed != len(archives) or bool(errors))
    except (OSError, ValueError, TypeError, ImportError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
