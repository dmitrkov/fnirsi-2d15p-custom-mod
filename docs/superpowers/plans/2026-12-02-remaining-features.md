# Решта функцій моду 2D15P — план реалізації

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** доробити шість функцій моду: діод/OL, батарея %, потік мультиметра на ПК з
програмою `dmm-panel.html`, англійська без китайської, щуп ×20, кліщі 100/10/1 мВ/А. Зібрати з
них один образ.

**Architecture:**
- Кожна функція — модуль `firmware/modules/<name>.json` (патчі однакової довжини і код у печері
  CJK-гліфів), збирається `tools/build.py`.
- Поведінку перевіряють тести pytest в емуляторі `tools/fwemu.py`; захист калібрування —
  `saved_writes(...) == []`.
- Програма для ПК — статична сторінка з окремим JS-модулем логіки, тести `node --test`.

**Tech Stack:** Python 3 (venv `tools/.venv`: unicorn, capstone, keystone, pytest), Thumb-2 asm
через keystone, HTML/CSS/JS без залежностей (Web Serial, File System Access), node 24 для тестів JS.

**Spec:** [docs/superpowers/specs/2026-12-02-remaining-features-design.md](../specs/2026-12-02-remaining-features-design.md)

## Global Constraints

- Вхід — лише заводський образ V2.7.0.7, CRC32 `B43E8C2D`; вихід `2D15P_V2.7.0.7_260826.bin`.
- Жодного нового запису у флеш; жодного запису в RAM полів із `saved_fields(stock)`. Виняток —
  `+0x450..+0x459` (генератор), уже використаний `knobs`.
- Заводське поле щупа `+0x106` мод не пише ніколи.
- Код у печері: наша ділянка `0x66600..0x6C249` (після Task 1). Тексти мови — поза нею (`CODE_RESERVED`
  у `lang_build`).
- keystone:
  - без `bne.w`/умовних широких переходів;
  - без IT-блоків;
  - далекий вихід — `cmp r0,#0; bne done`;
  - `build.py` звіряє кожну інструкцію з capstone і цілі міток.
- Код, що читає блок `0x11000`, — `"reads_config": true`.
- Програма на ПК надсилає в порт лише `*IDN?`.
- Англійська на приладі: лише ASCII; меню — заводські 2 рядки, назви скорочувати, не переносити.
- У режимі кліщів величина, яку не можна перерахувати, показується як «—».
- Кожен Python-тест нового коду в емуляторі закінчується `assert saved_writes(emu, saved) == []`.
- Команди (Git Bash, корінь репо): `P=tools/.venv/Scripts/python; S=firmware/stock/2D15P_V2.7.0.7_260826.bin`.

## Review Focus

1. Порт на ПК відкрито не на сторінці мультиметра, або сторінка змінилася посеред рядка: на ПК не
   повинні приходити обрізані чи змішані рядки. Парсер мусить пропускати неповний рядок, а не
   показувати сміття (Task 3, тест `partial and garbage lines`).
2. Кліщі, коли вимір недоступний («***»): має лишитися «***». «—» з'являється лише для
   неперераховних величин (Task 11, тест `test_clamp_keeps_stock_no_value`).
3. Батарея: від'єднали зарядку на 30-й хвилині. Вікно «реальне значення першу хвилину» має
   починатися знову (Task 7, тест `test_unplug_restarts_follow_window`).
4. CH1 у режимі 10 мВ/А, CH2 у 10X. Перемикання вкладки CH1/CH2 у панелі має підсвічувати кнопку
   свого каналу, а перерахунок має бути окремим для кожного каналу (Task 10, тест
   `test_modes_are_per_channel`).
5. Під час запису на ПК прилад від'єднали. Запис має зупинитися, файл — лишитися з усіма рядками
   до моменту від'єднання, сторінка — показати «Disconnected» (Task 4, ручна перевірка в кроці
   приймання + тест `recorder stops on close`).

---

### Task 1: Печера до кінця CJK-ділянки

**Files:**
- Modify: `tools/build.py:36` (`CAVE`)
- Test: `tests/test_build.py`

