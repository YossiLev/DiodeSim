"use strict";

const $ = id => document.getElementById(id);
const colors = ["#087e83", "#c16e36", "#547cb7"];
const continuableParameters={gain_current_a:"Gain current",absorber_bias_v:"Reverse bias",
  output_fraction:"Output fraction",grating_gdd_ps2:"Grating GDD",
  gain_recovery_ps:"Gain recovery",absorber_recovery_ps:"Absorber recovery"};
function continueUpdates(){
  const updates={};
  for(const key of Object.keys(continuableParameters)){
    const input=$("config-"+key);
    if(!input||!input.value.trim()||!Number.isFinite(Number(input.value)))throw Error("Enter a valid "+continuableParameters[key]+" value.");
    updates[key]=Number(input.value);
  }
  return updates;
}
function showContinueChanges(){
  if(!state?.snapshot||!$("continue-changes"))return;
  const changes=Object.keys(continuableParameters).filter(key=>{
    const input=$("config-"+key);
    return input&&(input.value.trim()===""||Number(input.value)!==state.snapshot.config[key]);
  });
  $("continue-changes").textContent=changes.length
    ? "On Continue: "+changes.map(key=>continuableParameters[key]).join(", ")+" will change. Other setup edits require Start new run."
    : "Continue preserves the current state. Six marked operating parameters can be edited in Setup and applied on Continue.";
}
let defaults, draft, state, saved = [], comparison = null, polling = false, busy = false;
let fixedMapPeak = null, studyState = null, diodeMoment = "0", pendingStudyAction = null;
const titles = {overview:"Cavity overview",diode:"Inside the diode",diagnostics:"Output diagnostics",setup:"Experiment setup",studies:"Sweeps & comparison",optics:"Optics test bed",beamtest:"Pulses test bench"};

// This browser preference is independent of simulation configuration/checkpoints.
const textPreferenceKey = "diodesim.largeText";
let textScale = 1;
function setLargeText(enabled) {
  textScale = enabled ? 1.3 : 1;
  document.documentElement.dataset.largeText = String(enabled);
  $("large-text-toggle").setAttribute("aria-pressed", String(enabled));
}
try { setLargeText(localStorage.getItem(textPreferenceKey) === "true"); }
catch { setLargeText(false); }
$("large-text-toggle").addEventListener("click", () => {
  const enabled = textScale === 1;
  setLargeText(enabled);
  try { localStorage.setItem(textPreferenceKey, String(enabled)); } catch { /* Storage may be disabled. */ }
  requestAnimationFrame(drawAll);
});

