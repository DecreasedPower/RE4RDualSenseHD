"""Install pinned local PAK-reading dependencies for CPython 3.10 on Linux x86_64."""

import hashlib
import io
import platform
import sys
from urllib.request import urlopen
import zipfile

from inventory import WORKSPACE
from pak_index import REASY_COMMIT


REASY = f"https://raw.githubusercontent.com/owwkmidream/REasy/{REASY_COMMIT}"
SOURCE_FILES = {
    "file_handlers/pak/pakfile.py": "e3e5b24e2021e9db5be6c95b595cdc894a3ee976fc77b6f19a96ef5a7d37f889",
    "LICENSE.txt": "36aed4da71d44fba52f7ad2bc93ed8d49077b3dfe369b34c13ca03cb0905bac1",
    "resources/data/lists/RE4_STM.list": "0d3cb2049acd544f55d1da3c289867949711e34a097c868361d10a14910077c9",
}
WHEELS = {
    "https://files.pythonhosted.org/packages/fd/e5/6d36f92a197c3c17729a2125e29c169f460538a7d939a27eaaa6dcfcba8e/"
    "zstandard-0.25.0-cp310-cp310-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
    "4b6d83057e713ff235a12e73916b6d356e3084fd3d14ced499d84240f3eecee0",
    "https://files.pythonhosted.org/packages/39/8e/29306d5eca6dfda4b899d22c95b5420db4e0ffb7e0b6389b17379654ece5/"
    "mmh3-5.2.0-cp310-cp310-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64.whl":
    "dfbead5575f6470c17e955b94f92d62a03dfc3d07f2e6f817d9b93dc211a1515",
}


def fetch_verified(url, sha256):
    with urlopen(url, timeout=30) as response:
        content = response.read(32 * 1024 * 1024 + 1)
    if hashlib.sha256(content).hexdigest() != sha256:
        raise ValueError(f"SHA-256 mismatch: {url}")
    return content


def main():
    if (sys.implementation.name, sys.version_info[:2], sys.platform, platform.machine()) != (
            "cpython", (3, 10), "linux", "x86_64"):
        raise SystemExit(__doc__)
    tools = WORKSPACE / "local" / "tools"
    if tools.resolve() != tools:
        raise SystemExit("local/tools must not point outside the workspace")
    reasy = tools / "reasy"
    python = tools / "python"
    if reasy.is_symlink() or python.is_symlink():
        raise SystemExit("PAK tool directories must not be symbolic links")
    reasy.mkdir(parents=True, exist_ok=True)
    python.mkdir(parents=True, exist_ok=True)
    for path, digest in SOURCE_FILES.items():
        destination = reasy / path.rsplit("/", 1)[-1]
        if destination.is_symlink():
            raise SystemExit(f"unexpected symbolic link: {destination}")
        if not destination.exists() or hashlib.sha256(destination.read_bytes()).hexdigest() != digest:
            destination.write_bytes(fetch_verified(f"{REASY}/{path}", digest))
    for url, digest in WHEELS.items():
        wheel = python / url.rsplit("/", 1)[-1]
        if wheel.is_symlink():
            raise SystemExit(f"unexpected symbolic link: {wheel}")
        if not wheel.exists() or hashlib.sha256(wheel.read_bytes()).hexdigest() != digest:
            content = fetch_verified(url, digest)
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                for member in archive.namelist():
                    if not (python / member).resolve().is_relative_to(python):
                        raise SystemExit(f"invalid wheel member: {member}")
                archive.extractall(python)
            wheel.write_bytes(content)
    print(f"PAK tools ready in {tools}")


if __name__ == "__main__":
    main()
