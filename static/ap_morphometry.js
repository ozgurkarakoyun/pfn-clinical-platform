"use strict";
(() => {
const add = (p,v,t) => [p[0]+v[0]*t,p[1]+v[1]*t];
const sub = (a,b) => [a[0]-b[0],a[1]-b[1]];
const cross = (a,b) => a[0]*b[1]-a[1]*b[0];
const length = p => Math.hypot(...p);
function geometry(points,w,h,spacing) {
  const [H,N,P,D,S] = ['head_center','neck_distal','shaft_proximal','shaft_distal','head_superior'].map(k=>points[k]);
  const inImage = p => Array.isArray(p) && p.length===2 && p.every(Number.isFinite) &&
    p[0]>=0 && p[0]<w && p[1]>=0 && p[1]<h;
  if (![H,P,D].every(inImage)) return null;
  const v=sub(D,P), axis=length(v);
  if(axis<1) return null;
  const c=spacing?.length===2 && spacing.every(n=>Number.isFinite(n)&&n>0) ? spacing:null;
  const [sx,sy]=c??[1,1], ax=sx*sx, ay=sy*sy;
  const fromP=sub(H,P);
  const projection=(fromP[0]*v[0]*ax+fromP[1]*v[1]*ay)/(v[0]*v[0]*ax+v[1]*v[1]*ay);
  const foot=add(P,v,projection), usableFoot=inImage(foot);
  let joint=null, along=null;
  if(inImage(N)) {
    const u=sub(N,H), d=length(u), det=cross(u,v), delta=sub(P,H);
    if(d>=1 && Math.abs(det)/(d*axis)>=0.0871557427) {
      const t=cross(delta,v)/det, s=cross(delta,u)/det, candidate=add(H,u,t);
      if(t>=1-1e-8 && t<=6 && s<=1e-8 && s>=-8 && inImage(candidate)) {
        joint=candidate;along=s;
      }
    }
  }
  // Extend proximally to the superior head landmark's level, or its projection
  // along the shaft for very oblique images. Clip only the visual shaft line.
  const superior=inImage(S)?S:H, delta=sub(superior,P);
  const atTop=Math.abs(v[1])/axis>=0.3 ? delta[1]/v[1] : (delta[0]*v[0]+delta[1]*v[1])/(axis*axis);
  let start=Math.min(0,atTop,along??0,usableFoot?projection:0), end=Math.max(1,usableFoot?projection:1);
  for (let i=0;i<2;i++) {
    if(Math.abs(v[i])<1e-8) continue;
    const a=-P[i]/v[i], b=([w,h][i]-1-P[i])/v[i];
    start=Math.max(start,Math.min(a,b));end=Math.min(end,Math.max(a,b));
  }
  const physical=(a,b)=>Math.hypot((a[0]-b[0])*sx,(a[1]-b[1])*sy);
  return {head:H,start:add(P,v,start),end:add(P,v,end),joint,foot:usableFoot?foot:null,
    offset:c && usableFoot?physical(H,foot):null,neck:c && joint?physical(H,joint):null};
}
function draw(ctx,points,w,h,scale,zoom,spacing) {
  const g=geometry(points,w,h,spacing);
  if(!g) return;
  const unit=1/zoom;
  ctx.save();
  function line(a,b,color,dashed=false) {
    ctx.beginPath();ctx.moveTo(a[0]*scale,a[1]*scale);ctx.lineTo(b[0]*scale,b[1]*scale);
    ctx.strokeStyle=color;ctx.lineWidth=2*unit;
    ctx.setLineDash(dashed?[5*unit,4*unit]:[]);ctx.stroke();ctx.setLineDash([]);
  }
  function label(a,b,name,mm,color,dy) {
    ctx.font=`600 ${13*unit}px sans-serif`;
    const text=name+(Number.isFinite(mm)?` ${mm.toFixed(1)} mm`:"");
    const x=Math.max(4*unit,Math.min((a[0]+b[0])*0.5*scale,w*scale-ctx.measureText(text).width-4*unit));
    const y=Math.max(15*unit,Math.min((a[1]+b[1])*0.5*scale+dy*unit,h*scale-4*unit));
    ctx.fillStyle=color;ctx.strokeStyle="#101827";ctx.lineJoin="round";ctx.lineWidth=4*unit;
    ctx.strokeText(text,x,y);ctx.fillText(text,x,y);
  }
  line(g.start,g.end,"#67e8f9");
  if(g.joint) line(g.head,g.joint,"#fde68a");
  if(g.foot) line(g.head,g.foot,"#bef264",true);
  if(g.joint) label(g.head,g.joint,"Boyun",g.neck,"#fde68a",-10);
  if(g.foot) label(g.head,g.foot,"Ofset",g.offset,"#bef264",17);
  if(!spacing && (g.joint || g.foot)) {
    ctx.font=`600 ${12*unit}px sans-serif`;
    const text="mm için: Kalibrasyon → Uygula";
    const x=8*unit,y=20*unit;
    ctx.fillStyle="#fff";ctx.strokeStyle="#101827";ctx.lineWidth=4*unit;
    ctx.strokeText(text,x,y);ctx.fillText(text,x,y);
  }
  ctx.restore();
}
window.postopAp={draw,geometry};
})();
