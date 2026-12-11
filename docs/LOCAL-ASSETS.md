# Local asset export and build

The release contains the helper, REFramework plugin and Lua script. To use the full bank, get the exporter scripts from this repository and run them on your own local Steam `22377325` and PS5 `PPSA07411` `01.590.000` archives. No game files are modified or uploaded.

## Export the full bank (Linux/WSL)

Use CPython 3.10 on x86-64 Linux. Copy `config.example.json` to `config.local.json` and set `pcRoot` and `ps5Root` to separate game directories outside the project. Set `pcSteamManifest` to the optional local Steam `appmanifest_2050650.acf` path. Use Linux paths such as `/mnt/c/Games/RE4` in WSL. Keep `toolsRoot` at its default.

Get the source of [vgmstream at `7c520e8`](https://github.com/vgmstream/vgmstream/tree/7c520e8f9b078dfde2f84f1b5bcbad0c6c415806) locally and compile its ATRAC9 decoder. Run these commands from the HD repository:

```sh
VGMS=/path/to/vgmstream
mkdir -p local/tools/vgmstream
cc -O2 -shared -fPIC \
  "$VGMS/src/coding/libs/atrac9_dec.c" \
  "$VGMS/src/coding/libs/atrac9_internal.c" \
  -lm -o local/tools/vgmstream/libatrac9.so

python3.10 tools/bootstrap_pak.py
python3.10 tools/pak_index.py --platform pc
python3.10 tools/pak_index.py --platform ps5
python3.10 tools/export_wp4000_wave.py --ps5-library local/tools/vgmstream/libatrac9.so \
  --effect wp4000-shot --effect wp4000-reload-pull \
  --effect wp4000-reload-set --effect wp4000-reload-slide
python3.10 tools/export_weapon_haptics.py --ps5-library local/tools/vgmstream/libatrac9.so --expanded
```

`artifacts/prototype/` contains the SG‑09 R shot and reload WAVs. Keep these WAVs together. `artifacts/weapon-haptics/` contains the additional WAVs and `expanded-haptics.json`. The adjacent coverage and source inventory files list exported streams and unresolved event bindings, including loops and custom durations. Omit `--expanded` to produce the original weapon-only manifest. Keep the chosen manifest and its WAVs together. Use Windows paths to both outputs in the full-bank `run` command in the [README](../README.md). For SG‑09 R only, omit `--arsenal` and the manifest path; add `--reload` if you also exported the reload WAVs.

## Build the Windows x64 release

From the repository root, publish the helper with the .NET 8 SDK. To build the plugin, install MinGW-w64 and put the [REFramework API header at `dcbe163`](https://github.com/praydog/REFramework/blob/dcbe1631f281577f606a2f8fb2283998e91766bd/include/reframework/API.h) at `sdk/reframework/API.h`.

```sh
dotnet publish src/hd-haptics/RE4.DualSenseHD.csproj -c Release -r win-x64 \
  --self-contained false -o artifacts/hd-helper
x86_64-w64-mingw32-gcc -std=c17 -O2 -Wall -Wextra -Werror -shared -static-libgcc \
  -Wl,--no-insert-timestamp -Isdk src/hd-haptics/native/mode_bridge.c \
  -lhid -o artifacts/RE4_DualSenseHDMode.dll
python3 packaging/hd/build.py artifacts/hd-helper artifacts/RE4_DualSenseHDMode.dll
```

The ZIP and SHA‑256 file go to `artifacts/release/`. Exported assets are excluded.

## На русском

Для полного банка скачай исходники этого репозитория и используй свои локальные архивы Steam `22377325` и PS5 `PPSA07411 01.590.000`. В Linux/WSL x86‑64 с CPython 3.10 скопируй `config.example.json` в `config.local.json`, укажи пути `pcRoot` и `ps5Root` вне папки проекта. Для WSL используй пути вида `/mnt/c/...`. В примере выше замени `VGMS` на путь к исходникам vgmstream и выполни команды из раздела **Export the full bank**.

Четыре WAV SG‑09 R из `artifacts/prototype/` оставь в одной папке. Манифест `expanded-haptics.json` оставь рядом с WAV из `artifacts/weapon-haptics/`. Подставь пути Windows к WAV выстрела и манифесту в команду `run … --arsenal` из [README](../README.md). Если нужен только SG‑09 R, опусти `--arsenal` и путь к манифесту; для его перезарядки укажи `--reload`.
