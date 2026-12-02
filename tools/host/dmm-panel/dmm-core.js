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

  const api = { FN_NAMES, parseLine, LineSplitter, gaugeScale, Stats, csvHeader, csvRow, Recorder, range, ChangeFilter };
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.DmmCore = api;
})(this);
