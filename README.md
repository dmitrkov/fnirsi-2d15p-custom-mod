# FNIRSI 2D15P — власний мод прошивки

Неофіційна модифікація прошивки **FNIRSI 2D15P** під власні потреби.
Лише для заводської **V2.7.0.7** (`2D15P_V2.7.0.7_260826.bin`, CRC32 `B43E8C2D`).
Не пов'язано з FNIRSI. Прошивка FNIRSI до репозиторію не входить.

## Обсяг

Рішення власника (2026-11-30):

- Мова: лише англійська (з виправленнями).
- **Жодного ризику для калібрування.** Мод не додає записів у флеш і не змінює
  в RAM поля, які заводська прошивка зберігає при вимкненні. Усі варіанти
  поведінки задаються при збірці.
- Виняток (рішення власника 2026-11-30): поля налаштувань генератора +0x450..+0x459
  (не калібрування) — лише через ті самі дії, що й заводські екранні кнопки, у заводських межах.

| # | Функція | Статус |
|---|---|---|
| 1 | Коротке натискання живлення = Back (мультиметр/генератор → осцилограф, закрити панель; перші 2 с після старту ігнорується) | `power-back`, тести ✓, прилад — ні |
| 2 | DDS: коротке — мультиметр, довге — генератор, повтор — осцилограф | `dds-key`, тести ✓, прилад — ні |
| 3 | Старт у мультиметрі (після скидання до заводських — перший старт в осцилографі) | `boot-dmm`, тести ✓, прилад — ні |
| 5 | Мультиметр: функції великою ручкою (Trigger), зупинка на краях | `knobs`, тести ✓, прилад — ні |
| 6 | Мультиметр: REL (довге Run) | `rel` (код giray), тести ✓, прилад — ні |
| 7 | Осцилограф: щуп ×20 | заплановано |
| 8 | Осцилограф: V → A для струмових щупів | заплановано |
| 9 | Генератор: Vertical — частота (натискання — крок, видно на екрані), Horizontal — амплітуда, Trigger — заповнення (Square) | `knobs`, тести ✓, прилад — ні |
| + | Звук у режимі діода, «OL» | заплановано (ідея UA) |
| + | Батарея у відсотках | заплановано (ідея UA) |
| + | Показання мультиметра на ПК (Windows) | заплановано (код giray) |
| + | Бекап налаштувань і калібрування в файл (лише читання) | `cfg-dump` + `tools/host/cfg_dump.py`, тести ✓, прилад — ні |

Побажання 4 (пам'ятати функцію після вимкнення) знято: без нового запису у флеш
воно неможливе.

## Збірка

```bash
S=firmware/stock/2D15P_V2.7.0.7_260826.bin
tools/.venv/Scripts/python tools/build.py $S firmware/work/out/2D15P_V2.7.0.7_260826.bin firmware/modules/*.json
tools/.venv/Scripts/python tools/bps_make.py $S firmware/work/out/2D15P_V2.7.0.7_260826.bin firmware/work/out/mod.bps
```

Модуль — `firmware/modules/<name>.json` з адресами MCU; код у ділянці 0x66600..0x66FFF
(0x66000..0x664F0 займає код giray). Якщо вибрати в налаштуваннях китайську, частина
ієрогліфів малюватиметься сміттям: їхні гліфи зайняв код.

## Бекап калібрування

Модуль `cfg-dump` додає до USB-порту приладу запит `CFG?NN`: прилад **лише читає**
блок налаштувань (флеш 0x11000, 4 КБ, разом із калібруванням) і віддає його по 16 байтів.

1. Прошити образ із `cfg-dump` (найобережніше — образ лише з цим модулем:
   `tools/build.py <stock> <out> firmware/modules/cfg-dump.json`).
2. На приладі USB Sharing вимкнено; підключити USB — з'явиться COM-порт.
3. `pip install -r tools/host/requirements.txt`, потім
   `python tools/host/cfg_dump.py` (або `--port COM5`).
4. Програма читає блок двічі, звіряє, зберігає `2D15P-config-<дата>.bin` і друкує CRC32/SHA-256.
   Файл зберігати в надійному місці. Програма надсилає лише `*IDN?` і `CFG?NN`.

Записати бекап назад у прилад цей мод не вміє (свідомо).

## Структура

```
firmware/stock/        заводський .bin (не в git, тільки читання)
firmware/work/         зібрані образи, xref.json (не в git)
tools/                 fw_patch, bps_*, fw_inspect, fw_xref (giray); fwemu, flash_guard, saved_fields (наші)
tests/                 pytest: патчі, емулятор, захист калібрування
reference/giray/       патчі giray як еталон (GPL-3.0)
notes/giray/           лабораторний журнал giray (GPL-3.0)
notes/findings.md      наші знахідки
```

## Команди

```bash
python -m venv tools/.venv
tools/.venv/Scripts/python -m pip install -r requirements-dev.txt
tools/.venv/Scripts/python -m pytest                       # усі тести

tools/.venv/Scripts/python tools/fw_patch.py firmware/stock/2D15P_V2.7.0.7_260826.bin <set.json> --dry-run
tools/.venv/Scripts/python tools/flash_guard.py firmware/stock/<stock.bin> <patched.bin>
tools/.venv/Scripts/python tools/saved_fields.py firmware/stock/<stock.bin>
tools/.venv/Scripts/python tools/fw_xref.py firmware/stock/<stock.bin> --build   # потім --func ADDR
```

## Тести і захист калібрування

- `tests/test_fw_patch.py` — патч накладається лише на заводський CRC, довжина не змінюється.
- `tests/test_flash_guard.py` — змінені байти не посилаються на функцію збереження
  0x31DF0, ROM-API флешу (0x110004xx) і блок налаштувань (0x11000).
- `tests/test_saved_fields.py` — перелік полів RAM, які заводська 0x31DF0 зберігає у
  флеш (з калібруванням: struct +0x138..+0x3B9). Отримано запуском 0x31DF0 в емуляторі.
- `tests/ram_guard.py` — кожен тест нового коду в емуляторі перевіряє:
  `saved_writes(emu, saved_fields(stock)) == []`.

Межі: перевірки бачать лише прямі посилання і шляхи, які пройшов емулятор.
Точки підключення до заводського коду додатково перевіряємо вручну.

## Безпека

Правила прошивки — у [notes/giray/flashing.md](notes/giray/flashing.md) і SAFETY.md giray.
Головне: перед першою прошивкою моду перевірити аварійне відновлення
(вимкнути, затиснути велику ручку, коротко натиснути живлення → USB-диск).
Ніколи не надсилати в USB-порт команди `CAL:`.

## Подяки і ліцензія

- [giray/fnirsi-2d15p-mod](https://github.com/giray/fnirsi-2d15p-mod) (GPL-3.0):
  інструменти, патчі-еталони, лабораторний журнал. Коміт `ea5b73d`.
- [AxonixDev/FNIRSI-2D15P-UA](https://github.com/AxonixDev/FNIRSI-2D15P-UA) (GPL-3.0):
  ідеї (звук діода, «OL», батарея у відсотках, генератор енкодерами).
- [ShoorupA/FNIRSI-2D15P-Community](https://github.com/ShoorupA/FNIRSI-2D15P-Community):
  лише ідеї (ліцензії немає).

Ліцензія: **GPL-3.0** ([LICENSE](LICENSE)).
