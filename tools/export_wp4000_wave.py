"""Export verified local SG-09 R and parry haptic waveforms."""

import argparse
import hashlib
import io
from pathlib import Path
import sys
import wave

from compare_haptics import atrac9_pcm, read_payload
from inspect_resources import riff_chunks, wave_metadata
from inventory import PC_ARCHIVE, PS5_ARCHIVE, WORKSPACE, load_config, output_dir


EXPECTED_RESOURCE = "dc562d19e997149ad8dc42ba302ff14564b212b62faea355a4f14f5babea2077"
# PS5 archive entry, decoded VSRC SHA-256, exported WAVE SHA-256.
PS5_SOURCES = {
    "wp4000-shot": (
        "b9be455f7e66b280", "9473aefb44521e9154ee774413efc5d0f3386e458a8eb8be477484371000cb99",
        "443c8b9fa1bd03c31f826a1a6642ac45bf9936429972e0f22af90317ef9dcd26"),
    "wp4000-reload-set": (
        "6fa379391fd460f9", "c7f912cf67b6ab2a5765830f4bd4ba571a20d18b721dcdf163acc1d560d243ed",
        "e837831073d2880bd921592876245bb3430656991a64e741cc3b3fb02679bcd3"),
    "wp4000-reload-slide": (
        "9d51340b8c411b3d", "9cce220f6e9aaa9cf5f55cf73b5c9e4782343dc2893c160ef64bf9e6c86c2b19",
        "922a1752e73ff1f1cbe000194bdfd20c7d3f59e5846095149ebc7ab9b6895134"),
    "wp4000-reload-pull": (
        "01177e1d55772e3a", "11be371f6dfd912ba25501c80edb9c6f79546e528da7dbb2bbc1f100dbd592f7",
        "489e077413cf7f5b73fa167528cfc940ac5da3c780465beb07d717a345266aef"),
    "parry": (
        "9d3e63bf8d59e0e7", "d5d981dc44891a5fdb7b4b9a7ae23c17635bcab7f53f10dfb8fcee420326ad71",
        "8dc7272c841aa6e4c66ab2adbffee6b7ff514bc62dee00bed6af5bbc072c6cb5"),
    "parry-just": (
        "9ab00dfa303cb27b", "05444ae4c009d79baa884dc0c4d355609cf28980d8b6ad28f2d8661cc4d1435b",
        "1ce00f164613a479d0222be5983a40f4c8ad9a34cb5328bb075bf408e5d5c214"),
}


def steam_wave(root, reader):
    record = {"archive": "re_chunk_000.pak", "entry_hash": "e04de949a0a18e8c"}
    payload = read_payload(root, record, PC_ARCHIVE, reader)
    if hashlib.sha256(payload).hexdigest() != EXPECTED_RESOURCE:
        raise ValueError("the resource differs from the verified Steam wp4000 source")
    offset = payload.find(b"RIFF")
    meta = wave_metadata(payload, offset)
    if not meta or (meta["encoding"], meta["channels"], meta["sample_rate_hz"], meta["sample_width_bytes"]) != (
            "NONE", 2, 48000, 2):
        raise ValueError("expected stereo PCM16 WAVE at 48 kHz")
    chunks = dict(riff_chunks(payload, offset))
    data = chunks[b"data"]
    if len(data) != meta["frames"] * 4:
        raise ValueError("WAVE data size does not match the verified frames")
    end = offset + 8 + int.from_bytes(payload[offset + 4:offset + 8], "little")
    return payload[offset:end]


def ps5_wave(root, reader, library, effect):
    entry, source_hash, wave_hash = PS5_SOURCES[effect]
    record = {"archive": "re_chunk_000.pak", "entry_hash": entry}
    payload = read_payload(root, record, PS5_ARCHIVE, reader)
    if hashlib.sha256(payload).hexdigest() != source_hash:
        raise ValueError(f"{effect}: the resource differs from the verified PS5 source")
    pcm, _ = atrac9_pcm(payload, payload.find(b"RIFF"), library)
    if sys.byteorder == "big":
        pcm.byteswap()
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        audio.writeframes(pcm.tobytes())
    output = stream.getvalue()
    if hashlib.sha256(output).hexdigest() != wave_hash:
        raise ValueError(f"{effect}: decoded samples differ from the verified PS5 WAVE")
    return output


def write_wave(name, output):
    target = output_dir("prototype") / name
    if target.exists():
        if target.read_bytes() != output:
            raise ValueError(f"refusing to overwrite an existing different file: {target}")
    else:
        with target.open("xb") as destination:
            destination.write(output)
    print(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ps5-library", type=Path, help="decode PS5 using the local vgmstream ATRAC9 library")
    parser.add_argument("--effect", action="append", choices=PS5_SOURCES, help="PS5 effect to export (repeatable)")
    args = parser.parse_args()
    if args.effect and not args.ps5_library:
        parser.error("--effect requires --ps5-library")
    config, roots = load_config(WORKSPACE / "config.local.json")
    tools = WORKSPACE / config.get("toolsRoot", "local/tools")
    sys.path[:0] = [str(tools / "reasy"), str(tools / "python")]
    from pakfile import PakFile

    if args.ps5_library:
        for effect in args.effect or ["wp4000-shot"]:
            output = ps5_wave(roots["ps5"], PakFile, args.ps5_library, effect)
            write_wave(f"{effect}-ps5-local.wav", output)
    else:
        write_wave("wp4000-shot-local.wav", steam_wave(roots["pc"], PakFile))


if __name__ == "__main__":
    main()