async function api(path, body, binary = false) {
  const options = body === undefined ? {} : {method:"POST",headers:{"Content-Type":binary?"application/octet-stream":"application/json"},body:binary?body:JSON.stringify(body)};
  const r = await fetch(path, options);
  const data = await r.json();
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`);
  return data;
}
function message(text, error=false) { $("message").hidden=false; $("message").textContent=text; $("message").className=error?"error":""; }
function fmt(v, digits=3) { return v === null || v === undefined || !Number.isFinite(v) ? "—" : (Math.abs(v)>0 && (Math.abs(v)<.001 || Math.abs(v)>=1e5)) ? v.toExponential(2) : Number(v.toFixed(digits)).toLocaleString(); }
function download(name, value) { const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:"application/json"})); const a=document.createElement("a"); a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000); }
function scalarInput(id, label, hint="", step="any") {
  const outer=document.createElement("div"), l=document.createElement("label"), input=document.createElement("input");
  l.htmlFor=`config-${id}`;l.textContent=label;input.id=l.htmlFor;input.dataset.config=id;input.type="number";input.step=step;
  input.value=draft[id];input.addEventListener("input",()=>{draft[id]=Number(input.value);syncSetupToOptics(id);showContinueChanges();});outer.append(l,input);
  if(continuableParameters[id])hint=(hint?hint+" · ":"")+"Applies on Continue; preserves simulation state";
  if(hint){const p=document.createElement("p");p.className="hint";p.textContent=hint;outer.append(p);}return outer;
}
function buildForm() {
  const groups={
    device:[
      ["orientation","Diode orientation"],["wavelength_nm","Wavelength (nm)"],["gain_length_mm","Gain length (mm)"],["absorber_length_mm","Absorber length (mm)"],
      ["stripe_width_um","Electrical stripe width (μm)"],["group_index","Group index","Estimated"],["effective_index","Effective phase index","Estimated"],
      ["fundamental_mhz",draft.optics_geometry?"Cavity 1/T (MHz, mirror-derived)":"Fundamental frequency (MHz)"],["gain_current_a","Gain current (A)"],["absorber_bias_v","Reverse-bias magnitude (V)"]],
    arm:[["arm_mode","External-arm calculation"],["temporal_filter_enabled","Left-arm grating / bandwidth filter"],["collision_mm","Nominal collision z (mm)","Derived equal-spacing optical midpoint; actual pulse positions are not prescribed"],
      ["output_fraction","Output power fraction (0–1)"],["grating_gdd_ps2","Grating GDD / arm visit (ps²)"],["filter_bandwidth_thz","Lumped filter RMS bandwidth (THz)","Provisional replacement for a calibrated material bandwidth"],
      ["left_b_m","Left arm B (m)"],["right_b_m","Right arm B (m)"],["left_c_inv_m","Left arm C (m⁻¹)"],["right_c_inv_m","Right arm C (m⁻¹)"]],
    material:[["gain_recovery_ps","Gain recovery (ps)","Zero accepted; calculations use at least 1e-9 ps"],["absorber_recovery_ps","Absorber recovery at 4.8 V (ps)","Zero accepted; reference time uses at least 1e-9 ps, then assumed τ ∝ (4.8 / V)²"],
      ["gain_coefficient_mm","Gain coefficient (mm⁻¹)"],["absorption_coefficient_mm","Absorption at 4.8 V (mm⁻¹)","Assumed absorption ∝ V / 4.8"],
      ["internal_loss_mm","Internal loss (mm⁻¹)"],["power_density_scale","Power-density scale W / (µm · a.u.)","Vertical mode already integrated; shared by output diagnostics and test pulses. Changing this scale changes the physical interpretation of saturation settings."],["gain_saturation_ps","Gain saturation scale (a.u.·ps)"],["absorber_saturation_ps","Absorber saturation scale (a.u.·ps)"],
      ["alpha_gain","Gain amplitude–phase factor"],["alpha_absorber","Absorber amplitude–phase factor"]],
    numerical:[["nx","Lateral cells","16–256; refine to check convergence","1"],["nz","Longitudinal material sections","20–1,200; spatial resolution requires convergence checks","1"],["temporal_substeps","Time samples per section transit","1 = reference scheme; >1 keeps fine time sampling with fewer material sections (experimental)","1"],["window_width_um","Lateral window (μm)"],
      ["noise_amplitude","Noise amplitude","Normalized additive field noise; section weighting preserves per-transit variance"],["seed","Master seed","Integer 0–4,294,967,295","1"]]
  };
  for(const [group,fields] of Object.entries(groups)) {
    const holder=$(group+"-fields");holder.replaceChildren();
    for(const [key,label,hint,step] of fields){
      if(key==="arm_mode"){
        const d=document.createElement("div"),l=document.createElement("label"),s=document.createElement("select");
        l.textContent=label;l.htmlFor="config-arm_mode";s.id=l.htmlFor;
        for(const [value,text] of [["full","Full spatial optics (ABCD when linked)"],["delay_only","Speed test: delay and output coupling only"]])s.add(new Option(text,value));
        s.value=draft.arm_mode||"full";s.onchange=()=>{draft.arm_mode=s.value;};
        const hint=document.createElement("p");hint.className="hint";hint.textContent="Delay-only bypasses arm dispersion, spectral filtering, spatial maps and mirror loss. Diode physics stays active. Apply with Start new run.";
        d.append(l,s,hint);holder.append(d);
      }else if(key==="temporal_filter_enabled"){
        const d=document.createElement("div"),l=document.createElement("label"),select=document.createElement("select");l.htmlFor="config-temporal-filter";l.textContent=label;select.id=l.htmlFor;
        select.add(new Option("Enabled: current GDD and bandwidth","true"));select.add(new Option("Bypassed: spatial optics still active","false"));select.value=String(draft.temporal_filter_enabled!==false);select.onchange=()=>{draft.temporal_filter_enabled=select.value==="true";$("optics-keep-temporal").checked=draft.temporal_filter_enabled;};d.append(l,select);holder.append(d);
      }else if(key==="orientation"){
        const d=document.createElement("div"),l=document.createElement("label"),s=document.createElement("select");l.textContent=label;l.htmlFor="config-orientation";s.id=l.htmlFor;
        for(const [value,text] of [["absorber_right","Gain → absorber (SA on right)"],["absorber_left","Absorber → gain (SA on left)"]]){const o=new Option(text,value);s.add(o);}
        s.value=draft.orientation;s.onchange=()=>{draft.orientation=s.value;syncOrientationControls();};d.append(l,s);holder.append(d);
      }else holder.append(scalarInput(key,label,hint,step));
    }
  }
  syncOrientationControls();
  showContinueChanges();
  const linked=!!draft.optics_geometry;
  $("geometry-draft-status").textContent=linked?`Setup follows Optics automatically: left mirror ${draft.optics_geometry.left.mirror_mm} mm, right mirror ${draft.optics_geometry.right.mirror_mm} mm from their facets. Mirror distances set delays; slow-axis ABCD sets arm propagation. Start new run applies geometry changes.`:"Optics is loading. Current optical geometry will be included automatically.";
  if(linked){
    const g=draft.optics_geometry,L=draft.gain_length_mm+draft.absorber_length_mm,ng=draft.group_index,op=(g.left.mirror_mm+g.right.mirror_mm+ng*L)/2-g.left.mirror_mm;
    $("config-fundamental_mhz").value=1e6/(2*(g.left.mirror_mm+g.right.mirror_mm+ng*L)/.299792458);
    $("config-collision_mm").value=op<0?op:op>ng*L?L+op-ng*L:op/ng;
    for(const key of ["fundamental_mhz","collision_mm","left_b_m","right_b_m","left_c_inv_m","right_c_inv_m"]){$("config-"+key).disabled=true;}
  }
}
function syncOrientationControls(){
  if(!draft)return;
  $("overview-orientation").value=draft.orientation;
  if($("config-orientation"))$("config-orientation").value=draft.orientation;
  const current=state?.snapshot?.config?.orientation;
  const pending=current && current!==draft.orientation;
  $("orientation-draft-hint").textContent=pending
    ? "Orientation change pending. Click Start new run to apply it. The diagram below shows the current run; Continue preserves it."
    : "Choose a side, then click Start new run to apply it. Continue preserves the current diode orientation.";
}
$("overview-orientation").onchange=()=>{if(draft){draft.orientation=$("overview-orientation").value;syncOrientationControls();}};
function view() {
  const name=location.hash.slice(1) || "overview";
  const current=titles[name]?name:"overview";
  document.querySelectorAll(".view").forEach(n=>n.hidden=n.id!==current);
  document.querySelectorAll(".nav a").forEach(n=>{n.classList.toggle("active",n.hash===`#${current}`);if(n.hash===`#${current}`)n.setAttribute("aria-current","page");else n.removeAttribute("aria-current");});
  document.body.classList.toggle("optics-view",current==="optics");
  $("workspace-subtitle").textContent=current==="optics"?"Gaussian optical geometry · automatically linked to Setup":"Actual numerical state · provisional physics · no prescribed pulse count";
  $("view-title").textContent=titles[current];requestAnimationFrame(drawAll);
}
function canvasContext(canvas) {
  const rect=canvas.getBoundingClientRect();if(rect.width<10)return null;
  const ratio=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(rect.width*ratio);canvas.height=Math.round(rect.height*ratio);
  const ctx=canvas.getContext("2d");ctx.scale(ratio,ratio);return {ctx,w:rect.width,h:rect.height};
}
function chart(id, series, xlabel, ylabel="Normalized value", bounds=null, xGrid=null, regions=null) {
  const canvas=$(id),p=canvasContext(canvas);if(!p)return;const {ctx,w,h}=p,l=62*textScale,r=(series.some(a=>a.phase||a.carrier)?52:18)*textScale,t=28*textScale,b=44*textScale;
  let xmin=Infinity,xmax=-Infinity,ymin=Infinity,ymax=-Infinity;
  for(const a of series){for(const v of a.x||[]){if(Number.isFinite(v)){xmin=Math.min(xmin,v);xmax=Math.max(xmax,v);}}if(!a.phase&&!a.carrier)for(const v of a.y||[]){if(Number.isFinite(v)){ymin=Math.min(ymin,v);ymax=Math.max(ymax,v);}}}
  if(bounds) [xmin,xmax,ymin,ymax]=bounds;
  const hasRange=Number.isFinite(xmin)&&xmin<xmax;
  if(!Number.isFinite(xmin)){xmin=0;xmax=1;ymin=0;ymax=1;}if(xmin===xmax)xmax=xmin+1;
  if(ymin>=0)ymin=0;if(ymin===ymax)ymax=ymin+1;
  ctx.clearRect(0,0,w,h);ctx.font=`${10*textScale}px system-ui`;ctx.lineWidth=1;
  ctx.strokeStyle="#e6eef0";ctx.fillStyle="#748693";
  for(let i=0;i<5;i++){
    const y=t+(h-t-b)*i/4;
    ctx.beginPath();ctx.moveTo(l,y);ctx.lineTo(w-r,y);ctx.stroke();
    ctx.textAlign="right";ctx.fillText(fmt(ymax-(ymax-ymin)*i/4,Math.min(8,Math.max(2,1-Math.floor(Math.log10(ymax-ymin))))),l-9,y+3);
    if(series.some(a=>a.phase||a.carrier)){ctx.textAlign="left";ctx.fillText(series.some(a=>a.phase)?["2π","3π/2","π","π/2","0"][i]:fmt(1-i/4,2),w-r+7,y+3);}
  }
  const plotWidth=w-l-r;
  const ticks=xGrid?(hasRange?xGrid(xmin,xmax,plotWidth):[]):Array.from({length:5},(_,i)=>{
    const value=xmin+(xmax-xmin)*i/4;
    return {value,label:fmt(value,2)};
  });
  ctx.textAlign="center";
  for(const {value,label} of ticks){
    const x=l+(value-xmin)/(xmax-xmin)*plotWidth;
    if(xGrid){ctx.beginPath();ctx.moveTo(x,t);ctx.lineTo(x,h-b);ctx.stroke();}
    ctx.fillText(label,x,h-25*textScale);
  }
  ctx.fillStyle="#617c89";ctx.textAlign="left";ctx.fillText(ylabel,l,14*textScale);ctx.textAlign="center";ctx.fillText(xlabel,l+(w-l-r)/2,h-7*textScale);
  if(series.some(a=>a.phase||a.carrier)){ctx.textAlign="right";ctx.fillText(series.some(a=>a.phase)?"Phase (rad)":"Carrier N",w-5,14*textScale);}
  ctx.save();ctx.beginPath();ctx.rect(l,t,w-l-r,h-t-b);ctx.clip();
  if(regions?.sections?.length){
    const period=regions.period_ps||0;
    ctx.save();ctx.font=`${9*textScale}px system-ui`;ctx.textAlign="center";
    for(const region of regions.sections){
      const regionStart=region.start??region.start_ps,regionEnd=region.end??region.end_ps;
      const first=period>0?Math.ceil((xmin-regionEnd)/period):0;
      const last=period>0?Math.floor((xmax-regionStart)/period):0;
      for(let copy=first;copy<=last;copy++){
        const start=regionStart+copy*period,end=regionEnd+copy*period;
        const x1=l+(start-xmin)/(xmax-xmin)*plotWidth;
        const x2=l+(end-xmin)/(xmax-xmin)*plotWidth;
        const gain=region.section==="gain";
        ctx.fillStyle=gain?"rgba(0,137,123,0.09)":"rgba(132,85,173,0.13)";
        ctx.fillRect(x1,t,x2-x1,h-t-b);
        ctx.strokeStyle=gain?"#50877e":"#8969a5";ctx.lineWidth=1;ctx.setLineDash([3,3]);
        ctx.beginPath();ctx.moveTo(x1,t);ctx.lineTo(x1,h-b);ctx.moveTo(x2,t);ctx.lineTo(x2,h-b);ctx.stroke();
        const label=(gain?"Gain":"Absorber")+(region.direction==="right"?" →":region.direction==="left"?" ←":"");
        const left=Math.max(l,x1),right=Math.min(w-r,x2);
        if(right-left>ctx.measureText(label).width+8*textScale){
          ctx.fillStyle=gain?"#386e65":"#76528f";
          ctx.fillText(label,(left+right)/2,t+12*textScale);
        }
      }
    }
    ctx.restore();
  }
  series.forEach((a,index)=>{
    ctx.strokeStyle=a.color||colors[index%3];ctx.lineWidth=1.7;ctx.setLineDash(a.phase||a.carrier||a.dashed?[6,4]:[]);ctx.beginPath();let started=false;
    for(let i=0;i<(a.x||[]).length;i++){
      if(!Number.isFinite(a.y[i])){started=false;continue;}
      const x=l+(a.x[i]-xmin)/(xmax-xmin)*(w-l-r);
      const y=t+((a.phase||a.carrier)?1-a.y[i]/(a.phase?2*Math.PI:1):(ymax-a.y[i])/(ymax-ymin))*(h-t-b);
      // Wrapped phase has a seam; do not draw a false jump across the plot.
      if(a.phase&&i>0&&Math.abs(a.y[i]-a.y[i-1])>Math.PI)started=false;
      if(started)ctx.lineTo(x,y);else{ctx.moveTo(x,y);started=true;}
    }
    ctx.stroke();
    if(a.points){
      ctx.fillStyle=a.color||colors[index%3];
      for(let i=0;i<(a.x||[]).length;i++)if(Number.isFinite(a.y[i])){
        const px=l+(a.x[i]-xmin)/(xmax-xmin)*(w-l-r),py=t+(ymax-a.y[i])/(ymax-ymin)*(h-t-b);
        ctx.beginPath();ctx.arc(px,py,3*textScale,0,2*Math.PI);ctx.fill();
      }
    }
  });ctx.restore();
}
function wavelengthSpectrum(spectrum, carrierNm) {
  const lightSpeedNmTHz=299792.458;
  const carrierTHz=lightSpeedNmTHz/carrierNm;
  const result={x:[],y:[]};
  // Increasing frequency corresponds to decreasing wavelength.
  for(let i=spectrum.x.length-1;i>=0;i--){
    const frequency=carrierTHz+spectrum.x[i];
    const wavelength=lightSpeedNmTHz/frequency;
    if(frequency>0&&Number.isFinite(wavelength)){
      result.x.push(wavelength);
      result.y.push(spectrum.y[i]);
    }
  }
  return result;
}
function wavelengthTicks(min,max,width) {
  const span=max-min;
  const intervals=Math.max(3,Math.floor(width/(70*textScale)));
  // Prefer whole-nanometer lines when they fit. Use 1/2/5 intervals at other scales.
  const spacing=Math.max(span/intervals,span>=2?1:0);
  const scale=10**Math.floor(Math.log10(spacing));
  const step=[1,2,5,10].map(n=>n*scale).find(n=>n>=spacing);
  const digits=Math.min(20,Math.max(0,-Math.floor(Math.log10(step))));
  const first=Math.ceil(min/step);
  const count=Math.floor(max/step)-first+1;
  return Array.from({length:count},(_,i)=>{
    const value=(first+i)*step;
    return {value,label:value.toLocaleString(undefined,{maximumFractionDigits:digits})};
  });
}
function drawOpticalSpectrum() {
  if(!state?.snapshot)return;
  const {spectrum,config}=state.snapshot;
  const wavelength=$("spectrum-axis").value==="wavelength";
  const xlabel=wavelength?"Wavelength (nm)":"Frequency offset (THz)";
  $("spectrum-chart").setAttribute("aria-label",`Optical spectrum · ${xlabel}`);
  const series=wavelength?wavelengthSpectrum(spectrum,config.wavelength_nm):spectrum;
  chart("spectrum-chart",[series],xlabel,"Relative power (dB)",null,wavelength?wavelengthTicks:null);
}
function matrixPeak(data){let peak=1e-30;for(const row of data)if(row)for(const value of row)if(value>peak)peak=value;return peak;}
function paintMapBand(ctx,data,nx,peak,x,y,width,height,phases=null,phaseMode=false){
  const nz=data.length;
  if(!nz)return;
  const buffer=document.createElement("canvas");buffer.width=nz;buffer.height=nx;
  const bc=buffer.getContext("2d"),img=bc.createImageData(nz,nx);
  for(let z=0;z<nz;z++){
    if(!data[z]||(phaseMode&&!phases?.[z]))continue;
    for(let x=0;x<nx;x++){
      const q=Math.max(0,Math.min(1,data[z][x]/peak)),i=((nx-1-x)*nz+z)*4;
      if(phaseMode){
        if(!Number.isFinite(phases[z][x]))continue;
        const rgb=DiodePhase.color(phases[z][x],data[z][x],peak,DiodePhase.threshold);
        img.data[i]=rgb[0];img.data[i+1]=rgb[1];img.data[i+2]=rgb[2];
      }else{img.data[i]=Math.round(240-231*q);img.data[i+1]=Math.round(247-125*q);img.data[i+2]=Math.round(247-120*q);}
      img.data[i+3]=255;
    }
  }
  bc.putImageData(img,0,0);ctx.drawImage(buffer,x,y,width,height);
}
function heatmap(id,data,carrier=false,opticalPeak=null,near=null,phase=null,surround=!!near){
  const p=canvasContext($(id));if(!p||!data?.length||!state?.snapshot)return;
  const {ctx,w,h}=p,s=state.snapshot,l=55*textScale,t=28*textScale,b=42*textScale,r=22*textScale;
  const length=s.config.gain_length_mm+s.config.absorber_length_mm, width=w-l-r, height=h-t-b;
  const xAt=z=>l+width*(surround?(z+length)/(3*length):z/length);
  const peak=carrier?1:fixedMapPeak||opticalPeak||matrixPeak(data), nx=data[0].length;
  ctx.clearRect(0,0,w,h);ctx.imageSmoothingEnabled=false;
  ctx.fillStyle=carrier?"#f3f6f7":"#dce0e3";ctx.fillRect(l,t,width,height);
  paintMapBand(ctx,data,nx,peak,xAt(0),t,xAt(length)-xAt(0),height,phase?.inside,!!phase);
  if(near){
    const mid=near.length/2;
    paintMapBand(ctx,near.slice(0,mid),nx,peak,l,t,xAt(0)-l,height,phase?.air?.slice(0,mid),!!phase);
    paintMapBand(ctx,near.slice(mid),nx,peak,xAt(length),t,xAt(2*length)-xAt(length),height,phase?.air?.slice(mid),!!phase);
  }
  ctx.font=`${10*textScale}px system-ui`;ctx.fillStyle="#617c89";ctx.textAlign="center";
  const ticks=surround?[-length,0,length,2*length]:[0,length/4,length/2,3*length/4,length];
  for(const tick of ticks)ctx.fillText(fmt(tick,2),xAt(tick),h-23*textScale);
  ctx.fillText("z from left facet (mm) → right",(w+l-r)/2,h-6*textScale);
  ctx.textAlign="left";ctx.fillText("x (μm)",5,13*textScale);ctx.textAlign="right";ctx.fillText(fmt(s.config.window_width_um/2,0),l-5,t+4);ctx.fillText("0",l-5,(h+t-b)/2);ctx.fillText(fmt(-s.config.window_width_um/2,0),l-5,h-b);
  if(surround){
    ctx.strokeStyle="#617c89";ctx.beginPath();
    for(const facet of [0,length]){ctx.moveTo(xAt(facet),t);ctx.lineTo(xAt(facet),h-b);}
    ctx.stroke();
  }
  const boundary=s.config.orientation==="absorber_right"?s.config.gain_length_mm:s.config.absorber_length_mm;
  ctx.strokeStyle="#c16e36";ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(xAt(boundary),t);ctx.lineTo(xAt(boundary),h-b);ctx.stroke();ctx.setLineDash([]);
  ctx.textAlign="right";ctx.fillText(carrier?"N · fixed scale 0–1":phase?"Envelope phase · 0–2π":`max ${fmt(peak)}`,w-r,14*textScale);
}
function selectedDiodeFrame() {
  if(globalThis.DiodeMovie?.frame)return globalThis.DiodeMovie.frame;
  const s=state.snapshot, captures=s.diode_captures, event=diodeMoment==="current"?null:captures?.events?.[Number(diodeMoment)];
  return {maps:event?.maps||s.maps, phases:event?event.phases:s.phases, near:event?event.near_field:s.near_field, event, captures};
}
function opticalPeak(frame){
  return Math.max(matrixPeak(frame.maps.plus),matrixPeak(frame.maps.minus),
    matrixPeak(frame.near?.plus||[]),matrixPeak(frame.near?.minus||[]));
}
function opticalSlice(frame, position, phase=false){
  const s=state.snapshot, length=s.config.gain_length_mm+s.config.absorber_length_mm;
  const near=position<0||position>length, source=near?frame.near:frame.maps;
  const rows=near?(source?.z_mm||[]):(frame.axes||s.axes).z_mm;
  if(!rows.length)return [[],[]];
  let index=0;
  for(let i=1;i<rows.length;i++)if(Math.abs(rows[i]-position)<Math.abs(rows[index]-position))index=i;
  const values=phase?(near?frame.near?.phases:frame.phases):source;
  return [values?.plus?.[index]||[],values?.minus?.[index]||[]];
}
function renderCaptureControls() {
  const s=state.snapshot, select=$("diode-moment"), events=s.diode_captures?.events||[];
  select.replaceChildren();
  events.forEach((event,i)=>{const option=document.createElement("option");option.value=String(i);option.textContent=`Moment ${i+1}${i===0?" · strongest":""} · ${fmt(event.within_roundtrip_ps/1000,3)} ns within RT`;select.append(option);});
  const option=document.createElement("option");option.value="current";option.textContent="Current / end-of-round-trip state";select.append(option);
  select.value=events.length?diodeMoment:"current";
  if(!select.value)select.value="0";
}
function describeDiodeFrame(frame) {
  if(frame.animation){globalThis.DiodeMovie.describe();return;}
  const s=state.snapshot,e=frame.event,c=frame.captures;
  $("map-status").textContent=(e
    ? `Captured moment ${Number(diodeMoment)+1} from RT ${c.roundtrip} · absolute time ${fmt(e.time_ns,4)} ns · ${fmt(e.within_roundtrip_ps,2)} ps into that round trip.`
    : `Current spatial state at RT ${fmt(s.fractional_roundtrip,3)} · ${fmt(s.time_ns,4)} ns.`)
    + ` Instantaneous fields and carrier population; ${s.preview?"spatial preview":"full lateral resolution"}.`
    + (frame.near?.trace_dt_ps>s.derived.dt_ps?` Air fields use ${fmt(frame.near.trace_dt_ps,3)} ps facet samples.`:"");
  $("capture-details").textContent=e
    ? `Total intensity ${fmt(e.total_intensity)} a.u. · forward ${fmt(e.forward_intensity)} · backward ${fmt(e.backward_intensity)}. Up to 3 selected candidates, ≥${fmt(c.minimum_separation_ps,1)} ps apart (10 cm), including across the round-trip seam. Every time step is tested; candidates are maxima in ${fmt(c.candidate_bin_ps,1)} ps bins; strongest is exact, secondary selection is approximate.`
    : "Strong moments are collected at every solver step and published after a completed round trip. Ranking uses the sum of forward and backward intensity over the diode; it does not specifically rank collisions.";
}
function drawDiode(){
  const s=state.snapshot, frame=selectedDiodeFrame(), maps=frame.maps;
  describeDiodeFrame(frame);
  const mapPeak=frame.animation?frame.peak:opticalPeak(frame);
  DiodePhase.sync(frame);
  if(DiodePhase.mode!=="phase"){
    heatmap("plus-map",maps.plus,false,mapPeak,frame.near?.plus);
    heatmap("minus-map",maps.minus,false,mapPeak,frame.near?.minus);
  }
  if(DiodePhase.mode!=="intensity"){
    heatmap("plus-phase-map",maps.plus,false,mapPeak,frame.near?.plus,{inside:frame.phases?.plus,air:frame.near?.phases?.plus});
    heatmap("minus-phase-map",maps.minus,false,mapPeak,frame.near?.minus,{inside:frame.phases?.minus,air:frame.near?.phases?.minus});
  }
  heatmap("carriers-map",maps.carriers,true,null,null,null,!!frame.near);
  const actual=Number($("slice-z").value),[plus,minus]=opticalSlice(frame,actual);
  const peak=Math.max(...plus,...minus,1e-30);
  const profiles=[plus,minus].map((values,index)=>({x:values.length?(frame.axes||s.axes).x_um:[],y:values.map(v=>Number.isFinite(v)?v/peak:null),color:colors[index]}));
  opticalSlice(frame,actual,true).forEach((values,index)=>profiles.push({
    x:values.length?(frame.axes||s.axes).x_um:[],
    y:values.map((v,i)=>Number.isFinite(v)&&[plus,minus][index][i]>0?v:null),
    color:colors[index],phase:true
  }));
  chart("slice-chart",profiles,"Lateral position (μm)",plus.length||minus.length?"Normalized intensity":"Field data unavailable");
}
function drawDiodeProbes(){
  const data=state.snapshot.diode_probes;
  if(!data)return;
  $("probe-status").textContent=`${data.complete?"Full round trip":"Collecting a full round trip"} · ${fmt(data.start_time_ns,4)}–${fmt(data.end_time_ns,4)} ns absolute time · ${data.samples.toLocaleString()} samples at Δt ${fmt(data.dt_ps,5)} ps. Beam z=${fmt(data.z_mm[0],4)} mm; gain z=${fmt(data.z_mm[1],4)} mm; absorber z=${fmt(data.z_mm[2],4)} mm. Display reduction preserves curve extrema; collection retains every time step.`;
  data.plots.forEach((plot,i)=>{
    $("probe-title-"+i).textContent=`x = ${fmt(plot.requested_x_um,2)} μm · sampled cell x = ${fmt(plot.actual_x_um,3)} μm`;
    const input=$("probe-x-"+i);
    if(!input.dataset.edited&&document.activeElement!==input)input.value=plot.requested_x_um;
    const beam=plot.beam.map(v=>v*(state.snapshot.config.power_density_scale??1));
    const peak=Math.max(...beam,1e-30);
    chart("probe-chart-"+i,[
      {x:plot.x,y:beam,color:colors[0]},
      {x:plot.x,y:plot.gain,color:colors[2],carrier:true},
      {x:plot.x,y:plot.absorber,color:colors[1],carrier:true}
    ],"Time within sampled round trip (ns)","Beam power density (W/μm)",[0,data.roundtrip_ns,0,peak]);
  });
}
function drawAll(){
  if(!$("beamtest").hidden){globalThis.DiodeBeamTest?.redraw();return;}
  if(!$("optics").hidden){globalThis.DiodeOpticsUI?.redraw();return;}
  if(!state?.snapshot)return;const s=state.snapshot;
  chart("train-chart",[s.power.train],"Time within cavity window (ns)","Output power (W)");chart("history-chart",[s.power.history],"Completed round trips","Output energy / RT (pJ)");chart("pulse-chart",[s.power.pulse],"Local time from strongest peak (ps)","Output power (W)");
  drawDiode();
  drawOpticalSpectrum();
  drawDiodeProbes();
  chart("rf-chart",[s.rf],"Frequency (GHz)","Relative power (dB)",[0,1,-120,0]);chart("compression-chart",[s.power.pulse,{...s.power.compressed,color:colors[1]}],"Local time (ps)","Power (W) · output / compressed");chart("ac-chart",[s.autocorrelation],"Delay (ps)","Normalized autocorrelation");
  const channel=s.channels[$("observation").value],screen=channel.fourier_screen;
  chart("spatial-chart",screen?.available?[channel,{...screen,color:colors[1],dashed:true}]:[channel],
    channel.unit==="mrad"?"Lateral angle (mrad)":screen?"Position at mirror / screen (μm)":"Lateral position (μm)");
  $("mirror-screen-legend").hidden=!screen;
  $("mirror-screen-legend").textContent=screen
    ? "Solid teal: mirror intensity. Dashed orange: external Fourier-screen intensity; 10 cm → f = 10 cm lens → 10 cm. Each curve uses its own peak normalization and physical position axis. Both average the same round trip. "+(screen.available?"Fourier intensity is phase-sensitive, but does not uniquely determine the mirror phase.":"Continue for one complete round trip to collect the screen profile.")
    : "";
  if(studyState){const done=(studyState.completed||[]).filter(j=>j.run);chart("sweep-chart",[{x:done.map(j=>j.value),y:done.map(j=>j.run.metrics.output_energy_pj??j.run.metrics.output_energy_au*(j.run.config.power_density_scale??1))}],studyState.plan?.parameter||"Parameter","Output energy / RT (pJ)");}
  if(comparison)drawComparison();
}
function renderProgress(){
  showContinueChanges();
  const p=state?.progress||state?.snapshot;if(!p)return;
  $("metric-rt").textContent=p.roundtrip;
  $("sidebar-roundtrip").textContent=fmt(p.fractional_roundtrip,3);
  const timing=state.roundtrip_timing;
  $("sidebar-timing").textContent=timing?`${fmt(timing.seconds,2)} s · ${fmt(timing.seconds/20,3)} s / RT average`:"Waiting for 20 round trips";
  $("sidebar-timing-range").textContent=(timing?`RT ${fmt(timing.start_roundtrip,0)}–${fmt(timing.end_roundtrip,0)}. `:"")+"Live calculation wall time; excludes pauses, chart generation and recording replay.";
  $("run-status").textContent=state.status;$("run-position").textContent=`RT ${fmt(p.fractional_roundtrip,3)} · ${fmt(p.time_ns,3)} ns`;
  $("run-target").textContent=state.status==="running"?`Automatic pause at RT ${fmt(state.target_roundtrip,0)} · Pause requests next round-trip boundary`:"Paused state is preserved. Continue advances the requested additional round trips.";
  $("progress").value=state.status==="running"?p.fractional_roundtrip/Math.max(state.target_roundtrip,1):(p.step>0?1:0);
  for(const id of ["new-run","continue","graphics-interval","checkpoint","load-checkpoint","import-checkpoint","apply-probes"] )$(id).disabled=["running","recording"].includes(state.status)||busy;
  $("pause").disabled=state.status!=="running"||busy;
  $("analyze").disabled=["running","recording"].includes(state.status)||busy;
  $("export-traces").disabled=["running","recording"].includes(state.status)||busy;
  globalThis.DiodeMovie?.sync(state);
  if(state.error)message(state.error,true);
}
function renderCalculationStatus(){
  const calculating=["running","recording"].includes(state?.status)||studyState?.status==="running"||studyState?.status==="pausing";
  document.documentElement.toggleAttribute("data-calculating",calculating);
  const icon=$("tab-icon"),path=calculating?"/favicon-calculating.svg":"/favicon.svg";
  if(icon.getAttribute("href")!==path)icon.setAttribute("href",path);
}
function render(){
  if(!state?.snapshot)return;const s=state.snapshot,c=s.config,d=s.derived,m=s.metrics;
  syncOrientationControls();
  renderCaptureControls();
  renderProgress();
  const analysis=s.analysis;
  $("rf-status").textContent=s.rf?.windows
    ? `0–1 GHz · ${s.rf.windows}/${s.rf.max_windows||100} completed round trips · ${fmt(s.rf.duration_ns,2)} ns record · ${fmt(s.rf.resolution_mhz,2)} MHz bin spacing · ${fmt(s.rf.samples_per_bin,0)} samples/bin · Hann window. Record ends at RT ${s.rf.end_roundtrip}.`
    : "0–1 GHz · waiting for completed round trips and full analysis; collecting up to 100 round trips.";
  $("diagnostics-status").textContent=analysis?.deferred
    ? `Plots refresh at the selected round-trip interval and on pause. Spectra, autocorrelation and compression ${analysis.step==null?"have not been computed":`are from RT ${fmt(analysis.roundtrip,3)}`}. They refresh automatically when the run pauses.`
    : `Full temporal diagnostics computed at RT ${fmt(analysis?.roundtrip ?? s.fractional_roundtrip,3)}. Repeated views reuse the cached analysis.`;
  $("metric-energy").textContent=fmt(m.output_energy_pj)+" pJ";$("metric-width").textContent=fmt(m.fwhm_ps,2);$("metric-peaks").textContent=m.peaks_above_30_percent;
  $("model-notice").textContent=`Uncalibrated numerical prototype. ${c.arm_mode==="delay_only"?"DELAY-ONLY ARM TEST: dispersion, filtering, spatial maps and mirror loss bypassed. ":""}Δt ${fmt(d.dt_ps,4)} ps; ${c.nz} × ${c.nx} diode cells. ${(c.temporal_substeps||1)>1?`EXPERIMENTAL SECTION DELAYS: ${c.temporal_substeps} temporal samples per section; compare finer material grids. `:""} ${d.dt_ps>.1?"Coarse grid: unsuitable for resolving a 1 ps pulse accurately. ":"Resolution still requires convergence checks. "}No coherent carrier grating, material-polarization dynamics, or carrier diffusion yet. Powers and saturation scales are normalized.`;
  $("model-notice").classList.toggle("warning",d.dt_ps>.1);
  const chip=$("chip-order");chip.replaceChildren();for(const key of c.orientation==="absorber_right"?["gain","absorber"]:["absorber","gain"]){const n=document.createElement("span");n.className=key;n.textContent=key==="gain"?`Gain · ${c.gain_length_mm} mm`:`SA · ${c.absorber_length_mm} mm`;chip.append(n);}
  $("orientation-label").textContent=`Absorber on ${c.orientation==="absorber_right"?"right (output arm)":"left (grating arm)"}`;
  $("collision-label").textContent=`Nominal equal-spacing optical midpoint z = ${fmt(d.nominal_collision_mm,4)} mm`;
  $("resolution-label").textContent=`${d.roundtrip_steps.toLocaleString()} samples / round trip`;
  $("extraction").textContent=`${fmt(c.output_fraction*100,1)}% output`;
  const length=c.gain_length_mm+c.absorber_length_mm;
  $("slice-z").min=-length;$("slice-z").max=2*length;
  $("slice-label").textContent=Number($("slice-z").value).toFixed(2)+" mm";
  $("m2-result").textContent=$("m2").checked?`Selected-channel M²ₓ: ${fmt(s.channels[$("observation").value]?.m2,3)}`:"M²ₓ: calculation off";
  const engine=s.environment?.backend||"unknown";
  $("backend-name").textContent=engine.startsWith("c-fftw")?"C / FFTW CPU engine":"NumPy CPU engine";
  $("backend-version").textContent=s.solver+" · "+engine+" · complex128 / float64";
  $("mirror-description").textContent=(c.optics_geometry&&c.arm_mode==="full")?"Mirror profiles use the configured facet-to-mirror ABCD maps and separate lateral grids. Their averaging window follows the outgoing facet samples, not a half-arm arrival-time trace. The temporal grating/filter remains lumped into the full left-arm return.":"Mirror profiles assume symmetric half-arm B/C maps. Exact laboratory camera planes require a calibrated optical prescription.";
  for(const side of ["left","right"]){const option=$("observation").querySelector(`[value="${side}_mirror"]`);option.textContent=`${side==="left"?"Left":"Right"} mirror · ${c.optics_geometry&&c.arm_mode==="full"?"one-way ABCD projection":"effective midpoint proxy"}`;}
  $("arm-model-description").textContent=c.arm_mode==="delay_only"?"Delay-only speed test: spatial maps, temporal filtering and mirror loss are bypassed. Linked geometry still sets arm travel times.":c.optics_geometry?"Active run uses full slow-axis ABCD maps from lens/mirror geometry; draft changes apply on Start new run.":"Restricted B-then-C paraxial maps for legacy saved runs.";
  if(s.spatial_warnings?.length)$("model-notice").textContent+=" "+s.spatial_warnings.join(" ");
  const facts=[["Current / reverse bias",`${c.gain_current_a} A / ${c.absorber_bias_v} V`],["Gain / absorber cells",`${d.gain_cells} / ${d.absorber_cells}`],["Master seed",c.seed],["Left / right arm delay",`${fmt(d.left_delay_ps)} / ${fmt(d.right_delay_ps)} ps`],["Actual sampled fundamental",`${fmt(d.actual_fundamental_mhz,5)} MHz`]];
  const holder=$("state-facts");holder.replaceChildren();for(const [a,b]of facts){const row=document.createElement("div");row.className="smallstat";const k=document.createElement("span"),v=document.createElement("strong");k.textContent=a;v.textContent=b;row.append(k,v);holder.append(row);}
  if(state.error)message(state.error,true);else if(s.replay_warning)message(s.replay_warning,true);drawAll();
}
async function refreshState(){
  const revision=state?.snapshot_revision;
  const update=await api("/api/state"+(revision?`?since_snapshot=${encodeURIComponent(revision)}`:""));
  const hasGraphics=Object.hasOwn(update,"snapshot");
  // Retain the last graph frame locally; scalar progress never redraws canvases.
  state=hasGraphics?update:{...state,...update};
  renderCalculationStatus();
  $("connection").textContent="Server connected";$("connection").className="badge";
  if(hasGraphics)render();else renderProgress();
}
async function refreshRuns(){
  saved=await api("/api/runs");for(const id of ["saved-runs","compare-a","compare-b"]){const holder=$(id),previous=holder.value;holder.replaceChildren();if(!saved.length)holder.add(new Option("No saved runs", ""));for(const run of saved)holder.add(new Option(`${run.label} · RT ${run.roundtrip} · seed ${run.config.seed}`,run.id));if(saved.some(r=>r.id===previous))holder.value=previous;}
  if(saved.length>1 && $("compare-a").value===$("compare-b").value)$("compare-b").selectedIndex=saved.findIndex(r=>r.id!==$("compare-a").value);
}
async function action(fn){if(busy)return;busy=true;render();try{await fn();await refreshState();}catch(e){message(e.message,true);}finally{busy=false;render();}}
function bind(id,fn){$(id).addEventListener("click",()=>action(fn));}
function increment(){const value=Number($("increment").value);if(!Number.isInteger(value)||value<1||value>10000)throw new Error("Enter a round-trip increment from 1 to 10,000");return value;}
function graphicsInterval(){
  const value=Number($("graphics-interval").value);
  if(!Number.isInteger(value)||value<1||value>100)throw new Error("Enter a graphics update interval from 1 to 100 round trips");
  return value;
}
function readSetupFields(){const result={...draft};for(const n of document.querySelectorAll("[data-config]")){if(!n.value.trim())throw new Error("Fill every numerical configuration field");result[n.dataset.config]=Number(n.value);}return result;}
function readDraft(){
  const source=readSetupFields();
  const optics=globalThis.DiodeOptics.validate(globalThis.DiodeOpticsUI.getConfig());
  globalThis.DiodeOptics.calculate(optics);
  return {...configurationWithOptics(source,optics,source.temporal_filter_enabled),arm_mode:source.arm_mode};
}
function showEstimate(d){$("grid-estimate").textContent=`Δt = ${fmt(d.dt_ps,5)} ps · Δz = ${fmt(d.dz_um,3)} μm · ${d.temporal_substeps||1} time samples / section\n${d.gain_cells} gain + ${d.absorber_cells} absorber cells\n${d.roundtrip_steps.toLocaleString()} samples / round trip\nApproximate main state: ${fmt(d.estimated_state_mb,1)} MB (workspace adds overhead)`;}
function selectedRun(){const id=$("saved-runs").value;if(!id)throw new Error("Save or import a checkpoint first");return id;}
function configurationWithOptics(source,optics,keepTemporal) {
  const ratio=source.absorber_length_mm/(source.gain_length_mm+source.absorber_length_mm);
  const geometry={version:1};
  for(const side of ["left","right"])geometry[side]={mirror_mm:optics[side].mirrorMm,lenses:optics[side].lenses.map(l=>({type:l.type,axis:l.axis,position_mm:l.positionMm,focal_mm:l.focalMm}))};
  return {...source,optics_geometry:geometry,arm_mode:"full",temporal_filter_enabled:keepTemporal,
    wavelength_nm:optics.wavelengthNm,group_index:optics.diodeGroupIndex,gain_length_mm:optics.diodeLengthMm*(1-ratio),absorber_length_mm:optics.diodeLengthMm*ratio,
    stripe_width_um:optics.apertureSlowUm,window_width_um:Math.max(source.window_width_um,optics.apertureSlowUm*1.5)};
}
// Overlay partial files without resetting fields that are absent. Arrays are complete values.
function mergeSetupPatch(base,patch){
  if(!patch||typeof patch!=="object"||Array.isArray(patch))throw Error("Setup must be a JSON object.");
  const result={...base};
  for(const [key,value] of Object.entries(patch)){
    if(["__proto__","constructor","prototype"].includes(key))throw Error("Invalid setup field.");
    result[key]=value&&typeof value==="object"&&!Array.isArray(value)
      ?mergeSetupPatch(base?.[key],value):value;
  }
  return result;
}
function opticsFromConfiguration(source,base){
  const optics=structuredClone(base);
  optics.wavelengthNm=source.wavelength_nm;
  optics.diodeLengthMm=source.gain_length_mm+source.absorber_length_mm;
  optics.diodeGroupIndex=source.group_index;
  optics.apertureSlowUm=source.stripe_width_um;
  if(source.optics_geometry)for(const side of ["left","right"]){
    const arm=source.optics_geometry[side];
    optics[side].mirrorMm=arm.mirror_mm;
    optics[side].lenses=arm.lenses.map(l=>({type:l.type,axis:l.axis,positionMm:l.position_mm,focalMm:l.focal_mm}));
  }
  return optics;
}
function setupImport(data,source,optics){
  if(!data||typeof data!=="object"||Array.isArray(data))throw Error("Setup must be a JSON object.");
  const joint=Object.hasOwn(data,"config")||Object.hasOwn(data,"optics");
  if(joint&&data.format!==undefined&&(data.format!=="diodesim-setup"||data.version!==1))throw Error("Unrecognized setup file format.");
  const config=mergeSetupPatch(source,joint?(data.config??{}):data);
  const nextOptics=globalThis.DiodeOptics.validate(mergeSetupPatch(opticsFromConfiguration(config,optics),joint?(data.optics??{}):{}));
  globalThis.DiodeOptics.calculate(nextOptics);
  return {config:{...configurationWithOptics(config,nextOptics,config.temporal_filter_enabled),arm_mode:config.arm_mode},optics:nextOptics};
}
function syncSetupToOptics(key){
  if(!globalThis.DiodeOpticsUI||!["wavelength_nm","gain_length_mm","absorber_length_mm","group_index","stripe_width_um"].includes(key))return;
  try{globalThis.DiodeOpticsUI.setConfig(opticsFromConfiguration(readSetupFields(),globalThis.DiodeOpticsUI.getConfig()),false);}
  catch{/* Keep incomplete numeric edits editable; validation reports errors on use. */}
}
globalThis.testConfigurationFromEditors=function() {
  if(!draft||!globalThis.DiodeOpticsUI)throw Error("Wait for Setup and Optics to finish loading.");
  return readDraft();
};
globalThis.opticsChanged=function(optics,keepTemporal){
  if(!draft)return;
  const source=readSetupFields();
  draft={...configurationWithOptics(source,optics,keepTemporal),arm_mode:source.arm_mode};
  buildForm();
};
function restoreSetupEditors(source,restoreGeometry=true){
  draft={...source};buildForm();
  $("optics-keep-temporal").checked=draft.temporal_filter_enabled;
  if(globalThis.DiodeOpticsUI){
    const optics=restoreGeometry&&source.optics_geometry?opticsFromConfiguration(source,globalThis.DiodeOpticsUI.getConfig()):globalThis.DiodeOpticsUI.getConfig();
    globalThis.DiodeOpticsUI.setConfig(optics);
  }
};
async function analyze(){await api("/api/analyze",{m2:$("m2").checked,compression_gdd_ps2:Number($("compressor").value)});}

