/* Actual presentation helpers with isolated labels; never a product control. */
'use strict';
const assert=require('node:assert/strict');
async function iconReuseFixture(page,snapshot){
 const result=await page.evaluate(snapshot=>{
  const button=document.createElement('button');button.type='button';button.textContent='Engineering icon →';document.body.append(button);
  const original=document.createTreeWalker;let walks=0;
  document.createTreeWalker=function(root,...rest){if(root===button)walks++;return original.call(this,root,...rest);};
  try{
   VT_CINEMATIC.render(snapshot);const initial={walks,glyphs:button.querySelectorAll('svg.inline-glyph').length};walks=0;
   for(let i=0;i<20;i++)VT_CINEMATIC.render(snapshot);
   const unchanged={walks,glyphs:button.querySelectorAll('svg.inline-glyph').length};
   button.textContent='Engineering icon →';VT_CINEMATIC.render(snapshot);
   const replaced={walks,glyphs:button.querySelectorAll('svg.inline-glyph').length};
   button.textContent='Changed engineering icon ↗';VT_CINEMATIC.render(snapshot);
   const changed={walks,glyphs:button.querySelectorAll('svg.inline-glyph').length,text:button.textContent};
   return {initial,unchanged,replaced,changed};
  }finally{document.createTreeWalker=original;button.remove();}
 },snapshot);
 assert.deepEqual(result.initial,{walks:1,glyphs:1});
 assert.deepEqual(result.unchanged,{walks:0,glyphs:1});
 assert.deepEqual(result.replaced,{walks:1,glyphs:1});
 assert.deepEqual(result.changed,{walks:2,glyphs:1,text:'Changed engineering icon ↗'});
 return ['Unchanged icon labels avoid repeated text-tree walks; replaced and changed labels still receive one real SVG icon'];
}
module.exports={iconReuseFixture};