**Interfaces:**
- Produces: `CAVE = range(0x66600, 0x6C249)`. Нові модулі кладуть код від `0x66C40` (вирівнювання 16).

- [ ] **Step 1: Write the failing test**

```python
def test_cave_spans_cjk_code_area():
    assert CAVE.start == 0x66600 and CAVE.stop == 0x6C249
```

- [ ] **Step 2:** `$P -m pytest tests/test_build.py -q` → FAIL.
- [ ] **Step 3:** у `build.py` `CAVE = range(0x66600, 0x6C249)`; оновити коментар.
- [ ] **Step 4:** `$P -m pytest -q` → усі PASS (176 + 1).
- [ ] **Step 5:** commit `build: cave covers the whole CJK code area (0x66600..0x6C249)`.

---

### Task 2: Модуль `dmm-stream` (потік показань у COM-порт)

**Files:**
- Create: `firmware/modules/dmm-stream.json` (переклад `reference/giray/firmware/dmm-stream.json` у наш
  формат: `offset` → `addr = offset + 0x11000`; байти без змін; `find_crc32` для печери)
- Modify: `tools/host/cfg_dump.py` (пропуск рядків `DMM,`)
- Test: `tests/test_dmm_stream.py`, `tests/test_cfg_host.py`

**Interfaces:**
- Produces (рядок на ПК, як у giray): `DMM,<fn>,<value|OL|token>,<unit>,<hold 0/1>\r\n`, де
  `fn ∈ {DCV, ACV, RES, CONT, DIODE, IND, CAP, DCMA, ACMA, DCA, ACA, TEMP, FREQ, NCV, LIVE, AUTO, TEST}`,
  `unit ∈ {mV, V, Ohm, kOhm, MOhm, nH, uH, mH, H, nF, uF, mF, F, uA, mA, A, degC, degF, Hz, kHz, MHz, ''}`.
  Значення числове — `%.*f`. Task 3 спирається на цей формат.
- Consumes: `build`, `Emu`, `saved_fields`, `saved_writes`.

- [ ] **Step 1: Write the failing tests** (`tests/test_dmm_stream.py`). Хук `0x441CC`
  (`bl 0x4F9F4` → печера `0x66100`). Стаб `0x4F9F4`; `+0xE33 = 1`; прапорець DTR-відкритого порту —
  `[0x20002D54 + 0x20C]` біт 0 (з коду giray: `ldrh [r5,#0x20C]; lsls #31`); значення показання —
  поля мультиметра як у `test_rel.py`.

```python
def test_emits_one_line_on_dmm_page_with_port_open(image): ...   # TX ring містить b'DMM,DCV,' ... b'\r\n'
def test_silent_off_dmm_page(image): ...                          # +0xE33 = 2 -> ring без змін
def test_silent_with_port_closed(image): ...                      # DTR = 0 -> ring без змін
def test_ol_reading_is_sent_as_OL(image): ...                     # перевантаження -> b',OL,'
def test_no_saved_field_is_written(image, stock): ...
def test_composes_with_cfg_dump_and_rel(stock): ...               # build(stock, [stream, cfg-dump, rel]) не падає
```

- [ ] **Step 2:** `$P -m pytest tests/test_dmm_stream.py -q` → FAIL (модуля немає).
- [ ] **Step 3:** створити `dmm-stream.json` (name, description з посиланням на giray `ea5b73d`, GPL-3.0).
- [ ] **Step 4:** тести → PASS. Якщо `test_no_saved_field_is_written` падає, зупинитися: записати
  адресу в `notes/findings.md` і перенести буфер giray на вільну RAM окремим патчем.
- [ ] **Step 5:** тест у `test_cfg_host.py`:
  `test_dump_ignores_interleaved_dmm_lines` — `FakePort` перед відповіддю `CFG,..` віддає
  `DMM,DCV,1.000,V,0\r\n`; `dump()` повертає ті самі 4096 Б. Потім у `cfg_dump.query` пропускати
  рядки з префіксом `DMM,`. → PASS.
- [ ] **Step 6:** `$P -m pytest -q` → PASS; commit `dmm-stream: giray DMM streaming as a module; cfg_dump skips DMM lines`.

