'use strict';
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const assert = require('node:assert/strict');
const { createRequire } = require('node:module');
const root = path.resolve(__dirname, '..');
const req = createRequire(path.join(root, 'package.json'));
const manifest = req('./package.json');
assert.equal(manifest.devDependencies['electron-builder'], '26.18.0');
assert.equal(req('electron-builder/package.json').version, '26.18.0');
const fromBuilder = createRequire(req.resolve('app-builder-lib'));
const asar = fromBuilder('@electron/asar');
const fromAsar = createRequire(fromBuilder.resolve('@electron/asar'));
const glob = fromAsar('glob');
const fromGlob = createRequire(fromAsar.resolve('glob'));
const mm = fromGlob('minimatch');
assert.equal(typeof mm.minimatch, 'function');
assert.equal(mm.minimatch('sub/example.txt', '**/*.txt'), true);
assert.equal(mm.minimatch('sub/example.log', '**/*.txt'), false);
assert.equal(new mm.Minimatch('**/*.txt').match('sub/example.txt'), true);
const fromUniversal = createRequire(fromBuilder.resolve('@electron/universal'));
const dc = fromUniversal('dir-compare');
const fromEjs = createRequire(fromBuilder.resolve('ejs'));
const fromJake = createRequire(fromEjs.resolve('jake'));
const { FileList } = fromJake('filelist');
const work = fs.mkdtempSync(path.join(os.tmpdir(), 'vt-desktop-dependency-'));
const timer = setTimeout(() => { console.error('Dependency smoke test timed out.'); process.exit(1); }, 60000);
(async () => {
  const input = path.join(work, 'input');
  fs.mkdirSync(path.join(input, 'sub'), { recursive: true });
  fs.writeFileSync(path.join(input, 'first.txt'), 'first');
  fs.writeFileSync(path.join(input, 'sub', 'second.txt'), 'second');
  fs.writeFileSync(path.join(input, 'sub', 'raw.bin'), 'unpacked fixture');
  fs.writeFileSync(path.join(input, '.hidden.txt'), 'hidden');
  const normalize = values => values.map(x => x.replace(/\\/g, '/')).sort();
  assert.deepEqual(normalize(glob.sync('**/*.txt', { cwd: input, nodir: true })), ['first.txt', 'sub/second.txt']);
  const asyncFiles = await new Promise((resolve, reject) => glob('**/*.txt', { cwd: input, nodir: true }, (e, rows) => e ? reject(e) : resolve(rows)));
  assert.deepEqual(normalize(asyncFiles), ['first.txt', 'sub/second.txt']);
  // Cover the exact crash and more than one happy-path pattern before packaging.
  const cases = [
    ['**/*.txt', {}, ['first.txt', 'sub/second.txt']],
    ['**/*.txt', {dot:true}, ['.hidden.txt', 'first.txt', 'sub/second.txt']],
    ['**/*.{txt,bin}', {}, ['first.txt','sub/raw.bin','sub/second.txt']],
    ['**/@(first|second).txt', {}, ['first.txt','sub/second.txt']],
    ['**/[fs]*.txt', {}, ['first.txt','sub/second.txt']],
    ['**/*.TXT', {nocase:true}, ['first.txt','sub/second.txt']],
    ['**/*.txt', {ignore:'sub/**'}, ['first.txt']],
    ['sub/*.bin', {}, ['sub/raw.bin']],
    ['sub/missing.*', {}, []],
    ['**/.*.txt', {}, ['.hidden.txt']],
    ['**/!(raw).bin', {}, []]
  ];
  for (const [pattern, extra, expected] of cases) {
    const opts = {cwd:input, nodir:true, ...extra};
    assert.deepEqual(normalize(glob.sync(pattern, opts)), expected.slice().sort(), 'sync: '+pattern);
    const files = await new Promise((resolve,reject) => glob(pattern, opts, (error, files) => error ? reject(error) : resolve(files)));
    assert.deepEqual(normalize(files), expected.slice().sort(), 'async: '+pattern);
  }
  const compiled = new glob.GlobSync('**/*.txt', {cwd:input, noprocess:true}).minimatch;
  const wildcard = compiled.set.flat().find(p => p && typeof p === 'object' && typeof p.test === 'function');
  assert(wildcard, 'Wildcard matcher missing');
  assert.equal(wildcard._glob, '*.txt', 'Legacy glob metadata missing');
  assert.equal(typeof wildcard[Symbol.match], 'function', 'Legacy String.match bridge missing');
  assert('example.txt'.match(wildcard));
  assert.equal('example.log'.match(wildcard), null);
  const original = process.cwd();
  try {
    process.chdir(input);
    // Preserve the original failing assertion; test inclusion separately too.
    const all = new FileList(); all.include('**/*.txt');
    assert.deepEqual(normalize(all.toArray()), ['first.txt', 'sub/second.txt'], 'FileList inclusion');
    const list = new FileList(); list.include('**/*.txt'); list.exclude('sub/**');
    assert.deepEqual(normalize(list.toArray()), ['first.txt'], 'FileList exclusion');
    const checks = [
      ['sub/*.txt', {}, ['sub/second.txt']],
      ['**/*.TXT', {nocase: true}, ['first.txt', 'sub/second.txt']],
      ['**/*.txt', {dot: true}, ['.hidden.txt', 'first.txt', 'sub/second.txt']],
      ['**/*.{txt,bin}', {}, ['first.txt', 'sub/raw.bin', 'sub/second.txt']]
    ];
    for (const [pattern, opts, expected] of checks) {
      const files = new FileList(); files.include(pattern, opts);
      assert.deepEqual(normalize(files.toArray()), expected.slice().sort(), 'FileList: ' + pattern);
    }
    // Exercise Windows pattern normalization even when this test runs on Linux.
    const windowsPattern = path.win32.normalize('**/*.txt').split(path.win32.sep).join('/');
    assert.equal(windowsPattern, '**/*.txt');
    assert.deepEqual(mm.match(['first.txt', 'sub/second.txt'], windowsPattern), ['first.txt', 'sub/second.txt']);
  } finally { process.chdir(original); }
  const left = path.join(work, 'left'), right = path.join(work, 'right');
  fs.mkdirSync(left); fs.mkdirSync(right);
  for (const dir of [left, right]) fs.writeFileSync(path.join(dir, 'same.txt'), 'same');
  fs.writeFileSync(path.join(left, 'ignore.log'), 'one');
  fs.writeFileSync(path.join(right, 'ignore.log'), 'two');
  assert.equal(dc.compareSync(left, right, { compareContent: true, includeFilter: '*.txt' }).same, true);
  assert.equal((await dc.compare(left, right, { compareContent: true, includeFilter: '*.txt' })).same, true);
  const archive = path.join(work, 'fixture.asar');
  await asar.createPackageWithOptions(input, archive, { unpack: '**/*.bin' });
  assert.equal(asar.extractFile(archive, 'first.txt').toString(), 'first');
  assert.equal(asar.extractFile(archive, 'sub/second.txt').toString(), 'second');
  assert.equal(asar.statFile(archive, 'sub/raw.bin').unpacked, true);
  assert.equal(fs.readFileSync(path.join(archive + '.unpacked', 'sub', 'raw.bin'), 'utf8'), 'unpacked fixture');
  assert.equal(typeof fromBuilder('minimatch').Minimatch, 'function');
  console.log('PASS: V3 matcher bridge, 11 sync/async glob cases, Windows filelist inclusion/exclusion, directory filters, ASAR packing/unpacking, unchanged Electron Builder.');
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; })
  .finally(() => { clearTimeout(timer); fs.rmSync(work, { recursive: true, force: true }); });
