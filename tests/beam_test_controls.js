// node tests/beam_test_controls.js
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const elements=new Map();
const $=id=>{
  if(!elements.has(id))elements.set(id,{checked:false,hidden:true,classList:{toggle(){}}});
  return elements.get(id);
};
const active={gain_enabled:false,absorber_enabled:true,passive_losses_enabled:false};
const requests=[];
const editorConfig={nz:120,temporal_substeps:5,power_density_scale:4};
const charts=new Map();
let sweepResponse={status:'idle',completed:[],total:0};
let showSweep=false;
const context=vm.createContext({$,fmt:String,testConfigurationFromEditors:()=>editorConfig,
  api:async(path,body)=>{requests.push({path,body});if(path==='/api/test/sweep')return sweepResponse;return {
    status:'paused',snapshot:showSweep?null:{test_options:active,step:0,dt_ps:.1,roundtrip_steps:100}};},
  chart:(id,curves,xLabel,yLabel)=>charts.set(id,{curves,xLabel,yLabel}),
  document:{createElement:()=>({style:{},append(){}})},
  message(){},window:{addEventListener(){}},setInterval(){}});
vm.runInContext(fs.readFileSync('diodesim/web/beam-test.js','utf8'),context);
(async()=>{
  await context.DiodeBeamTest.refresh();
  assert.match($('test-active-interactions').textContent,/Absorber ON/);
  assert.match($('test-active-interactions').textContent,/changes are pending/);
  $('test-absorber').checked=true;
  $('test-absorber').onchange();
  assert.doesNotMatch($('test-active-interactions').textContent,/pending/);
  $('test-absorber').checked=false;
  $('test-absorber').onchange();
  assert.match($('test-active-interactions').textContent,/Absorber ON.*Create \/ reset/);
  assert.equal(context.DiodeBeamTest.getState().test_options.absorber_enabled,true);
  for(const id of ['test-duration','test-width','test-energy','test-scale','test-position','test-order'])$(id).value='1';
  $('test-direction').value='right';
  await $('test-create').onclick();
  const init=requests.find(r=>r.path==='/api/test/initialize');
  assert.equal(init.body.config,editorConfig,'Create must read editors without an active main snapshot');
  assert.equal(init.body.pulse.absorber_enabled,false);
  assert.equal('power_scale' in init.body.pulse,false,'Scale comes only from Setup in new requests');
  assert.equal(requests.some(r=>r.path==='/api/reset'||r.path==='/api/advance'),false);
  for(const [id,value] of [['test-sweep-from',3],['test-sweep-through',6],['test-sweep-increment',.5],['test-sweep-steps',123],['test-sweep-profile-x',80],['test-sweep-profile-window',100]])$(id).value=String(value);
  $('test-sweep-parameter').value='absorber_bias_v';
  await $('test-sweep-start').onclick();
  const sweep=requests.find(r=>r.path==='/api/test/sweep'&&r.body);
  assert.equal(sweep.body.config,editorConfig);
  assert.equal(sweep.body.steps,123);
  assert.equal(sweep.body.profile_x_um,80);
  assert.equal(sweep.body.profile_window_ps,100);
  assert.equal(sweep.body.pulse.absorber_enabled,false);
  $('test-sweep-parameter').value='initial_energy_pj';
  await $('test-sweep-start').onclick();
  const energySweep=requests.filter(r=>r.path==='/api/test/sweep'&&r.body).at(-1);
  assert.equal(energySweep.body.parameter,'initial_energy_pj');
  assert.equal(energySweep.body.config,editorConfig);
  showSweep=true;
  $('beamtest').hidden=false;
  const profile=(peak_time_ps,peak)=>({x:[-1,0,1],y:[peak/2,peak,peak/3],peak_time_ps,roundtrip_ps:100,
    actual_x_um:1,requested_x_um:1,window_ps:2});
  sweepResponse={status:'complete',total:3,plan:{parameter:'initial_energy_pj'},
    completed:[{status:'complete',value:1,profile:profile(98,4)},
      {status:'complete',value:2,profile:profile(2,8)},
      {status:'complete',value:3,profile:profile(50,0)}],
    initial_profile:{...profile(81,2),energy_pj:1}};
  for(const id of ['test-sweep-results','test-sweep-profile-legend']){
    Object.assign($(id),{replaceChildren(){},append(){}});
  }
  const alignment=$('test-sweep-profile-alignment'),scale=$('test-sweep-profile-scale');
  alignment.value='tops';scale.value='power';
  await context.DiodeBeamTest.refresh();
  const pulseChart=()=>charts.get('test-sweep-profiles');
  const sample=(axis,i)=>Array.from(pulseChart().curves,curve=>curve[axis][i]);
  assert.deepEqual(sample('x',1),[0,0,0,0]);
  assert.deepEqual(sample('y',1),[4,8,0,2]);
  assert.equal(pulseChart().curves.at(-1).dashed,true);
  const requestCount=requests.length;
  alignment.value='time';alignment.onchange();
  assert.deepEqual(sample('x',1),[98,102,50,100],'Mean peak position uses the shared axis across the seam');
  assert.match(pulseChart().xLabel,/Common cavity/);
  scale.value='tops';scale.onchange();
  assert.deepEqual(sample('y',1),[1,1,0,1]);
  assert.deepEqual(sample('y',0),[.5,.5,0,.5]);
  assert.match(pulseChart().yLabel,/peak = 1/);
  alignment.value='tops';alignment.onchange();
  assert.deepEqual(sample('x',1),[0,0,0,0]);
  assert.equal(requests.length,requestCount);
  assert.equal(sweepResponse.completed[1].profile.peak_time_ps,2);
  assert.equal(sweepResponse.initial_profile.y[1],2);
  console.log('Beam test controls PASS: editor settings, pulse alignment, scaling and original-pulse overlay');
})().catch(error=>{console.error(error);process.exitCode=1;});
