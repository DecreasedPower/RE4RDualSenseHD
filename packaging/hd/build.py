"""Package the independently built Windows x64 HD helper and Lua entry point."""

import hashlib
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
PACKAGING = Path(__file__).resolve().parent
RELEASE = ROOT / "artifacts" / "release"
ARCHIVE = "RE4-DualSense-HD-0.3.2-test.zip"
LUA_PATH = "reframework/autorun/RE4_DualSenseHD.lua"
HELPER_FILES = (
    "RE4.DualSenseHD.exe",
    "RE4.DualSenseHD.dll",
    "RE4.DualSenseHD.deps.json",
    "RE4.DualSenseHD.runtimeconfig.json",
    "NAudio.Core.dll",
    "NAudio.Wasapi.dll",
)


def build(publish, mode_plugin):
    files = {
        LUA_PATH: (ROOT / "src" / LUA_PATH).read_bytes(),
        "reframework/plugins/RE4_DualSenseHDMode.dll": mode_plugin.read_bytes(),
        "README.md": (ROOT / "README.md").read_bytes(),
        "docs/LOCAL-ASSETS.md": (ROOT / "docs" / "LOCAL-ASSETS.md").read_bytes(),
        "helper/NAudio-LICENSE.txt": (PACKAGING / "NAudio-LICENSE.txt").read_bytes(),
    }
    files.update({f"helper/{name}": (publish / name).read_bytes() for name in HELPER_FILES})
    RELEASE.mkdir(parents=True, exist_ok=True)
    target = RELEASE / ARCHIVE
    with ZipFile(target, "w") as archive:
        for name, content in sorted(files.items()):
            member = ZipInfo(name, (2026, 12, 11, 0, 0, 0))
            member.external_attr = 0o644 << 16
            archive.writestr(member, content, compress_type=ZIP_DEFLATED)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    target.with_suffix(".sha256").write_text(f"{digest}  {ARCHIVE}\n", encoding="ascii")
    print(target)
    print(digest)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("Usage: python3 packaging/hd/build.py <Windows x64 helper build output> <mode plugin DLL>")
    build(Path(sys.argv[1]), Path(sys.argv[2]))
