'use strict';
const path = require('node:path');
const fs = require('node:fs');
const crypto = require('node:crypto');
const {safeUpdateURL} = require('./src/core.cjs');
const publisher = process.env.VT_UPDATE_PUBLISHER || '';
const updateURL = process.env.VT_UPDATE_URL || '';
if (updateURL && (!safeUpdateURL(updateURL) || !publisher || !(process.env.CSC_LINK || process.env.WIN_CSC_LINK))) {
  throw new Error('Automatic updates require HTTPS, an explicit signing publisher and a Windows code-signing identity.');
}
const backend = path.resolve(__dirname, '../../packaging/backend/dist/villaintrade-backend');
if (!fs.existsSync(backend)) throw new Error('Build the native Python sidecar first: python scripts/build-backend.py.');
const manifestPath=path.join(backend,'BUILD-MANIFEST.json');
if(!fs.existsSync(manifestPath))throw new Error('Native backend build manifest is missing; rebuild with scripts/build-backend.py.');
const manifest=JSON.parse(fs.readFileSync(manifestPath,'utf8'));
const windowsBuild=process.platform==='win32'||process.argv.some(value=>['--win','--windows','-w'].includes(value)||value.startsWith('--win='));
if(windowsBuild&&(!manifest.windows_compiled||manifest.platform!=='Windows'||!fs.existsSync(path.join(backend,'villaintrade-backend.exe'))))throw new Error('Windows packaging requires a Windows-compiled Python sidecar. A Linux binary cannot be installed as a Windows executable. Run the Windows CI build.');
for(const [name,digest]of Object.entries(manifest.files||{})){
  const file=path.resolve(backend,name);
  if(!file.startsWith(backend+path.sep)||!fs.existsSync(file)||crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex')!==digest)throw new Error('Backend build integrity verification failed: '+name);
}
if(windowsBuild&&fs.readFileSync(path.join(backend,'villaintrade-backend.exe')).subarray(0,2).toString()!=='MZ')throw new Error('Windows sidecar is not a native PE executable.');
module.exports = {
  appId: 'com.villaintrade.desktop', productName: 'VILLAINTRADE',
  artifactName: 'VILLAINTRADE-Setup.${ext}',
  directories: {output: 'dist', buildResources: '../../assets/branding'},
  files: ['src/**/*', 'package.json'], asar: true,
  extraResources: [{from: backend, to: 'backend'}, {from: '../../assets/branding/app-icon.png', to: 'app-icon.png'}],
  extraMetadata: {villaintradeRelease: {updateURL, publisher, signatureRequired: true}},
  win: {target: ['nsis'], icon: '../../assets/branding/app-icon.ico', verifyUpdateCodeSignature: true,
    ...(publisher ? {publisherName: [publisher]} : {})},
  nsis: {oneClick: false, allowToChangeInstallationDirectory: true, perMachine: false,
    createDesktopShortcut: true, createStartMenuShortcut: true, deleteAppDataOnUninstall: false,
    runAfterFinish: true, installerIcon: '../../assets/branding/app-icon.ico',
    uninstallerIcon: '../../assets/branding/app-icon.ico', include: 'resources/installer.nsh'},
  linux: {target: ['dir'], icon: '../../assets/branding/app-icon.png', category: 'Finance'},
  publish: updateURL ? [{provider: 'generic', url: updateURL}] : null
};