---

### Task 3: Логіка програми для ПК (`dmm-core.js`)

**Files:**
- Create: `tools/host/dmm-panel/dmm-core.js` (ES-модуль, без DOM)
- Test: `tools/host/dmm-panel/dmm-core.test.mjs`

**Interfaces:**
- Produces:
  - `parseLine(line: string) -> {fn, value: number|null, text: string, unit, hold: boolean} | null` —
    `null` для неповних/чужих рядків; `value = null` для `OL` і токенів.
  - `class LineSplitter { push(chunk: string) -> string[] }` — збирає рядки з шматків, `\r\n`/`\n`.
  - `gaugeScale(fn, unit, value) -> {min, max, ticks: number[]}` — 0..верх діапазону 1-2-5
    (верх ≥ |value|, мінімум 1 одиниця); для AC/DC — від 0; для OL — попередня шкала.
  - `class Stats { add(v); reset(); min; max; avg }`.
  - `csvHeader() -> 'time,function,value,unit,hold'`; `csvRow(isoTime, reading) -> string`
    (значення — сирий текст із приладу, OL як `OL`).
  - `FN_NAMES = {DCV: {en: 'DC Voltage', uk: 'Напруга DC'}, ...}` — для всіх `fn` із Task 2.

- [ ] **Step 1: Write the failing tests** (`node --test`):

```js
test('parses a reading', () => assert.deepEqual(parseLine('DMM,DCV,12.345,V,0'),
  {fn:'DCV', value:12.345, text:'12.345', unit:'V', hold:false}));
test('OL has no value', () => assert.equal(parseLine('DMM,RES,OL,MOhm,0').value, null));
test('partial and garbage lines', () => { assert.equal(parseLine('DMM,DCV,1.2'), null);
  assert.equal(parseLine('CFG,00,ab'), null); });
test('splitter joins chunks', () => { const s = new LineSplitter();
  assert.deepEqual(s.push('DMM,DCV,1'), []); assert.deepEqual(s.push('.0,V,0\r\nDMM'), ['DMM,DCV,1.0,V,0']); });
test('scale covers value', () => assert.deepEqual(gaugeScale('DCV','V',12.3).max, 20));
test('scale for 0.42 mA', () => assert.equal(gaugeScale('DCMA','mA',0.42).max, 1));
test('stats', () => { const s = new Stats(); [1,3,2].forEach(v=>s.add(v));
  assert.deepEqual([s.min,s.max,s.avg],[1,3,2]); });
test('csv', () => assert.equal(csvRow('2026-12-02T12:00:00.000Z', parseLine('DMM,DCV,OL,V,1')),
  '2026-12-02T12:00:00.000Z,DCV,OL,V,1'));
```

- [ ] **Step 2:** `node --test tools/host/dmm-panel/` → FAIL.
- [ ] **Step 3:** реалізувати `dmm-core.js` за інтерфейсами.
- [ ] **Step 4:** `node --test tools/host/dmm-panel/` → PASS.
- [ ] **Step 5:** commit `host: dmm-core (line parsing, gauge scale, stats, CSV) with node tests`.

---

### Task 4: Сторінка `dmm-panel.html`

**Files:**
- Create: `tools/host/dmm-panel/index.html` (імпортує `./dmm-core.js` як модуль; CSS і JS вбудовані)
- Modify: `tools/host/dmm-panel/dmm-core.js` (додати `class Recorder`), `dmm-core.test.mjs`

**Interfaces:**
- Consumes: усе з Task 3.
- Produces: `class Recorder { constructor(writable); write(reading); close(); rows }` — пише
  `csvHeader()` першим рядком, далі `csvRow`; `close()` ідемпотентний.

- [ ] **Step 1: Failing test:**
  `recorder stops on close` — фейковий writable збирає рядки; після `close()` наступний `write`
  нічого не дописує, а `rows` дорівнює кількості записаних.
