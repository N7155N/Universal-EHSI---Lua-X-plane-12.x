// Synthetic execution of real embedded renderer with a fake Canvas/DOM, not a browser/DPI measurement.
'use strict';
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=__dirname,src=fs.readFileSync(path.join(root,'Universal_GA_EHSI_v0.8.0_External.py'),'utf8');
const html=src.split("HTML = r'''")[1].split("'''")[0].replace('/* TYPOGRAPHY_HELPER */',fs.readFileSync(path.join(root,'typography.js'),'utf8'));
const scripts=[...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(x=>x[1]);
const realMetrics=process.env.EHSI_REAL_FONT_METRICS==='1'?require('@napi-rs/canvas').createCanvas(1,1).getContext('2d'):null;
let viewport={width:768,height:800},drawn=[],transforms=[],writes=0,clock=10000;
function fakeContext(){
 const c={font:'400 30px Arial',textAlign:'left',textBaseline:'alphabetic',fillStyle:'white',strokeStyle:'black',lineWidth:1,lineJoin:'miter',_stack:[]};
 c.save=()=>c._stack.push(Object.fromEntries(['font','textAlign','textBaseline','fillStyle','strokeStyle','lineWidth','lineJoin'].map(k=>[k,c[k]])));
 c.restore=()=>Object.assign(c,c._stack.pop()||{});
 c.measureText=t=>{if(realMetrics){realMetrics.font=c.font;realMetrics.textAlign=c.textAlign;realMetrics.textBaseline=c.textBaseline;return realMetrics.measureText(String(t))}let size=Number(c.font.match(/([\d.]+)px/)?.[1]||30),w=String(t).length*size*.51;
 return {width:w,actualBoundingBoxLeft:c.textAlign==='center'?w/2:c.textAlign==='right'?w:0,actualBoundingBoxRight:c.textAlign==='center'?w/2:c.textAlign==='right'?0:w,actualBoundingBoxAscent:size*(c.textBaseline==='middle'?.41:.78),actualBoundingBoxDescent:size*(c.textBaseline==='middle'?.41:.19)}};
 c.fillText=(t,x,y)=>drawn.push({t,x,y,font:c.font,align:c.textAlign,baseline:c.textBaseline});
 c.strokeText=()=>{};c.setTransform=(...a)=>transforms.push(a);
 for(let k of ['clearRect','strokeRect','fillRect','drawImage','beginPath','moveTo','lineTo','arc','closePath','clip','translate','rotate','stroke','fill','rect','setLineDash'])c[k]=()=>{};
 return c
}
const elements=new Map();
function elem(id=''){
 let width=1920,height=2000,c=fakeContext(),classes=new Set(),listeners={};
 return {id,value:({layerIsolation:'all',orientation:'HDG',declutter:'AUTO',range:'20',terrDemoAlt:'6000',testNote:''})[id]||'',
 hidden:id==='typeGate',textContent:'',style:{setProperty(){}},classList:{add:x=>classes.add(x),remove:x=>classes.delete(x),contains:x=>classes.has(x),toggle:(x,v)=>v?classes.add(x):classes.delete(x)},
 get width(){return width},set width(v){writes++;width=v},get height(){return height},set height(v){writes++;height=v},
 getContext:()=>c,getBoundingClientRect:()=>viewport,addEventListener(type,fn){(listeners[type]??=[]).push(fn)},setAttribute(){},appendChild(){},click(){if(!this.disabled)this.dispatchEvent({type:"click"})},dispatchEvent(e){this["on"+e.type]?.(e);for(const fn of listeners[e.type]||[])fn(e)},setPointerCapture(){}};
}
const document={getElementById:id=>{if(!elements.has(id))elements.set(id,elem(id));return elements.get(id)},createElement:()=>elem(),body:elem('body'),addEventListener(){},querySelector:()=>elem()};
const window={devicePixelRatio:1,addEventListener(){}},sandbox={document,window,console,performance:{now:()=>clock},fetch:()=>new Promise(()=>{}),requestAnimationFrame(){},setTimeout(){},clearTimeout(){},localStorage:{items:{},getItem(k){return this.items[k]??null},setItem(k,v){this.items[k]=v}},MutationObserver:class{observe(){}},Event:class{constructor(type){this.type=type}},Blob:class{},URL:{createObjectURL:()=>'',revokeObjectURL(){}},innerWidth:800,innerHeight:835,devicePixelRatio:1,assert,drawn,transforms};
const cx=vm.createContext(sandbox),run=s=>vm.runInContext(s,cx,{timeout:10000});
scripts.forEach(j=>run(j));
function pass(name,code){run(code);console.log('PASS: '+name)}
pass('all typography tokens mapped; floors at 640 and independent of range',`
 typeScale=640/1920;typeInvalidate();
 for(const id of Object.keys(TYPE_TOKENS)){let s=typeStyle(id);assert(s.size*typeScale+1e-8>=s.floor)}
 let size=typeStyle('apt.ident').size;range=5;assert.equal(typeStyle('apt.ident').size,size);range=80;assert.equal(typeStyle('apt.ident').size,size);
 assert.equal(typeStyle('hdg.primary').size,76);`);
pass('fractional DPR plan, exact physical observation, memory guard',`
 for(const w of [640,768,1024,1700])for(const d of [1,1.25,1.5,1.75,2,2.5]){
  const p=typePlan(w,w*25/24,d,null);
  assert(p.rawBytes<=TYPE_BUFFER_LIMIT);if(!p.gated)assert.equal(p.screen[0],Math.round(w*d));
 }
 assert.equal(typePlan(640,666.666,1.25,[801,834]).screen[0],801);
 assert(typePlan(3840,4000,2,null).gated);
 `);
pass('metrics cache bounded and volatile isolated',`
 typeStable.clear();typeVolatile.clear();
 typeMeasure('apt.ident','LOWI');let hits=typeStable.hits;typeMeasure('apt.ident','LOWI');assert.equal(typeStable.hits,hits+1);
 for(let i=0;i<150;i++)typeMeasure('val.readout',String(i));assert.equal(typeVolatile.map.size,128);
 assert(typeStable.map.has('apt.ident|left|alphabetic|LOWI'));
 for(let i=0;i<4200;i++)typeMeasure('geo.label','fixture-'+i);assert.equal(typeStable.map.size,4096);
 `);
pass('mixed run text is unchanged for airport, ILS, radio; bounding boxes and halos',`
 range=5;let p=[];p[2]='airport';p[3]='LOWI';p[4]='Innsbruck';assert.equal(xnavLabelOptions(p).join('|'),'LOWI · Innsbruck|LOWI');
 p[2]='ILS';p[3]='OEJ';p[5]='111.10';p[9]='LOWI';p[10]='26';p[11]=259;
 assert.equal(xnavLabelOptions(p).join('|'),'ILS OEJ LOWI RWY 26 111.10 259°M|ILS OEJ LOWI RWY 26 111.10|ILS OEJ 111.10|OEJ');
 let q=typeRuns(xnavLabelRuns(p)[0]),b=typeRunBox(q,100,100);assert(b[2]>100+q.advance&&b[1]<100&&b[3]>100);
 p[2]='VOR';p[3]='INN';p[5]='112.10';assert.equal(xnavLabelOptions(p).join('|'),'VOR INN 112.10|INN 112.10|INN');
 `);
pass('render all modes, both palettes, ranges, terrain loading; no unfit status in mock',`
 live=false;hasPosition=true;setTerrain(true);tfcOn=true;
 for(const m of ['MAP','ARC','HSI']){plotMode(m);for(const theme of ['day','night']){mode=theme;for(const r of [5,10,20,40,80]){range=r;draw(performance.now());assert.equal(typeIssues.length,0,JSON.stringify(typeIssues));assert.equal(canvas.width,768);assert($('typeGate').hidden)}}}
 assert(drawn.some(x=>x.t.includes('DATUM UNVERIFIED')));assert(drawn.some(x=>x.t==='TFC UNAVAIL'));
 `);
pass('composite scaling and no redundant backing writes',`
 setTerrain(true);plotMode('MAP');draw(performance.now());assert.equal(surfaces.flight.width,canvas.width);assert.equal(surfaces.terrain.width,canvas.width);
 assert(transforms.some(a=>a[0]===768/1920&&a[3]===800/2000));const gen=typeGeneration;draw(performance.now());assert.equal(typeGeneration,gen);
 `);
viewport={width:640,height:640*25/24};window.devicePixelRatio=1.25;
pass('resize and DPR change rebuild native backing, keep logical scale',`
 typeMarkResize();draw(performance.now());assert.equal(canvas.width,800);assert.equal(canvas.height,833);assert(Math.abs(typeScale-1/3)<.00001);assert($('typeGate').hidden);assert.equal(surfaces.flight.width,800);
 `);
viewport={width:320,height:320*25/24};
pass('undersized gate is explicit and retains mandatory strings',`
 typeMarkResize();draw(performance.now());assert(!$('typeGate').hidden);assert($('typeGate').textContent.includes('DISPLAY TOO SMALL'));assert($('typeGate').textContent.includes('DATUM UNVERIFIED'));
 `);
viewport={width:768,height:800};window.devicePixelRatio=1;
pass('recovery; mandatory placement failure exposed; simultaneous status slots',`
 typeMarkResize();draw(performance.now());assert($('typeGate').hidden);
 typeBegin();layer('flight');typeStatus('terr.status','TERR PARTIAL · DATUM UNVERIFIED',1845,298,'orange','#15212a');typeStatus('wx.status','WX STALE · 15m 10s',1850,298,'orange','#15212a');
 assert.equal(typeIssues.length,0);assert(!overlapLabel(typeStatusBoxes[0],typeStatusBoxes[1]));
 hazardLabel(CX,CY,'+12','white',[[0,0,W,H]],true);assert(typeIssues.some(t=>t.includes('Traffic annotation cannot fit')));typeEnd();assert(!$('typeGate').hidden);assert($('typeGate').textContent.includes('+12'));
 `);
pass('endurance recorder percentile and bounded storage',`
 assert.equal(typePercentile([1,2,3,4,5],.95),5);assert.equal(typeSummary([1,2,3]).mean,2);
 typePerfStart(900);typePerfPaint(performance.now(),12);assert.equal(typePerf.paint.length,1);typePerfCallback(performance.now(),14);assert.equal(typePerf.callbacks.length,1);typePerf=null;
 `);
pass('VSD grid peaks, unknown bins, range and Native gate',`
 live=false;hasPosition=true;dataSources={terrain_available:true};$('vsdEnabled').checked=true;$('vsdDirection').value='TRK';$('vsdWidth').value='0.5';range=20;plotMode('ARC');assert.equal(CY,1070);assert.equal(R,760);
 let c=camera(),span=R/c.scale*1.2;terrFrame={cx:c.wx,cy:c.wy,span,range_nm:range,size:64,v:new Int16Array(4096).fill(100),bad:new Uint8Array(4096),factor:9};
 let bins=vsdBins(terrFrame,c,heading,range,.5);assert.equal(bins.length,64);assert(bins.every(a=>a.max===100&&!a.unknown));
 terrFrame.v.fill(900);terrFrame.bad.fill(1);bins=vsdBins(terrFrame,c,heading,range,.5);assert(bins.every(a=>a.max===900&&a.unknown));
 terrFrame.bad.fill(0);terrError='';setTerrain(false);terrFrame={cx:c.wx,cy:c.wy,span,range_nm:range,size:64,v:new Int16Array(4096).fill(100),bad:new Uint8Array(4096),factor:9};
 updateVsd(c,performance.now());assert(vsdCurrent(c,performance.now()));draw(performance.now());assert(drawn.some(a=>a.t.includes('VSD · TRK')));assert(drawn.some(a=>a.t==='DATUM UNVERIFIED'));
 dataSources={terrain_available:false};assert(!terrainAllowed());assert(!vsdCurrent(c,performance.now()));draw(performance.now());assert(drawn.some(a=>a.t==='SOURCE UNAVAILABLE'));
 $('vsdEnabled').checked=false;applyVsdLayout();assert.equal(CY,1440);assert.equal(R,1040);plotMode('MAP');assert.equal(R,700);assert(!vsdActive());
 assert.equal(wxOpacity,.85);assert(TERR_RANGES.includes(160)&&!TERR_RANGES.includes(320));
 `);
pass('weather palette and explicit, separate unobserved coverage mask',`
 function fixture(p,missing=false){let rows=[];for(let y=-6;y<=6;y++)for(let x=-6;x<=6;x++)if(!missing||Math.abs(x)>1)rows.push([x/60,y/60,p,1]);return wxBuildRaster({rows,cx:.5,cy:.5,span:.00023,n:64,maxAge:85})}
 let dry=fixture(0),wet=fixture(.36),gap=fixture(.2,true);const k=(32*64+32)*4;
 assert.equal(dry.pixels[k+3],0);assert.equal(dry.coverageMask[k+3],0);
 assert.equal(wet.pixels[k+3],255);assert.deepEqual(Array.from(wet.pixels.slice(k,k+3)),[16,0,245]);assert.equal(wet.coverageMask[k+3],0);
 assert.equal(gap.pixels[k+3],0);assert(gap.coverageMask[k+3]>=210);assert(gap.coverage<wet.coverage);
 `);
pass('all nine provisional WX bands, dry, trace, stale and missing samples',`{
 const expected=[[188,228,237],[0,229,255],[100,149,237],[16,0,245],[0,237,0],[85,165,0],[52,124,0],[255,240,0],[255,204,0]];
 function scan(p,age=1){let rows=[];for(let y=-6;y<=6;y++)for(let x=-6;x<=6;x++)rows.push([x/60,y/60,p,age]);return {rows,cx:.5,cy:.5,span:.00023,n:64,maxAge:85}}
 // Serialize as the actual background worker does: no dependency on main-thread globals.
 const workerFn=eval('('+wxBuildRaster.toString()+')');
 const k=(32*64+32)*4;
 for(let i=0;i<9;i++){
  let r=workerFn(scan(i===0?.0001:i*.1+.05));
  assert.deepEqual(Array.from(r.pixels.slice(k,k+3)),expected[i]);assert.equal(r.pixels[k+3],255);
  assert.equal(r.band_counts[i],r.wet);assert.equal(r.band_counts.reduce((a,b)=>a+b,0),r.wet);
  assert.equal(r.coverageMask[k+3],0);
 }
 let dry=workerFn(scan(0)),stale=workerFn(scan(.9,86));
 assert.equal(dry.pixels[k+3],0);assert.equal(dry.coverageMask[k+3],0);
 assert.equal(stale.pixels[k+3],0);assert(stale.coverageMask[k+3]>0);
 assert.equal(WX_INTERVAL_MS,30000);assert.equal(WX_SAMPLE_TTL_S,85);assert.equal(WX_FRAME_TTL_MS,120000);
 assert.equal(WX_CACHE_KEY,'universal.ga.ehsi.weather.v076-native-provisional');
 }
 `);
pass('stale reason and coverage acceptance',`{
 live=true;hasPosition=true;telemetry={fresh:true,age_ms:0};latestReceipt=performance.now();
 const now=performance.now();wxRaster={coverage:.95,receipt:now,expiry:now+40000,convectiveEpoch:now-1000,convective:[[0,0,.5,30],[0,0,.7,84]]};
 assert.equal(wxStaleReason(now),null);

 wxStatus('holding',{last_candidate:'rejected: coverage/extent guard'});wxStatus('refreshing');assert.equal(wxInfo.last_candidate,'rejected: coverage/extent guard');
 wxRaster.expiry=now-1000;assert.equal(wxStaleReason(now),'oldest displayed sample expired');
 wxRaster.cached=true;assert.equal(wxStaleReason(now),'cached image (always stale)');
 const old={cx:.5,cy:.5,span:.1,coverage:.95};
 assert(!wxCandidateAllowed({...old,valid:1,coverage:.2},old,now));assert(wxCandidateAllowed({...old,valid:1,coverage:.8},old,now));
 wxRaster=null;live=false;
 }`);
viewport={width:400,height:400*25/24};window.devicePixelRatio=1.5;
pass('compact 400 CSS px canvas with VSD and terrain warnings',`{
 live=false;hasPosition=true;dataSources={terrain_available:true};$('vsdEnabled').checked=true;$('vsdDirection').value='TRK';$('vsdWidth').value='0.5';range=40;plotMode('ARC');tfcOn=true;setTerrain(true);
 let c=camera(),span=R/c.scale*1.2;terrFrame={cx:c.wx,cy:c.wy,span,range_nm:range,size:64,v:new Int16Array(4096).fill(100),bad:new Uint8Array(4096),factor:27,painted:6000,complete_pct:100};
 typeMarkResize();updateVsd(c,performance.now());draw(performance.now());assert.equal(typeCssWidth,400);assert(typeDiagnostics().compact);assert.equal(canvas.width,600);assert.equal(typeIssues.length,0,JSON.stringify(typeIssues));assert($('typeGate').hidden,$('typeGate').textContent);
 assert(typeStyle('hdg.primary').size*typeScale>=15);assert(typeStyle('val.readout').size*typeScale>=11);
 for(const m of ['MAP','HSI','ARC']){plotMode(m);draw(performance.now());assert($('typeGate').hidden,$('typeGate').textContent)}
 }`);
pass('compact live CDI, weather no scan and VSD coexist',`{
 live=true;hasPosition=true;telemetry={fresh:true,age_ms:0,ground:0,alt_ft:6000,vs_fpm:400};latestReceipt=performance.now();variation=2;trueHeading=313;heading=311;track=312;speed=120;
 nav={power:1,heading:311,source:'GPS1',bug:55,course:313,gps:true,lateral:true,cdi:.4,direction:'TO',vertical:false,vdi:null,gs_flag:false,dme:57.9,course_kind:'OBS',nav_reference:313};numericNav=nav;
 setTerrain(false);wxOn=true;wxRaster=null;plotMode('ARC');let c=camera(),span=R/c.scale*1.2;terrFrame={cx:c.wx,cy:c.wy,span,range_nm:range,size:64,v:new Int16Array(4096).fill(250),bad:new Uint8Array(4096),factor:27};updateVsd(c,performance.now());draw(performance.now());
 assert.equal(typeIssues.length,0,JSON.stringify(typeIssues));assert($('typeGate').hidden,$('typeGate').textContent);assert(drawn.some(a=>a.t==='WX NO SCAN'));
 }`);

pass('OPERA preference and Native gate, independent SIGMET',`{
 dataSources={external_allowed:false};$('wxSource').value='opera';$('wxSource').onchange();assert.equal(wxSource,'native');
 dataSources={external_allowed:true};$('wxSource').value='opera';$('wxSource').onchange();assert.equal(wxSource,'opera');assert.equal(savedWxSource(),'opera');assert(!$('conv').disabled);assert.equal(wxRaster,null);
 wxOn=true;range=40;operaRaster={age:600,receipt:performance.now(),stale:false,coverage:.8};assert(!operaStale(performance.now()));assert(operaStale(performance.now()+601000));
 $('wxSource').value='native';$('wxSource').onchange();assert.equal(operaRaster,null);assert(!$('conv').disabled);
 }`);
pass('compact FMGS readout and no synthetic CDI or course',`{
 live=true;hasPosition=true;telemetry={fresh:true,age_ms:0,ground:0,alt_ft:6000,vs_fpm:0};latestReceipt=performance.now();variation=2;trueHeading=115;heading=113;track=114;speed=200;
 nav={power:1,heading:113,source:'FMS',bug:null,course:null,gps:true,lateral:false,cdi:null,direction:'',vertical:false,vdi:null,gs_flag:false,dme:null,fms_mode:'NAV',fms_waypoint:'DEXEN',fms_distance_nm:20.94};numericNav=nav;wxOn=false;plotMode('MAP');draw(performance.now());assert(drawn.some(x=>x.t==='DEXEN'));assert(drawn.some(x=>x.t==='20.9'));assert.equal(typeIssues.length,0,JSON.stringify(typeIssues));
 }`);
pass('VSD scale has zero baseline at cruise, actual negatives, hysteresis and trend',`{
 vsdAxis=null;let a=vsdScale(30000,30200,[0,1200],0);assert.equal(a.low,0);assert.equal(a.high,40000);assert.deepEqual(Array.from(a.ticks),[0,10000,20000,30000,40000]);
 a=vsdScale(5000,5500,[0],1000);assert.equal(a.high,40000);
 a=vsdScale(5000,5500,[0],9500);assert(a.high<40000);
 a=vsdScale(5000,5500,[-100],10000);assert.equal(a.low,-500);assert(a.high>=5500);
 a=vsdScale(5000,5500,[0],11000);assert.equal(a.low,0);
 a=vsdScale(30000,45000,[0,1000],12000);assert(a.high>=45000);
 }`);
pass('SIGMET independent layer, missing lower bound, dateline and expiry',`{
 live=true;hasPosition=true;telemetry={fresh:true,age_ms:0,ground:0,alt_ft:30000,vs_fpm:0};latestReceipt=performance.now();dataSources={external_allowed:true,terrain_available:true};plotMode('MAP');wxOn=false;
 $('conv').click();assert(convOn);assert(!wxOn);
 const now=performance.now(),c=camera(),clockSec=100000;
 const f={hazard:'TS',qualifier:'EMBD',kind:'OBS',fir:'TEST',series:'1',start:clockSec-1,end:clockSec+30,base:null,top:30000,polygons:[[[[lon-.2,lat-.2],[lon+.2,lat-.2],[lon+.2,lat+.2],[lon-.2,lat+.2],[lon-.2,lat-.2]]]]};
 sigmetData={state:'current',checked:clockSec,age_s:0,features:[f]};sigmetReceipt=now;
 assert.equal(sigmetFeatures(now).length,1);assert.equal(sigmetAltitude(null),'?');
 draw(performance.now());assert.equal(sigmetVisible,1);assert(sigmetDetails[0].includes('?–30000FT'));assert.equal(typeIssues.length,0,JSON.stringify(typeIssues));
 const ring=sigmetRing({wx:.999},[[179,0],[-179,0],[-179,1],[179,0]]);assert(Math.abs(ring[1][0]-ring[0][0])<.01);
 sigmetData.features[0].end=clockSec;assert.equal(sigmetFeatures(now).length,0);
 sigmetData.state='unavailable';assert.equal(sigmetFeatures(now).length,0);
 dataSources={external_allowed:false};convState();assert($('conv').disabled);assert(!sigmetAllowed());
 }`);
pass('ARC and HSI lock heading-up; MAP restores North and Track; VSD independent',`{
 live=true;heading=100;trueHeading=103;variation=3;track=120;speed=200;
 nav={heading:100,power:1};telemetry={fresh:true,age_ms:0};latestReceipt=performance.now();
 $('modeMAP').click();$('orientation').value='NORTH';$('orientation').dispatchEvent(new Event('change'));
 assert.equal(orientationLabel(),'NORTH UP');assert.equal(camera().rotation,0);
 assert.equal(JSON.parse(localStorage.getItem('universal.ga.ehsi.housing.v072')).mapOrientation,'NORTH');
 $('modeARC').click();assert.equal(orientationLabel(),'HDG UP');assert.equal(camera().rotation,103*Math.PI/180);
 assert($('upKey').disabled);assert($('orientation').disabled);assert.equal($('upKey').textContent,'HDG');assert.equal($('orientation').value,'HDG');
 $('upKey').onclick();$('orientation').value='TRK';$('orientation').dispatchEvent(new Event('change'));
 assert.equal(camera().rotation,103*Math.PI/180);assert.equal($('orientation').value,'HDG');
 $('vsdDirection').value='TRK';assert.equal(vsdBearing(),120);
 $('modeHSI').click();assert($('upKey').disabled);assert.equal(orientationLabel(),'HDG UP');
 $('modeMAP').click();assert(!$('upKey').disabled);assert(!$('orientation').disabled);
 assert.equal($('upKey').textContent,'N UP');assert.equal($('orientation').value,'NORTH');
 $('upKey').click();assert.equal(orientationLabel(),'TRK UP');assert.equal(camera().rotation,120*Math.PI/180);
 $('modeARC').click();assert.equal(camera().rotation,103*Math.PI/180);
 $('modeMAP').click();assert.equal(orientationLabel(),'TRK UP');assert.equal(camera().rotation,120*Math.PI/180);
 track=null;assert.equal(orientationLabel(),'HDG UP · TRK UNAVAIL');assert.equal(vsdBearing(),null);
 $('modeARC').click();assert.equal(orientationLabel(),'HDG UP');
 assert.equal(JSON.parse(localStorage.getItem('universal.ga.ehsi.housing.v072')).mapOrientation,'TRK');
 }`);
// Fresh JS context and DOM, same persisted housing settings (restart simulation).
elements.clear();
const restart=vm.createContext({...sandbox});
for(const script of scripts)vm.runInContext(script,restart,{timeout:10000});
vm.runInContext(`
 assert.equal(displayMode,'ARC');assert.equal(orientationLabel(),'HDG UP');
 assert($('orientation').disabled);assert($('upKey').disabled);
 $('modeMAP').click();assert.equal($('orientation').value,'TRK');assert(!$('upKey').disabled);
`,restart,{timeout:10000});
console.log('PASS: restart in ARC with saved MAP Track Up restores preference');
console.log('SYNTHETIC RENDERER TESTS PASSED — fake DOM/Canvas; no WebView performance claims');
