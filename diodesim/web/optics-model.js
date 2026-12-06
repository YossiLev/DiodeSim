/* Independent paraxial Gaussian optics. Lengths: mm; angles: degrees. */
(function(root) {
  "use strict";
  const axes=["slow","fast"], sides=["left","right"], C_MM_PS=.299792458;
  const defaults=()=>({version:1,wavelengthNm:1064,diodeLengthMm:5,diodeGroupIndex:3.5,pulseSeparationFraction:.5,apertureSlowUm:300,apertureFastUm:1,
    sourceMode:"angle",angleConvention:"full",showReturn:true,sharedScale:false,aspect:"fit",view:"whole",nearMm:30,
    left:{mirrorMm:350,slow:{angleDeg:.26,waistUm:150},fast:{angleDeg:30,waistUm:1.3},
      lenses:[{positionMm:8,focalMm:8,type:"spherical",axis:"slow"},{positionMm:108,focalMm:100,type:"cylindrical",axis:"slow"}]},
    right:{mirrorMm:350,slow:{angleDeg:.26,waistUm:150},fast:{angleDeg:30,waistUm:1.3},
      lenses:[{positionMm:8,focalMm:8,type:"spherical",axis:"slow"},{positionMm:108,focalMm:100,type:"cylindrical",axis:"slow"}]}});
  function validate(c) {
    // Extend version-1 optical files without discarding their measured geometry.
    c={diodeGroupIndex:3.5,pulseSeparationFraction:.5,...c};
    const positive=(v,name,limit=1e6)=>{if(!Number.isFinite(v)||v<=0||v>limit)throw Error(`${name} must be positive and at most ${limit}.`);};
    if(!c||c.version!==1)throw Error("Unrecognized optics configuration.");
    positive(c.diodeGroupIndex,"Diode group index",100);
    positive(c.pulseSeparationFraction,"Pulse spacing / round trip",1);
    if(c.pulseSeparationFraction>=1)throw Error("Pulse spacing must be strictly between 0 and 1 round trip.");
    positive(c.wavelengthNm,"Wavelength",100000);positive(c.diodeLengthMm,"Diode length",1000);
    positive(c.apertureSlowUm,"Slow opening",100000);positive(c.apertureFastUm,"Fast opening",100000);
    if(!["angle","waist"].includes(c.sourceMode)||!["full","half"].includes(c.angleConvention))throw Error("Invalid source convention.");
    if(!["fit","true"].includes(c.aspect)||!["whole","near"].includes(c.view)||typeof c.showReturn!=="boolean"||typeof c.sharedScale!=="boolean")throw Error("Invalid view settings.");
    positive(c.nearMm,"Facet-region span",100000);
    for(const side of sides) {
      const arm=c[side];if(!arm||!Array.isArray(arm.lenses)||arm.lenses.length!==2)throw Error("Each arm needs two lens slots.");
      positive(arm.mirrorMm,`${side} mirror distance`,100000);
      for(const axis of axes) {
        if(!arm[axis])throw Error("Missing source parameters.");
        positive(arm[axis].waistUm,`${side} ${axis} waist`,100000);
        positive(arm[axis].angleDeg,`${side} ${axis} divergence`,150);
        if(arm[axis].angleDeg/(c.angleConvention==="full"?2:1)>=80)throw Error("Divergence half-angle must be below 80°.");
      }
      for(const lens of arm.lenses) {
        if(!["spherical","cylindrical","none"].includes(lens.type)||!axes.includes(lens.axis))throw Error("Invalid lens type or powered axis.");
        if(lens.type==="none")continue;
        positive(lens.positionMm,`${side} lens distance`,100000);
        if(lens.positionMm>=arm.mirrorMm)throw Error(`${side}: every active lens must lie between its facet and mirror.`);
        if(!Number.isFinite(lens.focalMm)||Math.abs(lens.focalMm)<.001||Math.abs(lens.focalMm)>100000)throw Error("Lens focal length must be nonzero (|f| ≥0.001 mm). Negative f is allowed.");
      }
      const active=arm.lenses.filter(l=>l.type!=="none");
      if(active.length===2&&Math.abs(active[0].positionMm-active[1].positionMm)<1e-8)throw Error(`${side}: place the two active lenses at distinct positions.`);
    }
    return c;
  }
  const mul=(a,b)=>[a[0]*b[0]+a[1]*b[2],a[0]*b[1]+a[1]*b[3],a[2]*b[0]+a[3]*b[2],a[2]*b[1]+a[3]*b[3]];
  function transform(q,m) {
    const ar=m[0]*q.re+m[1], ai=m[0]*q.im, br=m[2]*q.re+m[3], bi=m[2]*q.im, d=br*br+bi*bi;
    const result={re:(ar*br+ai*bi)/d,im:q.im*(m[0]*m[3]-m[1]*m[2])/d};
    if(!Number.isFinite(result.re)||!Number.isFinite(result.im)||result.im<=0)throw Error("Optical parameters exceed numerical range.");
    return result;
  }
  const propagate=(q,d)=>({re:q.re+d,im:q.im});
  const lens=(q,f)=>transform(q,[1,0,-1/f,1]);
  const radius=(q,lambda)=>Math.sqrt(lambda/Math.PI*(q.re*q.re+q.im*q.im)/q.im);
  function source(c,side,axis) {
    const lambda=c.wavelengthNm*1e-6,p=c[side][axis];
    let theta=p.angleDeg*Math.PI/180/(c.angleConvention==="full"?2:1);
    const w0=c.sourceMode==="angle"?lambda/(Math.PI*theta):p.waistUm/1000;
    theta=lambda/(Math.PI*w0);
    return {w0,theta,q:{re:0,im:Math.PI*w0*w0/lambda}};
  }
  function trace(c,side,axis) {
    const lambda=c.wavelengthNm*1e-6,arm=c[side],src=source(c,side,axis),sign=side==="left"?-1:1;
    const active=arm.lenses.map((l,i)=>({...l,index:i})).filter(l=>l.type!=="none").sort((a,b)=>a.positionMm-b.positionMm);
    const powered=l=>l.type==="spherical"||l.axis===axis;
    let q={...src.q},matrix=[1,0,0,1];
    function pass(events,start,end,direction) {
      const points=[],lensReadings=[];let position=start;
      function segment(target) {
        const distance=Math.abs(target-position),count=Math.max(4,Math.ceil(distance/arm.mirrorMm*700));
        const samples=Array.from({length:count+1},(_,i)=>distance*i/count);
        // Resolve real waists adaptively, including when the waist is tiny.
        for(const offset of [0,-4,-1,-.25,.25,1,4]) {
          const d=-q.re+offset*q.im;if(d>0&&d<distance)samples.push(d);
        }
        samples.sort((a,b)=>a-b);
        for(const d of samples) {
          const u=position+direction*d,at=propagate(q,d);
          points.push({z:sign*(c.diodeLengthMm/2+u),u,w:radius(at,lambda)});
        }
        q=propagate(q,distance);matrix=mul([1,distance,0,1],matrix);position=target;
      }
      for(const l of events) {
        segment(l.positionMm);lensReadings.push({index:l.index,w:radius(q,lambda),powered:powered(l)});
        if(powered(l)){q=lens(q,l.focalMm);matrix=mul([1,0,-1/l.focalMm,1],matrix);}
      }
      segment(end);return {points,lensReadings};
    }
    const outgoing=pass(active,0,arm.mirrorMm,1),mirrorRadius=radius(q,lambda),mirrorQ={...q},oneWayMatrix=[...matrix];
    // Plane mirror: identity in unfolded coordinates, followed by positive return distances.
    const returning=pass([...active].reverse(),arm.mirrorMm,0,-1);
    return {side,axis,source:src,outgoing,returning,mirrorRadius,mirrorQ,returnQ:q,returnRadius:radius(q,lambda),oneWayMatrix,matrix};
  }
  function timing(c) {
    c=validate(c);
    const leftMm=c.left.mirrorMm,rightMm=c.right.mirrorMm,chipOpticalMm=c.diodeLengthMm*c.diodeGroupIndex;
    const oneWayOpticalMm=leftMm+chipOpticalMm+rightMm;
    const toPhysical=s=>{
      let z,region;
      const tolerance=1e-9*Math.max(1,oneWayOpticalMm);
      if(Math.abs(s-leftMm)<=tolerance){z=-c.diodeLengthMm/2;region="left facet";}
      else if(Math.abs(s-leftMm-chipOpticalMm)<=tolerance){z=c.diodeLengthMm/2;region="right facet";}
      else if(s<leftMm){z=-c.diodeLengthMm/2+s-leftMm;region="left arm";}
      else if(s>leftMm+chipOpticalMm){z=c.diodeLengthMm/2+s-leftMm-chipOpticalMm;region="right arm";}
      else {z=-c.diodeLengthMm/2+(s-leftMm)/c.diodeGroupIndex;region="inside diode";}
      return {zMm:z,fromLeftFacetMm:z+c.diodeLengthMm/2,region,opticalFromLeftMirrorMm:s};
    };
    // Unfold the linear resonator into a ring of length 2*S. Two pulse copies
    // separated by fraction f meet on folding at optical positions f*S,(1-f)*S.
    // Equal spacing (f=1/2) makes these the same physical collision location.
    const positions=[c.pulseSeparationFraction*oneWayOpticalMm,(1-c.pulseSeparationFraction)*oneWayOpticalMm].sort((a,b)=>a-b);
    const meetings=positions.filter((s,i)=>!i||Math.abs(s-positions[i-1])>1e-9*Math.max(1,oneWayOpticalMm)).map(toPhysical);
    return {left:{oneWayPs:leftMm/C_MM_PS,returnDelayPs:2*leftMm/C_MM_PS,returnPathMm:2*leftMm},
      right:{oneWayPs:rightMm/C_MM_PS,returnDelayPs:2*rightMm/C_MM_PS,returnPathMm:2*rightMm},
      diodeTransitPs:chipOpticalMm/C_MM_PS,cavityRoundtripPs:2*oneWayOpticalMm/C_MM_PS,
      cavityFrequencyMHz:1e6/(2*oneWayOpticalMm/C_MM_PS),oneWayOpticalMm,
      pulseSeparationPs:c.pulseSeparationFraction*2*oneWayOpticalMm/C_MM_PS,
      pulseSeparationFraction:c.pulseSeparationFraction,meetings};
  }
  function calculate(c) {
    c=validate(c);const result={left:{},right:{},warnings:[],timing:timing(c)};
    for(const side of sides)for(const axis of axes) {
      const t=trace(c,side,axis);result[side][axis]=t;
      if(t.source.theta>.2)result.warnings.push(`${side} ${axis}: half-angle ${(t.source.theta*180/Math.PI).toFixed(1)}°; paraxial predictions are approximate at this angle.`);
      const aperture=c[axis==="slow"?"apertureSlowUm":"apertureFastUm"];
      if(t.source.w0*2000>aperture*1.05)result.warnings.push(`${side} ${axis}: Gaussian 1/e² diameter ${(t.source.w0*2000).toFixed(2)} µm exceeds the ${aperture} µm opening. Aperture clipping and waveguide emission are not modeled.`);
    }
    return result;
  }
  const api={defaults,validate,calculate,source,trace,propagate,lens,radius,transform,mul,timing,C_MM_PS};
  root.DiodeOptics=api;
  if(typeof module!=="undefined"&&module.exports)module.exports=api;
})(globalThis);
