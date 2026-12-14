"use strict";

// Cyclic envelope-phase colors; brightness carries only intensity confidence.
(function(root){
  const tau=2*Math.PI;
  function color(phase,intensity,reference,threshold=.1){
    const hue=((phase%tau)+tau)%tau*360/tau;
    const saturation=.85,lightness=.45,a=saturation*Math.min(lightness,1-lightness);
    const weight=Math.sqrt(Math.max(0,Math.min(1,intensity/Math.max(reference*threshold,1e-300))));
    return [0,8,4].map(n=>{
      const k=(n+hue/30)%12,channel=lightness-a*Math.max(-1,Math.min(k-3,9-k,1));
      return Math.round(255*(1-weight+weight*channel));
    });
  }
  const api={color,mode:"intensity",threshold:.1};
  root.DiodePhase=api;
  if(typeof module!=="undefined")module.exports=api;
  if(typeof document==="undefined")return;
  const savedKey="diodesim.phaseView.v1";
  try{const saved=JSON.parse(localStorage.getItem(savedKey)||"null");if(saved){
    if(["intensity","phase","both"].includes(saved.mode))api.mode=saved.mode;
    if(Number.isFinite(saved.threshold))api.threshold=Math.max(.001,Math.min(1,saved.threshold));
  }}catch{/* Presentation preferences do not affect numerical state. */}
  const radios=[...document.querySelectorAll('input[name="beam-view"]')],fade=document.getElementById("phase-fade");
  radios.forEach(r=>{r.checked=r.value===api.mode;r.onchange=()=>{api.mode=r.value;save();};});
  fade.value=api.threshold*100;
  fade.oninput=()=>{const v=Number(fade.value);if(!Number.isFinite(v)||v<.1||v>100)return;api.threshold=v/100;save();};
  function save(){
    try{localStorage.setItem(savedKey,JSON.stringify({mode:api.mode,threshold:api.threshold}));}catch{}
    if(typeof drawDiode==="function"&&state?.snapshot)drawDiode();
  }
  const legend=document.getElementById("phase-colorbar");
  legend.style.background="linear-gradient(to right,"+Array.from({length:65},(_,i)=>`rgb(${color(tau*i/64,1,1,1).join(",")}) ${i/64*100}%`).join(",")+")";
  api.sync=function(frame){
    const intensity=api.mode!=="phase",phase=api.mode!=="intensity";
    for(const side of ["plus","minus"]){
      document.getElementById(side+"-intensity-card").hidden=!intensity;
      document.getElementById(side+"-phase-card").hidden=!phase;
    }
    document.getElementById("phase-key").hidden=!phase;
    const missing=phase&&!frame.phases;
    document.getElementById("phase-availability").hidden=!missing;
    document.getElementById("phase-availability").textContent=missing?"This older captured moment has no saved phase. Choose Current state or continue for a complete round trip to capture phase.":"";
  };
})(globalThis);
