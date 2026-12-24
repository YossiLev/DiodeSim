// node tests/test_configuration_editors.js
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const model=require('../diodesim/web/optics-model.js');
let optics=model.defaults(),source={nz:120,temporal_substeps:5,gain_length_mm:4.5,
  absorber_length_mm:.5,window_width_um:450,arm_mode:'delay_only',gain_current_a:7,
  wavelength_nm:1064,group_index:3.5,stripe_width_um:300,temporal_filter_enabled:false};
optics.left.mirrorMm=370;optics.right.mirrorMm=410;optics.diodeLengthMm=6;
const original=structuredClone(source);
const context=vm.createContext({draft:{},readSetupFields:()=>({...source}),structuredClone,
  DiodeOptics:model,DiodeOpticsUI:{getConfig:()=>structuredClone(optics)},
  $:()=>({checked:false})});
const code=fs.readFileSync('diodesim/web/app.js','utf8');
vm.runInContext(code.slice(code.indexOf('function readDraft(){'),code.indexOf('function showEstimate('))+code.slice(code.indexOf('function configurationWithOptics('),code.indexOf('async function analyze()')),context);
const next=context.testConfigurationFromEditors();
assert.equal(next.nz,120);assert.equal(next.temporal_substeps,5);
assert.equal(next.optics_geometry.left.mirror_mm,370);assert.equal(next.optics_geometry.right.mirror_mm,410);
assert.equal(next.gain_length_mm,5.4);assert.ok(Math.abs(next.absorber_length_mm-.6)<1e-12);
assert.equal(next.arm_mode,'delay_only');assert.equal(next.temporal_filter_enabled,false);
assert.deepEqual(source,original);
optics.left.mirrorMm=390;source.nz=240;
assert.equal(context.testConfigurationFromEditors().nz,240);
assert.equal(context.testConfigurationFromEditors().optics_geometry.left.mirror_mm,390);
const imported=context.setupImport({gain_current_a:9},source,optics);
assert.equal(imported.config.gain_current_a,9);
assert.equal(imported.config.nz,240);
assert.equal(imported.optics.left.mirrorMm,390);
const joint=context.setupImport({format:'diodesim-setup',version:1,
  config:{nz:64},optics:{right:{mirrorMm:470},apertureFastUm:1.7}},source,optics);
assert.equal(joint.config.nz,64);
assert.equal(joint.config.gain_current_a,7);
assert.equal(joint.config.optics_geometry.right.mirror_mm,470);
assert.equal(joint.optics.left.lenses[0].focalMm,optics.left.lenses[0].focalMm);
assert.equal(joint.optics.apertureFastUm,1.7);
const roundtrip=context.setupImport(JSON.parse(JSON.stringify({format:'diodesim-setup',version:1,
  config:joint.config,optics:joint.optics})),source,model.defaults());
assert.deepEqual(JSON.parse(JSON.stringify(roundtrip)),JSON.parse(JSON.stringify(joint)));
const legacy=context.setupImport({optics_geometry:{version:1,
  left:joint.config.optics_geometry.left,right:joint.config.optics_geometry.right}},source,optics);
assert.equal(legacy.optics.right.mirrorMm,470);
assert.throws(()=>context.setupImport([],source,optics));
assert.throws(()=>context.setupImport({format:'diodesim-setup',version:2,config:{}},source,optics));
assert.throws(()=>context.setupImport(JSON.parse('{"__proto__":{"polluted":true}}'),source,optics));
assert.equal({}.polluted,undefined);
optics.left.mirrorMm=-1;
assert.throws(()=>context.testConfigurationFromEditors());
console.log('Test editor configuration PASS: fresh Setup/Optics, invalid geometry rejected, no main reset');
