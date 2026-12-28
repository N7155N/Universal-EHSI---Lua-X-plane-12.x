/* EHSI v0.7.2 frozen typography tokens. Logical coordinates, no data acquisition. */
const TYPE_MIN_WIDTH=400, TYPE_FULL_WIDTH=640, TYPE_BUFFER_LIMIT=256*1024*1024;
const TYPE_FAMILY='"Segoe UI", Arial, sans-serif';
const TYPE_TOKENS=Object.freeze(Object.fromEntries(Object.entries({
 'air.class':[23,11,700,5,'center','middle'], 'air.lim':[23,10,700,5,'center','middle'],
 'nav.vfr':[23,11,700,5,'left','middle'], 'trend.time':[23,10,700,6,'left','middle'],
 'apt.ident':[27,12,700,6,'left','alphabetic'], 'apt.name':[27,10,700,6,'left','alphabetic'],
 'apt.freq':[27,10,700,6,'left','alphabetic'], 'nav.pri':[27,11,700,6,'left','alphabetic'],
 'nav.sec':[27,10,700,6,'left','alphabetic'], 'geo.label':[24,10,700,4,'left','middle'],
 'trf.note':[36,10,700,6,'left','middle',true], 'wx.note':[36,10,700,6,'left','middle'],
 'cmp.numeral':[36,10,400,0,'center','alphabetic'], 'hdr.mode':[34,10,400,0,'left','alphabetic'],
 'val.range':[55,13,400,0,'left','alphabetic',true], 'hdg.primary':[76,19,400,0,'center','alphabetic',true],
 'hdr.source':[32,10,400,0,'right','alphabetic'], 'sys.crit':[30,11,400,0,'center','alphabetic',true],
 'trf.status':[27,11,700,0,'left','middle',true], 'wx.status':[29,11,700,0,'right','middle',true],
 'terr.status':[25,11,700,0,'right','middle',true], 'nav.direction':[32,11,400,7,'center','alphabetic'],
 'nav.vert':[28,10,400,0,'center','alphabetic'], 'nav.vertflag':[28,11,400,0,'center','alphabetic'],
 'val.caption':[28,10,400,0,'left','alphabetic'], 'val.readout':[46,13,400,0,'left','alphabetic',true],
 'diag.sec':[22,9,400,0,'left','alphabetic',true],
 'terr.elev':[24,11,700,5,'left','middle'],
 'vsd.title':[36,11,600,0,'left','alphabetic'], 'vsd.warning':[31,11,700,0,'right','middle',true],
 'vsd.axis':[30,10,500,0,'left','alphabetic'], 'vsd.tick':[33,10,500,0,'center','alphabetic']
}).map(([id,a])=>[id,Object.freeze({base:a[0],floor:a[1],family:TYPE_FAMILY,weight:a[2],
 halo:a[3],align:a[4],baseline:a[5],volatile:!!a[6]})])));
class TypeLRU {
 constructor(limit){this.limit=limit;this.map=new Map();this.hits=0;this.misses=0;this.evictions=0}
 get(key){if(!this.map.has(key)){this.misses++;return undefined}let v=this.map.get(key);this.map.delete(key);this.map.set(key,v);this.hits++;return v}
 put(key,v){if(this.map.has(key))this.map.delete(key);this.map.set(key,v);if(this.map.size>this.limit){this.map.delete(this.map.keys().next().value);this.evictions++}}
 clear(){this.map.clear()}
 stats(){return {size:this.map.size,limit:this.limit,hits:this.hits,misses:this.misses,evictions:this.evictions}}
}
const typeStable=new TypeLRU(4096),typeVolatile=new TypeLRU(128),typeStyles=new Map();
let typeScale=1,typeCssWidth=W,typeCssHeight=H,typeDpr=0,typeBacking=[W,H],typeRaster=[W,H],
 typeResizePending=true,typeObserved=null,typeResizeAt=0,typeGeneration=0,typeBudgetGate=false,typeDomIssues=[],typeIssues=[],typeStatusBoxes=[],typeMandatory=[];