- [ ] **Step 2:** `node --test` → FAIL; **Step 3:** `Recorder`; **Step 4:** PASS.
- [ ] **Step 5: Сторінка** за макетом `docs/superpowers/specs/2026-12-02-dmm-panel-mockup.html`
  (варіант 2):
  - плитка великих цифр (функція з `FN_NAMES`, мітки HOLD/AUTO/REL — лише ті, що є в потоці);
  - стрілка (`gaugeScale`, пружна анімація `cubic-bezier(.3,1.6,.5,1)`);
  - MIN/MAX/AVG + «Reset»;
  - графік (canvas) з вікнами 1 min / 10 min / All;
  - кнопки «Connect» (Web Serial, фільтр `usbVendorId 0x0416, usbProductId 0x50A1`, після
    відкриття — `*IDN?`, перевірка `2D15P`) і «Record» (`showSaveFilePicker`, `.csv`) з таймером;
  - перемикач EN/UK (типово `navigator.language`, `localStorage` у `try/catch`).

  Тексти EN/UK — об'єкт `I18N` у сторінці. Без Web Serial — повідомлення «Open in Edge or Chrome».
  Під час від'єднання: `Recorder.close()`, статус «Disconnected».
- [ ] **Step 6: Перевірка без приладу:** відкрити `index.html` в Edge через `npx http-server` або
  `python -m http.server` (модулі не працюють з `file://`), переконатися, що сторінка малюється й
  показує «Connect». Задокументувати запуск у `tools/host/dmm-panel/README.md` (EN+UK, 10 рядків).
- [ ] **Step 7:** commit `host: dmm-panel page (EN/UK, live view, gauge, chart, CSV recording)`.

---

### Task 5: Модуль `dmm-diode` (звук діода + «OL»)

**Files:**
- Create: `firmware/modules/dmm-diode.json`
- Test: `tests/test_dmm_diode.py`

**Interfaces:**
- Consumes: CAVE (Task 1). Код від першої вільної адреси після `0x66C40`, яку видає збірка всіх
  модулів (див. Task 12 — адреси модулів не перетинаються, перевіряє `build`).

- [ ] **Step 1: Дослідження (результат — запис у `notes/findings.md`):**
  - (а) де заводський код вирішує пищати в прозвонці (`+0x460 == 3`): функція й умова; виклик
    бузера;
  - (б) звідки береться «.OL»: рядок `.OL` у `0x5A3C4` (токени) або друк — адреса і всі місця
    використання;
  - (в) значення показання діода у вольтах для порівняння з 0,05 (поле/float, як у `rel` `+0x464`).

  Перевірка: для кожної адреси тест читає заводські байти (`find`).
- [ ] **Step 2: Failing tests:**

```python
@pytest.mark.parametrize('volts,beep', [(0.0, True), (0.049, True), (0.05, False), (0.6, False), (-0.01, False)])
def test_diode_beeps_below_50mV(image, volts, beep): ...      # виклик бузера присутній/відсутній
def test_diode_silent_on_ol_and_hold(image): ...
def test_continuity_unchanged(image, stock): ...                # та сама поведінка, що в stock
def test_ol_without_dot(image): ...                             # рядок, переданий у малювання, == b'OL'
def test_no_saved_field_is_written(image, stock): ...
```

- [ ] **Step 3:** FAIL → **Step 4:** модуль (хук в обробку показання діода; рядок `OL`) → PASS.
- [ ] **Step 5:** `$P -m pytest -q` → PASS; commit `dmm-diode: beep below 50 mV in diode mode, OL without dot`.

---

### Task 6: Крива розряду UA

**Files:**
- Create: `tools/ua_curve.py` (одноразовий екстрактор у репо: `bps_apply` UA 1.6 → diff зі stock →
  пошук монотонної таблиці u16 у змінених байтах), `firmware/modules/data/battery_curve.json`
- Test: `tests/test_battery_curve.py`

**Interfaces:**
- Produces: `battery_curve.json` = `{"source": "UA mod 1.6 (GPL-3.0)", "points": [[raw, percent], ...]}`,
  `percent` 100 → 0 монотонно; `raw` — у тих самих одиницях, що заводський вимір батареї (визначити
  в Task 7 Step 1; записати поле `"unit"`).

