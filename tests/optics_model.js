// Run: node tests/optics_model.js — analytic checks of the independent optics.
"use strict";
const assert=require("node:assert/strict"),M=require("../diodesim/web/optics-model.js");
const close=(a,b,tol=1e-9)=>assert.ok(Math.abs(a-b)<=tol*Math.max(1,Math.abs(a),Math.abs(b)),`${a} != ${b}`);
const clone=v=>JSON.parse(JSON.stringify(v));
const c=M.defaults(),lambda=c.wavelengthNm*1e-6;
M.validate(c);
for(const side of ["left","right"])for(const axis of ["slow","fast"]) {
  const t=M.trace(c,side,axis),q=M.transform(t.source.q,t.matrix);
  close(q.re,t.returnQ.re);close(q.im,t.returnQ.im);
  close(t.matrix[0]*t.matrix[3]-t.matrix[1]*t.matrix[2],1);
  close(t.source.w0*t.source.theta,lambda/Math.PI);
  close(t.outgoing.points[0].w,t.source.w0);
  close(t.outgoing.points.at(-1).w,t.mirrorRadius);
  close(t.returning.points[0].w,t.mirrorRadius);
  close(t.returning.points.at(-1).w,t.returnRadius);
}
const empty=clone(c);for(const side of ["left","right"])empty[side].lenses.forEach(l=>l.type="none");
const free=M.trace(empty,"right","slow"),d=empty.right.mirrorMm,zr=free.source.q.im;
close(free.mirrorRadius,free.source.w0*Math.sqrt(1+(d/zr)**2));
close(free.returnRadius,free.source.w0*Math.sqrt(1+(2*d/zr)**2));
assert.deepEqual(free.matrix,[1,2*d,0,1]);
// Plane reflection does NOT conjugate q and retrace a diverging Gaussian.
assert.ok(free.returnRadius>free.mirrorRadius);
const q={re:7,im:3},f=8,after=M.lens(q,f);
close(after.re/(after.re**2+after.im**2),q.re/(q.re**2+q.im**2)-1/f);
close(after.im/(after.re**2+after.im**2),q.im/(q.re**2+q.im**2));
const changed=clone(c);changed.left.lenses[1].focalMm=-50;
const a=M.calculate(c),b=M.calculate(changed);
close(a.left.fast.returnRadius,b.left.fast.returnRadius); // Cylinder off this axis.
assert.ok(Math.abs(a.left.slow.returnRadius-b.left.slow.returnRadius)>1e-5);
close(a.right.slow.returnRadius,b.right.slow.returnRadius); // Independent arms.
changed.left.lenses[1].axis="fast";
assert.ok(Math.abs(M.calculate(changed).left.fast.returnRadius-a.left.fast.returnRadius)>1e-5);
const half=clone(c);half.angleConvention="half";
close(M.source(half,"left","fast").w0,M.source(c,"left","fast").w0/2);
const waist=clone(c);waist.sourceMode="waist";waist.left.fast.waistUm=3;
close(M.source(waist,"left","fast").w0,.003);
const opening=clone(c);opening.apertureSlowUm=20;
close(M.calculate(opening).left.slow.mirrorRadius,a.left.slow.mirrorRadius);
assert.ok(M.calculate(c).warnings.some(w=>w.includes("paraxial")));
assert.ok(M.calculate(c).warnings.some(w=>w.includes("opening")));
const reversed=clone(c);reversed.left.lenses.reverse();
close(M.calculate(reversed).left.slow.returnRadius,a.left.slow.returnRadius);
for(const mutate of [x=>x.left.mirrorMm=0,x=>x.wavelengthNm=NaN,x=>x.left.lenses[0].focalMm=0,x=>x.left.lenses[0].positionMm=400,x=>x.left.lenses[1].positionMm=8,x=>x.left.fast.angleDeg=-1,x=>x.left.lenses[0].axis="polarization",x=>x.aspect="unknown"]) {
  const invalid=clone(c);mutate(invalid);assert.throws(()=>M.calculate(invalid));
}
console.log("Optics model PASS: free propagation, q/ABCD, flat return, lens continuity, cylinder axes, symmetry, conventions and validation");

