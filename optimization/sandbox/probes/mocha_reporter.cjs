// Writes one JSON line per test: [name, outcome, seconds].
'use strict';
const fs = require('fs');
module.exports = function OptReporter(runner) {
  const rows = [];
  const add = (outcome) => (t) => rows.push([t.fullTitle(), outcome, (t.duration || 0) / 1000]);
  runner.on('pass', add('passed'));
  runner.on('fail', add('failed'));
  runner.on('pending', add('skipped'));
  runner.once('end', () => fs.writeFileSync(process.env.OPT_REPORT, JSON.stringify(rows)));
};
