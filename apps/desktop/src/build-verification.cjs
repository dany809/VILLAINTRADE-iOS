'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
function digest(file){return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');}
function contained(root,name){const file=path.resolve(root,name);if(typeof name!=='string'||path.isAbsolute(name)||!file.startsWith(path.resolve(root)+path.sep))throw new Error('Backend manifest contains an invalid path.');return file;}
function verifyBackendManifest({manifest,backend,sourceRoot,windowsBuild}){
  if(!manifest||typeof manifest!=='object'||manifest.source_unchanged_during_build!==true)throw new Error('Native backend build was not verified against unchanged sources. Rebuild it.');
  const identity=manifest.build_identity;
  if(!identity||!['build_id','source_commit','source_tree_sha256','application_version'].every(key=>typeof identity[key]==='string'&&identity[key].length>0)||!/^[a-f0-9]{64}$/.test(identity.source_tree_sha256))throw new Error('Native backend build identity is missing or invalid. Rebuild the current sources.');
  if(windowsBuild&&(!manifest.windows_compiled||manifest.platform!=='Windows'||!fs.existsSync(path.join(backend,'villaintrade-backend.exe'))))throw new Error('Windows packaging requires a Windows-compiled Python sidecar. Run the Windows CI build.');
  for(const [mapping,root,label] of [[manifest.files,backend,'payload'],[manifest.source_inputs,sourceRoot,'source']]){
    if(!mapping||typeof mapping!=='object'||Array.isArray(mapping)||!Object.keys(mapping).length)throw new Error('Backend '+label+' manifest is empty. Rebuild it.');
    for(const [name,expected]of Object.entries(mapping)){
      const file=contained(root,name);
      if(!/^[a-f0-9]{64}$/.test(expected)||!fs.existsSync(file)||!fs.statSync(file).isFile()||digest(file)!==expected)throw new Error('Backend '+label+' integrity verification failed: '+name+'. Rebuild the backend from the current sources.');
    }
  }
  if(windowsBuild&&fs.readFileSync(path.join(backend,'villaintrade-backend.exe')).subarray(0,2).toString()!=='MZ')throw new Error('Windows sidecar is not a native PE executable.');
  return identity;
}
module.exports={verifyBackendManifest};
