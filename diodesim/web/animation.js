"use strict";

// Frames travel only on explicit playback/scrubbing requests, never in live polls.
globalThis.DiodeMovie = (() => {
  let meta=null, frame=null, playing=false, timer=null, request=0, controller=null;
  let clip=0, index=0, displayed=-1;
  const cache=new Map();
  function stop(){playing=false;clearTimeout(timer);$("movie-play").textContent="Play beam intensity";}
  function invalidate(){request++;controller?.abort();controller=null;}
  function exit(redraw=true){stop();invalidate();frame=null;if(redraw&&state?.snapshot)drawDiode();}
  function bounds(){const c=meta?.clips?.[clip];if(!c)return;$("movie-time").max=c.frames-1;$("movie-time").value=index;}
  function sync(s){
    const phase=s.recording_status||"idle", next=s.recording;
    const active=["armed","arming","building"].includes(phase);
    $("record-next").disabled=active||s.status==="recording"||busy||s.status==="error";
    if(s.status==="running"||s.status==="recording"){if(frame||playing)exit(false);}
    if(next?.status==="ready" && next.id===s.recording_id && next.id!==meta?.id){
      exit(false);meta=next;clip=0;index=0;displayed=-1;cache.clear();
      $("movie-clip").replaceChildren();
      meta.clips.forEach((c,i)=>$("movie-clip").add(new Option(`Moment ${i+1} · peak ${fmt(c.peak_time_ns,4)} ns · ${c.frames} frames`,i)));
      bounds();
    }
    if(s.recording_id!==meta?.id && meta){exit(false);meta=null;cache.clear();}
    const ready=!!meta && phase==="ready";
    $("movie-player").hidden=!ready;
    for(const id of ["movie-play","movie-back","movie-next","movie-time","movie-clip"])$(id).disabled=!ready||s.status!=="paused";
    $("movie-status").textContent=phase==="armed"
      ?`Armed for complete round trip ${s.recording_roundtrip}. The run will pause when it ends. Pause cancels the recording.`
      :phase==="building"?"Live simulation paused. Extracting the three windows by deterministic replay…"
      :phase==="ready"?`RT ${meta?.roundtrip}: ${meta?.clips.length} temporary clips · Δt ${fmt(meta?.dt_ps,6)} ps · ${fmt((meta?.bytes||0)/1e6,1)} MB on disk. Play or scrub below.`
      :phase==="error"?`Recording failed: ${next?.message||"see run status"}`
      :phase==="empty"?"No nonzero diode intensity moments were found in the selected round trip."
      :`On demand: three strong moments, ±50 ps at every simulation time step. Windows are clipped at round-trip boundaries. The run pauses automatically. Maximum temporary frame storage: ${fmt(3*(2*Math.ceil(50/s.snapshot.derived.dt_ps)+1)*(5*s.snapshot.config.nz+8*Math.min(s.snapshot.config.nz,128))*s.snapshot.config.nx*4/1e6,1)} MB (8 GB limit).`;
  }
  async function show(target){
    if(!meta)return false;
    index=Math.max(0,Math.min(meta.clips[clip].frames-1,target));bounds();
    const generation=++request, id=meta.id, moment=clip, requested=index, key=`${id}:${moment}:${requested}`;
    controller?.abort();controller=new AbortController();
    try{
      let data=cache.get(key);
      if(!data){
        const response=await fetch(`/api/recording/frame?id=${encodeURIComponent(id)}&clip=${moment}&frame=${requested}`,{signal:controller.signal});
        if(!response.ok){const error=await response.json();throw Error(error.error||"Frame request failed");}
        data=new Float32Array(await response.arrayBuffer());
        if(generation!==request)return false;
        cache.set(key,data);
        const capacity=Math.max(1,Math.min(8,Math.floor(16_000_000/data.byteLength)));
        while(cache.size>capacity)cache.delete(cache.keys().next().value);
      }
      if(generation!==request||meta?.id!==id)return false;
      const [,nz,nx]=meta.shape;
      const [,nearRows]=meta.near_shape;
      if(data.length!==5*nz*nx+4*nearRows*nx)throw Error("Recorded frame has an unexpected size");
      const maps={};
      ["plus","minus","carriers"].forEach((name,ch)=>{maps[name]=Array.from({length:nz},(_,z)=>data.subarray((ch*nz+z)*nx,(ch*nz+z+1)*nx));});
      const near={...meta.near_field};
      ["plus","minus"].forEach((name,ch)=>{near[name]=Array.from({length:nearRows},(_,z)=>{
        const start=3*nz*nx+(ch*nearRows+z)*nx,row=data.subarray(start,start+nx);
        return row.every(Number.isFinite)?row:null;
      });});
      const phaseOffset=3*nz*nx+2*nearRows*nx, phases={};
      ["plus","minus"].forEach((name,ch)=>{
        phases[name]=Array.from({length:nz},(_,z)=>{const start=phaseOffset+(ch*nz+z)*nx;return data.subarray(start,start+nx);});
      });
      near.phases={};
      ["plus","minus"].forEach((name,ch)=>{near.phases[name]=Array.from({length:nearRows},(_,z)=>{
        const start=phaseOffset+2*nz*nx+(ch*nearRows+z)*nx,row=data.subarray(start,start+nx);
        return row.every(Number.isFinite)?row:null;
      });});
      frame={maps,phases,near,animation:true,axes:meta.axes,peak:meta.clips[moment].peak_intensity};
      displayed=requested;drawDiode();return true;
    }catch(error){if(error.name!=="AbortError"){stop();message(error.message,true);}return false;}
  }
  function describe(){
    const c=meta.clips[clip],offset=(displayed-c.peak_frame)*meta.dt_ps;
    $("movie-time-label").textContent=`${offset>=0?"+":""}${fmt(offset,5)} ps from peak · frame ${displayed+1}/${c.frames} · absolute ${fmt((c.start_step+displayed)*meta.dt_ps/1000,6)} ns`;
    $("map-status").textContent=`Recorded RT ${meta.roundtrip} · moment ${clip+1} · ${$("movie-time-label").textContent}`;
    $("capture-details").textContent=`Synchronized forward/backward intensity and carriers at full diode-grid resolution. Δt ${fmt(meta.dt_ps,6)} ps. Window ${fmt(c.first_offset_ps,3)} to +${fmt(c.last_offset_ps,3)} ps; clipped at round-trip boundaries. Includes one chip length of air on each side; gray marks unavailable fields. Air facet sampling ${fmt(meta.near_field.trace_dt_ps,6)} ps.`;
  }
  async function tick(){
    if(!playing)return;
    const ok=await show(index);
    if(!playing)return;
    if(!ok||index>=meta.clips[clip].frames-1){stop();return;}
    index++;
    timer=setTimeout(tick,1000/Number($("movie-fps").value));
  }
  $("record-next").onclick=()=>action(async()=>{exit(false);await api("/api/record",{});message("Recording armed for the next complete round trip. The simulation will pause automatically; frames are extracted only for this request.");});
  $("movie-play").onclick=()=>{if(playing){stop();return;}if(!meta)return;if(index>=meta.clips[clip].frames-1)index=0;playing=true;$("movie-play").textContent="Pause playback";tick();};
  $("movie-time").oninput=()=>{stop();show(Number($("movie-time").value));};
  $("movie-back").onclick=()=>{stop();show((displayed<0?index:displayed)-1);};
  $("movie-next").onclick=()=>{stop();show((displayed<0?index:displayed)+1);};
  $("movie-clip").onchange=()=>{stop();clip=Number($("movie-clip").value);index=0;show(0);};
  $("movie-exit").onclick=()=>exit();
  window.addEventListener("hashchange",()=>{if(location.hash!=="#diode")stop();});
  return {get frame(){return frame;},sync,describe,exit};
})();
