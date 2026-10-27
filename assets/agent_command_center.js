/* VILLAINTRADE / STAGE 17 — SIX INDEPENDENT 3D STAR SCULPTURES.
   Each star is a real rotating 3D faceted mesh, software-projected to a 2D canvas.
   No WebGL dependency, no remote assets, no trading calls, no mock market data.
   Motion is decorative; the agent status is rendered exclusively by /agents.
*/
(()=>{
'use strict';
const names=['Alpha','Bravo','Charlie','Delta','Echo','Foxtrot'];
const colors={Alpha:[81,220,227],Bravo:[239,186,114],Charlie:[181,154,255],Delta:[117,156,255],Echo:[105,227,184],Foxtrot:[239,135,158]};
const reduced=window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const state={active:false,frames:0,canvases:[],lastDraw:0,renderer:'faceted-mesh-3d',initialized:false};
window.villaintrade3D=state;
const vec=(x,y,z)=>[x,y,z];
const subtract=(a,b)=>vec(a[0]-b[0],a[1]-b[1],a[2]-b[2]);
const cross=(a,b)=>vec(a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]);
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const normalize=a=>{let n=Math.hypot(...a)||1;return a.map(v=>v/n)};
const normal=(a,b,c)=>normalize(cross(subtract(b,a),subtract(c,a)));
const points=[];
// Ten alternating star outline vertices, and two raised centers; proper 3D volume.
for(let i=0;i<10;i++){
    const angle=-Math.PI/2+i*Math.PI/5;
    const radius=i%2===0?1.02:.44;
    points.push(vec(Math.cos(angle)*radius,Math.sin(angle)*radius,0));
}
const facets=[];
const front=vec(0,0,.36),back=vec(0,0,-.26);
for(let i=0;i<10;i++){
    const next=(i+1)%10;
    const p=points[i],q=points[next];
    facets.push({vertices:[front,p.map((v,k)=>k===2?.13:v),q.map((v,k)=>k===2?.13:v)],layer:'front',index:i});
    facets.push({vertices:[back,q.map((v,k)=>k===2?-.15:v),p.map((v,k)=>k===2?-.15:v)],layer:'back',index:i});
    const a=vec(p[0],p[1],.13),b=vec(q[0],q[1],.13),c=vec(q[0],q[1],-.15),d=vec(p[0],p[1],-.15);
    facets.push({vertices:[a,b,c],layer:'rim',index:i});
    facets.push({vertices:[a,c,d],layer:'rim',index:i});
}
function transform(p,t,seed){
    const rx=-.20+Math.sin(t*.29+seed)*.11;
    const ry=(reduced?.35:t*.55+seed*.39);
    const rz=reduced?-.06:Math.sin(t*.16+seed)*.07;
    let [x,y,z]=p;
    let X=x*Math.cos(ry)+z*Math.sin(ry),Z=-x*Math.sin(ry)+z*Math.cos(ry);
    let Y=y*Math.cos(rx)-Z*Math.sin(rx);Z=y*Math.sin(rx)+Z*Math.cos(rx);
    x=X*Math.cos(rz)-Y*Math.sin(rz);y=X*Math.sin(rz)+Y*Math.cos(rz);
    return [x,y,Z];
}
function faceColor(base,n,layer,i){
    const light=normalize([-0.54,0.72,1.0]);
    const diffuse=Math.max(0,dot(n,light));
    const brightness=layer==='back'?.22:layer==='rim'?.35:.48;
    const specular=Math.pow(diffuse,6)*.42;
    const factor=Math.max(.22,Math.min(1.35,brightness+diffuse*.72+specular+(i%2?.015:-.015)));
    return base.map(c=>Math.max(0,Math.min(255,Math.round(c*factor))));
}
function render(canvas,index,t){
    const ctx=canvas.getContext('2d',{alpha:true}); if(!ctx)return;
    const rect=canvas.getBoundingClientRect();
    // Cap DPR and pixel dimensions: six panels stay fast on laptops and phones.
    const dpr=Math.min(1.75,window.devicePixelRatio||1),w=Math.min(700,Math.max(1,Math.round(rect.width*dpr))),h=Math.min(500,Math.max(1,Math.round(rect.height*dpr)));
    if(canvas.width!==w ||canvas.height!==h){canvas.width=w;canvas.height=h;}
    const scale=Math.min(w*.26,h*.41),ox=w*.5,oy=h*.49;
    ctx.clearRect(0,0,w,h);
    const col=colors[names[index]],shadow=`rgba(${col[0]},${col[1]},${col[2]},0.24)`;
    // Single hand-painted atmospheric halo, not a space/orbit scene.
    const halo=ctx.createRadialGradient(ox,oy,scale*.1,ox,oy,scale*1.45);
    halo.addColorStop(0,`rgba(${col.join(',')},0.21)`);halo.addColorStop(.54,`rgba(${col.join(',')},0.07)`);halo.addColorStop(1,'rgba(0,0,0,0)');
    ctx.fillStyle=halo;ctx.beginPath();ctx.arc(ox,oy,scale*1.5,0,Math.PI*2);ctx.fill();
    const projected=facets.map(face=>{
        const vertices=face.vertices.map(p=>transform(p,t,index));
        const n=normal(...vertices);
        const polygon=vertices.map(v=>{
            const persp=3.8/(3.8-v[2]*.27);
            return [ox+v[0]*scale*persp,oy+v[1]*scale*persp];
        });
        return {...face,n,polygon,depth:vertices.reduce((a,v)=>a+v[2],0)/3};
    }).sort((a,b)=>a.depth-b.depth);
    ctx.save();ctx.shadowBlur=scale*.22;ctx.shadowColor=shadow;
    for(const face of projected){
        const rgb=faceColor(col,face.n,face.layer,face.index);
        ctx.beginPath();face.polygon.forEach((p,i)=>i?ctx.lineTo(...p):ctx.moveTo(...p));ctx.closePath();
        ctx.fillStyle=`rgb(${rgb.join(',')})`;ctx.fill();
        ctx.shadowBlur=0;ctx.strokeStyle=`rgba(255,255,255,${face.layer==='front'?.19:.05})`;ctx.lineWidth=Math.max(.6,dpr*.65);ctx.stroke();
    }
    // Raised core glints, enamel-like shine; no artificial data encoding.
    const reflection=transform([-.19,.18,.36],t,index);
    const grd=ctx.createRadialGradient(ox+reflection[0]*scale,oy+reflection[1]*scale,0,ox+reflection[0]*scale,oy+reflection[1]*scale,scale*.43);
    grd.addColorStop(0,'rgba(255,255,255,.22)');grd.addColorStop(1,'rgba(255,255,255,0)');
    ctx.globalCompositeOperation='screen';ctx.fillStyle=grd;ctx.beginPath();ctx.arc(ox,oy,scale*1.06,0,Math.PI*2);ctx.fill();
    ctx.restore();
}
function loop(ms){
    requestAnimationFrame(loop);
    if(document.hidden || !document.getElementById('page-agents')?.classList.contains('active')) return;
    if(ms-state.lastDraw<(reduced?180:40))return;
    state.lastDraw=ms;state.frames++;
    const canvases=document.querySelectorAll('#agentGrid canvas[data-star-agent]');
    if(canvases.length!==6)return;
    state.initialized=true;
    canvases.forEach((canvas,index)=>{
        try{render(canvas,index,ms/1000)}catch(err){
          if(!canvas.dataset.renderError){console.warn('Star renderer fallback:',String(err));canvas.dataset.renderError='1';}
        }
    });
}
// The six cards are generated by renderAgents(); wait for that authenticated response.
requestAnimationFrame(loop);
})();