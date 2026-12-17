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
const context=vm.createContext({$,fmt:String,api:async()=>({status:'paused',snapshot:{
  test_options:active,step:0,dt_ps:.1,roundtrip_steps:100}}),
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
  console.log('Beam test controls PASS: active settings and unapplied checkbox edits');
})().catch(error=>{console.error(error);process.exitCode=1;});
