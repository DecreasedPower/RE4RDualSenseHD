# Resident Evil 4 Remake — DualSense HD Haptics

HD vibration for weapon shots and reloads in the Windows version of Resident Evil 4 Remake. The helper sends the haptic signal to the rear USB audio channels of a wired DualSense. Your usual game audio stays on your headphones or speakers.

[Инструкция на русском](#инструкция-на-русском) · [Local asset export and build instructions](docs/LOCAL-ASSETS.md)

## Requirements

- Resident Evil 4 Remake on Windows, Steam build `22377325`.
- [REFramework for RE4](https://github.com/praydog/REFramework/releases), tested with `dcbe163` (TDB 71).
- [.NET 8 Runtime x64](https://dotnet.microsoft.com/download/dotnet/8.0) and one DualSense connected via USB and detected directly by the game. If the game sees an Xbox controller, check whether Steam Input is enabled for RE4.
- In Windows sound settings, configure the DualSense playback endpoint as **Quadraphonic / four channels, 48 kHz**. Keep your usual playback device as the system default.

## Install and use

1. Close the game and unpack `RE4-DualSense-HD-0.4.0-test.zip`. Copy the archive's `reframework` folder into the folder containing `re4.exe`. Keep `helper/` in the unpacked folder. Existing REFramework and DLSS files can stay in place.
2. From the unpacked folder, open PowerShell and check the audio endpoint. Replace the example path with your installation:

   ```powershell
   $game = 'C:\Games\RESIDENT EVIL 4 BIOHAZARD RE4'
   .\helper\RE4.DualSenseHD.exe probe $game
   ```

3. Launch the game, then run one of these commands from the same PowerShell window:

   ```powershell
   # Steam-only test: the SG-09 R shot from your PC archive, at reduced test gain.
   .\helper\RE4.DualSenseHD.exe run $game

   # Full weapon bank: export the local assets first (see the guide above).
   .\helper\RE4.DualSenseHD.exe run $game 'C:\haptics\wp4000-shot-ps5-local.wav' --arsenal 'C:\haptics\weapon-haptics\expanded-haptics.json'
   ```

4. In the game, open **Insert → Script Generated UI → RE4 DualSense HD Haptics**, check **Weapon HD effects (experimental)**, and close the menu. The mod starts off on every launch.

The full bank covers the SG‑09 R shot and three reload events plus 99 events across 23 additional weapon IDs. Playtests and USB captures cover a subset; physical parity with a PS5 has not been measured. Shots give HD priority over compatible vibration during playback. Reloads keep separate stock motor pulses; while those pulses are active the controller may prioritize them. If a compatible USB output path cannot be confirmed, the game keeps its usual vibration.

The expanded test bank adds 100 one-shot events, including parries, knife attacks, movement and damage. These match the PC/PS5 event tables and passed bank preflight, but still need in-game checks. The old weapon-only manifest works with the new helper.

This mod works alongside [DualSense Adaptive Triggers](https://github.com/DecreasedPower/RE4RDualSenseAdaptiveTriggers). For troubleshooting, look for `accepted` in the helper console and `[RE4-DualSense/HD]` in the game's `re2_framework_log.txt`.

To uninstall, close the game, stop the helper and remove `reframework/autorun/RE4_DualSenseHD.lua`, `reframework/plugins/RE4_DualSenseHDMode.dll`, and the unpacked mod folder. `reframework/data/re4-dualsense-hd` contains temporary data and can also be removed.

## Инструкция на русском

Мод добавляет HD-вибрацию выстрелов и перезарядки в Resident Evil 4 Remake на Windows, Steam build `22377325`. Обычный звук остаётся на выбранном устройстве вывода. [Мод адаптивных триггеров](https://github.com/DecreasedPower/RE4RDualSenseAdaptiveTriggers) можно использовать одновременно.

1. Установи [REFramework для RE4](https://github.com/praydog/REFramework/releases) и [.NET 8 Runtime x64](https://dotnet.microsoft.com/download/dotnet/8.0). Подключи один DualSense по USB и настрой его устройство воспроизведения на **Quadraphonic / 4 канала, 48 кГц**. Оставь наушники или колонки устройством по умолчанию.
2. Закрой игру. Распакуй `RE4-DualSense-HD-0.4.0-test.zip`, скопируй папку `reframework` в каталог с `re4.exe`, а `helper/` оставь в распакованной папке. Уже установленный REFramework и DLSS менять не нужно.
3. В PowerShell из распакованной папки выполни `probe` для проверки устройства. Запусти игру, затем выполни одну из команд `run` из примера выше. Без локальных дорожек доступен тестовый выстрел SG‑09 R из Steam с ослаблением. Для полного банка используй [инструкцию по извлечению из своих архивов](docs/LOCAL-ASSETS.md#на-русском).
4. В игре включи **Insert → Script Generated UI → RE4 DualSense HD Haptics → Weapon HD effects (experimental)** и закрой меню. При каждом запуске мод по умолчанию выключен.

В полном банке — выстрел и три события перезарядки SG‑09 R и ещё 99 событий для 23 ID оружия. Дорожки подаются на задние USB-аудиоканалы DualSense. Для части оружия вывод проверен в игре и по USB; физическое совпадение с PS5 не измерено. ZIP не содержит игровых дорожек.

Расширенный тестовый банк добавляет 100 одиночных событий: в том числе парирование, удары ножом, движение и урон. Привязки сверены по PC и PS5; игровые проверки новых событий ещё нужны. Старый оружейный манифест по-прежнему поддерживается.

Для удаления закрой игру и помощника, удали `reframework/autorun/RE4_DualSenseHD.lua`, `reframework/plugins/RE4_DualSenseHDMode.dll` и распакованную папку мода. Временную папку `reframework/data/re4-dualsense-hd` также можно удалить.
