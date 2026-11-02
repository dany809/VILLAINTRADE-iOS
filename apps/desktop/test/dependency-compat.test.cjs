/* Exercise the actual locked build-library graph, never market/provider data. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {spawnSync}=require('node:child_process');
const path=require('node:path');
test('patched minimatch retains real glob, filelist, directory and ASAR behavior',()=>{
 const result=spawnSync(process.execPath,[path.resolve(__dirname,'../scripts/vt-minimatch-smoke.cjs')],{cwd:path.resolve(__dirname,'..'),encoding:'utf8',timeout:65000});
 assert.ifError(result.error);
 assert.equal(result.status,0,result.stdout+'\n'+result.stderr);
 assert.match(result.stdout,/PASS: V3 matcher bridge/);
});