let typeCpu=0,typeDrawCount=0,typeSkipped=0,typeMetricFallbacks=0,typeMissed=0,typeSlots=0;
function typePlan(cssW,cssH,dpr,physical){
 const s=Math.min(cssW/W,cssH/H),w=physical?physical[0]:Math.round(cssW*dpr),h=physical?physical[1]:Math.round(cssH*dpr);
 // Output + navigation, geographyLabels, convection, hazards, flight and terrain require native pixels.
 // Three non-terrain raster-only surfaces can be reduced within the raw RGBA budget. No change to source tiles.
 let bw=Math.max(1,w),bh=Math.max(1,h),bytes=bw*bh*4;
 const gated=bytes*7>TYPE_BUFFER_LIMIT*.88 || bw>8192 || bh>8192;
 if(gated){let f=Math.min(1,Math.sqrt(TYPE_BUFFER_LIMIT*.75/(bytes*7)),8192/bw,8192/bh);bw=Math.max(1,Math.floor(bw*f));bh=Math.max(1,Math.floor(bh*f));bytes=bw*bh*4}
 const f=Math.min(1,Math.sqrt(Math.max(0,TYPE_BUFFER_LIMIT-7*bytes)/(3*bytes)));
 return {s,screen:[bw,bh],raster:[Math.max(1,Math.floor(bw*f)),Math.max(1,Math.floor(bh*f))],gated,rawBytes:7*bytes+3*Math.max(1,Math.floor(bw*f))*Math.max(1,Math.floor(bh*f))*4};
}
function typeInvalidate(){typeStable.clear();typeVolatile.clear();typeStyles.clear()}
function typeMarkResize(){typeResizePending=true;dirty=true}
function typeSync(){
 const dpr=window.devicePixelRatio||1;
 if(!typeResizePending&&dpr===typeDpr)return;
 const r=canvas.getBoundingClientRect();if(r.width<=0||r.height<=0)return;
 const obs=typeObserved,physical=obs&&Math.abs(obs.css[0]-r.width)<.5&&Math.abs(obs.css[1]-r.height)<.5&&obs.dpr===dpr?obs.px:null;
 const plan=typePlan(r.width,r.height,dpr,physical);
 let changed=plan.screen.some((n,i)=>n!==typeBacking[i])||plan.raster.some((n,i)=>n!==typeRaster[i]);
 if(Math.abs(typeScale-plan.s)>1e-6)typeInvalidate();
 typeScale=Math.max(.001,plan.s);typeCssWidth=r.width;typeCssHeight=r.height;typeDpr=dpr;typeBudgetGate=plan.gated;
 typeBacking=plan.screen;typeRaster=plan.raster;typeResizePending=false;typeCheckDOM();
 if(changed||canvas.width!==typeBacking[0]||canvas.height!==typeBacking[1]){
  if(canvas.width!==typeBacking[0])canvas.width=typeBacking[0];if(canvas.height!==typeBacking[1])canvas.height=typeBacking[1];
  typeResizeAt=performance.now();typeGeneration++;
  // Drop backing surfaces before lazy recreation, retaining all source-data caches.
  for(const name of Object.keys(surfaces)){surfaces[name].width=1;surfaces[name].height=1;delete surfaces[name]}
 }
}
function typeInstallResize(){
 if(typeof ResizeObserver!=='undefined'){
  const observer=new ResizeObserver(entries=>{const e=entries[0],p=e.devicePixelContentBoxSize?.[0];
   typeObserved=p?{css:[e.contentRect.width,e.contentRect.height],px:[p.inlineSize,p.blockSize],dpr:window.devicePixelRatio||1}:null;typeMarkResize()});
  try{observer.observe(canvas,{box:'device-pixel-content-box'})}catch(_){observer.observe(canvas)}
 }
 window.addEventListener('resize',typeMarkResize);
 if(document.fonts){document.fonts.ready.then(()=>{typeInvalidate();dirty=true});document.fonts.addEventListener?.('loadingdone',()=>{typeInvalidate();dirty=true})}
}
function typeStyle(id,align,baseline){
 const t=TYPE_TOKENS[id];if(!t)throw Error('Unknown typography token '+id);
 let a=align||t.align,b=baseline||t.baseline,k=id+'|'+a+'|'+b;
 let v=typeStyles.get(k);if(v)return v;
 const compact=typeCssWidth<TYPE_FULL_WIDTH;
 const critical=['hdg.primary','val.readout','val.range','sys.crit','trf.status','wx.status','terr.status','vsd.warning','nav.vertflag'].includes(id);
 const floor=compact?Math.max(critical?9:7,Math.ceil(t.floor*(critical?.78:.72))):t.floor;
 let size=Math.max(t.base,floor/typeScale);
 v={...t,align:a,baseline:b,size,halo:t.halo*size/t.base,font:t.weight+' '+size+'px '+t.family,id};typeStyles.set(k,v);return v;
}
function typeSet(c,s){c.font=s.font;c.textAlign=s.align;c.textBaseline=s.baseline}
function typeMeasure(id,text,align,baseline){
 const start=performance.now(),s=typeStyle(id,align,baseline);text=String(text);
 let cache=s.volatile?typeVolatile:typeStable,key=s.id+'|'+s.align+'|'+s.baseline+'|'+text;
 let m=text.length<=256?cache.get(key):undefined;
 if(!m){typeSet(ctx,s);let t=ctx.measureText(text),a=t.actualBoundingBoxAscent,d=t.actualBoundingBoxDescent,l=t.actualBoundingBoxLeft,r=t.actualBoundingBoxRight;
  if(![a,d,l,r].every(Number.isFinite)){typeMetricFallbacks++;a=s.baseline==='middle'?s.size*.65:s.size*1.1;d=s.baseline==='middle'?s.size*.65:s.size*.35;l=s.align==='center'?t.width/2:s.align==='right'?t.width:0;r=s.align==='center'?t.width/2:s.align==='right'?0:t.width}
  m={advance:t.width,left:l,right:r,ascent:a,descent:d};if(text.length<=256)cache.put(key,m)
 }
 typeCpu+=performance.now()-start;return {s,m,text};
}
function typeBox(q,x,y,pad=4,haloOverride=null){
 const start=performance.now(),h=(haloOverride===null?q.s.halo:haloOverride)/2+pad;
 const b=[x-q.m.left-h,y-q.m.ascent-h,x+q.m.right+h,y+q.m.descent+h];typeCpu+=performance.now()-start;return b;
}
function typeUnion(a,b){const start=performance.now(),r=[Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[2],b[2]),Math.max(a[3],b[3])];typeCpu+=performance.now()-start;return r}
function typePaint(q,x,y,color,halo,haloOverride=null){
 const start=performance.now();typeSet(ctx,q.s);
 const stroke=haloOverride===null?q.s.halo:haloOverride;
 if(halo&&stroke){ctx.strokeStyle=halo;ctx.lineWidth=stroke;const join=ctx.lineJoin;ctx.lineJoin='round';ctx.strokeText(q.text,x,y);ctx.lineJoin=join}
 ctx.fillStyle=color;ctx.fillText(q.text,x,y);typeDrawCount++;typeCpu+=performance.now()-start;
}
function typeText(id,text,x,y,color,halo=null,align=null,baseline=null){
 const q=typeMeasure(id,text,align,baseline);typePaint(q,x,y,color,halo);return typeBox(q,x,y,0);
}
function typeFits(b,occupied,inside=true){const start=performance.now(),ok=(!inside||labelInside(b))&&!occupied.some(a=>overlapLabel(a,b));typeCpu+=performance.now()-start;return ok}
function typeRuns(runs){
 const measured=runs.map(([id,t])=>typeMeasure(id,t,'left','alphabetic'));
 let x=0,b=null;for(let q of measured){let a=typeBox(q,x,0,4);b=b?typeUnion(b,a):a;x+=q.m.advance}
 return {measured,advance:x,bounds:b||[0,0,0,0],offset:b?-(b[1]+b[3])/2:0}
}
function typeRunBox(r,x,y){let b=r.bounds;return [x+b[0],y+r.offset+b[1],x+b[2],y+r.offset+b[3]]}
function typeRunPaint(r,x,y,color,halo){for(let q of r.measured){typePaint(q,x,y+r.offset,color,halo);x+=q.m.advance}}
function typeFault(msg){if(!typeIssues.includes(msg)&&typeIssues.length<128)typeIssues.push(msg)}
function typeCheckDOM(){
 if(!document.querySelectorAll)return;
 typeDomIssues=[];
 for(let e of document.querySelectorAll('.front header,.instrument-drag,.rail button,.bottomkeys button,.bottom .horizontal,.bottom .reverse,.bottom')){
  if(e.clientWidth>0&&e.scrollWidth>e.clientWidth+2)typeDomIssues.push('Bezel text does not fit: '+(e.id||e.className||e.tagName));
 }
}
function typeBegin(){typeCpu=0;typeDrawCount=0;typeSkipped=0;typeIssues=[];typeStatusBoxes=[];typeMandatory=[];typeSync();
 if(Math.abs(typeCssHeight-typeCssWidth*H/W)>2)typeFault('Display aspect ratio unsupported');
 for(const issue of typeDomIssues)typeFault(issue)
}
function typeEnd(){
 const gate=$('typeGate'),sizeBad=typeCssWidth+0.1<TYPE_MIN_WIDTH,fail=sizeBad||typeBudgetGate||typeIssues.length>0;
 // A normal-size face is never covered. Unsupported size or unplaceable mandatory text
 // explicitly invalidates full-face mode; retain the mandatory strings in the gate.
 const text=fail?[(sizeBad?'DISPLAY TOO SMALL — ENLARGE TO 400 CSS PX':typeBudgetGate?'DISPLAY RESOLUTION EXCEEDS BUFFER BUDGET':'TYPOGRAPHY FIT FAILURE — ENLARGE DISPLAY'),...typeIssues,...typeMandatory].join('\n'):'';
 if(gate.textContent!==text)gate.textContent=text;if(gate.hidden===fail)gate.hidden=!fail;
}
function typeReserve(b,msg){if(b[0]<0||b[1]<0||b[2]>W||b[3]>H||typeStatusBoxes.some(a=>overlapLabel(a,b)))typeFault('Unfitted status: '+msg);typeStatusBoxes.push(b)}
function typeStatus(id,msg,x,y,color,bg=null,align=null){
 const start=performance.now(),before=typeCpu;let q=typeMeasure(id,msg,align),b=typeBox(q,x,y,bg?12:6);
 typeMandatory.push(msg);
 // WX and TERR are normally mutually exclusive. Deterministic second slot is a
 // defensive presentation fallback, never changes their enable/state conditions.
 if(typeStatusBoxes.some(a=>overlapLabel(a,b))){y+=Math.max(46,b[3]-b[1]+8);b=typeBox(q,x,y,bg?12:6)}
 typeReserve(b,msg);
 if(bg){ctx.fillStyle=bg;ctx.fillRect(b[0],b[1],b[2]-b[0],b[3]-b[1])}
 typePaint(q,x,y,color);typeCpu+=Math.max(0,performance.now()-start-(typeCpu-before));
}
function typeDiagnostics(){return {css:[typeCssWidth,typeCssHeight],physical:typeBacking.slice(),raster:typeRaster.slice(),dpr:typeDpr,logical_scale:typeScale,
 supported:typeCssWidth+.1>=TYPE_MIN_WIDTH&&!typeBudgetGate&&!typeIssues.length,min_css_width:TYPE_MIN_WIDTH,compact:typeCssWidth<TYPE_FULL_WIDTH,buffer_budget_bytes:TYPE_BUFFER_LIMIT,
 raw_surface_bytes:(7*typeBacking[0]*typeBacking[1]+3*typeRaster[0]*typeRaster[1])*4,
 resize_generation:typeGeneration,resize_age_ms:performance.now()-typeResizeAt,
 stable:typeStable.stats(),volatile:typeVolatile.stats(),metric_fallbacks:typeMetricFallbacks,draw_count:typeDrawCount,
 optional_skipped:typeSkipped,fit_issues:typeIssues.slice(),typography_cpu_ms:typeCpu,scheduled_slots:typeSlots,missed_slots:typeMissed}}

