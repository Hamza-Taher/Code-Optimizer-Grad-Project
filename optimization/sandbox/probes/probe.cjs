// Loaded with NODE_OPTIONS=--require. Instrumented functions reach it through
// process.__opt, which also works inside the sandboxes of jest and vitest.
'use strict';
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const now = process.hrtime.bigint.bind(process.hrtime);
const times = new Map();
const digests = new Map();
let depth = 0;
let root = 0n;
let rootStart = 0n;

function describe(value, level, seen) {
  if (value === null || typeof value !== 'object') {
    if (typeof value === 'function') return 'function';
    if (typeof value === 'string') return JSON.stringify(value);
    return typeof value + ':' + (Object.is(value, -0) ? '-0' : String(value));
  }
  if (level > 5 || seen.has(value)) return '...';
  seen.add(value);
  let out;
  if (Array.isArray(value) || ArrayBuffer.isView(value)) {
    out = '[' + Array.from(value).slice(0, 20000).map((v) => describe(v, level + 1, seen)).join() + ']' + value.length;
  } else if (Object.prototype.toString.call(value) === '[object Map]') {
    out = 'Map' + describe(Array.from(value.entries()), level + 1, seen);
  } else if (Object.prototype.toString.call(value) === '[object Set]') {
    out = 'Set' + describe(Array.from(value.values()), level + 1, seen);
  } else if (Object.prototype.toString.call(value) === '[object Date]') {
    out = 'Date' + Number(value);
  } else {
    out = '{' + Object.keys(value).slice(0, 2000).map((k) => {
      const d = Object.getOwnPropertyDescriptor(value, k);
      return JSON.stringify(k) + ':' + (d && 'value' in d ? describe(d.value, level + 1, seen) : 'getter');
    }).join() + '}';
  }
  seen.delete(value);
  return out;
}

process.__opt = {
  e(id) {
    let t = times.get(id);
    if (!t) times.set(id, (t = { calls: 0, ns: 0n, depth: 0 }));
    t.calls++;
    const start = now();
    if (depth++ === 0) rootStart = start;
    return t.depth++ === 0 ? start : -1n;
  },
  x(id, start) {
    const end = now();
    const t = times.get(id);
    t.depth--;
    if (start !== -1n) t.ns += end - start;
    if (--depth === 0) {
      root += end - rootStart;
      saveSoon();
    }
  },
  r(id, value) {
    let list = digests.get(id);
    if (!list) digests.set(id, (list = []));
    if (list.length < 3000) {
      let text;
      try { text = describe(value, 0, new Set()); } catch (e) { text = 'unreadable'; }
      list.push(crypto.createHash('sha256').update(text).digest('hex').slice(0, 20));
    }
    return value;
  },
};

// Some test runners kill their workers, so results are also saved along the way.
const delay = setTimeout;
const file = `${process.pid}-${crypto.randomBytes(4).toString('hex')}.txt`;
let pending = false;
let saved = now();
function saveSoon() {
  if (now() - saved > 200000000n) {
    save();
  } else if (!pending) {
    pending = true;
    delay(() => { pending = false; save(); }, 5).unref();
  }
}

function save() {
  if (!process.env.OPT_PROBE_OUT || (times.size === 0 && digests.size === 0)) return;
  const lines = [`R ${root}`];
  for (const [id, t] of times) lines.push(`T ${id} ${t.calls} ${t.ns}`);
  for (const [id, list] of digests) for (const d of list) lines.push(`D ${id} ${d}`);
  fs.writeFileSync(path.join(process.env.OPT_PROBE_OUT, file), lines.join('\n'));
  saved = now();
}

process.on('exit', save);
