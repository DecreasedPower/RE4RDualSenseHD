"""Inventory the configured game inputs without following directory links."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat


WORKSPACE = Path(__file__).resolve().parents[1]
PC_ARCHIVE = re.compile(
    r"re_chunk_\d+\.pak(?:\.patch_\d+\.pak)?|dlc/re_dlc_stm_\d+\.pak", re.I
)
PS5_ARCHIVE = re.compile(
    r"re_chunk_\d+\.pak(?:\.patch_\d+\.pak)?|dlc\d+/re_dlc_\d+\.pak", re.I
)


def load_config(path):
    with path.open(encoding="utf-8") as source:
        config = json.load(source)
    if not isinstance(config, dict):
        raise ValueError("config must be a JSON object")
    workspace = (path.absolute().parent / config.get("workspace", ".")).resolve()
    if workspace != WORKSPACE:
        raise ValueError(f"workspace must be the project directory: {WORKSPACE}")
    roots = {}
    for platform in ("pc", "ps5"):
        setting = config.get(f"{platform}Root")
        if setting:
            root = (path.absolute().parent / setting).resolve(strict=True)
            if not root.is_dir():
                raise ValueError(f"{platform}Root must be a directory: {root}")
            if workspace.is_relative_to(root) or root.is_relative_to(workspace):
                raise ValueError(f"{platform}Root and workspace must be separate trees")
            roots[platform] = root
    return config, roots


def output_dir(name):
    output = (WORKSPACE / "artifacts" / name).resolve()
    if not output.is_relative_to(WORKSPACE / "artifacts"):
        raise ValueError("artifact output must stay under the workspace artifacts directory")
    output.mkdir(parents=True, exist_ok=True)
    return output


def write_report(directory, filename, write):
    # Write via a temporary file so existing outputs, including links, are replaced
    # only when the new report is complete.
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="",
                            dir=directory, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            write(handle)
            handle.close()
            temporary.replace(directory / filename)
        finally:
            temporary.unlink(missing_ok=True)


def selected_files(root, platform, errors):
    def report_error(error):
        errors.append(str(error))

    for folder, dirs, files in os.walk(root, followlinks=False, onerror=report_error):
        parent = Path(folder)
        # PC scope: the executable and official archive naming patterns only.
        dirs[:] = sorted(
            name for name in dirs
            if (platform != "pc" or (parent == root and name.lower() == "dlc"))
            and not (parent / name).is_symlink()
            and (parent / name).resolve().is_relative_to(root)
        )
        for name in sorted(files):
            path = parent / name
            relative = path.relative_to(root).as_posix()
            if platform == "pc" and relative.lower() != "re4.exe" and not PC_ARCHIVE.fullmatch(relative):
                continue
            try:
                details = path.lstat()
                if stat.S_ISREG(details.st_mode) and path.resolve().is_relative_to(root):
                    yield path, relative, details
            except OSError as error:
                report_error(error)


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as binary:
        for block in iter(lambda: binary.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pc_build(root, manifest):
    match = re.search(r'^\t"buildid"\s+"([0-9]+)"\s*$', manifest, re.M)
    identity = {}
    for key in ("appid", "installdir"):
        field = re.search(rf'^\t"{key}"\s+"([^"\n]+)"\s*$', manifest, re.M)
        identity[key] = field[1] if field else None
    if manifest and identity != {"appid": "2050650", "installdir": root.name}:
        raise ValueError("Steam manifest does not describe the configured RE4 PC directory")
    exe = root / "re4.exe"
    if exe.is_symlink() or not exe.is_file():
        raise ValueError("the configured PC directory must contain a regular re4.exe")
    return {"steam_app_id": identity["appid"], "steam_build_id": match[1] if match else None,
            "executable": exe.name, "executable_sha256": sha256(exe)}


def ps5_build(root):
    metadata = root / "sce_sys" / "param.json"
    if not metadata.is_file() or not metadata.resolve().is_relative_to(root):
        return {}
    with metadata.open(encoding="utf-8-sig") as source:
        params = json.load(source)
    return {key: params.get(key) for key in ("titleId", "contentId", "contentVersion", "masterVersion")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=WORKSPACE / "config.local.json")
    parser.add_argument("--dry-run", action="store_true", help="show the inputs; write no reports")
    args = parser.parse_args()
    try:
        config, roots = load_config(args.config)
        if not roots:
            raise ValueError("configure pcRoot or ps5Root; no filesystem search was performed")
        for platform in ("pc", "ps5"):
            print(f"{platform}: {roots.get(platform, 'not configured')}")
        if args.dry_run:
            return 0

        output = output_dir("inventory")
        errors = []
        builds = {"pc": {"status": "not_configured"}, "ps5": {"status": "not_configured"}}
        for platform, root in roots.items():
            rows = []
            seen = set()
            collisions = set()
            scan_errors = []
            for _, relative, details in selected_files(root, platform, scan_errors):
                key = relative.casefold()
                if key in seen:
                    collisions.add(key)
                seen.add(key)
                rows.append({
                    "path": relative, "normalized_path": key, "bytes": details.st_size,
                    "extension": Path(relative).suffix.lower(),
                    "modified_utc": datetime.fromtimestamp(details.st_mtime, timezone.utc).isoformat(),
                })

            def save_inventory(handle):
                writer = csv.DictWriter(handle, ["path", "normalized_path", "bytes", "extension", "modified_utc"])
                writer.writeheader()
                writer.writerows(rows)

            write_report(output, f"{platform}.csv", save_inventory)
            builds[platform] = {
                "status": "partial" if scan_errors else "inventoried",
                "files": len(rows), "bytes": sum(row["bytes"] for row in rows),
                "extensions": dict(Counter(row["extension"] for row in rows)),
                "normalized_path_collisions": sorted(collisions), "access_errors": scan_errors,
            }
            errors.extend(scan_errors)
            if platform == "pc":
                manifest = config.get("pcSteamManifest")
                text = ((args.config.absolute().parent / manifest).read_text(encoding="utf-8-sig")
                        if manifest else "")
                builds["pc"].update(pc_build(root, text))
            else:
                builds["ps5"].update(ps5_build(root))
            print(f"{platform}: {len(rows)} files, {len(scan_errors)} access errors")
        write_report(output, "summary.json", lambda handle: json.dump(builds, handle, indent=2))
        return int(bool(errors))
    except (OSError, ValueError, TypeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