// Geometrical/group timing is separate from q propagation and from the solver.
const timing=M.timing(c),speed=M.C_MM_PS;
close(timing.left.returnDelayPs,2*c.left.mirrorMm/speed);
close(timing.right.returnDelayPs,2*c.right.mirrorMm/speed);
close(timing.diodeTransitPs,c.diodeLengthMm*c.diodeGroupIndex/speed);
close(timing.cavityRoundtripPs,timing.left.returnDelayPs+timing.right.returnDelayPs+2*timing.diodeTransitPs);
close(timing.cavityFrequencyMHz,1e6/timing.cavityRoundtripPs);
assert.equal(timing.meetings.length,1);close(timing.meetings[0].zMm,0);
assert.equal(timing.meetings[0].region,"inside diode");
for(const side of ["left","right"])for(const axis of ["slow","fast"]) {
  const t=M.trace(c,side,axis),atMirror=M.transform(t.source.q,t.oneWayMatrix);
  close(atMirror.re,t.mirrorQ.re);close(atMirror.im,t.mirrorQ.im);
  close(t.oneWayMatrix[0]*t.oneWayMatrix[3]-t.oneWayMatrix[1]*t.oneWayMatrix[2],1);
}
assert.deepEqual(free.oneWayMatrix,[1,d,0,1]);
const inside=clone(c);inside.right.mirrorMm+=10;
const im=M.timing(inside).meetings[0];
close(im.zMm,10/(2*c.diodeGroupIndex));
assert.equal(im.region,"inside diode");
for(const side of ["left","right"]) {
  const outside=clone(c);outside[side].mirrorMm+=50;
  const t=M.timing(outside),meet=t.meetings[0];
  assert.equal(meet.region,side+" arm");close(meet.zMm,side==="left"?-18.75:18.75);
  close(meet.opticalFromLeftMirrorMm,t.oneWayOpticalMm/2);
  assert.ok(meet.zMm>=-outside.left.mirrorMm-outside.diodeLengthMm/2);
  assert.ok(meet.zMm<=outside.right.mirrorMm+outside.diodeLengthMm/2);
  const facet=clone(c);facet[side].mirrorMm+=c.diodeGroupIndex*c.diodeLengthMm;
  const fm=M.timing(facet).meetings[0];assert.equal(fm.region,side+" facet");
  close(fm.zMm,side==="left"?-c.diodeLengthMm/2:c.diodeLengthMm/2);
}
const phase=clone(c);phase.pulseSeparationFraction=.25;
const pt=M.timing(phase);assert.equal(pt.meetings.length,2);
close(pt.meetings[0].opticalFromLeftMirrorMm,.25*pt.oneWayOpticalMm);
close(pt.meetings[1].opticalFromLeftMirrorMm,.75*pt.oneWayOpticalMm);
assert.equal(pt.meetings[0].region,"left arm");assert.equal(pt.meetings[1].region,"right arm");
phase.pulseSeparationFraction=.75;
assert.deepEqual(M.timing(phase).meetings,pt.meetings);
const moved=clone(c);moved.left.lenses[0].positionMm=9;moved.left.lenses[0].focalMm=10;
assert.deepEqual(M.timing(moved),timing);
assert.notDeepEqual(M.calculate(moved).left.fast.oneWayMatrix,a.left.fast.oneWayMatrix);
const index=clone(c);index.diodeGroupIndex=7;
assert.deepEqual(M.calculate(index).left.fast.matrix,a.left.fast.matrix);
close(M.timing(index).diodeTransitPs,2*timing.diodeTransitPs);
// Older optics files get timing defaults without losing their arm tuning.
const old=clone(c);delete old.diodeGroupIndex;delete old.pulseSeparationFraction;old.left.mirrorMm=400;
const migrated=M.validate(old);assert.equal(migrated.diodeGroupIndex,3.5);assert.equal(migrated.pulseSeparationFraction,.5);assert.equal(migrated.left.mirrorMm,400);
for(const value of [0,1,-.1,NaN]){const bad=clone(c);bad.pulseSeparationFraction=value;assert.throws(()=>M.calculate(bad));}
for(const value of [0,-1,NaN,null]){const bad=clone(c);bad.diodeGroupIndex=value;assert.throws(()=>M.calculate(bad));}
console.log("Timing/matrices PASS: separate arm delays, diode group delay, one-way maps, inside/outside/facet collisions, pulse-spacing dependence and old-file defaults");
