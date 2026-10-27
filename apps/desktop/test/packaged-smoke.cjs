/* Actual packaged Linux desktop + frozen backend; no developer data-directory bypass. */
const {_electron:electron}=require('playwright-core');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),net=require('node:net');
async function run(){
 const root=path.resolve(__dirname,'../../..'),temporary=fs.mkdtempSync(path.join(os.tmpdir(),'vt-packed-'));
 const listener=net.createServer();await new Promise(r=>listener.listen(0,'127.0.0.1',r));const port=listener.address().port;await new Promise(r=>listener.close(r));
 let app;const checks=[];
 try{
  app=await electron.launch({executablePath:path.resolve(__dirname,'../dist/linux-unpacked/villaintrade-desktop'),args:['--no-sandbox','--user-data-dir='+path.join(temporary,'profile')],timeout:90000,env:{...process.env,VT_AI_PROVIDER:'ollama',VT_AI_MODEL:'',VT_AI_API_KEY:'',GROQ_API_KEY:'',VT_ENABLE_LIVE_EXECUTION:'false',VT_RESEARCH30_DB_PATH:path.join(temporary,'missing-study.sqlite')}});
  const isPackaged=await app.evaluate(({app})=>app.isPackaged);if(!isPackaged)throw new Error('Expected actual packaged Electron');checks.push('Actual packaged Electron executable launched with production packaged resource paths');
  let settings;for(let i=0;i<100;i++){settings=app.windows().find(p=>p.url().endsWith('/settings.html'));if(settings)break;await new Promise(r=>setTimeout(r,100));}if(!settings)throw new Error('First-run native settings missing');
  await settings.locator('#new-data').click();await settings.locator('#port').fill(String(port));await settings.locator('#save').click();await settings.locator('#start').click();
  let workspace;for(let i=0;i<300;i++){workspace=app.windows().find(p=>p.url()==='http://127.0.0.1:'+port+'/');if(workspace)break;await new Promise(r=>setTimeout(r,100));}if(!workspace)throw new Error('Frozen backend workspace failed to load');checks.push('Native first-run controls choose private workspace and automatically start bundled executable');
  const health=await (await fetch('http://127.0.0.1:'+port+'/api/final/health')).json();if(health.version!=='20.0.0'||health.live_execution_enabled!==false||!health.instance_id)throw new Error('Unexpected frozen runtime health');checks.push('Bundled frozen backend20.0 responds with verified native identity and live execution disabled');
  await workspace.locator('#auth-dialog').waitFor({state:'visible'});checks.push('Preserved desktop interface renders its actual backend authentication state');
  if(fs.existsSync(path.join(temporary,'missing-study.sqlite')))throw new Error('Replacement study created');checks.push('Actual frozen build does not create or reset unavailable original Research30');
  await app.close();app=null;let stopped=false;for(let i=0;i<50;i++){try{await fetch('http://127.0.0.1:'+port+'/api/final/health',{signal:AbortSignal.timeout(250)});}catch{stopped=true;break;}await new Promise(r=>setTimeout(r,100));}if(!stopped)throw new Error('Frozen backend survived packaged app quit');checks.push('Quitting packaged native application gracefully stops its frozen backend');
  const report={type:'Actual Linux packaged Electron + bundled PyInstaller executable',passed:checks.length,checks,windows_verified:false,ios_verified:false,real_transactions:0,original_user_data_accessed:false,headless_test_no_sandbox:true};fs.writeFileSync(path.join(root,'docs/PACKAGED_DESKTOP_SMOKE.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));
 }finally{if(app)await app.close();fs.rmSync(temporary,{recursive:true,force:true});}
}
run().catch(e=>{console.error(e.stack);process.exitCode=1;});