- [ ] **Step 1: Failing test:** точки монотонні, перша — 100 %, остання — 0 %, `raw` для 0 % відповідає
  порогу 3,68 В у заводських одиницях.
- [ ] **Step 2:** запустити `tools/ua_curve.py .temp/ref/FNIRSI-2D15P-UA/2D15P_V2.7.0.7_UA-mod-1.6.bps $S`.
  Таблицю не знайдено → **зупинитися й спитати власника** (spec).
- [ ] **Step 3:** тест PASS; commit `battery: discharge curve from UA 1.6 (GPL-3.0)`.

---

### Task 7: Модуль `battery-pct`

**Files:**
- Create: `firmware/modules/battery-pct.json` (таблиця з Task 6 вбудовується в печеру як дані)
- Test: `tests/test_battery_pct.py`

**Interfaces:**
- Consumes: `battery_curve.json`; xTickCount `0x20003808` (1 кГц).
- Produces: стан у вільній RAM (адреси довести тестом «stock ніколи не читає/пише» як для `0x2000060B`):
  `shown_pct u8`, `last_change_tick u32`, `follow_until_tick u32`, `was_charging u8`.

- [ ] **Step 1: Дослідження:** функція, що малює значок батареї (на сторінках 1, 2, 3), звідки вона
  бере рівень (сирий вимір і крок 10 %), ознака заряджання, координати значка. Запис у findings.
- [ ] **Step 2: Failing tests** (виклик хука з різними `raw`, тиками й заряджанням; перехоплення
  `0x1984C`):

```python
def test_percent_from_curve(image): ...                 # raw кожної точки -> її percent
def test_text_and_colour(image): ...                    # '57%' білим; '19%' червоним (заводський червоний)
def test_lightning_when_charging(image): ...
def test_follows_real_value_first_minute(image): ...   # tick < 60000 -> shown == real
def test_never_rises_on_battery(image): ...            # після хвилини real росте -> shown не росте
def test_falls_1pct_per_15s(image): ...                # real на 3 % нижче -> -1 % не частіше ніж раз на 15000 тиків
def test_falls_1pct_per_3s_when_5pct_behind(image): ...
def test_unplug_restarts_follow_window(image): ...     # зарядка 1->0 -> знову 60 с «реального»
def test_no_saved_field_is_written(image, stock): ...
```

- [ ] **Step 3:** FAIL → **Step 4:** модуль → PASS (`$P -m pytest -q`).
- [ ] **Step 5:** commit `battery-pct: percent from the UA curve instead of the icon, smoothed`.

---

### Task 8: Модуль `lang-en` (англійська без китайської)

**Files:**
- Create: `tools/lang_build.py`, `tools/fw_font.py` (з giray `.temp/ref/fnirsi-2d15p-mod/tools/`,
  GPL-3.0), `lang/en.json`, `lang/slots.json`, `lang/layout.json` (без патчів тришарового меню);
  вихід `firmware/modules/lang-en.json`
- Test: `tests/test_lang_en.py`

**Interfaces:**
- Produces: `lang_build.py STOCK en --module firmware/modules/lang-en.json` — пише модуль у
  нашому форматі (`addr`, `find`/`find_crc32`, `replace`), без бази `dmm-first`.

- [ ] **Step 1: Failing tests:**

```python
def test_both_language_values_show_english(image): ...   # для +0xE28 = 1 і 2 ті самі рядки, напр. 'Horiz.'
def test_menu_labels_fit_stock_boxes(image): ...        # ширина кожного пункту меню (fw_font) <= заводської кнопки
def test_menu_has_two_rows(image, stock): ...           # таблиці координат/дотику меню == stock
def test_settings_language_shows_only_english(image): ...
def test_fixes_present(image): ...                       # 'About', 'Auto Off', 'Triangle', 'Offset', '2.bmp saving...'
def test_no_overlap_with_our_modules(stock): ...        # build(stock, усі модулі) не падає
def test_factory_reset_language_byte_unchanged(image, stock): ...   # байт @0x31F66.. == stock
```

- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** перенести інструменти; `MENU_MAX_ROWS = 2`; додати в `PIXEL_LIMIT` пункти меню з
  шириною заводських кнопок; `--module` вихід; прибрати з `layout.json` тришарове меню й записи, що
  перетинаються з `boot-dmm`. Назви меню (якщо повна не вміщається):

  | stock | нова |
  |---|---|
  | Level | Horiz. |
  | Picture | Pictures (або Pics) |
  | USB Sharing | USB Drive |
  | Set | Setup |

  Повна назва завжди переважає, якщо вміщається. Решта виправлень — `lang/en.json` giray плюс UA
  з README, яких там немає.
- [ ] **Step 4:** `$P tools/lang_build.py $S en --module firmware/modules/lang-en.json`; тести → PASS.
- [ ] **Step 5:** README «Подяки»: giray `lang_build`, UA — список виправлень. Commit
  `lang-en: English in both language slots, fixed labels within the stock 2-row menu`.

---

### Task 9: Дослідження осцилографа для `probe-ext`

**Files:**
- Modify: `notes/findings.md` (новий розділ); Create: `tests/test_probe_map.py` (заводські байти всіх
  знайдених точок)

**Interfaces:**
- Produces (у findings + константи в тесті, якими користуються Task 10–11):
  - `VDIV_LABEL_SITES` — місця, де береться `0x5A24C[...]` (вже: `0x2C322`, CH2 у `0x2C3A0`) і всі інші;
  - `PROBE_LABEL_SITES` — `0x5A240[...]` (`0x2C2E4`, `0x2C4AA`);
  - `MEAS_FORMAT` — функція(ї), що форматує автоматичні виміри, і де в них множник щупа;
  - `CURSOR_FORMAT`, `TRIG_LEVEL_FORMAT` — аналогічно;
  - `PANEL_VERTICAL` — функція малювання панелі Vertical (рядок «Prob»), її висота, таблиця
    сенсорних зон і обробники `0x49B20..0x49C84`;
  - `PROBE_UNUSED_RAM` — 2 байти вільної RAM для режимів CH1/CH2;
  - перелік величин, які рахує ПЛІС (якщо є) → у кліщах «—».

- [ ] **Step 1:** знайти всі читання `+0x106` (список уже є: `0x1AEB0`, `0x23018`, `0x2C1E0`, `0x2C3A0`,
  `0x2D8FC`, `0x2DFF4`, `0x428CC`, `0x49028`, `0x49B20`) і класифікувати кожне.
- [ ] **Step 2:** `test_probe_map.py` перевіряє заводські байти кожної точки → PASS на stock.
- [ ] **Step 3:** якщо хоч одна величина неперераховна — записати; **повідомити власника** перед Task 11.
- [ ] **Step 4:** commit `probe-ext: map of probe-dependent drawing and measurements`.

---

### Task 10: `probe-ext` — режими й панель

**Files:**
- Create: `firmware/modules/probe-ext.json`
- Test: `tests/test_probe_ext_panel.py`

**Interfaces:**
- Consumes: `PANEL_VERTICAL`, `PROBE_UNUSED_RAM` (Task 9).
- Produces:
  - байт режиму на канал `mode ∈ {0 stock, 1 x20, 2 clamp100mV, 3 clamp10mV, 4 clamp1mV}`;
  - функція печери `probe_mult(ch) -> (float mult, u8 is_amp)` (у `r0`/`s0` і `r1`) — множник
    відносно X1: stock → 1/10/100 за `+0x106`; x20 → 20; кліщі → 10/100/1000; `is_amp = 1` для кліщів.
    Task 11 кличе лише її.

- [ ] **Step 1: Failing tests:**

```python
def test_boot_mode_is_stock(image): ...                        # обидва байти 0 після init
def test_x20_button_sets_mode_and_keeps_0x106(image): ...      # дотик у зону 20X -> mode=1, +0x106 без змін
@pytest.mark.parametrize('zone,mode', [('100mV/A',2),('10mV/A',3),('1mV/A',4)])
def test_clamp_buttons(image, zone, mode): ...
def test_stock_probe_button_clears_mode(image): ...            # 10X -> mode=0, +0x106 як у stock
def test_modes_are_per_channel(image): ...                     # вкладка CH2 змінює лише байт CH2
def test_probe_mult(image): ...                                # усі 5 режимів x 3 значення +0x106
def test_panel_draws_two_rows(image): ...                      # рядки 'Probe' (1X 10X 20X 100X) і 'Clamp'
def test_no_saved_field_is_written(image, stock): ...          # включно з +0x106
```