bind("new-run",async()=>{
  const roundtrips=increment(), graphics_interval=graphicsInterval();
  const v=await api("/api/validate",{config:readDraft()});
  await api("/api/reset",{config:v.config});
  fixedMapPeak=null;
  await api("/api/advance",{roundtrips,graphics_interval});
  message("New numerical run started from noise.");
});
bind("continue",async()=>{
  const result=await api("/api/advance",{roundtrips:increment(),graphics_interval:graphicsInterval(),updates:continueUpdates()});
  const changed=Object.keys(result.updated||{});
  let text=changed.length?"Continuing with updated "+changed.map(key=>continuableParameters[key]).join(", ")+"; fields, carriers and random streams are preserved.":"Continuing the existing state and random streams.";
  if(result.filter_history_padded_samples)text+=` The larger GDD filter needs ${result.filter_history_padded_samples} older samples (${fmt(result.filter_history_padding_ps,3)} ps) that were not retained; only that history prefix is zero-filled, so expect a brief filter transient.`;
  if(changed.includes("grating_gdd_ps2")&&!result.grating_filter_active)text+=" Grating GDD is stored but inactive because the current run bypasses the temporal filter.";
  message(text);
});
bind("pause",async()=>{await api("/api/pause",{});message("Pause requested at the next round-trip boundary.");});
bind("checkpoint",async()=>{const info=await api("/api/checkpoint",{label:$("checkpoint-label").value||"Saved run"});await refreshRuns();$("saved-runs").value=info.id;message("Checkpoint saved, including all random-generator states.");});
$("show-saved").onclick=()=>{$("saved-panel").open=!$("saved-panel").open;};
bind("refresh-runs",refreshRuns);
bind("load-checkpoint",async()=>{await api("/api/load",{id:selectedRun()});await refreshState();restoreSetupEditors(state.snapshot.config);fixedMapPeak=null;message("Checkpoint restored. Continue advances from its saved state.");});
bind("download-checkpoint",async()=>{const id=selectedRun();const a=document.createElement("a");a.href=`/api/checkpoints/${id}`;a.download=`diodesim-${id}.npz`;a.click();});
$("import-checkpoint").onchange=e=>action(async()=>{const f=e.target.files[0];if(!f)return;if(f.size>200000000)throw new Error("Portable checkpoint upload limit is 200 MB");await api("/api/import",await f.arrayBuffer(),true);await refreshState();restoreSetupEditors(state.snapshot.config);await refreshRuns();fixedMapPeak=null;message("Portable checkpoint imported and restored.");e.target.value="";});
bind("validate",async()=>{const v=await api("/api/validate",{config:readDraft()});showEstimate(v.derived);message("Draft configuration is valid; the current simulation is unchanged.");});
bind("regenerate-seed",async()=>{const value=new Uint32Array(1);crypto.getRandomValues(value);draft.seed=value[0];$("config-seed").value=draft.seed;message("New draft seed selected. Start new run to use it; Continue preserves the current streams.");});
bind("save-config",async()=>{const config=readDraft(),optics=globalThis.DiodeOpticsUI.getConfig();const v=await api("/api/validate",{config});download("diodesim-setup.json",{format:"diodesim-setup",version:1,config:v.config,optics});});
$("import-config").onchange=e=>action(async()=>{
  try{
    const f=e.target.files[0];if(!f)return;if(f.size>1000000)throw Error("Setup file is too large.");
    const next=setupImport(JSON.parse(await f.text()),readSetupFields(),globalThis.DiodeOpticsUI.getConfig());
    const v=await api("/api/validate",{config:next.config});
    draft=v.config;buildForm();$("optics-keep-temporal").checked=draft.temporal_filter_enabled;
    globalThis.DiodeOpticsUI.setConfig(next.optics);showEstimate(v.derived);
    message("Setup loaded, including supplied optics. Omitted fields were preserved. Start new run to apply it.");
  }finally{e.target.value="";}
});
bind("reset-draft",async()=>{draft={...defaults};buildForm();$("optics-keep-temporal").checked=draft.temporal_filter_enabled;globalThis.DiodeOpticsUI.setConfig(globalThis.DiodeOptics.defaults());message("Setup and optics restored to defaults. Current run is unchanged.");});
for(let i=0;i<3;i++)$("probe-x-"+i).oninput=()=>{$("probe-x-"+i).dataset.edited="true";};
bind("apply-probes",async()=>{
  const inputs=Array.from({length:3},(_,i)=>$("probe-x-"+i));
  if(inputs.some(input=>!input.value.trim()))throw Error("Enter all three x positions.");
  await api("/api/probes",{x_um:inputs.map(input=>Number(input.value))});
  inputs.forEach(input=>delete input.dataset.edited);
  message("Probe positions applied. Continue for one round trip to collect their traces; the physical state is preserved.");
});
bind("analyze",analyze);$("m2").onchange=()=>action(analyze);
$("spectrum-axis").onchange=drawOpticalSpectrum;
$("diode-moment").onchange=()=>{globalThis.DiodeMovie?.exit(false);diodeMoment=$("diode-moment").value;drawAll();};
$("observation").onchange=render;$("slice-z").oninput=()=>{$("slice-label").textContent=Number($("slice-z").value).toFixed(2)+" mm";drawAll();};
$("fixed-scale").onchange=()=>{fixedMapPeak=$("fixed-scale").checked&&state?.snapshot?opticalPeak(selectedDiodeFrame()):null;drawAll();};
bind("export-traces",async()=>{if(!state?.snapshot)throw new Error("No numerical state");download("diodesim-traces.json",state.snapshot);});

