/* V11 planets restored. Dedicated canvas is UI-only; accessible agent controls are separate HTML. */
(()=>{'use strict';
const stage=document.getElementById('const-stage'), canvas=document.getElementById('v11-agent-canvas');
if(!stage||!canvas)return;
const g=canvas.getContext('2d',{alpha:true});if(!g)return;
const TAU=Math.PI*2, PI=Math.PI, colors=['255,108,76','255,181,115','212,172,255','255,89,132','129,181,255','146,230,198'], hex=['#ff6c4c','#ffb573','#d4acff','#ff5984','#81b5ff','#92e6c6'];
let W=1,H=1,dpr=1,time=0,last=0,visible=false,reduced=matchMedia('(prefers-reduced-motion:reduce)').matches,paused=false,selection=0,dirty=true,rects=[];
function circle(x,y,r,fill){if(r<=0)return;g.beginPath();g.arc(x,y,r,0,TAU);g.fillStyle=fill;g.fill()}
function glow(x,y,r,c,power=1){let z=g.createRadialGradient(x,y,0,x,y,r);z.addColorStop(0,`rgba(${c},${.33*power})`);z.addColorStop(.19,`rgba(${c},${.17*power})`);z.addColorStop(.52,`rgba(${c},${.055*power})`);z.addColorStop(1,`rgba(${c},0)`);g.fillStyle=z;g.fillRect(x-r,y-r,2*r,2*r)}
function world(x,y,R,idx,selected){if(R<10)return;const tone=colors[idx],gl=selected?1.4:.85;glow(x,y,R*2.6,tone,gl);g.save();g.translate(x,y);const orbitTilt=-.28;
for(let k=0;k<3;k++){g.beginPath();g.ellipse(0,0,R*(1.30+k*.19),R*(.34+k*.05),orbitTilt+k*.2,PI,TAU);g.strokeStyle=`rgba(${tone},${.2+k*.12})`;g.lineWidth=k?1:2;g.stroke()}
let grd=g.createRadialGradient(-R*.40,-R*.46,R*.045,0,0,R*1.05),base=['#96333b','#995126','#57466b','#9f315a','#294b83','#2d7362'][idx];grd.addColorStop(0,'#fff7e5');grd.addColorStop(.16,hex[idx]);grd.addColorStop(.4,base);grd.addColorStop(.74,'#181020');grd.addColorStop(1,'#040408');circle(0,0,R,grd);
g.save();g.beginPath();g.arc(0,0,R-.6,0,TAU);g.clip();for(let k=0;k<55;k++){let latitude=-R+k*R*2/55,lr=Math.sqrt(Math.max(0,R*R-latitude*latitude)),warp=Math.sin(k*.61+idx*1.4+time*.045)*R*.11;g.beginPath();g.ellipse(warp,latitude,lr,Math.max(.7,R*.025*(1+Math.sin(k*.5))),Math.sin(idx+k*.3)*.17,0,TAU);g.strokeStyle=k%6===0?'rgba(255,244,215,.22)':`rgba(${tone},${.032+Math.sin(k)**2*.035})`;g.lineWidth=k%6===0?2:.7;g.stroke()}
for(let k=0;k<18;k++){let ang=k*2.3999+idx*2.4,rr=R*Math.sqrt((k+.5)/19)*.83,px=Math.cos(ang)*rr,py=Math.sin(ang)*rr,rs=R*(.006+(k%5)*.0035);g.beginPath();g.arc(px,py,rs,0,TAU);g.strokeStyle=`rgba(255,220,176,${.08+(k%3)*.07})`;g.lineWidth=.7;g.stroke()}g.restore();
g.save();g.rotate(orbitTilt);g.beginPath();g.ellipse(0,0,R*1.31,R*.34,0,0,PI);g.strokeStyle=`rgba(${tone},${selected?.9:.60})`;g.lineWidth=selected?2.1:1.3;g.shadowBlur=selected?13:6;g.shadowColor=hex[idx];g.stroke();g.restore();
g.beginPath();g.arc(0,0,R*1.12,time*.24,time*.24+PI*.9);g.strokeStyle=`rgba(${tone},${selected?.62:.22})`;g.lineWidth=1;g.stroke();if(selected){g.beginPath();g.setLineDash([4,9]);g.arc(0,0,R*1.54,time*.13,time*.13+PI*1.62);g.strokeStyle=`rgba(${tone},.64)`;g.lineWidth=.8;g.stroke();g.setLineDash([]);circle(R*1.51,0,1.8,'#fff0dc')}g.restore()}
function measure(){const box=stage.getBoundingClientRect();W=box.width;H=box.height;const device=window.devicePixelRatio||1;dpr=Math.min(2,device);let w=Math.max(1,Math.round(W*dpr)),h=Math.max(1,Math.round(H*dpr));if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}rects=[...stage.querySelectorAll('.node')].map(n=>{let r=n.getBoundingClientRect();return{x:r.left-box.left+r.width*.5,y:r.top-box.top+r.height*.30,r:Math.min(73,r.width*.35)}});dirty=false}
const observer=new IntersectionObserver(es=>{visible=es[0].isIntersecting;dirty=true},{rootMargin:'240px'});observer.observe(stage);
new ResizeObserver(()=>dirty=true).observe(stage);window.addEventListener('resize',()=>dirty=true,{passive:true});
window.addEventListener('scroll',()=>dirty=true,{passive:true});
const buttons=[...stage.querySelectorAll('.node')];buttons.forEach((b,i)=>b.addEventListener('click',()=>{selection=i}));
function frame(now){requestAnimationFrame(frame);if(!visible||document.hidden)return;let dt=last?Math.min(.05,(now-last)/1000):0;last=now;if(dirty)measure();const active=stage.querySelector('.node.selected');if(active)selection=Number(active.dataset.agent)||0;if(!reduced&&document.getElementById('motion')?.getAttribute('aria-pressed')!=='true')time+=dt;g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,W,H);for(let i=0;i<rects.length;i++){let p=rects[i];world(p.x,p.y,p.r,i,i===selection)}if(!stage.classList.contains('v11-agents-ready'))stage.classList.add('v11-agents-ready')}
requestAnimationFrame(frame);
window.VT_V11_AGENTS={mode:'Original V11 procedural worlds',count:6,ready:()=>stage.classList.contains('v11-agents-ready')};
})();