- [ ] **Step 2:** FAIL → **Step 3:** модуль → PASS. Якщо панель не може стати вищою без шкоди
  іншим панелям — **зупинитися й показати власнику** (spec).
- [ ] **Step 4:** commit `probe-ext: x20 and clamp modes per channel, Probe/Clamp rows in Vertical panel`.

---

### Task 11: `probe-ext` — перерахунок показаного

**Files:**
- Modify: `firmware/modules/probe-ext.json`
- Test: `tests/test_probe_ext_scale.py`

**Interfaces:**
- Consumes: `probe_mult(ch)` (Task 10), сайти з Task 9.
- Produces: перехоплення сайтів `VDIV_LABEL_SITES`, `PROBE_LABEL_SITES`, `MEAS_FORMAT`, `CURSOR_FORMAT`,
  `TRIG_LEVEL_FORMAT`. Режим 0 — поведінка байт-у-байт заводська.

- [ ] **Step 1: Failing tests** (перехоплення рядків для `0x1984C`):

```python
def test_mode0_identical_to_stock(image, stock): ...                       # усі сайти, усі +0x106
@pytest.mark.parametrize('vdiv_idx,text', [(0,'100mV'),(2,'400mV'),(3,'1V')])   # 5mV,20mV,50mV x20
def test_x20_vdiv_labels(image, vdiv_idx, text): ...
@pytest.mark.parametrize('mode,vdiv,text', [(2,'1V','10A'),(3,'1V','100A'),(4,'10mV','10A')])
def test_clamp_vdiv_labels(image, mode, vdiv, text): ...
def test_probe_label_text(image): ...                                       # 'X20', '100mV/A', '10mV/A', '1mV/A'
def test_measurements_scaled_and_in_amps(image): ...                       # Vpp 0.5V, 10mV/A -> '50.0A'
def test_cursor_and_trigger_level_scaled(image): ...
def test_clamp_keeps_stock_no_value(image): ...                            # '***' лишається '***'
def test_unscalable_value_shows_dash(image): ...                           # для величин зі списку Task 9 (якщо є)
def test_no_saved_field_is_written(image, stock): ...
```

  Точні значення підписів — з таблиці `0x5A24C` × множник; форматування як у заводських (3 значущі
  цифри, префікси m/k).
- [ ] **Step 2:** FAIL → **Step 3:** модуль → PASS → **Step 4:** commit `probe-ext: labels, measurements, cursors and trigger level follow x20/clamp modes`.

---

### Task 12: Повна збірка, документація, прошивка

**Files:**
- Modify: `tests/test_all_modules.py` (нічого, якщо проходить), `README.md`, `HANDOFF.md`, `notes/findings.md`

- [ ] **Step 1:** `$P -m pytest -q` і `node --test tools/host/dmm-panel/` → усе PASS.
- [ ] **Step 2:** `$P tools/build.py $S firmware/work/stage6/2D15P_V2.7.0.7_260826.bin firmware/modules/*.json`;
  `bps_make.py` → `.bps`; записати CRC32.
- [ ] **Step 3:** README: таблиця функцій (статус «тести ✓, прилад —»), розділ «Показання на ПК»,
  подяки (giray stream/lang, UA крива/ідеї). HANDOFF: стан, модулі, CRC.
- [ ] **Step 4:** commit `stage 6: all remaining features built (CRC32 ...)`.
- [ ] **Step 5: Прилад, по кроку з власником** (spec, «Перевірка на приладі»):
  1. діод/OL;
  2. батарея;
  3. потік + `dmm-panel`;
  4. мова;
  5. ×20;
  6. кліщі (з CP024/CC-65);
  7. регресія старих модулів.

  Кожен результат — у `notes/findings.md`; невдалий модуль вимикається при збірці.
