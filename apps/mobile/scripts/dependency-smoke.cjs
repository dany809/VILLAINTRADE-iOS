'use strict';
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const projectRequire = createRequire(path.resolve('package.json'));
function metadata(entry, expected) {
  let dir = path.dirname(entry);
  while (true) {
    const candidate = path.join(dir, 'package.json');
    if (fs.existsSync(candidate)) {
      const p = JSON.parse(fs.readFileSync(candidate, 'utf8'));
      if (p.name === expected) return p;
    }
    const parent = path.dirname(dir);
    if (parent === dir) throw new Error('Cannot resolve metadata for ' + expected);
    dir = parent;
  }
}
(async () => {
  const capFile = projectRequire.resolve('@capacitor/cli/package.json');
  const cap = JSON.parse(fs.readFileSync(capFile, 'utf8'));
  assert.equal(cap.version, '7.6.9', 'Capacitor changed unexpectedly.');
  const fromCap = createRequire(capFile);
  const rimrafEntry = fromCap.resolve('rimraf');
  const fromRimraf = createRequire(rimrafEntry);
  const globEntry = fromRimraf.resolve('glob');
  const fromGlob = createRequire(globEntry);
  const matchEntry = fromGlob.resolve('minimatch');
  assert.equal(metadata(globEntry, 'glob').version, '14.0.2');
  assert.equal(metadata(matchEntry, 'minimatch').version, '11.0.1');
  const rr = fromCap('rimraf');
  const g = fromRimraf('glob');
  const mm = fromGlob('minimatch');
  assert.equal(typeof rr.rimraf, 'function');
  assert.equal(typeof rr.rimrafSync, 'function');
  assert.equal(typeof g.glob, 'function');
  assert.equal(typeof g.globSync, 'function');
  assert.equal(typeof mm.minimatch, 'function');
  assert.equal(mm.minimatch('sub/example.txt', '**/*.txt'), true);
  const fixture = fs.mkdtempSync(path.join(os.tmpdir(), 'vt-mobile-audit-'));
  const timer = setTimeout(() => {
    console.error('Dependency smoke test timed out. No full build should start.');
    process.exit(1);
  }, 30000);
  try {
    fs.mkdirSync(path.join(fixture, 'sub'));
    fs.writeFileSync(path.join(fixture, 'first.txt'), 'fixture');
    fs.writeFileSync(path.join(fixture, 'sub', 'second.txt'), 'fixture');
    fs.writeFileSync(path.join(fixture, 'sub', 'keep.log'), 'fixture');
    const options = { cwd: fixture, nodir: true, posix: true };
    assert.deepEqual((await g.glob('**/*.txt', options)).sort(), ['first.txt', 'sub/second.txt']);
    assert.deepEqual(g.globSync('**/*.txt', options).sort(), ['first.txt', 'sub/second.txt']);
    // Exercise rimraf's actual glob dependency, only in this new fixture directory.
    const pattern = path.join(fixture, 'sub', '*.txt').split(path.sep).join('/');
    await rr.rimraf(pattern, { glob: true });
    assert(!fs.existsSync(path.join(fixture, 'sub', 'second.txt')));
    assert(fs.existsSync(path.join(fixture, 'sub', 'keep.log')));
    fs.writeFileSync(path.join(fixture, 'sub', 'third.txt'), 'fixture');
    rr.rimrafSync(pattern, { glob: true });
    assert(!fs.existsSync(path.join(fixture, 'sub', 'third.txt')));
    assert(fs.existsSync(path.join(fixture, 'sub', 'keep.log')));
    console.log('PASS: dependency versions, CommonJS imports, matching, globbing, rimraf async/sync.');
  } finally {
    clearTimeout(timer);
    fs.rmSync(fixture, { recursive: true, force: true });
  }
})().catch(error => { console.error(error.stack || error.message); process.exitCode = 1; });
