"use strict";
(function(){
  let snapshot=null,status="paused",progress={},revision=null,busy=false,polling=false;
  let sweep={status:"idle",completed:[],total:0};
  const sweepLabels={absorber_bias_v:"Absorber reverse bias (V)",gain_current_a:"Gain current (A)",
    gain_recovery_ps:"Gain recovery (ps)",absorber_recovery_ps:"Absorber recovery at 4.8 V (ps)",
    grating_gdd_ps2:"Grating GDD (ps²)",output_fraction:"Output extracted power fraction",
    initial_energy_pj:"Initial pulse energy (pJ)",duration_ps:"Intensity FWHM (ps)"};
  const profileColor=i=>`hsl(${(i*137.508)%360},65%,38%)`;
  const initialColor="#253647";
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
  async function lineout(){await api("/api/test/lineout",{x_um:read("test-x"),shift_ps:read("test-shift"),view_ps:read("test-view"),plot_shift_ps:read("test-plot-shift"),
    spatial_x_um:read("test-spatial-x"),spatial_half_range_mm:read("test-spatial-range")});}
  function definition(){
    const state=$("test-direction").value;
    const pulse={
      duration_ps:read("test-duration"),width_um:read("test-width"),energy_pj:read("test-energy"),
      position_mm:read("test-position"),order:read("test-order"),
      initial_state:state,direction:state==="opposing"?"right":state,gain_enabled:$("test-gain").checked,
      absorber_enabled:$("test-absorber").checked,passive_losses_enabled:$("test-passive").checked};
    if(state==="opposing")pulse.second_pulse={
      duration_ps:read("test-second-duration"),width_um:read("test-second-width"),
      energy_pj:read("test-second-energy"),position_mm:read("test-second-position"),order:read("test-second-order")};
    return {config:globalThis.testConfigurationFromEditors(),pulse};
  }
  function initialStateControls(){$("test-second-pulse").hidden=$("test-direction").value!=="opposing";}
  $("test-direction").onchange=()=>{
    initialStateControls();
    if($("test-direction").value==="opposing")$("test-view").value="0";
  };
  $("test-create").onclick=()=>run(async()=>{
    await api("/api/test/initialize",definition());
    $("test-x").value="0";$("test-shift").value="0";
    await lineout();
  });
  $("test-advance").onclick=()=>run(()=>api("/api/test/advance",{steps:read("test-steps")}));
  $("test-round").onclick=()=>run(()=>api("/api/test/advance",{steps:snapshot.roundtrip_steps}));
  $("test-pause").onclick=()=>run(()=>api("/api/test/pause",{}));
  $("test-sweep-start").onclick=()=>run(()=>api("/api/test/sweep",{...definition(),
    parameter:$("test-sweep-parameter").value,start:read("test-sweep-from"),stop:read("test-sweep-through"),
    step:read("test-sweep-increment"),steps:read("test-sweep-steps"),
    profile_x_um:read("test-sweep-profile-x"),profile_window_ps:read("test-view")}));
  $("test-sweep-stop").onclick=()=>run(()=>api("/api/test/sweep/stop",{}));
  $("test-sweep-export").onclick=()=>download("diodesim-pulse-sweep.json",sweep);
  for(const id of ["test-sweep-profile-alignment","test-sweep-profile-scale"])$(id).onchange=redraw;
  $("test-sweep-separated").onchange=redraw;
  for(const id of ["test-gain","test-absorber","test-passive"])$(id).onchange=controls;
  $("test-lineout").onclick=()=>run(lineout);
  $("test-view").onchange=()=>{redraw();if(snapshot&&status!=="running")run(lineout);};
  $("test-x").onchange=()=>{if(snapshot&&status!=="running")run(lineout);};
  $("test-shift").onchange=()=>{if(snapshot&&status!=="running")return run(lineout);};
  $("test-plot-shift").onchange=()=>{if(snapshot&&status!=="running")return run(lineout);};
  for(const id of ["test-spatial-x","test-spatial-range"])$(id).onchange=()=>{if(snapshot&&status!=="running")return run(lineout);};
  $("test-align").onclick=()=>run(async()=>{$("test-shift").value=snapshot.peak_shift_ps;await lineout();});
  $("test-shift-reset").onclick=()=>run(async()=>{$("test-shift").value=0;await lineout();});
  function drawSweepProfiles(profiles){
    const alignTime=$("test-sweep-profile-alignment").value==="time";
    const matchTops=$("test-sweep-profile-scale").value==="tops";
    const origin=profiles[0]?.profile.peak_time_ps??0;
    const windowPs=Number($("test-view").value);
    const withWindow=profile=>({...profile,...profile.windows?.[String(windowPs)]});
    const outputTops=[];
    function displayCurve(profile, shift, color, dashed=false){
      profile=withWindow(profile);
      const peak=Math.max(0,...profile.y);
      return {
        x:profile.x.map(x=>x+shift),
        y:matchTops&&peak>0?profile.y.map(y=>y/peak):profile.y,
        color,dashed,points:profile.x.length===1
      };
    }
    const curves=profiles.map(({profile},i)=>{
      let peakTime=0;
      if(alignTime){
        peakTime=profile.peak_time_ps;
        const period=profile.roundtrip_ps;
        // Use the nearest copy on the shared cavity axis at the round-trip seam.
        if(period>0)peakTime-=Math.round((peakTime-origin)/period)*period;
      }
      if(profile.y.some(y=>y>0))outputTops.push(peakTime);
      return displayCurve(profile,peakTime,profileColor(i));
    });
    const initial=sweep.initial_profile;
    if(initial&&profiles.length){
      const meanTop=outputTops.length?outputTops.reduce((sum,t)=>sum+t,0)/outputTops.length:(alignTime?origin:0);
      curves.push(displayCurve(initial,meanTop,initialColor,true));
    }
    const timeTicks=(min,max,width)=>{
      const count=Math.max(2,Math.min(5,Math.floor(width/100)));
      return Array.from({length:count},(_,i)=>{
        const value=min+(max-min)*(i+.5)/count;
        return {value,label:fmt(value,2)};
      });
    };
    const meanTop=outputTops.length?outputTops.reduce((sum,t)=>sum+t,0)/outputTops.length:(alignTime?origin:0);
    const center=alignTime?meanTop:0;
    const ymax=curves.reduce((max,curve)=>Math.max(max,...curve.y),0)||1;
    chart("test-sweep-profiles",curves,
      alignTime?"Common cavity travel time (ps)":"Time from pulse peak (ps)",
      matchTops?"Relative power density (peak = 1)":"Power density (W/μm)",
      windowPs>0?[center-windowPs/2,center+windowPs/2,0,ymax]:null,alignTime?timeTicks:null);
    const legend=$("test-sweep-profile-legend");legend.replaceChildren();
    function addLegend(label,color,dashed=false){
      const item=document.createElement("span");
      item.style.borderLeft=`4px ${dashed?"dashed":"solid"} ${color}`;
      item.textContent=label;
      legend.append(item);
    }
    for(const [i,point] of profiles.entries()){
      const parameter=sweep.plan.parameter;
      addLegend(`${sweepLabels[parameter]||parameter}: ${fmt(point.value,6)}`,profileColor(i));
    }
    if(initial&&profiles.length){
      const paired=initial.pulse_count===2;
      const reference=sweep.plan.parameter==="initial_energy_pj"?` (${fmt(initial.energy_pj,6)} pJ ${paired?"total ":""}reference)`:
        sweep.plan.parameter==="duration_ps"?` (${fmt(initial.duration_ps,6)} ps FWHM ${paired?"pulse 1 ":""}reference)`:"";
      addLegend((paired?"Original input pulses":"Original input pulse")+reference,initialColor,true);
    }
    const sample=profiles[0]?.profile&&withWindow(profiles[0].profile);
    $("test-sweep-profile-caption").textContent=sample
      ? `Requested x=${fmt(sample.requested_x_um,3)} μm (sampled x=${fmt(sample.actual_x_um,3)} μm). Window ${fmt(sample.window_ps,3)} ps per curve. `+
        (alignTime?"Final pulses share the cavity time axis, unwrapped near the first output peak. ":"Final pulse peaks align at 0 ps. ")+
        (matchTops?"Positive peaks are scaled to 1. ":"All curves use physical power density. ")+
        (initial?"The dashed original peaks at the mean output peak time. ":"")+
        (profiles.some(p=>!p.profile.windows?.[String(windowPs)])?"Older profiles have a fixed captured window; rerun the sweep to capture all zoom levels.":"")
      : "Completed runs will appear here in different colors.";
  }
  function redraw(){
    controls();if(!shown())return;
    const completed=sweep.completed.filter(p=>p.status==="complete");
    chart("test-sweep-chart",[{x:completed.map(p=>p.value),y:completed.map(p=>p.energy_pj),points:true}],
      sweepLabels[sweep.plan?.parameter]||"Swept parameter","Final stored-field energy (pJ)");
    const profiles=completed.filter(p=>p.profile);
    drawSweepProfiles(profiles);
    const windowPs=Number($("test-view").value);
    for(const section of ["absorber","gain"]){
      const curves=profiles.map((p,i)=>p.carrier_history
        ? {...p.carrier_history[section],color:profileColor(i)} : {x:[],y:[],color:profileColor(i)});
      const end=Math.max(1,...profiles.map(p=>p.elapsed_ps));
      let center=end/2,change=0;
      for(const curve of curves){
        const initial=curve.y[0];
        curve.y.forEach((n,i)=>{
          if(Math.abs(n-initial)>change){change=Math.abs(n-initial);center=curve.x[i];}
        });
      }
      // Keep elapsed time, with a common window for all runs in this chart.
      const width=windowPs>0?Math.min(windowPs,end):end;
      const start=Math.max(0,Math.min(center-width/2,end-width));
      chart(`test-sweep-${section}-history`,curves,
        "Elapsed simulation time (ps)",`${section==="gain"?"Gain":"Absorber"} population N`,
        [start,start+width,0,1]);
    }
    const carrierSample=profiles.find(p=>p.carrier_history)?.carrier_history;
    $("test-sweep-carrier-caption").textContent=carrierSample
      ? `Carrier histories at x=${fmt(carrierSample.actual_x_um,3)} μm (requested ${fmt(carrierSample.requested_x_um,3)} μm), absorber z=${fmt(carrierSample.absorber.z_mm,4)} mm and gain z=${fmt(carrierSample.gain.z_mm,4)} mm. Fixed N scale 0–1; time starts at pulse initialization, without peak alignment. `+
        (windowPs>0?"The shared plot window follows the strongest departure from initial N in each chart, clipped to the recorded time range. ":"The complete recorded time range is shown. ")+
        "Colors match the final pulse curves."
      : "Each run records N at the represented z center of each section and the selected overlay x. Colors match the final pulse curves.";
    const separate=$("test-sweep-separated").checked;
    for(const pulse of [1,2])for(const metric of ["energy","ratio","fwhm"])
      $(`test-sweep-p${pulse}-${metric}-head`).hidden=!separate;
    const tbody=$("test-sweep-results");tbody.replaceChildren();
    for(const point of sweep.completed){
      const row=document.createElement("tr");
      const values=[fmt(point.value,6),point.status,point.status==="complete"?fmt(point.energy_pj,8):point.error,
        fmt(point.energy_ratio,6),Number.isFinite(point.final_fwhm_ps)?fmt(point.final_fwhm_ps,5):"—"];
      if(separate)for(const index of [0,1]){
        const pulse=point.final_pulses?.[index];
        for(const key of ["energy_pj","energy_ratio","fwhm_ps"])
          values.push(Number.isFinite(pulse?.[key])?fmt(pulse[key],6):"—");
      }
      values.push(fmt(point.elapsed_ps,5));
      for(const value of values){
        const cell=document.createElement("td");cell.textContent=value;row.append(cell);
      }tbody.append(row);
    }
    if(!snapshot)return;
    const s=snapshot;
    $("test-scale-source").textContent=`This test uses Setup power-density scale ${fmt(s.config.power_density_scale??1,6)} W/(µm·a.u.). Setup edits apply on the next Create/reset or Start sweep.`;
    const plotShift=s.plot_shift_ps||0;
    const sections=(s.diode_sections||[]).map(section=>({...section,
      start_ps:section.start_ps+plotShift,end_ps:section.end_ps+plotShift}));
    const bounds=s.plot_bounds_ps
      ? [...s.plot_bounds_ps,0,Math.max(0,...s.initial.y,...s.current.y)||1] : null;
    chart("test-chart",[{...s.current,color:colors[0]},{...s.initial,color:colors[1],dashed:true}],
      plotShift?"Cavity travel time with picture shift (ps)":
        "Unfolded cavity travel time from left facet, heading right (ps)","Power density (W/μm)",
      bounds,null,{period_ps:s.roundtrip_ps,sections});
    const diodePs=(s.config.gain_length_mm+s.config.absorber_length_mm)*s.config.group_index/.299792458;
    $("test-diode-caption").textContent=`Diode transit: ${fmt(diodePs,2)} ps per passage. Pale teal: gain; pale violet: absorber. Vertical dashed lines mark the facets and gain–absorber boundary on both passages. Whole-picture shift moves both curves and these markers together; the additional current-curve shift leaves the markers fixed.`;
    $("test-initial-energy").textContent=fmt(s.initial_energy_pj,6)+" pJ";
    $("test-current-energy").textContent=fmt(s.energy_pj,6)+" pJ";
    $("test-energy-ratio").textContent=fmt(s.energy_ratio,6);
    $("test-carrier-means").textContent=`${fmt(s.carriers.gain_mean,5)} / ${fmt(s.carriers.absorber_mean,5)}`;
    $("test-warning").textContent=s.warnings.join(" ");
    $("test-lineout-caption").textContent=`Original: dashed orange; current: solid teal. ${s.pulses?.length===2?"Two initial opposing pulses; energy totals include both. ":""}x=${fmt(s.requested_x_um,3)} μm, sampled x=${fmt(s.actual_x_um,3)} μm. Shared scale; no independent normalization. Position limits ${fmt(s.position_limits_mm[0],3)} to ${fmt(s.position_limits_mm[1],3)} mm. First segment: +z diode, then right arm, −z diode, left arm. Arm x is a facet reference.`;
    const spatial=s.spatial;
    if(spatial){
      const curves=[{x:spatial.z_mm,y:spatial.total,color:colors[0]}];
      if(spatial.initial)curves.push({x:spatial.initial.z_mm,y:spatial.initial.total,color:colors[1],dashed:true});
      chart("test-spatial-chart",curves,
        "Physical z from diode center (mm)","Total power density (W/μm)",
        [-spatial.half_range_mm,spatial.half_range_mm,0,Math.max(0,...spatial.total,...(spatial.initial?.total||[]))||1],
        null,{sections:spatial.diode_sections});
      $("test-spatial-caption").textContent=`Original: dashed orange; current: solid teal. Step ${fmt(s.step,0)} · x=${fmt(spatial.requested_x_um,3)} μm (sampled ${fmt(spatial.actual_x_um,3)} μm). Rightward + leftward power density at each physical z, with a shared scale. Diode center is 0 mm; pale teal marks gain and pale violet absorber. Range ±${fmt(spatial.half_range_mm,3)} mm. Arm profiles retain the facet-referred lumped-optics approximation. Time-chart display shifts do not affect this view.`;
    }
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
  setInterval(()=>{if(status==="running"||sweep.status==="running")return refresh().catch(e=>message(e.message,true));},1000);
  if(shown())refresh().catch(e=>message(e.message,true));
  initialStateControls();
  controls();
})();
