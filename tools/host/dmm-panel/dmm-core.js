// FNIRSI 2D15P multimeter panel: logic without the page (no DOM).
// A classic script so the page works when opened straight from disk (file://):
// in the browser it defines the global DmmCore, in node it is a CommonJS module.
//
// Device line (module dmm-stream): DMM,<fn>,<value|token>,<unit>,<hold 0/1>
(function (root) {
  'use strict';

  const FN_NAMES = {
    DCV: { en: 'DC Voltage', uk: 'Напруга DC' },
    ACV: { en: 'AC Voltage', uk: 'Напруга AC' },
    RES: { en: 'Resistance', uk: 'Опір' },
    CONT: { en: 'Continuity', uk: 'Прозвонка' },
    DIODE: { en: 'Diode', uk: 'Діод' },
    IND: { en: 'Inductance', uk: 'Індуктивність' },
    CAP: { en: 'Capacitance', uk: 'Ємність' },
    DCMA: { en: 'DC Current', uk: 'Струм DC' },
    ACMA: { en: 'AC Current', uk: 'Струм AC' },
    DCA: { en: 'DC Current', uk: 'Струм DC' },
    ACA: { en: 'AC Current', uk: 'Струм AC' },
    TEMP: { en: 'Temperature', uk: 'Температура' },
    FREQ: { en: 'Frequency', uk: 'Частота' },
    NCV: { en: 'NCV', uk: 'NCV' },
    LIVE: { en: 'Live wire', uk: 'Фаза' },
    AUTO: { en: 'Auto', uk: 'Авто' },
    TEST: { en: 'Self-test', uk: 'Самоперевірка' },
  };

  const LINE = /^DMM,([A-Z]+),([^,]*),([^,]*),([01])$/;
  const NUMBER = /^-?\d+(\.\d+)?$/;

  function parseLine(line) {
    const m = LINE.exec(line);
    if (!m || !(m[1] in FN_NAMES)) return null;
    const raw = m[2];
    const isNumber = NUMBER.test(raw);
    const text = raw === '.OL' ? 'OL' : raw;
    return { fn: m[1], value: isNumber ? Number(raw) : null, text, unit: m[3], hold: m[4] === '1' };
  }

  class LineSplitter {
    constructor() { this.buf = ''; }
    push(chunk) {
      this.buf += chunk;
      const parts = this.buf.split('\n');
      this.buf = parts.pop();
      return parts.map(p => p.replace(/\r$/, '')).filter(p => p.length);
    }
  }

  // smallest 1-2-5 step >= |value|, at least 1
  function niceMax(v) {
    for (let decade = 1; ; decade *= 10) {
      for (const m of [1, 2, 5]) if (m * decade >= v) return m * decade;
    }
  }

  function gaugeScale(value, prevMax = 1) {
    const max = value === null ? prevMax : niceMax(Math.abs(value));
    const min = value !== null && value < 0 ? -max : 0;
    const ticks = [0, 1, 2, 3, 4].map(i => min + (max - min) * i / 4);
    return { min, max, ticks };
  }

  class Stats {
    constructor() { this.reset(); }
    reset() { this.min = null; this.max = null; this.avg = null; this.n = 0; this.sum = 0; }
    add(v) {
      if (v === null) return;
      this.min = this.min === null ? v : Math.min(this.min, v);
      this.max = this.max === null ? v : Math.max(this.max, v);
      this.n += 1; this.sum += v; this.avg = this.sum / this.n;
    }
  }

  const csvHeader = () => 'time,function,value,unit,hold';
  const csvRow = (isoTime, r) => [isoTime, r.fn, r.text, r.unit, r.hold ? 1 : 0].join(',');

  // Appends CSV lines to a FileSystemWritableFileStream (or anything with async write/close),
  // in order; after close() further rows are dropped.
  class Recorder {
    constructor(writable) {
      this.writable = writable;
      this.rows = 0;
      this.closed = false;
      this.chain = writable.write(csvHeader() + '\n');
    }
    write(isoTime, reading) {
      if (this.closed || this.error) return;
      this.rows += 1;
      const line = csvRow(isoTime, reading) + '\n';
      this.chain = this.chain.then(() => this.writable.write(line))
        .catch(e => { if (!this.error) this.error = e; });
    }
    close() {
      if (!this.closed) {
        this.closed = true;
        // the file is committed only on close: close it even after a failed write
        this.chain = this.chain.catch(() => {}).then(() => this.writable.close());
      }
      return this.chain;
    }
  }

  // The device sends a line every ~10 ms, mostly repeats: record a row when the reading changes
  // (value text, unit, function or HOLD), and at least one row per keepAliveMs.
  class ChangeFilter {
    constructor(keepAliveMs = 1000) { this.keepAliveMs = keepAliveMs; this.last = null; this.at = 0; }
    accept(nowMs, r) {
      const key = [r.fn, r.text, r.unit, r.hold].join('|');
      if (key === this.last && nowMs - this.at < this.keepAliveMs) return false;
      this.last = key;
      this.at = nowMs;
      return true;
    }
  }

  // ---------- config backup (module cfg-dump; read-only: '*IDN?' and 'CFG?NN' only) ----------
  const CFG_CHUNKS = 256, CFG_CHUNK = 16;
  const cfgCommand = n => 'CFG?' + n.toString(16).toUpperCase().padStart(2, '0');

  // 16 bytes of chunk n from any text that contains its reply, or null (missing, other chunk, bad sum)
  function parseCfgReply(text, n) {
    const re = /CFG,([0-9A-F]{2}),([0-9A-F]{32}),([0-9A-F]{2})/g;
    for (let m; (m = re.exec(text));) {
      if (parseInt(m[1], 16) !== n) continue;
      const bytes = Uint8Array.from(m[2].match(/../g), h => parseInt(h, 16));
      if (bytes.reduce((a, b) => (a + b) & 0xff, 0) === parseInt(m[3], 16)) return bytes;
    }
    return null;
  }

  function crc32(bytes) {
    let c = ~0;
    for (const b of bytes) {
      c ^= b;
      for (let k = 0; k < 8; k++) c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
    }
    return ~c >>> 0;
  }

  // ask(cmd) -> Promise<text received after sending cmd>; reads the 4 KB block twice and compares
  async function dumpConfig(ask, onProgress = () => {}, retries = 3) {
    const idn = await ask('*IDN?');
    if (!/2D15P/.test(idn) || !/V2\.7\.0\.7/.test(idn)) throw new Error(`unexpected device: ${idn} (need 2D15P V2.7.0.7)`);
    const pass = async k => {
      const block = new Uint8Array(CFG_CHUNKS * CFG_CHUNK);
      for (let n = 0; n < CFG_CHUNKS; n++) {
        // the device keeps commands in a 256-byte ring: a command that crosses its wrap arrives in two parts
        // and gets 'ERRERR' (device 2026-12-02); the next try starts clean, so ERR is retried too
        let chunk = null, text = '';
        for (let r = 0; r < retries && !chunk; r++) {
          text = await ask(cfgCommand(n));
          chunk = parseCfgReply(text, n);
        }
        if (!chunk) {
          const why = /^ERR/.test(text) ? 'ERR: unknown command (no cfg-dump module?)' : 'no valid reply';
          throw new Error(`${cfgCommand(n)} -> ${JSON.stringify(text.slice(0, 60))}: ${why}`);
        }
        block.set(chunk, n * CFG_CHUNK);
        onProgress((k * CFG_CHUNKS + n + 1) / (2 * CFG_CHUNKS));
      }
      return block;
    };
    const first = await pass(0), second = await pass(1);
    if (first.some((b, i) => b !== second[i])) throw new Error('two passes differ; check the cable and try again');
    return first;
  }

  // [min, max] of the non-null .v values (a loop: spreading 100k+ values into Math.min throws)
  function range(points) {
    let lo = Infinity, hi = -Infinity;
    for (const p of points) {
      if (p.v === null) continue;
      if (p.v < lo) lo = p.v;
      if (p.v > hi) hi = p.v;
    }
    return lo === Infinity ? null : [lo, hi];
  }

  const api = { FN_NAMES, parseLine, LineSplitter, gaugeScale, Stats, csvHeader, csvRow, Recorder, range, ChangeFilter,
    cfgCommand, parseCfgReply, crc32, dumpConfig };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.DmmCore = api;
})(this);
