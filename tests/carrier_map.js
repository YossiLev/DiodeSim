// Run with: node tests/carrier_map.js
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('diodesim/web/app.js','utf8');
let bands=[],facets=[],labels=[];
const context=vm.createContext({
  $:id=>({id}),textScale:1,fixedMapPeak:17,fmt:String,
  canvasContext:()=>({w:600,h:280,ctx:{
    clearRect(){},fillRect(){},fillText(text){labels.push(text);},
    beginPath(){},moveTo(x){facets.push(x);},lineTo(){},stroke(){},setLineDash(){}
  }}),
  paintMapBand:(...args)=>bands.push(args.slice(1)),
  state:{snapshot:{config:{gain_length_mm:4.5,absorber_length_mm:.5,
    window_width_um:450,orientation:'absorber_right'}}}
});
vm.runInContext(source.slice(source.indexOf('function heatmap('),source.indexOf('function selectedDiodeFrame(')),context);
vm.runInContext("heatmap('plus-map',[[.2,.8],[.1,.5]],false,1,[[.1,.2],[.3,.4]])",context);
const beamBand=bands[0],beamFacets=[...facets];
bands=[];facets=[];labels=[];
vm.runInContext("heatmap('carriers-map',[[.2,.8],[.1,.5]],true,null,null,null,true)",context);
assert.equal(bands.length,1,'Only material cells are painted; no carriers in air');
assert.deepEqual(bands[0].slice(3,7),beamBand.slice(3,7),'Diode image bounds must align exactly with optical maps');
assert.deepEqual(facets,beamFacets,'Facet and gain/absorber markers must align');
assert.equal(bands[0][2],1,'Carrier scale stays 0–1 despite fixed optical peak');
assert(labels.includes('N · fixed scale 0–1'));
assert(labels.includes('-5')&&labels.includes('10'),'Use the full beam-map z extent');
const html=fs.readFileSync('diodesim/web/index.html','utf8');
assert(html.indexOf('id="carriers-card"')>html.indexOf('id="minus-phase-card"'));
assert.equal((html.match(/id="carriers-map"/g)||[]).length,1);
console.log('Carrier map PASS: same image dimensions/coordinates, blank exterior, fixed N scale, below optical maps');