/* Bounded independent endurance recorder; does not change acquisition or paint schedule. */
let typePerf=null;
function typePercentile(values,p){if(!values.length)return null;const sorted=values.slice().sort((a,b)=>a-b);return sorted[Math.max(0,Math.ceil(p*sorted.length)-1)]}
function typeSummary(a){return {count:a.length,mean:a.length?a.reduce((x,y)=>x+y,0)/a.length:null,p50:typePercentile(a,.5),p95:typePercentile(a,.95),p99:typePercentile(a,.99),max:a.length?a.reduce((x,y)=>Math.max(x,y),-Infinity):null}}
function typePerfStart(seconds=900){
 if(typePerf)return;
 typePerf={start:performance.now(),started_utc:new Date().toISOString(),seconds,initial:typeDiagnostics(),paint:[],callbacks:[],overflow:0,
 note:$('testNote').value.slice(0,300),lastPaint:null,fit_failures:0,resize_frames:0};
 $('typePerfStart').disabled=true;$('typePerfStop').disabled=false;$('typePerfStatus').textContent='Recording active workload…';
}
function typePerfPaint(now,elapsed){
 if(!typePerf)return;
 const p=typePerf,resize=performance.now()-typeResizeAt<2000;
 if(p.paint.length<50000)p.paint.push([now-p.start,elapsed,typeCpu,p.lastPaint===null?null:now-p.lastPaint,resize?1:0,typeIssues.length,typeCssWidth,typeDpr]);else p.overflow++;
 p.lastPaint=now;if(typeIssues.length||typeCssWidth+.1<TYPE_MIN_WIDTH||typeBudgetGate)p.fit_failures++;if(resize)p.resize_frames++;
}
function typePerfCallback(now,cpu){
 if(!typePerf)return;
 const p=typePerf,age=now-p.start;
 if(p.callbacks.length<240000)p.callbacks.push([age,cpu,performance.now()-typeResizeAt<2000?1:0]);else p.overflow++;
 if(p.callbacks.length%60===0)$('typePerfStatus').textContent=Math.round(age/1000)+' / '+p.seconds+' s · '+p.paint.length+' paints';
 if(age>=p.seconds*1000)typePerfStop();
}
function typePerfStop(){
 if(!typePerf)return;
 const p=typePerf;typePerf=null;const end=typeDiagnostics(),duration=(performance.now()-p.start)/1000;
 const steady=p.paint.filter(x=>!x[4]),resize=p.paint.filter(x=>x[4]),cb=p.callbacks.filter(x=>!x[2]);
 const report={version:'0.7.2',scope:'JS Canvas submission/metrics only; no GPU present timing or Windows process memory',started_utc:p.started_utc,note:p.note,
 requested_seconds:p.seconds,elapsed_seconds:duration,complete:duration>=p.seconds&&!p.overflow,overflow:p.overflow,initial:p.initial,final:end,
 active_render_hz:p.paint.length/duration,active_slots:end.scheduled_slots-p.initial.scheduled_slots,missed_slots:end.missed_slots-p.initial.missed_slots,
 fit_failures:p.fit_failures,resize_frames:p.resize_frames,
 steady:{draw_ms:typeSummary(steady.map(x=>x[1])),typography_ms:typeSummary(steady.map(x=>x[2])),render_interval_ms:typeSummary(steady.map(x=>x[3]).filter(Number.isFinite)),callback_ms:typeSummary(cb.map(x=>x[1]))},
 resize:{draw_ms:typeSummary(resize.map(x=>x[1])),typography_ms:typeSummary(resize.map(x=>x[2])),callback_ms:typeSummary(p.callbacks.filter(x=>x[2]).map(x=>x[1]))},
 paint_columns:['elapsed_ms','draw_ms','typography_ms','interval_ms','resize_transient','fit_issue_count','css_width','dpr'],paint:p.paint,
 callback_columns:['elapsed_ms','callback_cpu_ms','resize_transient'],callbacks:p.callbacks};
 let url=URL.createObjectURL(new Blob([JSON.stringify(report)],{type:'application/json'})),link=document.createElement('a');
 link.href=url;link.download='EHSI_Typography_Performance_v0.7.2_'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 $('typePerfStart').disabled=false;$('typePerfStop').disabled=true;$('typePerfStatus').textContent='Saved '+p.paint.length+' paints; '+(report.complete?'completed':'partial/overflow')+'.';
}
