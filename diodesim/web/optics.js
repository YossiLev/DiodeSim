/* Browser geometry workbench; explicit staging changes only the new-run draft. */
(function() {
  "use strict";
  const M=globalThis.DiodeOptics, $=id=>document.getElementById(id), key="diodesim.optics.v1";
  let config=M.defaults(), result=null, renderKey="";
  const number=(n,d=3)=>n!==0&&(Math.abs(n)<1e-4||Math.abs(n)>=1e8)?n.toExponential(d-1):n.toLocaleString(undefined,{maximumSignificantDigits:d});
  const get=path=>path.split(".").reduce((v,k)=>v[k],config);
  function set(path,value){const parts=path.split("."),last=parts.pop();parts.reduce((v,k)=>v[k],config)[last]=value;}
  try {const saved=localStorage.getItem(key);if(saved)config=M.validate(JSON.parse(saved));}catch{/* Invalid/blocked storage leaves defaults. */}
  function field(parent,label,path,options=null,hint="") {
    const wrap=document.createElement("div"),l=document.createElement("label"),id="opt-"+path.replaceAll(".","-");l.htmlFor=id;l.textContent=label;
    if(path==="sourceMode"||path==="angleConvention")wrap.className="wide";
    const input=document.createElement(options?"select":"input");input.id=id;input.dataset.opticsPath=path;
    if(options)for(const [value,text]of options){const o=document.createElement("option");o.value=value;o.textContent=text;input.append(o);}
    else {input.type="number";input.step="any";input.inputMode="decimal";}
    input.value=get(path);input.addEventListener(options?"change":"input",()=>{
      set(path,options?input.value:Number(input.value));update();
    });
    wrap.append(l,input);if(hint){const p=document.createElement("p");p.className="hint";p.textContent=hint;wrap.append(p);}parent.append(wrap);
  }
  function build() {
    $("optics-source-fields").replaceChildren();
    const shared=$("optics-source-fields");
    field(shared,"Wavelength (nm)","wavelengthNm");field(shared,"Diode length (mm)","diodeLengthMm");
    field(shared,"Diode group index nɡ · timing only","diodeGroupIndex",null,"Independent estimate for pulse transit through the chip.");
    field(shared,"Pulse spacing / cavity round-trip time","pulseSeparationFraction",null,"0.5 = two equally spaced pulses. Other values between 0 and 1 can give two meeting locations.");
    field(shared,"Horizontal opening · full width (µm)","apertureSlowUm");field(shared,"Vertical opening · full height (µm)","apertureFastUm");
    field(shared,"Gaussian source specified by","sourceMode",[["angle","Divergence → derive waist"],["waist","Waist → derive divergence"]]);
    field(shared,"Interpret entered divergence as","angleConvention",[["full","Full angle between both edges"],["half","Half-angle from the optical axis"]],"All divergence inputs refer to 1/e² intensity edges.");
    for(const side of ["left","right"]) {
      const holder=$("optics-"+side+"-fields");holder.replaceChildren();
      field(holder,"Flat mirror · distance from facet (mm)",side+".mirrorMm");
      for(const [axis,name]of [["slow","Slow / horizontal"],["fast","Fast / vertical"]]) {
        const h=document.createElement("h3");h.className="wide optics-subhead";h.textContent=name+" emission";holder.append(h);
        field(holder,"Opening angle (degrees)",`${side}.${axis}.angleDeg`);
        field(holder,"Waist radius w₀ at facet (µm)",`${side}.${axis}.waistUm`,null,"Radius, not diameter. Used only in waist mode.");
      }
      for(let i=0;i<2;i++) {
        const base=`${side}.lenses.${i}`,h=document.createElement("h3");h.className="wide optics-subhead";h.textContent="Lens "+(i+1);holder.append(h);
        field(holder,"Type",base+".type",[["spherical","Spherical · both axes"],["cylindrical","Cylindrical · one axis"],["none","Removed / bypassed"]]);
        field(holder,"Cylindrical powered axis",base+".axis",[["slow","Slow / horizontal"],["fast","Fast / vertical"]]);
        field(holder,"Distance from own facet (mm)",base+".positionMm");
        field(holder,"Focal length in air (mm)",base+".focalMm",null,"Positive: converging. Negative: diverging.");
      }
    }
    sync();
  }
  function sync() {
    document.querySelectorAll("[data-optics-path]").forEach(input=>{
      const path=input.dataset.opticsPath;
      input.disabled=(path.endsWith("angleDeg")&&config.sourceMode!=="angle")||(path.endsWith("waistUm")&&config.sourceMode!=="waist");
      if(path.includes(".lenses.")&&!path.endsWith(".type")) {
        const base=path.split(".").slice(0,3).join("."),type=get(base+".type");
        input.disabled=type==="none"||(path.endsWith(".axis")&&type!=="cylindrical");
      }
    });
    $("optics-return").checked=config.showReturn;$("optics-shared-scale").checked=config.sharedScale;
    $("optics-aspect").value=config.aspect;
    $("optics-viewport").value=config.view;$("optics-near").value=config.nearMm;
    $("optics-near").disabled=config.view!=="near";
  }
  const S=(tag,attrs={},text="")=>{const e=document.createElementNS("http://www.w3.org/2000/svg",tag);for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text)e.textContent=text;return e;};
  function visibleRange(){return config.view==="near"?[-config.diodeLengthMm/2-config.nearMm,config.diodeLengthMm/2+config.nearMm]:[-config.diodeLengthMm/2-config.left.mirrorMm,config.diodeLengthMm/2+config.right.mirrorMm];}
  function maxRadius(axis,range) {
    let max=.001;
    for(const side of ["left","right"])for(const branch of config.showReturn?["outgoing","returning"]:["outgoing"])
      for(const p of result[side][axis][branch].points)if(p.z>=range[0]&&p.z<=range[1])max=Math.max(max,p.w);
    return max;
  }
  function draw(axis,range,maxY) {
    const svg=$("optics-"+axis+"-drawing"),width=Math.max(320,svg.getBoundingClientRect().width),scale=parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--text-scale"))||1;
    const height=350*scale,left=78*scale,right=24*scale,top=58*scale,bottom=52*scale,pw=width-left-right,ph=height-top-bottom,center=top+ph/2;
    if(config.aspect==="true")maxY=ph/2/(pw/(range[1]-range[0]));
    const X=z=>left+(z-range[0])/(range[1]-range[0])*pw,Y=y=>center-y/maxY*ph/2;
    svg.setAttribute("viewBox",`0 0 ${width} ${height}`);svg.style.height=height+"px";svg.replaceChildren();
    const title=S("title",{},`${axis==="slow"?"Slow horizontal":"Fast vertical"} axis. Gaussian 1/e² beam radii in millimeters; outgoing solid, return dashed.`);svg.append(title);
    const defs=S("defs"),clip=S("clipPath",{id:"optics-clip-"+axis});clip.append(S("rect",{x:left,y:top,width:pw,height:ph}));defs.append(clip);svg.append(defs);
    const label=(x,y,text,attrs={})=>svg.append(S("text",{x,y,"font-size":12*scale,fill:"#526c7b",...attrs},text));
    for(let i=0;i<=4;i++) {
      const z=range[0]+(range[1]-range[0])*i/4,x=X(z);
      svg.append(S("line",{x1:x,x2:x,y1:top,y2:height-bottom,stroke:"#e4edef"}));label(x,height-bottom+22*scale,number(z),{"text-anchor":"middle"});
      const y=-maxY+2*maxY*i/4;
      svg.append(S("line",{x1:left,x2:width-right,y1:Y(y),y2:Y(y),stroke:"#e4edef"}));label(left-9*scale,Y(y)+4*scale,number(y),{"text-anchor":"end"});
    }
    label(left,20*scale,axis==="slow"?"Horizontal displacement x (mm)":"Vertical displacement y (mm)");
    label(left+pw/2,height-8*scale,"Cavity position z (mm) · diode center = 0",{"text-anchor":"middle"});
    const g=S("g",{"clip-path":`url(#optics-clip-${axis})`});svg.append(g);
    const color=axis==="slow"?"#087e83":"#547cb7";
    for(const side of ["left","right"]) {
      const t=result[side][axis];
      const path=points=>points.map((p,i)=>`${i?"L":"M"}${X(p.z).toFixed(3)},${Y(p.w).toFixed(3)}`).join(" ")+[...points].reverse().map(p=>`L${X(p.z).toFixed(3)},${Y(-p.w).toFixed(3)}`).join(" ")+" Z";
      g.append(S("path",{d:path(t.outgoing.points),fill:color,"fill-opacity":.16,stroke:color,"stroke-width":1.8}));
      if(config.showReturn)g.append(S("path",{d:path(t.returning.points),fill:"none",stroke:"#b96430","stroke-width":1.8,"stroke-dasharray":"6 4"}));
      const sign=side==="left"?-1:1,mirror=sign*(config.diodeLengthMm/2+config[side].mirrorMm);
      g.append(S("line",{x1:X(mirror),x2:X(mirror),y1:top,y2:height-bottom,stroke:"#243e4e","stroke-width":5}));
      if(mirror>=range[0]&&mirror<=range[1])label(X(mirror)+(side==="left"?5:-5),height-bottom-6*scale,side==="left"?"Left HR":"Right HR",{"text-anchor":side==="left"?"start":"end"});
      config[side].lenses.forEach((lens,i)=>{
        if(lens.type==="none")return;
        const z=sign*(config.diodeLengthMm/2+lens.positionMm),x=X(z),powered=lens.type==="spherical"||lens.axis===axis;
        g.append(S("line",{x1:x,x2:x,y1:top+8*scale,y2:height-bottom-8*scale,stroke:powered?"#8360a2":"#aebcc3","stroke-width":powered?2.5:1.5,"stroke-dasharray":powered?"none":"3 4"}));
        if(z>=range[0]&&z<=range[1])label(x+(side==="left"?-4:4)*scale,top-(i%2?6:24)*scale,`${side==="left"?"L":"R"}${i+1}${powered?"":" (off axis)"}`,{"text-anchor":side==="left"?"end":"start"});
      });
    }
    // Shaded chip region indicates untraced guided propagation, not chip height.
    g.append(S("rect",{x:X(-config.diodeLengthMm/2),y:top,width:X(config.diodeLengthMm/2)-X(-config.diodeLengthMm/2),height:ph,fill:"#dce4e9","fill-opacity":.8}));
    for(const z of [-config.diodeLengthMm/2,config.diodeLengthMm/2])g.append(S("line",{x1:X(z),x2:X(z),y1:top,y2:height-bottom,stroke:"#6f8190","stroke-width":1}));
    g.append(S("line",{x1:left,x2:width-right,y1:center,y2:center,stroke:"#8da5af","stroke-dasharray":"3 5"}));
    result.timing.meetings.forEach((meeting,i)=>{
      if(meeting.zMm<range[0]||meeting.zMm>range[1])return;
      const x=X(meeting.zMm);
      g.append(S("line",{x1:x,x2:x,y1:top,y2:height-bottom,stroke:"#ae3571","stroke-width":1.8,"stroke-dasharray":"2 4"}));
      g.append(S("circle",{cx:x,cy:center,r:4*scale,fill:"#ae3571"}));
      label(x,top+16*scale,`Meet${result.timing.meetings.length>1?" "+(i+1):""}`,{"text-anchor":"middle",fill:"#ae3571"});
    });
    label(X(0),top-6*scale,"Chip",{"text-anchor":"middle"});
    $("optics-"+axis+"-scale").textContent=`Edges: ±w at 1/e² intensity (13.5% of peak). ${config.aspect==="true"?"Equal longitudinal/transverse mm scales; envelope portions outside the frame are clipped.":`Transverse scale factor ×${number((ph/(2*maxY))/(pw/(range[1]-range[0])))} relative to z; page angles are not physical ray angles.`}`;
    svg.onpointermove=e=>{
      const rect=svg.getBoundingClientRect(),z=range[0]+((e.clientX-rect.left)*width/rect.width-left)/pw*(range[1]-range[0]);
      if(Math.abs(z)<config.diodeLengthMm/2){$("optics-probe").textContent=`z = ${number(z)} mm · guided region inside chip; no free-space Gaussian trace here.`;return;}
      const side=z<0?"left":"right",t=result[side][axis],u=Math.abs(z)-config.diodeLengthMm/2;
      if(u<0||u>config[side].mirrorMm)return;
      const closest=points=>points.reduce((best,p)=>Math.abs(p.z-z)<Math.abs(best.z-z)?p:best,points[0]);
      $("optics-probe").textContent=`${axis} · ${side} arm · ${number(u)} mm from facet · outgoing diameter ${number(closest(t.outgoing.points).w*2)} mm${config.showReturn?` · return diameter ${number(closest(t.returning.points).w*2)} mm`:""} (nearest plotted sample).`;
    };
  }
  function timingSummary() {
    const t=result.timing,body=$("optics-timing-readings");body.replaceChildren();
    for(const side of ["left","right"]) {
      const row=document.createElement("tr");
      for(const text of [side,number(config[side].mirrorMm,6)+" mm",number(t[side].oneWayPs/1000,6)+" ns",number(t[side].returnDelayPs/1000,6)+" ns"]){const cell=document.createElement("td");cell.textContent=text;row.append(cell);}body.append(row);
    }
    $("optics-cavity-timing").textContent=`Diode transit (one way): ${number(t.diodeTransitPs,6)} ps · full cavity round trip: ${number(t.cavityRoundtripPs/1000,6)} ns · cavity 1/T: ${number(t.cavityFrequencyMHz,6)} MHz · pulse spacing: ${number(t.pulseSeparationPs/1000,6)} ns.`;
    const meetings=$("optics-meetings");meetings.replaceChildren();
    t.meetings.forEach((p,i)=>{const item=document.createElement("p");item.textContent=`${t.meetings.length>1?"Meeting "+(i+1)+": ":"Meeting: "}${p.region} · z = ${number(p.zMm,7)} mm from diode center · ${number(p.fromLeftFacetMm,7)} mm from left facet.`;meetings.append(item);});
    $("optics-meeting-convention").textContent=t.meetings.length===1
      ? "Two equally spaced pulses (half a round trip apart): meeting is at the group-delay midpoint between mirrors. This is a kinematic prediction, not simulated pulse formation."
      : `Assumed pulse spacing is ${number(t.pulseSeparationFraction*100,5)}% of the full round trip. Two distinct locations are predicted; geometry alone does not fix pulse spacing.`;
    const matrixBody=$("optics-arm-matrices");matrixBody.replaceChildren();
    const matrixCell=m=>{
      const cell=document.createElement("td"),grid=document.createElement("div");grid.className="optics-matrix";
      for(const [label,value,unit]of [["A",m[0],""],["B",m[1]," mm"],["C",m[2]," /mm"],["D",m[3],""]]){
        const element=document.createElement("span");element.textContent=`${label} = ${number(value,7)}${unit}`;grid.append(element);
      }
      cell.append(grid);return cell;
    };
    for(const side of ["left","right"])for(const axis of ["slow","fast"]) {
      const tr=document.createElement("tr"),name=document.createElement("td");name.textContent=side+" · "+axis;
      tr.append(name,matrixCell(result[side][axis].oneWayMatrix),matrixCell(result[side][axis].matrix));matrixBody.append(tr);
    }
  }
  function summary() {
    const body=$("optics-readings");body.replaceChildren();
    for(const side of ["left","right"])for(const axis of ["slow","fast"]) {
      const t=result[side][axis],row=document.createElement("tr");
      for(const value of [side+" · "+axis,number(t.source.w0*2000)+" µm",number(t.source.theta*360/Math.PI)+"°",number(t.mirrorRadius*2)+" mm",number(t.returnRadius*2000)+" µm"]){const cell=document.createElement("td");cell.textContent=value;row.append(cell);}body.append(row);
    }
    const matrices=[];
    for(const side of ["left","right"])for(const axis of ["slow","fast"]) {
      const [a,b,c,d]=result[side][axis].matrix;const one=result[side][axis].oneWayMatrix;
      matrices.push(`${side} / ${axis} · facet → mirror: A=${number(one[0],6)}, B=${number(one[1],6)} mm, C=${number(one[2],6)} /mm, D=${number(one[3],6)}`);
      matrices.push(`${side} / ${axis} · facet → mirror → facet: A=${number(a,6)}, B=${number(b,6)} mm, C=${number(c,6)} /mm, D=${number(d,6)}`);
    }
    $("optics-matrices").textContent=matrices.join("\n");
    timingSummary();
    const warnings=$("optics-warnings");warnings.replaceChildren();warnings.hidden=!result.warnings.length;
    for(const text of result.warnings){const p=document.createElement("p");p.textContent=text;warnings.append(p);}
  }
  function redraw(force=false) {
    if(!result||$("optics").hidden||!$("optics-error").hidden)return;
    const next=JSON.stringify(config)+$("optics-slow-drawing").getBoundingClientRect().width+getComputedStyle(document.documentElement).getPropertyValue("--text-scale");
    if(!force&&next===renderKey)return;renderKey=next;
    const range=visibleRange(),slow=maxRadius("slow",range)*1.15,fast=maxRadius("fast",range)*1.15;
    draw("slow",range,config.sharedScale?Math.max(slow,fast):slow);draw("fast",range,config.sharedScale?Math.max(slow,fast):fast);
  }
  function update() {
    sync();
    try {result=M.calculate(config);$("optics-error").hidden=true;summary();renderKey="";redraw();
      try{localStorage.setItem(key,JSON.stringify(config));}catch{/* Still usable without storage. */}
    }catch(error){$("optics-error").hidden=false;$("optics-error").textContent=error.message+" Drawing retains the last valid geometry.";}
  }
  for(const [id,path]of [["optics-return","showReturn"],["optics-shared-scale","sharedScale"]])$(id).onchange=()=>{config[path]=$(id).checked;update();};
  $("optics-aspect").onchange=()=>{config.aspect=$("optics-aspect").value;update();};
  $("optics-viewport").onchange=()=>{config.view=$("optics-viewport").value;update();};
  $("optics-near").oninput=()=>{config.nearMm=Number($("optics-near").value);update();};
  $("optics-apply").onclick=async()=>{
    const button=$("optics-apply");button.disabled=true;
    try {M.validate(config);await globalThis.applyOpticsToSimulationDraft(structuredClone(config),$("optics-keep-temporal").checked);}
    catch(error){$("optics-error").hidden=false;$("optics-error").textContent="Could not stage geometry: "+error.message;}
    finally{button.disabled=false;}
  };
  $("optics-reset").onclick=()=>{config=M.defaults();build();update();};
  $("optics-copy-left").onclick=()=>{config.right=structuredClone(config.left);build();update();};
  $("optics-save").onclick=()=>{
    try{M.validate(config);const url=URL.createObjectURL(new Blob([JSON.stringify(config,null,2)],{type:"application/json"})),a=document.createElement("a");a.href=url;a.download="diodesim-optics.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(error){$("optics-error").hidden=false;$("optics-error").textContent=error.message;}
  };
  $("optics-load").onchange=async e=>{
    try {const file=e.target.files[0];if(!file)return;if(file.size>100000)throw Error("Optics file is too large.");const imported=M.validate(JSON.parse(await file.text()));M.calculate(imported);config=imported;build();update();}
    catch(error){$("optics-error").hidden=false;$("optics-error").textContent="Could not load optics: "+error.message;}finally{e.target.value="";}
  };
  globalThis.DiodeOpticsUI={redraw,getConfig:()=>structuredClone(config),getResult:()=>result};
  build();update();
})();
