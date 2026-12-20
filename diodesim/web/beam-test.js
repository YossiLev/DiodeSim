"use strict";
(function(){
  let snapshot=null,status="paused",progress={},revision=null,busy=false,polling=false;
  let sweep={status:"idle",completed:[],total:0};
  const sweepLabels={absorber_bias_v:"Absorber reverse bias (V)",gain_current_a:"Gain current (A)",
    grating_gdd_ps2:"Grating GDD (ps²)",output_fraction:"Output extracted power fraction",
    initial_energy_pj:"Initial pulse energy (pJ)"};
  function shown(){return !$("beamtest").hidden;}
  function controls(){
    const running=status==="running";
    for(const id of ["test-create","test-advance","test-round","test-lineout","test-align","test-shift-reset"])
      $(id).disabled=busy||running||(id!=="test-create"&&!snapshot);
    $("test-pause").disabled=busy||!running;
    $("test-sweep-start").disabled=busy||sweep.status==="running";
    $("test-sweep-stop").disabled=busy||sweep.status!=="running";
    $("test-sweep-export").disabled=!sweep.plan;
    $("test-sweep-status").textContent=`${sweep.status} · ${sweep.completed.length} / ${sweep.total} points`+
      (sweep.status==="running"?` · value ${fmt(sweep.current_value,6)} · step ${fmt(sweep.current_step,0)} / ${fmt(sweep.steps,0)}`:"");
    const switches=[["test-gain","gain_enabled","Gain"],
      ["test-absorber","absorber_enabled","Absorber"],
      ["test-passive","passive_losses_enabled","Passive losses"]];
    const active=snapshot?.test_options;
    const pending=active&&switches.some(([id,key])=>$(id).checked!==active[key]);
    $("test-active-interactions").textContent=active
      ? `Active test: ${switches.map(([,key,label])=>`${label} ${active[key]?"ON":"OFF"}`).join(" · ")}.${pending?" Checkbox changes are pending: press Create / reset test pulse to apply them. Advancing keeps the active settings above.":""}`
      : "Switches apply when you create the test pulse.";
    $("test-active-interactions").classList.toggle("warning",!!pending);
    $("test-progress").textContent=snapshot
      ? `${status} · step ${fmt(progress.step??snapshot.step,0)}${running?` / ${fmt(progress.target_step,0)}`:""} · Δt ${fmt(snapshot.dt_ps,5)} ps · ${fmt(snapshot.roundtrip_steps,0)} steps / RT · ${fmt((progress.step??snapshot.step)*snapshot.dt_ps,3)} ps elapsed`
      : "Create an initial pulse first. Main simulation controls are separate.";
  }
  async function refresh(){
    if(polling)return;
    polling=true;
    try{
      const [result,sweepResult]=await Promise.all([
        api("/api/test/state"+(revision?"?since_snapshot="+encodeURIComponent(revision):"")),
        api("/api/test/sweep")]);
      sweep=sweepResult;
      status=result.status;progress=result.progress||{};
      if(Object.prototype.hasOwnProperty.call(result,"snapshot"))snapshot=result.snapshot;
      if(result.snapshot_revision)revision=result.snapshot_revision;
      if(result.error)message(result.error,true);
      controls();if(shown())redraw();
    }finally{polling=false;}
  }
  async function run(fn){
    if(busy)return;
    busy=true;controls();
    try{await fn();await refresh();}catch(error){message(error.message,true);}
    finally{busy=false;controls();}
  }
  function read(id){const input=$(id);if(!input.value.trim())throw Error("Fill all test parameters.");const n=Number(input.value);if(!Number.isFinite(n))throw Error("Use finite test parameters.");return n;}
  async function lineout(){await api("/api/test/lineout",{x_um:read("test-x"),shift_ps:read("test-shift"),view_ps:read("test-view")});}
  function definition(){return {config:globalThis.testConfigurationFromEditors(),pulse:{
      duration_ps:read("test-duration"),width_um:read("test-width"),energy_pj:read("test-energy"),
      position_mm:read("test-position"),order:read("test-order"),
      direction:$("test-direction").value,gain_enabled:$("test-gain").checked,
      absorber_enabled:$("test-absorber").checked,passive_losses_enabled:$("test-passive").checked}};}
  $("test-create").onclick=()=>run(async()=>{
    await api("/api/test/initialize",definition());
    $("test-x").value="0";$("test-shift").value="0";
  });
  $("test-advance").onclick=()=>run(()=>api("/api/test/advance",{steps:read("test-steps")}));
  $("test-round").onclick=()=>run(()=>api("/api/test/advance",{steps:snapshot.roundtrip_steps}));
  $("test-pause").onclick=()=>run(()=>api("/api/test/pause",{}));
  $("test-sweep-start").onclick=()=>run(()=>api("/api/test/sweep",{...definition(),
    parameter:$("test-sweep-parameter").value,start:read("test-sweep-from"),stop:read("test-sweep-through"),
    step:read("test-sweep-increment"),steps:read("test-sweep-steps"),
    profile_x_um:read("test-sweep-profile-x"),profile_window_ps:read("test-sweep-profile-window")}));
  $("test-sweep-stop").onclick=()=>run(()=>api("/api/test/sweep/stop",{}));
  $("test-sweep-export").onclick=()=>download("diodesim-pulse-sweep.json",sweep);
  for(const id of ["test-gain","test-absorber","test-passive"])$(id).onchange=controls;
  $("test-lineout").onclick=()=>run(lineout);
  $("test-view").onchange=()=>{if(snapshot&&status!=="running")run(lineout);};
  $("test-x").onchange=()=>{if(snapshot&&status!=="running")run(lineout);};
  $("test-shift").onchange=()=>{if(snapshot&&status!=="running")run(lineout);};
  $("test-align").onclick=()=>run(async()=>{$("test-shift").value=snapshot.peak_shift_ps;await lineout();});
  $("test-shift-reset").onclick=()=>run(async()=>{$("test-shift").value=0;await lineout();});
  function redraw(){
    controls();if(!shown())return;
    const completed=sweep.completed.filter(p=>p.status==="complete");
    chart("test-sweep-chart",[{x:completed.map(p=>p.value),y:completed.map(p=>p.energy_pj),points:true}],
      sweepLabels[sweep.plan?.parameter]||"Swept parameter","Final stored-field energy (pJ)");
    const profiles=completed.filter(p=>p.profile);
    const profileColor=i=>`hsl(${(i*137.508)%360},65%,38%)`;
    chart("test-sweep-profiles",profiles.map((p,i)=>({...p.profile,color:profileColor(i)})),
      "Time from each final pulse peak (ps)","Power density (W/μm)");
    for(const section of ["absorber","gain"]){
      chart(`test-sweep-${section}-history`,profiles.map((p,i)=>p.carrier_history
        ? {...p.carrier_history[section],color:profileColor(i)} : {x:[],y:[],color:profileColor(i)}),
        "Elapsed simulation time (ps)",`${section==="gain"?"Gain":"Absorber"} population N`,
        [0,Math.max(1,...profiles.map(p=>p.elapsed_ps)),0,1]);
    }
    const carrierSample=profiles.find(p=>p.carrier_history)?.carrier_history;
    $("test-sweep-carrier-caption").textContent=carrierSample
      ? `Carrier histories at x=${fmt(carrierSample.actual_x_um,3)} μm (requested ${fmt(carrierSample.requested_x_um,3)} μm), absorber z=${fmt(carrierSample.absorber.z_mm,4)} mm and gain z=${fmt(carrierSample.gain.z_mm,4)} mm. Fixed N scale 0–1; time starts at pulse initialization, without peak alignment. Colors match the final pulse curves.`
      : "Each run records N at the represented z center of each section and the selected overlay x. Colors match the final pulse curves.";
    const legend=$("test-sweep-profile-legend");legend.replaceChildren();
    for(const [i,point] of profiles.entries()){
      const item=document.createElement("span");
      item.style.borderLeft=`4px solid ${profileColor(i)}`;
      item.textContent=`${sweepLabels[sweep.plan.parameter]||sweep.plan.parameter}: ${fmt(point.value,6)}`;
      legend.append(item);
    }
    $("test-sweep-profile-caption").textContent=profiles.length
      ? `Final pulses at requested x=${fmt(profiles[0].profile.requested_x_um,3)} μm (sampled x=${fmt(profiles[0].profile.actual_x_um,3)} μm). Each peak is aligned at 0 ps; shared intensity scale, no individual normalization. Window ${fmt(profiles[0].profile.window_ps,3)} ps. Coordinates/window were captured at Start sweep.`
      : "Completed runs will appear here in different colors. Peaks align at 0 ps; intensity is not independently normalized.";
    const tbody=$("test-sweep-results");tbody.replaceChildren();
    for(const point of sweep.completed){
      const row=document.createElement("tr");
      for(const value of [fmt(point.value,6),point.status,point.status==="complete"?fmt(point.energy_pj,8):point.error,
        fmt(point.energy_ratio,6),fmt(point.elapsed_ps,5)]){
        const cell=document.createElement("td");cell.textContent=value;row.append(cell);
      }tbody.append(row);
    }
    if(!snapshot)return;
    const s=snapshot;
    $("test-scale-source").textContent=`This test uses Setup power-density scale ${fmt(s.config.power_density_scale??1,6)} W/(µm·a.u.). Setup edits apply on the next Create/reset or Start sweep.`;
    chart("test-chart",[s.initial,{...s.current,color:colors[1],dashed:true}],
      "Unfolded cavity travel time from left facet, heading right (ps)","Power density (W/μm)");
    $("test-initial-energy").textContent=fmt(s.initial_energy_pj,6)+" pJ";
    $("test-current-energy").textContent=fmt(s.energy_pj,6)+" pJ";
    $("test-energy-ratio").textContent=fmt(s.energy_ratio,6);
    $("test-carrier-means").textContent=`${fmt(s.carriers.gain_mean,5)} / ${fmt(s.carriers.absorber_mean,5)}`;
    $("test-warning").textContent=s.warnings.join(" ");
    $("test-lineout-caption").textContent=`Original: solid teal; current: dashed orange. x=${fmt(s.requested_x_um,3)} μm, sampled x=${fmt(s.actual_x_um,3)} μm. Shared scale; no independent normalization. Position limits ${fmt(s.position_limits_mm[0],3)} to ${fmt(s.position_limits_mm[1],3)} mm. First segment: +z diode, then right arm, −z diode, left arm. Arm x is a facet reference.`;
    const p=canvasContext($("test-carriers"));if(!p)return;
    const {ctx,w,h}=p,l=55*textScale,r=22*textScale,t=28*textScale,b=42*textScale;
    const length=s.config.gain_length_mm+s.config.absorber_length_mm;
    ctx.clearRect(0,0,w,h);ctx.imageSmoothingEnabled=false;
    paintMapBand(ctx,s.carriers.values,s.carriers.x_um.length,1,l,t,w-l-r,h-t-b);
    ctx.font=`${10*textScale}px system-ui`;ctx.fillStyle="#617c89";ctx.textAlign="center";
    for(let i=0;i<5;i++)ctx.fillText(fmt(i*length/4,2),l+(w-l-r)*i/4,h-23*textScale);
    ctx.fillText("z from left facet (mm)",(w+l-r)/2,h-6*textScale);
    ctx.textAlign="right";ctx.fillText(fmt(s.config.window_width_um/2,0),l-5,t+4);ctx.fillText("0",l-5,(h+t-b)/2);ctx.fillText(fmt(-s.config.window_width_um/2,0),l-5,h-b);
    ctx.fillText("N · fixed scale0–1",w-r,14*textScale);ctx.textAlign="left";ctx.fillText("x (μm)",5,13*textScale);
    const boundary=s.config.orientation==="absorber_right"?s.config.gain_length_mm:s.config.absorber_length_mm;
    ctx.strokeStyle=colors[1];ctx.setLineDash([4,4]);ctx.beginPath();ctx.moveTo(l+(w-l-r)*boundary/length,t);ctx.lineTo(l+(w-l-r)*boundary/length,h-b);ctx.stroke();ctx.setLineDash([]);
    $("test-carrier-caption").textContent=`Shared instantaneous N at step ${s.step}. Dashed boundary separates gain and absorber. Scale0–1. Carriers start at the biased no-light steady state.`;
  }
  globalThis.DiodeBeamTest={redraw,refresh,getState:()=>snapshot,getSweep:()=>sweep};
  window.addEventListener("hashchange",()=>{if(shown())refresh().catch(e=>message(e.message,true));});
  setInterval(()=>{if(shown()||status==="running"||sweep.status==="running")refresh().catch(e=>message(e.message,true));},1000);
  if(shown())refresh().catch(e=>message(e.message,true));
  controls();
})();
