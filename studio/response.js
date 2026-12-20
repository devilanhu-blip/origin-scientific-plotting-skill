/* Measurements stay in this page. No paths, data values or system identifiers. */
let lookEvents=[],pendingLook=null,lookSerial=0,firstElapsed=null;
function resetReadyTiming(){
 lookEvents=[];pendingLook=null;lookSerial=0;
 for(const key of ['elapsedLook','readyLook'])set(key,'');
 $('responseRows').replaceChildren();$('timingText').hidden=true;$('timingText').value='';set('timingNote','')
}
function timingStart(){
 if(!displayCache||displayCache.rows.length<2400){pendingLook=null;return}
 const sample={started:performance.now(),serial:sequence+1,num:++lookSerial,logic:null,second:null,checked:null,
   focus:document.hasFocus(),visible:document.visibilityState==='visible',replaced:false};
 if(pendingLook&&pendingLook.checked==null)pendingLook.replaced=true;
 pendingLook=sample;lookEvents.push(sample);
 if(lookEvents.length>40)lookEvents.shift()
}
function elapsed(sample){return Math.round((performance.now()-sample.started)*10)/10}
function noteTab(sample){
 sample.focus=sample.focus&&document.hasFocus();
 sample.visible=sample.visible&&document.visibilityState==='visible'
}
function responseStats(key,events){
 const ms=events.map(t=>t[key]).filter(Number.isFinite).sort((a,b)=>a-b);
 if(!ms.length)return '尚待完成';
 const at=p=>ms[Math.ceil(ms.length*p)-1];
 return ms.length+' 次 · 中位 '+at(.5)+' ms · P95 '+at(.95)+' ms'
}
function responseTable(){
 const out=$('responseRows');out.replaceChildren();
 if(!$('responseDetail').open)return;
 for(const m of lookEvents){
  const tr=element('tr','');
  for(const cell of [m.num,!m.visible?'后台':m.focus?'有焦点':'无焦点',m.logic,m.second,m.checked])
   tr.append(element('td',cell==null?'—':String(cell)));
  out.append(tr)
 }
}
function responseSample(sample){
 if(!lookEvents.includes(sample))return;
 $('speed').hidden=false;
 const subset=lookEvents.slice(-30).filter(t=>!t.replaced);
 set('elapsedLook','最近 '+subset.length+' 次。绘制逻辑 '+responseStats('logic',subset)+'。两帧估计 '+responseStats('second',subset)+'。');
 set('readyLook','操作至复核结束 '+responseStats('checked',subset)+'。按最近 30 次内已完成项统计，不含后续保存与原生绘制。');
 if(!$('timingText').hidden)$('timingText').hidden=true;
 responseTable()
}
function timingReady(seq,p){
 const sample=pendingLook;
 if(!sample||seq!==sample.serial||seq!==sequence)return;
 sample.checked=elapsed(sample);
 if(sample.logic===null)timingEnd();
 noteTab(sample);pendingLook=null;
 responseSample(sample)
}
function timingEnd(){
 const sample=pendingLook;
 if(!sample||sample.serial!==sequence||sample.logic!==null)return;
 sample.logic=elapsed(sample);
 noteTab(sample);
 requestAnimationFrame(()=>{
  noteTab(sample);
  requestAnimationFrame(()=>{
   sample.second=elapsed(sample);noteTab(sample);
   if(sequence!==sample.serial)sample.replaced=true;
   responseSample(sample)
  })
 })
}
$('responseDetail').ontoggle=responseTable;
function sampleTimes(){
 return lookEvents.map(v=>({number:v.num,draw_ms:v.logic,frames_ms:v.second,
  ready_ms:v.checked,visible:v.visible,focus:v.focus,interrupted:v.replaced}))
}
$('copyTimings').onclick=()=>{
 const text=$('timingText');
 text.value=JSON.stringify(sampleTimes());
 text.hidden=false;text.focus();text.select()
};

let checkedPages=[],pageGroup='';
function recordHistory(root,index,cards,listed,first,elapsed,focus,visible){
 const key=[root,index,cards].join('/');
 if(key!==pageGroup){checkedPages=[];pageGroup=key}
 const number=(checkedPages.at(-1)?.number||0)+1;
 checkedPages.push({number,cards,listed_ms:listed,first_checked_ms:first,page_checked_ms:elapsed,
  focus:focus&&document.hasFocus(),visible:visible&&document.visibilityState==='visible'});
 if(checkedPages.length>40)checkedPages.shift();
 set('pageTiming',number+' 次 · 列出本页 '+listed+' ms · 首项复核 '+first+' ms · 本页复核 '+elapsed+' ms。仅保留最近 40 次同范围的计时。');
 $('historyPerf').hidden=false;set('pageTimingNote','')
}
async function exportTimes(view){
 const plot=view==='looks',node=plot?'timingNote':'pageTimingNote',button=plot?$('saveTimings'):$('savePageTiming');
 if(busy||button.disabled)return;
 button.disabled=true;
 const samples=plot?sampleTimes():checkedPages.slice();
 try{
  if(plot&&(!plan||anchor))throw Error('请完成本次预览核对并退出比较。');
  const saved=await api('timing-log',{view,session:st.session,samples,first_ms:plot?firstElapsed:null});
  set(node,'已另存 '+saved.count+' 条 · timing/'+saved.file)
 }catch(e){set(node,e.message)}
 finally{button.disabled=false}
}
$('saveTimings').onclick=()=>exportTimes('looks');
$('savePageTiming').onclick=()=>exportTimes('history');
