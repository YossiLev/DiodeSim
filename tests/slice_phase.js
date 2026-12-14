// Run with: node tests/slice_phase.js
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('diodesim/web/app.js','utf8');
const paths=[],labels=[];
let path,dash=[];
const ctx={
  clearRect(){},fillText(text){labels.push(text);},save(){},restore(){},rect(){},clip(){},
  setLineDash(value){dash=value;},beginPath(){path=[];},
  moveTo(x,y){path.push(['M',x,y]);},lineTo(x,y){path.push(['L',x,y]);},
  stroke(){paths.push({dash:[...dash],points:path});}
};
const context=vm.createContext({
  $:()=>({}),canvasContext:()=>({ctx,w:600,h:300}),textScale:1,
  colors:['teal','orange'],fmt:String,
  state:{snapshot:{config:{gain_length_mm:4.5,absorber_length_mm:.5},axes:{z_mm:[1,4]}}}
});
vm.runInContext(source.slice(source.indexOf('function chart('),source.indexOf('function wavelengthSpectrum('))+
  source.slice(source.indexOf('function opticalSlice('),source.indexOf('function renderCaptureControls(')),context);
vm.runInContext(`
  const frame={maps:{plus:[[1],[2]],minus:[[3],[4]]},phases:{plus:[[.1],[.2]],minus:[[.3],[.4]]},
    near:{z_mm:[-1,6],plus:[[5],[6]],minus:[[7],[8]],phases:{plus:[[.5],[.6]],minus:[[.7],[.8]]}}};
`,context);
assert.equal(JSON.stringify(vm.runInContext('opticalSlice(frame,4,true)',context)),'[[0.2],[0.4]]');
assert.equal(JSON.stringify(vm.runInContext('opticalSlice(frame,6,true)',context)),'[[0.6],[0.8]]');
assert.equal(JSON.stringify(vm.runInContext('opticalSlice(frame,-1)',context)),'[[5],[7]]');
assert.equal(JSON.stringify(vm.runInContext('opticalSlice({...frame,phases:null},1,true)',context)),'[[],[]]');
vm.runInContext(`chart('slice',[
  {x:[0,1,2,3,4],y:[0,1,.5,.5,0]},
  {x:[0,1,2,3,4],y:[6,.1,.2,null,.3],phase:true}
],'x','Intensity')`,context);
const intensity=paths.at(-2),phase=paths.at(-1);
assert.deepEqual(intensity.dash,[]);
assert.deepEqual(phase.dash,[6,4]);
assert.deepEqual(phase.points.map(p=>p[0]),['M','M','L','M'],'Wrap and missing data must break phase curves');
assert.equal(intensity.points[1][2],28,'Phase must not expand the intensity scale');
assert(labels.includes('2π')&&labels.includes('Phase (rad)'));
console.log('Slice phase PASS: diode/air selection, missing legacy phases, dashed curves, independent axes and wrap breaks');