async function refreshStudy(){
  const study=await api("/api/study");studyState=study;
  const terminal=["complete","stopped","error"].includes(study.status);
  if(terminal||(pendingStudyAction==="pause"&&study.status==="paused")||
      (pendingStudyAction==="resume"&&study.status==="running"))pendingStudyAction=null;
  renderCalculationStatus();if(!$("sweep-status"))return;
  $("sweep-status").textContent=`${study.status} · ${(study.completed||[]).length} / ${study.total||0} jobs · current job ${fmt((study.job_fraction||0)*100,1)}%`;
  const body=$("sweep-results");body.replaceChildren();for(const job of study.completed||[]){const tr=document.createElement("tr");for(const text of [job.value,job.seed,job.status,job.run?fmt(job.run.metrics.output_energy_pj??job.run.metrics.output_energy_au*(job.run.config.power_density_scale??1)):job.error]){const td=document.createElement("td");td.textContent=text;tr.append(td);}body.append(tr);}
}
function drawComparison(){
  if(!comparison)return;
  const [a,b]=comparison.map(r=>r.snapshot);
  for(const [suffix,label]of [["spectrum","Frequency offset (THz)"],["pulse","Local time from peak (ps)"],["spatial",null]]){
    const key=$("compare-observation").value;
    const all=suffix==="spatial"?[a.channels[key],b.channels[key]]:[a[suffix],b[suffix]];
    const x=all.flatMap(x=>x.x),y=all.flatMap(x=>x.y);
    const bounds=[Math.min(...x),Math.max(...x),Math.min(0,...y),Math.max(...y)||1];
    const xlabel=label||(all[0].unit==="mrad"?"Lateral angle (mrad)":"Lateral position (μm)");
    const ylabel=suffix==="spectrum"?"Relative power (dB)":"Normalized intensity";
    chart(`compare-a-${suffix}`,[all[0]],xlabel,ylabel,bounds);
    chart(`compare-b-${suffix}`,[{...all[1],color:colors[1]}],xlabel,ylabel,bounds);
  }
}
$("compare-observation").onchange=drawComparison;
bind("start-sweep",async()=>{
  const plan={config:readDraft(),parameter:$("sweep-parameter").value,start:Number($("sweep-start").value),stop:Number($("sweep-stop").value),step:Number($("sweep-step").value),replicates:Number($("sweep-replicates").value),roundtrips:Number($("sweep-rt").value),independent_seeds:$("sweep-independent").checked};
  const result=await api("/api/sweep",plan);message(`Started a ${result.jobs}-job sweep in a separate worker.`);await refreshStudy();
});
for(const [id,actionName]of [["pause-sweep","pause"],["resume-sweep","resume"],["stop-sweep","stop"]])bind(id,async()=>{await api(`/api/study/${actionName}`,{});pendingStudyAction=actionName;await refreshStudy();});
bind("export-sweep",async()=>{if(!studyState?.plan)throw new Error("No sweep to export");download("diodesim-sweep.json",studyState);});
bind("compare",async()=>{if(!$("compare-a").value||!$("compare-b").value)throw new Error("Save two runs before comparing");comparison=await Promise.all([$("compare-a").value,$("compare-b").value].map(id=>api(`/api/runs/${id}`)));const [a,b]=comparison;$("compare-a-title").textContent=a.info.label;$("compare-b-title").textContent=b.info.label;const differences=Object.keys(a.info.config).filter(k=>JSON.stringify(a.info.config[k])!==JSON.stringify(b.info.config[k])).map(k=>`${k}: ${JSON.stringify(a.info.config[k])} → ${JSON.stringify(b.info.config[k])}`);$("config-diff").textContent=`A: RT ${a.info.roundtrip}, ${a.info.solver}\nB: RT ${b.info.roundtrip}, ${b.info.solver}\nDifferences:\n${differences.join("\n")||"None"}`;drawComparison();});
bind("export-comparison",async()=>{if(!comparison)throw new Error("Select and compare runs first");download("diodesim-comparison.json",comparison);});

window.addEventListener("hashchange",view);window.addEventListener("resize",()=>requestAnimationFrame(drawAll));
async function poll(){
  if(polling)return;
  const mainActive=["starting","running","recording"].includes(state?.status);
  const studyActive=pendingStudyAction||["starting","running","pausing"].includes(studyState?.status);
  if(!mainActive&&!studyActive)return;
  polling=true;
  try{if(mainActive)await refreshState();if(studyActive)await refreshStudy();}
  catch(e){$("connection").textContent="Disconnected";$("connection").className="badge amber";}
  finally{polling=false;}
}
view();
(async()=>{try{const d=await api("/api/defaults");defaults=d.config;restoreSetupEditors(defaults);showEstimate(d.derived);await refreshState();if(state.snapshot){restoreSetupEditors(state.snapshot.config,false);}await refreshRuns();view();await refreshStudy();setInterval(poll,1000);}catch(e){message(e.message,true);}})();
