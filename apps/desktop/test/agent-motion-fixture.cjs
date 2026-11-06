/* Shared browser/installed-Electron acceptance for the real V11 canvas.
   This fixture changes presentation preferences only; it sends no backend commands. */
'use strict';
const assert=require('node:assert/strict');

async function agentMotionFixture(page){
 const motion=page.locator('#motion'),canvas=page.locator('#v11-agent-canvas');
 const original={paused:await motion.getAttribute('aria-pressed'),
  selected:await page.locator('#const-stage .node.selected').getAttribute('data-agent'),
  reduced:await page.evaluate(()=>matchMedia('(prefers-reduced-motion:reduce)').matches)};
 const counter=await page.evaluateHandle(()=>{
  const context=document.getElementById('v11-agent-canvas').getContext('2d');
  const state={context,descriptor:Object.getOwnPropertyDescriptor(context,'clearRect'),original:context.clearRect,paints:0,start:0};
  Object.defineProperty(context,'clearRect',{configurable:true,writable:true,value:function(...args){state.paints++;return state.original.apply(this,args);}});
  return state;
 });
 const checks=[];
 async function settle(){
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  await page.waitForTimeout(100);
 }
 async function checkpoint(){await counter.evaluate(state=>state.start=state.paints);}
 async function expectIdle(label){
  await settle();await checkpoint();const pixels=await canvas.evaluate(element=>element.toDataURL());
  await page.waitForTimeout(600);
  assert.equal(await counter.evaluate(state=>state.paints-state.start),0,label+' must not repaint a static scene');
  assert.equal(await canvas.evaluate(element=>element.toDataURL()),pixels,label+' must preserve the frozen world pixels');
 }
 async function selectOther(){
  const current=Number(await page.locator('#const-stage .node.selected').getAttribute('data-agent'));
  await checkpoint();const pixels=await canvas.evaluate(element=>element.toDataURL());
  const next=(current+1)%6;
  await page.locator('#const-stage .node[data-agent="'+next+'"]').click();
  await page.waitForFunction(state=>state.paints>state.start,counter);
  assert.equal(await page.locator('#const-stage .node.selected').getAttribute('data-agent'),String(next));
  assert.notEqual(await canvas.evaluate(element=>element.toDataURL()),pixels,'Selecting a different specialist must update the paused highlight');
 }
 try{
  await page.emulateMedia({reducedMotion:'no-preference'});
  if(await motion.getAttribute('aria-pressed')!=='true')await motion.click();
  await expectIdle('User-paused V11 animation');
  checks.push('Real V11 canvas stops steady repaint work when the user pauses animation');
  await selectOther();await expectIdle('New specialist selected while paused');
  checks.push('Selecting a specialist repaints the paused worlds correctly and then returns to idle');
  await checkpoint();await motion.click();
  await page.waitForFunction(state=>state.paints>state.start+1,counter);
  await page.emulateMedia({reducedMotion:'reduce'});
  assert.equal(await page.evaluate(()=>matchMedia('(prefers-reduced-motion:reduce)').matches),true);
  await expectIdle('Dynamically enabled OS reduced motion');
  await selectOther();await expectIdle('New specialist selected with reduced motion');
  checks.push('OS reduced motion takes effect while the actual canvas is running, retaining specialist selection');
 }finally{
  try{
   if(!page.isClosed()){
    if(original.selected!==null)await page.locator('#const-stage .node[data-agent="'+original.selected+'"]').click();
    if(await motion.getAttribute('aria-pressed')!==original.paused)await motion.click();
    // Restore the caller's effective preference; no OS setting is changed.
    await page.emulateMedia({reducedMotion:original.reduced?'reduce':'no-preference'});
    await settle();
   }
  }finally{
   await counter.evaluate(state=>{if(state.descriptor)Object.defineProperty(state.context,'clearRect',state.descriptor);else delete state.context.clearRect;}).catch(error=>{if(!page.isClosed())throw error;});
   await counter.dispose();
  }
 }
 return checks;
}
module.exports={agentMotionFixture};
