// node tests/chart_regions.js
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('diodesim/web/app.js','utf8');
const fills=[],labels=[],lines=[];
const ctx=new Proxy({}, {get(target,key){
  if(key==='fillRect')return (...args)=>fills.push(args);
  if(key==='fillText')return text=>labels.push(text);
  if(key==='moveTo'||key==='lineTo')return (...args)=>lines.push(args);
  if(key==='measureText')return text=>({width:text.length*5});
  return target[key]??(()=>{});
}});
const context=vm.createContext({$:()=>({}),canvasContext:()=>({ctx,w:680,h:260}),
  textScale:1,colors:['teal'],fmt:String});
vm.runInContext(source.slice(source.indexOf('function chart('),source.indexOf('function wavelengthSpectrum(')),context);
const sections=[
  {start_ps:0,end_ps:50,section:'gain',direction:'right'},
  {start_ps:50,end_ps:58.4,section:'absorber',direction:'right'},
  {start_ps:500,end_ps:508.4,section:'absorber',direction:'left'},
  {start_ps:508.4,end_ps:558.4,section:'gain',direction:'left'}
];
function draw(min,max,regions={period_ps:1000,sections}){
  fills.length=labels.length=lines.length=0;
  context.chart('test',[{x:[min,max],y:[0,1]}],'Time','Density',[min,max,0,1],null,regions);
}
const near=(a,b)=>assert(Math.abs(a-b)<1e-9,`${a} != ${b}`);
draw(-20,80);
assert.equal(fills.length,2,'Only the visible forward passage is shaded');
near(fills[0][0],182);near(fills[0][2],300);
near(fills[1][0],482);near(fills[1][2],50.4);
assert(labels.includes('Gain →'));
draw(980,1080);
assert.equal(fills.length,2,'Diode repeats across the wrapped seam');
near(fills[0][0],182);near(fills[1][0],482);
draw(-20,20);
assert.equal(fills.length,1,'A zoom inside the diode retains its shaded region');
draw(480,580);
assert.equal(fills.length,2);
assert(labels.includes('Gain ←'));
draw(70,100);
assert.equal(fills.length,0,'The external arm is unshaded');
draw(0,1000,null);
assert.equal(fills.length,0,'Existing charts render without region annotations');
draw(-20,20,{sections:[{start:-2.5,end:2,section:'gain'},{start:2,end:2.5,section:'absorber'}]});
assert.equal(fills.length,2,'Physical sections are shaded once without a periodic axis');
near(fills[0][0],324.5);near(fills[0][2],67.5);
assert(labels.includes('Gain'));
console.log('Chart regions PASS: facets, section boundary, both passages, seam wrapping and zoom');
