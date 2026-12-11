# Resident Evil 4 Remake — DualSense HD Haptics

HD vibration for weapon shots and reloads in the Windows version of Resident Evil 4 Remake. The helper sends the haptic signal to the rear USB audio channels of a wired DualSense. Your usual game audio stays on your headphones or speakers.

[Инструкция на русском](#инструкция-на-русском) · [Effect coverage / таблица эффектов](#покрытие-hd-эффектов) · [Local asset export and build instructions](docs/LOCAL-ASSETS.md)

## Requirements

- Resident Evil 4 Remake on Windows, Steam build `22377325`.
- [REFramework for RE4](https://github.com/praydog/REFramework/releases), tested with `dcbe163` (TDB 71).
- [.NET 8 Runtime x64](https://dotnet.microsoft.com/download/dotnet/8.0) and one DualSense connected via USB and detected directly by the game. If the game sees an Xbox controller, check whether Steam Input is enabled for RE4.
- In Windows sound settings, configure the DualSense playback endpoint as **Quadraphonic / four channels, 48 kHz**. Keep your usual playback device as the system default.

## Install and use

Download the expanded bank build from [v0.4.0-test](https://github.com/DecreasedPower/RE4RDualSenseHD/releases/tag/v0.4.0-test). For the previous weapon-bank-only build, see [v0.3.2-test and its instructions](https://github.com/DecreasedPower/RE4RDualSenseHD/blob/v0.3.2-test/README.md).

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

   # Expanded bank: export the local assets first (see the guide above).
   .\helper\RE4.DualSenseHD.exe run $game 'C:\haptics\wp4000-shot-ps5-local.wav' --arsenal 'C:\haptics\weapon-haptics\expanded-haptics.json'
   ```

4. In the game, open **Insert → Script Generated UI → RE4 DualSense HD Haptics**, check **Weapon HD effects (experimental)**, and close the menu. The mod starts off on every launch.

The full bank covers the SG‑09 R shot and three reload events plus 99 events across 23 additional weapon IDs. Playtests and USB captures cover a subset; physical parity with a PS5 has not been measured. Shots give HD priority over compatible vibration during playback. Reloads keep separate stock motor pulses; while those pulses are active the controller may prioritize them. If a compatible USB output path cannot be confirmed, the game keeps its usual vibration.

The expanded test bank adds 100 one-shot events, including parries, knife attacks, movement and damage. Both parry types were verified on USB; see the [coverage table](#покрытие-hd-эффектов) for the status of the other groups. The old weapon-only manifest works with the new helper.

This mod works alongside [DualSense Adaptive Triggers](https://github.com/DecreasedPower/RE4RDualSenseAdaptiveTriggers). For troubleshooting, look for `accepted` in the helper console and `[RE4-DualSense/HD]` in the game's `re2_framework_log.txt`.

To uninstall, close the game, stop the helper and remove `reframework/autorun/RE4_DualSenseHD.lua`, `reframework/plugins/RE4_DualSenseHDMode.dll`, and the unpacked mod folder. `reframework/data/re4-dualsense-hd` contains temporary data and can also be removed.

## Инструкция на русском

Мод добавляет HD-вибрацию выстрелов и перезарядки в Resident Evil 4 Remake на Windows, Steam build `22377325`. Обычный звук остаётся на выбранном устройстве вывода. [Мод адаптивных триггеров](https://github.com/DecreasedPower/RE4RDualSenseAdaptiveTriggers) можно использовать одновременно.

Сборка с расширенным банком — [v0.4.0-test](https://github.com/DecreasedPower/RE4RDualSenseHD/releases/tag/v0.4.0-test). Для предыдущей оружейной сборки есть [отдельная инструкция](https://github.com/DecreasedPower/RE4RDualSenseHD/blob/v0.3.2-test/README.md).

1. Установи [REFramework для RE4](https://github.com/praydog/REFramework/releases) и [.NET 8 Runtime x64](https://dotnet.microsoft.com/download/dotnet/8.0). Подключи один DualSense по USB и настрой его устройство воспроизведения на **Quadraphonic / 4 канала, 48 кГц**. Оставь наушники или колонки устройством по умолчанию.
2. Закрой игру. Распакуй `RE4-DualSense-HD-0.4.0-test.zip`, скопируй папку `reframework` в каталог с `re4.exe`, а `helper/` оставь в распакованной папке. Уже установленный REFramework и DLSS менять не нужно.
3. В PowerShell из распакованной папки выполни `probe` для проверки устройства. Запусти игру, затем выполни одну из команд `run` из примера выше. Без локальных дорожек доступен тестовый выстрел SG‑09 R из Steam с ослаблением. Для полного банка используй [инструкцию по извлечению из своих архивов](docs/LOCAL-ASSETS.md#на-русском).
4. В игре включи **Insert → Script Generated UI → RE4 DualSense HD Haptics → Weapon HD effects (experimental)** и закрой меню. При каждом запуске мод по умолчанию выключен.

В полном банке — выстрел и три события перезарядки SG‑09 R и ещё 99 событий для 23 ID оружия. Дорожки подаются на задние USB-аудиоканалы DualSense. Для части оружия вывод проверен в игре и по USB; физическое совпадение с PS5 не измерено. ZIP не содержит игровых дорожек.

Для удаления закрой игру и помощника, удали `reframework/autorun/RE4_DualSenseHD.lua`, `reframework/plugins/RE4_DualSenseHDMode.dll` и распакованную папку мода. Временную папку `reframework/data/re4-dualsense-hd` также можно удалить.

## Покрытие HD-эффектов

Количество указано в **игровых событиях**, а не в WAV: одна дорожка может использоваться для нескольких событий. **Добавлено** означает, что эффект подключён к банку; игровой или USB-тест отмечен отдельно.

| Группа | Уже добавлено | Пока не добавлено / не проверено |
|---|---|---|
| SG‑09 R (`wp4000`) | **4**: выстрел и три действия перезарядки (`pull`, `set`, `slide`). Выстрел проверен по USB, перезарядка — в игре. | Отдельного USB-замера перезарядки пока нет. |
| Остальное огнестрельное оружие | **99** событий — 23 выстрела и 76 действий перезарядки или механики оружия. В банке: `wp4001–4005`, `wp4100–4102`, `wp4200–4202`, `wp4400–4402`, `wp4500–4502`, `wp4600`, `wp4900`, `wp6000`, `wp6001`, `wp6102`, `wp6304`. В игре и по USB проверена часть банка. | Модели без подтверждённой привязки, отдельные дорожки нажатия и отпускания триггера `wp4402`, `wp6102_no_trigger`. |
| Парирование ножом | **2**: обычное (`parry`, `b7aad47e`) и идеальное (`parry_just`, `beca542d`). Оба подтверждены по USB; перед HD наблюдался отдельный штатный моторный импульс. | Смешивание дорожек и физический отклик на PS5 не измерялись. |
| Взмахи и добивание ножом | **5**: короткий и длинный взмах; попадание, вонзание и извлечение при добивании. Приём события попадания подтверждён журналом помощника. | Отдельного USB-замера этих пяти эффектов нет. |
| Движение | **65**: шаги, бег и повороты на дереве, гравии, камне, металле, в грязи и воде; два эффекта подвесного моста. События шагов видны в игровом журнале. | **4** конфликтующих ID бега по гравию; не установлено, какую запись выбирает игра. |
| Урон и эффекты противников | **7**: электричество, начало и конец горения, `unique1`–`unique4`. | Цикл горения (`dmg_fire_loop`). Игровые проверки остальных дорожек этой группы пока не закрыты. |
| Автомат с жетонами | **8**: вставка жетона, движение и остановка механизма, выдача капсулы, открытие и закрытие крышки, перекатывание и удар капсулы. | Воспроизведение в интерфейсе автомата ещё не проверено. |
| Крафт | **1**: успешное создание предмета (`ui_craft_success`). | Цикл крафта (`ui_craft_loop2`); воспроизведение в интерфейсе крафта ещё не проверено. |
| Общие импульсы | **12** событий на семи дорожках. Некоторые подтверждены по USB вместе с парированием. | `0x7e1c63dc` не запускается как самостоятельная HD-дорожка: оружейная логика уже обрабатывает его как сопутствующий импульс выстрела. |
| Транспорт | — | **46** событий лодки, гидроцикла и вагонетки: двигатель, повороты, столкновения, вода, торможение и другие эффекты. Дорожки извлечены; длительность и остановка ещё не перенесены. |
| Другие известные дорожки | — | Крюк-кошка (`hookshot_*`) пока не подключена. `sin_60hz_l/r` — тестовые сигналы; к игровым событиям не привязаны. |

Итого в `0.4.0-test`: **203 подключённых события** — 4 SG‑09 R, 99 оружейных и 100 дополнительных. Список конкретных дорожек и причины пропусков формируются локальным экспортом: [`expanded-sources.json` и `expanded-haptics-coverage.json`](docs/LOCAL-ASSETS.md). ZIP не содержит игровые дорожки.
