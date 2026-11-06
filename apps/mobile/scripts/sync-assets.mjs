import {copyFile,mkdir,access} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../../..');
const dest=path.resolve(root,'apps/mobile/public');
await mkdir(path.join(dest,'vendor'),{recursive:true});
await copyFile(path.join(root,'public/assets/plotly-vt.bundle.min.js'),path.join(dest,'vendor/plotly.min.js'));
await mkdir(path.join(dest,'icons'),{recursive:true});
for(const name of ['app-icon.png','app-icon-192.png','app-icon-512.png']){
 const source=path.join(root,'assets/branding',name);
 try{await access(source);await copyFile(source,path.join(dest,'icons',name));}catch{console.warn('Branding asset unavailable at build time:',name);}
}

// One canonical scene shared with desktop; fail the build if missing.
await mkdir(path.join(dest,'cinematic'),{recursive:true});
await copyFile(path.join(root,'public/assets/cinematic/penthouse-dusk.webp'),path.join(dest,'cinematic/penthouse-dusk.webp'));
