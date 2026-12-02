// node --test tools/host/dmm-panel/
const test = require('node:test');
const assert = require('node:assert/strict');
const { parseLine, LineSplitter, gaugeScale, Stats, csvHeader, csvRow, FN_NAMES } = require('./dmm-core.js');

test('parses a reading', () => assert.deepEqual(parseLine('DMM,DCV,12.345,V,0'),
  { fn: 'DCV', value: 12.345, text: '12.345', unit: 'V', hold: false }));

test('hold flag', () => assert.equal(parseLine('DMM,RES,12.0,kOhm,1').hold, true));

test('OL has no value (stock .OL and modded OL)', () => {
  assert.equal(parseLine('DMM,RES,OL,MOhm,0').value, null);
  assert.equal(parseLine('DMM,RES,.OL,MOhm,0').value, null);
  assert.equal(parseLine('DMM,RES,.OL,MOhm,0').text, 'OL');
});

test('tokens other than OL keep their text', () => {
  const r = parseLine('DMM,AUTO,CAL,,0');
  assert.equal(r.value, null);
  assert.equal(r.text, 'CAL');
});

test('partial and garbage lines', () => {
  assert.equal(parseLine('DMM,DCV,1.2'), null);
  assert.equal(parseLine('CFG,00,ab'), null);
  assert.equal(parseLine('MM,DCV,1.0,V,0'), null);
  assert.equal(parseLine('DMM,XYZ,1.0,V,0'), null);
  assert.equal(parseLine('DMM,DCV,1.0,V,2'), null);
});

test('splitter joins chunks', () => {
  const s = new LineSplitter();
  assert.deepEqual(s.push('DMM,DCV,1'), []);
  assert.deepEqual(s.push('.0,V,0\r\nDMM'), ['DMM,DCV,1.0,V,0']);
  assert.deepEqual(s.push(',ACV,2.0,V,0\nDMM,DCV,3.0,V,0\r\n'), ['DMM,ACV,2.0,V,0', 'DMM,DCV,3.0,V,0']);
});

test('scale covers value', () => assert.equal(gaugeScale(12.3).max, 20));
test('scale for 0.42 mA', () => assert.equal(gaugeScale(0.42).max, 1));
test('scale 1-2-5', () => assert.deepEqual([3, 7, 150, 600].map(v => gaugeScale(v).max), [5, 10, 200, 1000]));
test('scale is symmetric for negative values', () => assert.deepEqual(
  [gaugeScale(-3.2).min, gaugeScale(-3.2).max], [-5, 5]));
test('scale keeps previous range on OL', () => assert.equal(gaugeScale(null, 50).max, 50));
test('ticks split the range', () => assert.deepEqual(gaugeScale(12.3).ticks, [0, 5, 10, 15, 20]));

test('stats', () => {
  const s = new Stats();
  [1, 3, 2].forEach(v => s.add(v));
  assert.deepEqual([s.min, s.max, s.avg], [1, 3, 2]);
  s.add(null);                                   // OL does not count
  assert.equal(s.avg, 2);
  s.reset();
  assert.deepEqual([s.min, s.max, s.avg], [null, null, null]);
});

test('csv', () => {
  assert.equal(csvHeader(), 'time,function,value,unit,hold');
  assert.equal(csvRow('2026-12-02T12:00:00.000Z', parseLine('DMM,DCV,OL,V,1')),
    '2026-12-02T12:00:00.000Z,DCV,OL,V,1');
  assert.equal(csvRow('2026-12-02T12:00:00.000Z', parseLine('DMM,DCV,-1.250,V,0')),
    '2026-12-02T12:00:00.000Z,DCV,-1.250,V,0');
});

test('every function has EN and UK names', () => {
  const fns = ['DCV', 'ACV', 'RES', 'CONT', 'DIODE', 'IND', 'CAP', 'DCMA', 'ACMA', 'DCA', 'ACA', 'TEMP',
    'FREQ', 'NCV', 'LIVE', 'AUTO', 'TEST'];
  for (const f of fns) assert.ok(FN_NAMES[f] && FN_NAMES[f].en && FN_NAMES[f].uk, f);
});

test('recorder writes header then rows and stops on close', async () => {
  const { Recorder } = require('./dmm-core.js');
  const lines = [];
  let closed = 0;
  const writable = { write: async s => { lines.push(s); }, close: async () => { closed += 1; } };
  const rec = new Recorder(writable);
  rec.write('2026-12-02T12:00:00.000Z', parseLine('DMM,DCV,1.000,V,0'));
  rec.write('2026-12-02T12:00:01.000Z', parseLine('DMM,DCV,OL,V,0'));
  await rec.close();
  await rec.close();                                   // idempotent
  rec.write('2026-12-02T12:00:02.000Z', parseLine('DMM,DCV,2.000,V,0'));
  assert.deepEqual(lines, ['time,function,value,unit,hold\n',
    '2026-12-02T12:00:00.000Z,DCV,1.000,V,0\n', '2026-12-02T12:00:01.000Z,DCV,OL,V,0\n']);
  assert.equal(rec.rows, 2);
  assert.equal(closed, 1);
});

test('recorder still closes the file after a failed write', async () => {
  const { Recorder } = require('./dmm-core.js');
  let closed = 0, n = 0;
  const writable = {
    write: async () => { n += 1; if (n === 2) throw new Error('disk full'); },
    close: async () => { closed += 1; },
  };
  const rec = new Recorder(writable);
  rec.write('t1', parseLine('DMM,DCV,1.000,V,0'));
  rec.write('t2', parseLine('DMM,DCV,2.000,V,0'));
  await rec.close();
  assert.equal(closed, 1);
  assert.equal(rec.error && rec.error.message, 'disk full');
});

test('range of many values without spreading them into a call', () => {
  const { range } = require('./dmm-core.js');
  const big = Array.from({ length: 300000 }, (_, i) => ({ v: i % 1000 === 0 ? null : i }));
  assert.deepEqual(range(big), [1, 299999]);
  assert.equal(range([{ v: null }]), null);
});

test('change filter: writes changes, and at least one row per second', () => {
  const { ChangeFilter } = require('./dmm-core.js');
  const f = new ChangeFilter(1000);
  const r = s => parseLine(s);
  assert.equal(f.accept(0, r('DMM,DCV,1.000,V,0')), true);        // first
  assert.equal(f.accept(10, r('DMM,DCV,1.000,V,0')), false);      // repeat
  assert.equal(f.accept(20, r('DMM,DCV,1.001,V,0')), true);       // value
  assert.equal(f.accept(30, r('DMM,DCV,1.001,V,1')), true);       // HOLD
  assert.equal(f.accept(40, r('DMM,DCV,1.001,mV,1')), true);      // unit
  assert.equal(f.accept(50, r('DMM,ACV,1.001,mV,1')), true);      // function
  assert.equal(f.accept(1049, r('DMM,ACV,1.001,mV,1')), false);
  assert.equal(f.accept(1050, r('DMM,ACV,1.001,mV,1')), true);    // keep-alive after 1 s
  assert.equal(f.accept(1060, r('DMM,ACV,1.001,mV,1')), false);
});
