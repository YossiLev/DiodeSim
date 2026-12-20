// node tests/test_configuration_editors.js
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const model=require('../diodesim/web/optics-model.js');
let optics=model.defaults(),source={nz:120,temporal_substeps:5,gain_length_mm:4.5,
  absorber_length_mm:.5,window_width_um:450,arm_mode:'delay_only',gain_current_a:7};
optics.left.mirrorMm=370;optics.right.mirrorMm=410;optics.diodeLengthMm=6;
const original=structuredClone(source);
const context=vm.createContext({draft:{},readDraft:()=>({...source}),
  DiodeOptics:model,DiodeOpticsUI:{getConfig:()=>structuredClone(optics)},
  $:()=>({checked:false})});
const code=fs.readFileSync('diodesim/web/app.js','utf8');
vm.runInContext(code.slice(code.indexOf('function configurationWithOptics('),code.indexOf('globalThis.applyOpticsToSimulationDraft=')),context);
const next=context.testConfigurationFromEditors();
assert.equal(next.nz,120);assert.equal(next.temporal_substeps,5);
assert.equal(next.optics_geometry.left.mirror_mm,370);assert.equal(next.optics_geometry.right.mirror_mm,410);
assert.equal(next.gain_length_mm,5.4);assert.ok(Math.abs(next.absorber_length_mm-.6)<1e-12);
assert.equal(next.arm_mode,'delay_only');assert.equal(next.temporal_filter_enabled,false);
assert.deepEqual(source,original);
optics.left.mirrorMm=390;source.nz=240;
assert.equal(context.testConfigurationFromEditors().nz,240);
assert.equal(context.testConfigurationFromEditors().optics_geometry.left.mirror_mm,390);
optics.left.mirrorMm=-1;
assert.throws(()=>context.testConfigurationFromEditors());
console.log('Test editor configuration PASS: fresh Setup/Optics, invalid geometry rejected, no main reset');
