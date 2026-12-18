"use strict";
(() => {
const el = id => document.getElementById(id);
const data = JSON.parse(el("ap-config").textContent);
const fields = ["head_center", "neck_distal", "shaft_proximal", "shaft_distal"];
const all = [...fields, "ref_a", "ref_b"];
const colors = ["#fbbf24", "#fde68a", "#67e8f9", "#67e8f9", "#f9a8d4", "#f9a8d4"];
let selected = fields[0], edited = {}, checked = null, busy = false;
const value = id => el(id).value;
const number = id => value(id).trim() === "" ? null : Number(value(id));
const valid = p => Array.isArray(p) && p.length === 2 && p.every(Number.isFinite);
const point = k => edited[k] ?? (fields.includes(k) ? state.keypoints[k] : null);
const ready = () => state.image && state.image.naturalWidth === data.width &&
  state.image.naturalHeight === data.height && state.imageWidth === data.width && state.imageHeight === data.height;
function show(r, preview=false) {
  const mm = v => Number.isFinite(v) ? v.toFixed(2) + " mm" : "–";
  el("ap-offset-summary").textContent = mm(r?.femoral_offset_mm);
  el("ap-length-summary").textContent = mm(r?.femoral_neck_length_mm);
  el("ap-summary-method").textContent = !r ? "Ofset / Boyun modunda ölçümü önizleyin."
    : (preview ? "Önizleme" : "Son kayıt") +
      (r.method_version === "AP_LOCAL_V1" ? " · V1 işaretli nokta" : " · V2 eksen kesişimi") +
      (Number.isFinite(r.femoral_offset_mm) ? "" : " · Doğrulanmış ölçek yok; mm hesaplanmadı.");
}
function invalidate({landmarks=false, calibration=false}={}) {
  checked = null;
  el("save").disabled = true;
  if (landmarks) el("confirmed").checked = false;
  if (calibration) el("calibration-verified").checked = false;
  show(data.latest);
}
function sync() {
  const method = value("calibration-method");
  el("calibration-two").hidden = method !== "two_point";
  el("calibration-xy").hidden = method !== "patient_plane_xy";
  el("calibration-verify").hidden = method === "none";
  if (method !== "two_point" && selected.startsWith("ref_")) select(fields[0]);
}
function select(key) {
  selected = key;
  el("ap-anatomy").querySelectorAll("[data-point]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.point === key)));
}
function form() {
  return {width:data.width,height:data.height,confirmed:el("confirmed").checked,
    side:value("side"),timepoint:value("timepoint"),day:value("day"),
    points:Object.fromEntries(fields.map(k=>[k,point(k)])),
    calibration:{method:value("calibration-method"),verified:el("calibration-verified").checked,
      a:point("ref_a"),b:point("ref_b"),reference_mm:number("reference-mm"),spacing_x:number("spacing-x"),spacing_y:number("spacing-y")}};
}
function refresh() {
  el("ap-anatomy").hidden = state.mode !== "ap-anatomy";
  el("preview").disabled = !ready() || busy;
  if (state.image && !ready()) el("status").textContent = "Görüntü boyutu kayıtla uyuşmuyor. Yeni ölçüm alınamaz.";
}
function draw(ctx, scale, zoom) {
  if (!ready() || (state.mode !== "ap-anatomy" && !checked)) return;
  ctx.save();
  const r = 4/zoom;
  const seg = (a,b,color,dash=[]) => {
    if (!valid(a) || !valid(b)) return;
    ctx.setLineDash(dash); ctx.strokeStyle=color; ctx.lineWidth=2/zoom;
    ctx.beginPath(); ctx.moveTo(a[0]*scale,a[1]*scale); ctx.lineTo(b[0]*scale,b[1]*scale); ctx.stroke();
    ctx.setLineDash([]);
  };
  const [h,n,p,d] = fields.map(point);
  const x = checked?.result.landmark_data?.neck_shaft_intersection;
  seg(h,valid(x)?x:n,colors[0]);
  seg(p,d,colors[2]);
  if (valid(x)) seg(p,x,colors[2],[r*2,r]);
  const c = checked?.result.calibration;
  if (valid(h) && valid(p) && valid(d) && Number.isFinite(c?.spacing_x) && Number.isFinite(c?.spacing_y)) {
    const dx=d[0]-p[0], dy=d[1]-p[1], sx2=c.spacing_x**2, sy2=c.spacing_y**2;
    const den=dx*dx*sx2+dy*dy*sy2;
    if (den>0) {
      const t=((h[0]-p[0])*dx*sx2+(h[1]-p[1])*dy*sy2)/den;
      seg(h,[p[0]+t*dx,p[1]+t*dy],"#a3e635",[r*2,r]);
    }
  }
  if (value("calibration-method")==="two_point" && state.mode==="ap-anatomy") seg(point("ref_a"),point("ref_b"),colors[4],[r,r]);
  const mark = (p,label,color) => {
    if (!valid(p)) return;
    const bx=p[0]*scale, by=p[1]*scale;
    ctx.beginPath();ctx.arc(bx,by,r,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();
    ctx.font=`bold ${11/zoom}px sans-serif`;ctx.lineWidth=3/zoom;ctx.strokeStyle="#131923";
    ctx.strokeText(label,bx+r*1.5,by-r);ctx.fillText(label,bx+r*1.5,by-r);
  };
  if (state.mode==="ap-anatomy") all.forEach((key,i) => {
    if (i<4 || value("calibration-method")==="two_point")
      mark(point(key), ["1","2","3","4","A","B"][i],colors[i]);
  });
  mark(x,"Kesişim","#fff");
  ctx.restore();
}
window.postopAp = {refresh,draw,
  place(x,y) {
    if (!ready() || busy || x<0 || y<0 || x>=data.width || y>=data.height) return;
    edited[selected]=[x,y];
    invalidate({landmarks:fields.includes(selected),calibration:selected.startsWith("ref_")});
    el("status").textContent="Nokta güncellendi. Ölçümü yeniden önizleyin.";
    drawCanvas();
  },
  landmarkChanged(key) {
    if (fields.includes(key) && !edited[key]) invalidate({landmarks:true});
  }
};
for (const b of el("ap-anatomy").querySelectorAll("[data-point]")) b.addEventListener("click",()=>select(b.dataset.point));
for (const id of ["side","timepoint","day","confirmed","calibration-verified"])
  el(id).addEventListener("input",()=>{invalidate();drawCanvas();});
for (const id of ["calibration-method","reference-mm","spacing-x","spacing-y"])
  el(id).addEventListener("input",()=>{invalidate({calibration:true});sync();drawCanvas();});
el("use-implant-points").addEventListener("click",()=>{
  fields.forEach(k=>delete edited[k]);
  invalidate({landmarks:true});drawCanvas();
  el("status").textContent="Grafideki güncel Keypoint noktaları kullanılıyor.";
});
el("use-saved-points")?.addEventListener("click",()=>{
  for (const k of fields) {
    const p=data.latest?.landmark_data?.[k];
    if (valid(p)) edited[k]=p.slice(); else delete edited[k];
  }
  invalidate({landmarks:true});drawCanvas();
  el("status").textContent="Son AP kaydının noktaları aynı grafiye yüklendi.";
});
el("use-implant-scale").addEventListener("click",()=>{
  const ref=state.apManualReference;
  if (!ref) {el("status").textContent="Önce Kalibrasyon modunda bu oturuma ait iki noktayı uygulayın.";return;}
  edited.ref_a=ref.a.slice();edited.ref_b=ref.b.slice();el("reference-mm").value=ref.mm;
  invalidate({calibration:true});sync();drawCanvas();
  el("status").textContent="Referans alındı. Hasta düzlemine uygunluğunu doğrulayın.";
});
async function send(action) {
  if (!ready() || busy) return;
  const input=form(), snapshot=JSON.stringify(input);
  if (action==="save" && checked?.snapshot!==snapshot) return;
  busy=true; refresh();el("save").disabled=true;
  try {
    const r=await fetch(data.endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-AP-CSRF":data.csrf},
      body:JSON.stringify({...input,action,receipt:checked?.result.receipt})});
    const j=await r.json();
    if (!r.ok) throw new Error(j.error || "Ölçüm tamamlanamadı.");
    if (action==="save") {
      history.replaceState(null,"",location.pathname+location.search+"#ap-anatomy");
      location.reload();
    } else if (snapshot === JSON.stringify(form())) {
      checked={snapshot,result:j};show(j,true);drawCanvas();
      el("status").textContent="Önizleme hazır. Değerleri ve grafideki çizgileri kontrol edin.";
    }
  } catch(e) {
    invalidate();drawCanvas();el("status").textContent=e.message;
  } finally {
    busy=false;refresh();el("save").disabled=checked?.snapshot!==JSON.stringify(form());
  }
}
if (data.latest) {
  const l=data.latest,c=l.calibration;
  el("side").value=l.side;el("timepoint").value=l.timepoint;el("day").value=l.postoperative_day??"";
  el("calibration-method").value=c.method;
  if (c.method==="two_point") {edited.ref_a=c.a;edited.ref_b=c.b;el("reference-mm").value=c.reference_mm;}
  if (c.method==="patient_plane_xy") {el("spacing-x").value=c.spacing_x;el("spacing-y").value=c.spacing_y;}
}
el("preview").addEventListener("click",()=>send("preview"));
el("save").addEventListener("click",()=>send("save"));
show(data.latest);sync();refresh();
if (location.hash==="#ap-anatomy") document.querySelector('[data-mode="ap-anatomy"]')?.click();
})();
