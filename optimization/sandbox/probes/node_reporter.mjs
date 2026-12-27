// Reporter for `node --test`. Writes [name, outcome, seconds] per test.
import fs from 'node:fs';
import path from 'node:path';
export default async function* report(source) {
  const rows = [];
  for await (const { type, data } of source) {
    if ((type !== 'test:pass' && type !== 'test:fail') || data.details?.type === 'suite') continue;
    const file = data.file ? path.relative(process.cwd(), data.file).replaceAll('\\', '/') : '';
    const outcome = data.skip !== undefined || data.todo !== undefined ? 'skipped' : type === 'test:pass' ? 'passed' : 'failed';
    rows.push([`${file}:${data.line ?? ''} ${data.name}`, outcome, (data.details?.duration_ms ?? 0) / 1000]);
  }
  fs.writeFileSync(process.env.OPT_REPORT, JSON.stringify(rows));
  yield '';
}
