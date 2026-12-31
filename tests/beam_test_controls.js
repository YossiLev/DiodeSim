// node tests/beam_test_controls.js
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const elements=new Map();
const $=id=>{
  if(!elements.has(id)){
    let value='';
    elements.set(id,{checked:false,hidden:true,classList:{toggle(){}},
      get value(){return value;},set value(next){value=String(next);}});
  }
  return elements.get(id);
};
const active={gain_enabled:false,absorber_enabled:true,passive_losses_enabled:false};
const requests=[];
const editorConfig={nz:120,temporal_substeps:5,power_density_scale:4};
const charts=new Map();
let sweepResponse={status:'idle',completed:[],total:0};
let showSweep=false;
let timer,testStatus='paused';
let snapshotResponse={test_options:active,step:0,dt_ps:.1,roundtrip_steps:100};
const context=vm.createContext({$,fmt:String,testConfigurationFromEditors:()=>editorConfig,
  api:async(path,body)=>{requests.push({path,body});if(path==='/api/test/sweep')return sweepResponse;return {
    status:testStatus,snapshot:showSweep?null:snapshotResponse};},
  chart:(id,curves,xLabel,yLabel,bounds,xGrid,regions)=>charts.set(id,{curves,xLabel,yLabel,bounds,regions}),
  colors:['teal','orange'],canvasContext:()=>null,
  document:{createElement:()=>({style:{},children:[],append(...nodes){this.children.push(...nodes);}})},
  message(){},window:{addEventListener(){}},setInterval(fn){timer=fn;}});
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
  $('test-plot-shift').value='25';
  $('test-spatial-x').value='0';$('test-spatial-range').value='20';
  $('test-view').value='500';
  await $('test-create').onclick();
  const init=requests.find(r=>r.path==='/api/test/initialize');
  assert.equal(init.body.config,editorConfig,'Create must read editors without an active main snapshot');
  assert.equal(init.body.pulse.absorber_enabled,false);
  assert.equal('power_scale' in init.body.pulse,false,'Scale comes only from Setup in new requests');
  $('test-direction').value='opposing';$('test-direction').onchange();
  assert.equal($('test-second-pulse').hidden,false);
  assert.equal($('test-view').value,'0','Selecting two opposing pulses defaults to showing both traveling branches');
  for(const [key,value] of [['duration',25],['width',70],['energy',3],['position',10],['order',1]])
    $('test-second-'+key).value=String(value);
  await $('test-create').onclick();
  const paired=requests.filter(r=>r.path==='/api/test/initialize').at(-1).body.pulse;
  assert.equal(paired.initial_state,'opposing');
  assert.equal(paired.direction,'right');
  assert.deepEqual(JSON.parse(JSON.stringify(paired.second_pulse)),{
    duration_ps:25,width_um:70,energy_pj:3,position_mm:10,order:1});
  assert.equal(requests.filter(r=>r.path==='/api/test/lineout').at(-1).body.view_ps,0);
  $('test-view').value='250';
  await $('test-create').onclick();
  assert.equal(requests.filter(r=>r.path==='/api/test/lineout').at(-1).body.view_ps,250,
    'An explicit zoom selected after opposing mode is still honored on Create/reset');
  $('test-direction').value='left';$('test-direction').onchange();
  assert.equal($('test-second-pulse').hidden,true);
  $('test-second-duration').value='';
  await $('test-create').onclick();
  const left=requests.filter(r=>r.path==='/api/test/initialize').at(-1).body.pulse;
  assert.equal(left.initial_state,'left');
  assert.equal('second_pulse' in left,false,'Hidden second-pulse inputs never block a single-pulse test');
  $('test-direction').value='right';$('test-direction').onchange();
  for(const view of [20,50,100,250,500,0]){
    $('test-view').value=String(view);
    $('test-x').value='80';$('test-shift').value='25';
    const start=requests.length;
    await $('test-create').onclick();
    const calls=requests.slice(start);
    assert.deepEqual(calls.map(r=>r.path),[
      '/api/test/initialize','/api/test/lineout','/api/test/state','/api/test/sweep'
    ],'Apply the selected window before fetching the initial chart');
    assert.deepEqual(JSON.parse(JSON.stringify(calls[1].body)),{x_um:0,shift_ps:0,view_ps:view,plot_shift_ps:25,
      spatial_x_um:0,spatial_half_range_mm:20});
    assert.equal($('test-view').value,String(view),'Reset preserves the window selection');
    assert.equal($('test-plot-shift').value,'25','Reset preserves the whole-picture shift');
  }
  assert.equal(requests.some(r=>r.path==='/api/reset'||r.path==='/api/advance'),false);
  for(const [id,value] of [['test-sweep-from',3],['test-sweep-through',6],['test-sweep-increment',.5],['test-sweep-steps',123],['test-sweep-profile-x',80],['test-view',100]])$(id).value=String(value);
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
  for(const parameter of ['gain_recovery_ps','absorber_recovery_ps','duration_ps']){
    $('test-sweep-parameter').value=parameter;
    await $('test-sweep-start').onclick();
    assert.equal(requests.filter(r=>r.path==='/api/test/sweep'&&r.body).at(-1).body.parameter,parameter);
  }
  $('test-direction').value='opposing';$('test-direction').onchange();
  $('test-second-duration').value='25';
  await $('test-sweep-start').onclick();
  const opposingSweep=requests.filter(r=>r.path==='/api/test/sweep'&&r.body).at(-1).body.pulse;
  assert.equal(opposingSweep.initial_state,'opposing');
  assert.equal(opposingSweep.second_pulse.energy_pj,3);
  $('test-direction').value='right';$('test-direction').onchange();
  showSweep=true;
  $('beamtest').hidden=false;
  const profile=(peak_time_ps,peak)=>({x:[-1,0,1],y:[peak/2,peak,peak/3],peak_time_ps,roundtrip_ps:1000,
    actual_x_um:1,requested_x_um:1,window_ps:2,
    windows:Object.fromEntries([20,50,100,250,500,0].map(width=>[String(width),{
      x:[-(width||1000)/2,0,(width||1000)/2],y:[peak/2,peak,peak/3],window_ps:width||1000}]))});
  sweepResponse={status:'complete',total:3,plan:{parameter:'initial_energy_pj'},
    completed:[{status:'complete',value:1,profile:profile(998,4),elapsed_ps:1000,final_fwhm_ps:12.5,
      final_pulses:[{energy_pj:2,energy_ratio:1.5,fwhm_ps:12},null],
      carrier_history:{actual_x_um:1,requested_x_um:1,
        gain:{x:[0,100,900,1000],y:[.8,.5,.7,.8],z_mm:2},
        absorber:{x:[0,100,900,1000],y:[0,.2,.9,.1],z_mm:4.75}}},
      {status:'complete',value:2,profile:profile(2,8),elapsed_ps:1000,final_fwhm_ps:null},
      {status:'complete',value:3,profile:profile(500,0),elapsed_ps:1000}],
    initial_profile:{...profile(81,2),energy_pj:1}};
  for(const id of ['test-sweep-results','test-sweep-profile-legend']){
    Object.assign($(id),{children:[],replaceChildren(){this.children=[];},append(...nodes){this.children.push(...nodes);}});
  }
  const alignment=$('test-sweep-profile-alignment'),scale=$('test-sweep-profile-scale');
  alignment.value='tops';scale.value='power';
  await context.DiodeBeamTest.refresh();
  const tableWidths=()=>$('test-sweep-results').children.map(row=>row.children[4].textContent);
  assert.deepEqual(tableWidths(),['12.5','—','—'],'Final FWHM column handles measured, unavailable and legacy values');
  assert.equal($('test-sweep-results').children[0].children.length,6);
  const beforeToggle=requests.length;
  $('test-sweep-separated').checked=true;$('test-sweep-separated').onchange();
  assert.equal($('test-sweep-results').children[0].children.length,12);
  assert.deepEqual($('test-sweep-results').children[0].children.slice(5,11).map(cell=>cell.textContent),
    ['2','1.5','12','—','—','—']);
  assert.deepEqual($('test-sweep-results').children[1].children.slice(5,11).map(cell=>cell.textContent),Array(6).fill('—'));
  assert.equal($('test-sweep-p1-energy-head').hidden,false);
  $('test-sweep-separated').checked=false;$('test-sweep-separated').onchange();
  assert.equal($('test-sweep-results').children[0].children.length,6);
  assert.equal($('test-sweep-p1-energy-head').hidden,true);
  assert.equal(requests.length,beforeToggle,'Separate table metrics can be toggled without rerunning/fetching');
  const pulseChart=()=>charts.get('test-sweep-profiles');
  const sample=(axis,i)=>Array.from(pulseChart().curves,curve=>curve[axis][i]);
  assert.deepEqual(sample('x',1),[0,0,0,0]);
  assert.deepEqual(sample('y',1),[4,8,0,2]);
  assert.equal(pulseChart().curves.at(-1).dashed,true);
  const requestCount=requests.length;
  alignment.value='time';alignment.onchange();
  assert.deepEqual(sample('x',1),[998,1002,500,1000],'Mean peak position uses the shared axis across the seam');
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
  $('test-view').value='20';$('test-view').onchange();
  assert.deepEqual(Array.from(pulseChart().bounds.slice(0,2)),[-10,10]);
  assert.deepEqual(sample('x',0),[-10,-10,-10,-10]);
  assert.deepEqual(Array.from(charts.get('test-sweep-gain-history').bounds),[90,110,0,1]);
  assert.deepEqual(Array.from(charts.get('test-sweep-absorber-history').bounds),[890,910,0,1]);
  for(const width of [50,250]){
    $('test-view').value=String(width);$('test-view').onchange();
    assert.deepEqual(Array.from(pulseChart().bounds.slice(0,2)),[-width/2,width/2]);
    assert.deepEqual(sample('x',0),Array(4).fill(-width/2));
    const gainBounds=width===50?[75,125,0,1]:[0,250,0,1];
    assert.deepEqual(Array.from(charts.get('test-sweep-gain-history').bounds),gainBounds);
  }
  $('test-view').value='500';$('test-view').onchange();
  assert.deepEqual(Array.from(pulseChart().bounds.slice(0,2)),[-250,250]);
  assert.deepEqual(sample('x',0),[-250,-250,-250,-250]);
  alignment.value='time';alignment.onchange();
  assert.deepEqual(Array.from(pulseChart().bounds.slice(0,2)),[750,1250]);
  $('test-view').value='0';$('test-view').onchange();
  assert.equal(pulseChart().bounds,null);
  assert.deepEqual(Array.from(charts.get('test-sweep-gain-history').bounds),[0,1000,0,1]);
  assert.deepEqual(Array.from(charts.get('test-sweep-absorber-history').bounds),[0,1000,0,1]);
  assert.equal(requests.length,requestCount,'Window changes redraw sweeps without numerical requests');
  assert.deepEqual(tableWidths(),['12.5','—','—'],'FWHM values do not depend on plot window or normalization');
  await timer();
  assert.equal(requests.length,requestCount,'Visible idle test bench must make no periodic requests');
  testStatus='running';await context.DiodeBeamTest.refresh();
  let beforePoll=requests.length;
  await timer();assert.equal(requests.length,beforePoll+2,'Running test must keep refreshing');
  testStatus='paused';await timer();
  beforePoll=requests.length;await timer();
  assert.equal(requests.length,beforePoll,'Test completion must stop background requests');
  sweepResponse={...sweepResponse,status:'running'};await context.DiodeBeamTest.refresh();
  beforePoll=requests.length;await timer();
  assert.equal(requests.length,beforePoll+2,'Sweep must refresh while the individual test is paused');
  sweepResponse={...sweepResponse,status:'complete'};await timer();
  beforePoll=requests.length;await timer();
  assert.equal(requests.length,beforePoll,'Finished sweep must stop background requests');
  showSweep=false;
  const sections=[{start_ps:0,end_ps:58.4,section:'gain',direction:'right'}];
  snapshotResponse={...snapshotResponse,config:{gain_length_mm:4.5,absorber_length_mm:.5,group_index:3.5},
    initial:{x:[-20,0,80],y:[0,1,0]},current:{x:[-20,0,80],y:[0,1,0]},
    roundtrip_ps:1000,diode_sections:sections,plot_shift_ps:25,plot_bounds_ps:[-50,50],
    carriers:{gain_mean:.8,absorber_mean:0},
    warnings:[],position_limits_mm:[-350,355]};
  snapshotResponse.spatial={z_mm:[-20,-2.5,0,2.5,20],total:[0,1,2,1,0],
    initial:{z_mm:[-20,-2.5,0,2.5,20],total:[0,4,0,4,0]},
    half_range_mm:20,requested_x_um:0,actual_x_um:1,
    diode_sections:[{start:-2.5,end:2,section:'gain'},{start:2,end:2.5,section:'absorber'}]};
  await context.DiodeBeamTest.refresh();
  const displayedSections=()=>JSON.parse(JSON.stringify(charts.get('test-chart').regions.sections));
  assert.deepEqual(displayedSections(),[{...sections[0],start_ps:25,end_ps:83.4}]);
  assert.equal(charts.get('test-chart').regions.period_ps,1000);
  assert.deepEqual(Array.from(charts.get('test-spatial-chart').bounds),[-20,20,0,4],'Both curves share a scale that includes the initial peak');
  assert.equal(charts.get('test-spatial-chart').curves[0].y,snapshotResponse.spatial.total);
  for(const id of ['test-chart','test-spatial-chart']){
    const curves=charts.get(id).curves;
    assert.equal(curves[0].color,'teal');
    assert.notEqual(curves[0].dashed,true);
    assert.equal(curves[1].color,'orange');
    assert.equal(curves[1].dashed,true);
  }
  assert.equal(charts.get('test-spatial-chart').curves[1].y,snapshotResponse.spatial.initial.total);
  assert.equal(charts.get('test-spatial-chart').regions.period_ps,undefined,'Spatial diode is not repeated');
  assert.deepEqual(Array.from(charts.get('test-chart').bounds),[-50,50,0,1],'Viewport stays fixed so the whole picture moves');
  assert.match($('test-diode-caption').textContent,/58\.3737.*ps per passage/);
  $('test-shift').value='37';await $('test-shift').onchange();
  assert.deepEqual(displayedSections(),[{...sections[0],start_ps:25,end_ps:83.4}],'Additional current shift leaves diode markers fixed');
  assert.deepEqual(Array.from(charts.get('test-spatial-chart').bounds),[-20,20,0,4],'Time shifts leave physical z fixed');
  $('test-plot-shift').value='-40';await $('test-plot-shift').onchange();
  const sharedShift=requests.filter(r=>r.path==='/api/test/lineout').at(-1).body;
  assert.equal(sharedShift.plot_shift_ps,-40);
  assert.equal(sharedShift.shift_ps,37,'Whole-picture shift preserves the additional current offset');
  await $('test-shift-reset').onclick();
  assert.equal($('test-plot-shift').value,'-40','Reset display shift only resets the current-curve offset');
  $('test-spatial-x').value='80';$('test-spatial-range').value='35';
  await $('test-spatial-range').onchange();
  const spatialRequest=requests.filter(r=>r.path==='/api/test/lineout').at(-1).body;
  assert.equal(spatialRequest.spatial_x_um,80);
  assert.equal(spatialRequest.spatial_half_range_mm,35);
  console.log('Beam test controls PASS: editor settings, pulse alignment, scaling and original-pulse overlay');
})().catch(error=>{console.error(error);process.exitCode=1;});
