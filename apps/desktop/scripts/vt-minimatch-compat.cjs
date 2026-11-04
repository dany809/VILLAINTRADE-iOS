'use strict';
// VT_DESKTOP_MINIMATCH_COMPAT_V3. Build-time adapter; does not change minimatch code.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..');
const lock = JSON.parse(fs.readFileSync(path.join(root, 'package-lock.json'), 'utf8').replace(/^\uFEFF/, ''));
const expected = new Map([
  ['@electron/asar', '3.4.1'], ['dir-compare', '4.2.0'],
  ['filelist', '1.0.6'], ['glob', '7.2.3']
]);
const marker = '/* VT_MINIMATCH_IMPORT_ADAPTER_V1 */';
const importRE = /\brequire\(\s*(['"])minimatch\1\s*\)/g;
// Legacy users call require('minimatch') directly. Modern users use named exports.
// All matching still runs in the real patched minimatch package.
const adapted = `${marker}((m) => { if (typeof m === 'function') return m; if (typeof m.minimatch !== 'function') throw new Error('Unsupported minimatch exports'); const f = (...args) => m.minimatch(...args); return Object.assign(f, m.minimatch, m); })(require('minimatch'))`;
function wrapLegacyGlobMinimatch(m) {
  if (typeof m.minimatch !== 'function' || typeof m.Minimatch !== 'function') {
    throw new Error('Unsupported minimatch exports; refusing to alter glob');
  }
  class GlobCompatibleMinimatch extends m.Minimatch {
    parse(pattern) {
      const part = super.parse(pattern);
      if (part && typeof part === 'object' && !(part instanceof RegExp)) {
        if (typeof part.test !== 'function' || typeof part.testUnchecked !== 'function') {
          throw new Error('Unknown minimatch path-portion type');
        }
        // glob 7 reads _glob and calls String.match. minimatch 11 returns
        // Matcher objects instead of RegExp objects. Keep its actual matcher
        // and add only those two legacy interface properties.
        if (part._glob !== undefined && part._glob !== pattern) {
          throw new Error('Unexpected matcher pattern metadata');
        }
        if (part._glob === undefined) {
          Object.defineProperty(part, '_glob', { value: pattern, configurable: true });
        }
        if (part[Symbol.match] === undefined) {
          Object.defineProperty(part, Symbol.match, {
            configurable: true,
            value(input) {
              const text = String(input);
              if (!this.test(text)) return null;
              const result = [text];
              result.index = 0;
              result.input = text;
              return result;
            }
          });
        }
      }
      return part;
    }
    // Keep glob 7's row-to-globSet correspondence (notably nonull).
    // Matching and bounds still come from patched minimatch, not a regex rewrite.
    mergeRows() {}
  }
  const f = (...args) => m.minimatch(...args);
  return Object.assign(f, m.minimatch, m, { Minimatch: GlobCompatibleMinimatch });
}
const globMarker = '/* VT_GLOB_MATCHER_ADAPTER_V2 */';
const globAdapted = `${globMarker}(${wrapLegacyGlobMinimatch.toString()})(require('minimatch'))`;
// Filelist normalizes patterns with Windows backslashes but normalizes
// candidate filenames to forward slashes. Modern minimatch treats a pattern
// backslash as an escape. Normalize BOTH sides to the same separator here.
// This patch is confined to filelist's existing globSync path conversion.
function fixFilelistPaths(source) {
  const old = 'pat = path.normalize(pat);';
  const replacement = "pat = path.normalize(pat).split(path.sep).join('/'); /* VT_FILELIST_PATHS_V3 */";
  if (source.includes('VT_FILELIST_PATHS_V3')) {
    assert.equal(source.split(replacement).length - 1, 1, 'Filelist path repair differs');
    assert.equal(source.split(old).length - 1, 0, 'Partially repaired filelist');
    return source;
  }
  assert.equal(source.split(old).length - 1, 1, 'Unknown filelist path normalization');
  return source.replace(old, replacement);
}

const changes = [];
const found = new Set();
let verified = 0;
for (const [relative, pkg] of Object.entries(lock.packages || {})) {
  const name = relative.split('node_modules/').pop();
  if (name === 'minimatch') {
    assert.equal(pkg.version, '11.0.1', 'An unpatched minimatch remains in the lockfile: ' + relative);
    const installed = path.join(root, relative, 'package.json');
    if (fs.existsSync(installed)) {
      assert.equal(JSON.parse(fs.readFileSync(installed, 'utf8')).version, '11.0.1');
      verified++;
    }
  }
  if (!expected.has(name)) continue;
  assert.equal(pkg.version, expected.get(name), 'Consumer changed; review the adapter before modifying ' + name);
  const dir = path.resolve(root, relative);
  assert(dir.startsWith(root + path.sep), 'Invalid lockfile path');
  assert(!fs.lstatSync(dir).isSymbolicLink(), 'Linked dependency not modified');
  const actual = JSON.parse(fs.readFileSync(path.join(dir, 'package.json'), 'utf8'));
  assert.equal(actual.name, name); assert.equal(actual.version, pkg.version);
  const selectedAdapter = name === 'glob' ? globAdapted : adapted;
  const selectedMarker = name === 'glob' ? globMarker : marker;
  let imports = 0;
  function visit(folder) {
    for (const entry of fs.readdirSync(folder, { withFileTypes: true })) {
      if (entry.isSymbolicLink() || entry.name === 'node_modules') continue;
      const file = path.join(folder, entry.name);
      if (entry.isDirectory()) visit(file);
      else if (entry.isFile() && /\.(?:js|cjs)$/.test(entry.name)) {
        const original = fs.readFileSync(file, 'utf8');
        const text = name === 'filelist' && file === path.join(dir, 'index.js')
          ? fixFilelistPaths(original) : original;
        const matches = [...text.matchAll(importRE)];
        if (!matches.length) continue;
        if (text.includes(selectedMarker)) {
          assert.equal(text.split(selectedAdapter).length - 1, matches.length, 'Partial or altered adapter: ' + file);
          if (text !== original) {
            new vm.Script(text, { filename: file });
            changes.push([file, text]);
          }
          imports += matches.length; continue;
        }
        assert(!text.includes('VT_GLOB_MATCHER_ADAPTER_') && !text.includes(marker), 'Old/partial adapter remains; run a clean npm ci: ' + file);
        const output = text.replace(importRE, () => selectedAdapter);
        new vm.Script(output, { filename: file });
        changes.push([file, output]); imports += matches.length;
      }
    }
  }
  visit(dir);
  assert(imports > 0, 'Expected minimatch imports not found in ' + name);
  found.add(name);
}
assert(verified > 0, 'Patched minimatch is not installed');
for (const name of expected.keys()) assert(found.has(name), 'Expected dependency missing: ' + name);
// Complete all structure and syntax checks before writing any consumer file.
for (const [file, text] of changes) fs.writeFileSync(file, text, 'utf8');
console.log(`Desktop V3 compatibility (including Windows filelist paths): ${changes.length} files updated; ${verified} installed patched copies verified.`);
