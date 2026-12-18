"use strict";
(() => {
const byId = id => document.getElementById(id);
const data = JSON.parse(byId("ap-config").textContent);
const canvas = byId("image-canvas");
const ctx = canvas.getContext("2d");
const image = new Image();
const fields = ["head_center", "neck_distal", "shaft_proximal", "shaft_distal"];
const colors = ["#f2ba55", "#f4dc7f", "#78d9d0", "#78d9d0", "#fda8ce", "#fda8ce"];
let mode = fields[0], ready = false, checked = null, busy = false;
let points = Object.fromEntries(fields.flatMap(key => {
  const p = (data.latest?.landmark_data ?? data.points)?.[key];
  return Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) ? [[key, p]] : [];
}));
const value = id => byId(id).value;
const numeric = id => value(id).trim() === "" ? null : Number(value(id));
function previewIntersection() {
  const [h,n,p,d] = fields.map(k => points[k]);
  if (!h || !n || !p || !d) return null;
  const [ux,uy]=[n[0]-h[0],n[1]-h[1]], [vx,vy]=[d[0]-p[0],d[1]-p[1]];
  const neck=Math.hypot(ux,uy), shaft=Math.hypot(vx,vy), c=ux*vy-uy*vx;
  if(Math.min(neck,shaft)<1 || Math.abs(c)/(neck*shaft)<0.0871557427) return null;
  const [wx,wy]=[p[0]-h[0],p[1]-h[1]], t=(wx*vy-wy*vx)/c, s=(wx*uy-wy*ux)/c;
  if(t<1-1e-8 || t>6 || s>1e-8 || s< -8) return null;
  const x=h[0]+t*ux, y=h[1]+t*uy;
  return x>=0 && x<canvas.width && y>=0 && y<canvas.height ? [x,y] : null;
}
function draw() {
  if (!ready) return;
  const w = Math.max(1, byId("stage").clientWidth - 16) * Number(value("zoom")) / 100;
  canvas.style.width = `${w}px`;
  const radius = Math.max(2, 5 * canvas.width / w);
  ctx.drawImage(image, 0, 0);
  function segment(a, b, color) {
    if (!points[a] || !points[b]) return;
    ctx.beginPath(); ctx.moveTo(...points[a]); ctx.lineTo(...points[b]);
    ctx.strokeStyle = color; ctx.lineWidth = radius / 2; ctx.stroke();
  }
  segment(fields[0], fields[1], colors[0]);
  segment(fields[2], fields[3], colors[2]);
  const a = checked?.intersection ?? previewIntersection();
  if (a && points.neck_distal && points.shaft_proximal) {
    ctx.setLineDash([radius*2, radius]);
    ctx.beginPath(); ctx.moveTo(...points.shaft_proximal); ctx.lineTo(...a);
    ctx.strokeStyle=colors[2]; ctx.lineWidth=radius/2; ctx.stroke();
    ctx.beginPath(); ctx.moveTo(...points.neck_distal); ctx.lineTo(...a);
    ctx.strokeStyle=colors[0]; ctx.stroke(); ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(...a, radius*1.25, 0, Math.PI*2);
    ctx.strokeStyle="#f1f8fc";ctx.lineWidth=radius/2;ctx.stroke();
    ctx.fillStyle="#fff";ctx.font=`bold ${radius*2.2}px sans-serif`;
    ctx.fillText("Kesişim",a[0]+radius*1.5,a[1]-radius);
  }
  if (value("calibration-method") === "two_point") segment("ref_a", "ref_b", colors[4]);
  if (points[fields[0]] && points[fields[2]] && points[fields[3]]) {
    const h = points[fields[0]], p = points[fields[2]], d = points[fields[3]];
    const c = checked?.calibration;
    const sx2 = (c?.spacing_x ?? 1) ** 2, sy2 = (c?.spacing_y ?? 1) ** 2;
    const x = d[0]-p[0], y = d[1]-p[1], d2 = x*x*sx2+y*y*sy2;
    if (d2 > 1e-8) {
      const factor = ((h[0]-p[0])*x*sx2 + (h[1]-p[1])*y*sy2)/d2;
      ctx.beginPath(); ctx.moveTo(...h); ctx.lineTo(p[0]+factor*x,p[1]+factor*y);
      ctx.strokeStyle = "#b5de8f"; ctx.lineWidth = radius / 2; ctx.setLineDash([radius, radius]); ctx.stroke(); ctx.setLineDash([]);
    }
  }
  [...fields, "ref_a", "ref_b"].forEach((name, i) => {
    if (!points[name] || (i > 3 && value("calibration-method") !== "two_point")) return;
    const [x,y] = points[name]; ctx.beginPath(); ctx.arc(x, y, radius, 0, Math.PI * 2);
    ctx.fillStyle = colors[i]; ctx.fill(); ctx.lineWidth = radius / 3; ctx.strokeStyle="#142e35"; ctx.stroke();
    ctx.fillStyle = "#fff"; ctx.font = `bold ${radius*2.2}px sans-serif`;
    ctx.fillText(i < 4 ? String(i+1) : (i===4?"A":"B"), x+radius*1.3, y-radius);
  });
}
function invalidate(resetVerified=false) {
  checked = null; byId("save").disabled=true;
  if(resetVerified) byId("calibration-verified").checked=false;
}
document.querySelectorAll("[data-point]").forEach(b => b.addEventListener("click", () => {
  mode = b.dataset.point;
  document.querySelectorAll("[data-point]").forEach(x => x.setAttribute("aria-pressed", String(x === b)));
}));
canvas.addEventListener("click", event => {
  if(!ready || busy) return;
  const rect = canvas.getBoundingClientRect();
  const pos = [(event.clientX - rect.left) * canvas.width / rect.width, (event.clientY - rect.top) * canvas.height / rect.height];
  points[mode] = pos.map((v,i) => Math.min((i===0?canvas.width:canvas.height)-1, Math.max(v,0)));
  invalidate(mode.startsWith("ref_"));
  if (!mode.startsWith("ref_")) {
    byId("confirmed").checked=false;
    byId("landmark-source").textContent="İşaretler bu oturumda elle düzenlendi. Kaydetmeden önce tüm noktaları doğrulayın.";
  }
  draw();
});
function syncCalibration() {
  const v = value("calibration-method");
  byId("calibration-two").hidden = v !== "two_point";
  byId("calibration-xy").hidden = v !== "patient_plane_xy";
  byId("calibration-verify").hidden = v === "none";
  if(v !== "two_point" && mode.startsWith("ref_")) document.querySelector("[data-point=head_center]").click();
  draw();
}
for(const id of ["side","timepoint","day","confirmed","calibration-verified"]) byId(id).addEventListener("input", () => { invalidate(); draw(); });
for(const id of ["calibration-method","reference-mm","spacing-x","spacing-y"]) byId(id).addEventListener("input", () => { invalidate(true); syncCalibration(); });
byId("zoom").addEventListener("input", () => { byId("zoom-out").value = value("zoom")+"%"; draw(); });
window.addEventListener("resize", draw);
function render(r) {
  const shown = v => Number.isFinite(v) ? v.toFixed(2) + " mm" : "–";
  byId("ap-offset-summary").textContent = shown(r.femoral_offset_mm);
  byId("ap-length-summary").textContent = shown(r.femoral_neck_length_mm);
  byId("ap-summary-method").textContent =
    (r.receipt ? "Önizleme · " : "Son kayıt · ") +
    (r.method_version === "AP_LOCAL_V1" ? "V1 · İşaretli nokta" : "V2 · Eksen kesişimi");
  byId("neck-length-label").textContent = r.method_version==="AP_LOCAL_V1"
    ? "Boyun uzunluğu (işaretli nokta, V1)" : "Boyun uzunluğu (eksen kesişimi, V2)";
  for (const [id, v, unit] of [["nsa",r.nsa_site_deg,"°"],["nsa-qc",r.nsa_scaled_qc_deg,"°"],["offset",r.femoral_offset_mm," mm"],["neck-length",r.femoral_neck_length_mm," mm"]]) byId(id).textContent = Number.isFinite(v) ? v.toFixed(2)+unit : "–";
}
if(data.latest) {
  const l=data.latest;
  byId("side").value=l.side; byId("timepoint").value=l.timepoint;
  byId("day").value=l.postoperative_day ?? "";
  const c=l.calibration; byId("calibration-method").value=c.method;
  if(c.method==="two_point") { points.ref_a=c.a; points.ref_b=c.b; byId("reference-mm").value=c.reference_mm; }
  if(c.method==="patient_plane_xy") { byId("spacing-x").value=c.spacing_x; byId("spacing-y").value=c.spacing_y; }
  render(l);
  byId("status").textContent=l.method_version==="AP_LOCAL_V1"
    ? "Bu değer son V1 kaydına aittir; çizilen yeni kesişim için V2 ölçümünü önizleyin."
    : "Son V2 kaydının işaretleri yüklendi. Yeni kayıt için yeniden doğrulayın.";
  syncCalibration();
}
function form() {
  const payload = {width:canvas.width,height:canvas.height,confirmed:byId("confirmed").checked,
    side:value("side"), timepoint:value("timepoint"), day:value("day"),
    points: Object.fromEntries(fields.map(name=>[name,points[name]])),
    calibration: {method:value("calibration-method"), verified:byId("calibration-verified").checked,
      a:points.ref_a,b:points.ref_b,reference_mm:numeric("reference-mm"),spacing_x:numeric("spacing-x"),spacing_y:numeric("spacing-y")}};
  return payload;
}
async function send(action) {
  if(!ready || busy) return;
  const curr = form();
  if(action==="save" && (!checked || checked.form!==JSON.stringify(curr))) return;
  busy=true; byId("preview").disabled=true; byId("save").disabled=true;
  try {
    const r = await fetch(data.endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-AP-CSRF":data.csrf},
      body:JSON.stringify({...curr,action,receipt:checked?.receipt})});
    const j=await r.json();
    if(!r.ok) throw new Error(j.error || "Ölçüm işlemi tamamlanamadı.");
    render(j);
    if(action==="preview") {
      checked={form:JSON.stringify(curr),receipt:j.receipt,calibration:j.calibration,intersection:j.landmark_data?.neck_shaft_intersection};
      draw();
      byId("status").textContent="Önizleme hazır. Noktaları ve değerleri kontrol edin.";
    } else {
      location.hash="ap-anatomy";
      location.reload();
    }
  } catch(e) {
    checked=null; byId("status").textContent=e.message;
  } finally {
    busy=false; byId("preview").disabled=false;
    byId("save").disabled=!checked || checked.form!==JSON.stringify(form());
  }
}
byId("use-implant-points").addEventListener("click", () => {
  if (busy) return;
  const proposed = Object.fromEntries(fields.flatMap(name => {
    const p = window.apImplantPoints?.()?.[name];
    return Array.isArray(p) && p.length === 2 && p.every(Number.isFinite) ? [[name, p.slice()]] : [];
  }));
  if (Object.keys(proposed).length !== fields.length) {
    byId("status").textContent = "İmplant ekranında dört nokta hazır değil. Grafide eksik noktaları elle işaretleyin.";
    return;
  }
  for (const name of fields) points[name] = proposed[name];
  byId("confirmed").checked = false;
  invalidate();
  byId("status").textContent = "İmplant noktaları aktarıldı. Ölçüm öncesi kontrol edin.";
  draw();
});
byId("use-implant-scale").addEventListener("click", () => {
  if (busy) return;
  const ref = window.apImplantReference?.();
  if (!ref) {
    byId("status").textContent = "Önce implant ekranında bu oturumda iki nokta kalibrasyonu uygulayın.";
    return;
  }
  points.ref_a = ref.a.slice(); points.ref_b = ref.b.slice();
  byId("calibration-method").value = "two_point";
  byId("reference-mm").value = ref.mm;
  invalidate(true); syncCalibration();
  byId("status").textContent = "İki nokta aktarıldı. Hasta düzlemi uygunluğunu ayrıca doğrulayın.";
});
byId("preview").addEventListener("click", () => send("preview"));
byId("save").addEventListener("click", () => send("save"));
byId("preview").disabled=true;
image.onload=()=>{
  if(image.naturalWidth!==data.width || image.naturalHeight!==data.height) {
    byId("ap-image-status").textContent="Görüntü boyutu kayıtla uyuşmuyor. Yeni ölçüm alınamaz."; return;
  }
  canvas.width=image.naturalWidth; canvas.height=image.naturalHeight;
  ready=true; draw(); byId("preview").disabled=false;
};
image.onerror=()=>{byId("ap-image-status").textContent="Kayıtlı görüntü yüklenemedi.";};
image.src=data.image;
})();
