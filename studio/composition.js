/* Purpose presets only supply visual and delivery preferences. */
const purposes=designCatalog.purposes;
const tasksForPicker={
 compare:['比较样品','先确认横轴和各响应列。多圈测量请在原表结构选“样品 × 条件或循环”。'],
 replicate:['重复与误差','请在原表结构选择平行读数宽表或长表。先看原值与 n，确认独立性后再选择 SD 或 SEM。'],
 scan:['往返与扫描','请先看重复点、原行和圈界。需要连线时，在图型分析中确认采集顺序。'],
 calibration:['标准曲线','先查标准、质控和未知样。可在图型分析中仅看标准点，再决定是否拟合。'],
 arrhenius:['求活化能','请提供同一反应的温度与一级速率常数。图型分析中另核单位、模型和适用温区。'],
 job:['连续变化法','请选同一工作簿中的读数与配方两张表，核对试剂身份、条件和端点。']
};
let entryGoal='',homeIntent='',comparisonView='page',zoomSide='',pendingHistory=false;
function clearHomeChoice(){
 homeIntent='';galleryIntent='';pendingHistory=false;homeShape=''
}
function chooseLocal(goal=''){
 homeIntent=goal;$('csvfile').value='';$('csvfile').click()
}
function startEntry(goal){
 clearHomeChoice();
 const sample={compare:'dual',replicate:'widths',scan:'mono',calibration:'calibration',arrhenius:'energy',job:'jobraw'}[goal];
 if(galleries[sample]){galleryChoice=sample;showGallery(sample)}
 set('intentHint',tasksForPicker[goal][1]);chooseLocal(goal)
}
for(const [key,[name,tip]] of Object.entries(tasksForPicker)){
 const btn=element('button',name);
 btn.title=tip;btn.type='button';
 btn.onclick=()=>startEntry(key);$('intentChoices').append(btn)
}
$('homeResume').onclick=()=>openWork();
$('exitResumeHelp').onclick=()=>$('resumeHelp').close();
$('selectForResume').onclick=()=>{
 $('resumeHelp').close();clearHomeChoice();pendingHistory=true;chooseLocal()
};
function showGallery(key){
 const sample=galleries[key];if(!sample)return;
 set('galleryHint',sample.desc);
 $('homePair').hidden=key!=='dual';
 set('tryGallery',key==='dual'?'只借外观，选择表格 →':key==='slide'?'用我的表试宽屏与汇报配色 →':'用我的表试这个外观 →');
 for(const btn of $('galleryNav').children)btn.setAttribute('aria-pressed',String(btn.dataset.gallery===key));
 const graph=$('galleryGraph');graph.src=sample.source;graph.alt='Origin 导出的模拟'+sample.title;
 const panel=$('carryCard');panel.replaceChildren();
 for(const [caption,field] of [['会沿用','borrow'],['适用表','requires'],['另核对','recheck']]){
  const row=element('div','');
  row.append(element('strong',caption),element('span',sample[field].join('　·　')));panel.append(row)
 }
}
function sourceAssistance(s){
 const note=$('sourceAssist');note.replaceChildren();
 if(entryGoal&&tasksForPicker[entryGoal]){
  const [name,tip]=tasksForPicker[entryGoal];
  note.append(element('b',name),element('span',tip));
  const edit=element('button',entryGoal==='job'?'检查双表':'查看相关设置');
  edit.className='link';edit.onclick=()=>{
   if(entryGoal==='job'&&!isWorkbook())return announce('连续变化法需要两张可见工作表。请选工作簿，或另选已处理的普通坐标。',true);
   const analysis=['calibration','arrhenius','scan'].includes(entryGoal);
   showPanel(analysis?'analysis':'data');
   const field=analysis?(entryGoal==='scan'?'plotMode':'analysis'):'dataShape';
   $(field).scrollIntoView({block:'center'});$(field).focus({preventScroll:true})
  };note.append(edit)
 }
 const prompt=st.proposal?.draft?st.proposal:null;
 if(st.proposal?.job||prompt?.choice?.job){
  note.append(element('b','连续变化法'),element('span','波长是测量条件。横轴由配方中的物质的量和所选方向计算。'))
 }
 if(prompt?.purpose&&purposes[prompt.purpose]){
  note.append(element('b','Agent 用途 · '+purposes[prompt.purpose].title),
              element('span','已带入偏好，实际点线、图页和文件看下方选择。'))
 }
 note.hidden=!note.childElementCount;
 if(!note.hidden){
  const close=element('button','收起');close.className='link';close.onclick=()=>{note.hidden=true};
  note.append(close)
 }
}
function showFacts(s){
 const facts=$('guideEvidence');facts.replaceChildren();
 const locked=st.proposal?.draft?st.proposal.suggestions:null;
 const summary=plan?.selection_guide||locked||s;
 const items=summary.evidence||[];
 const prompts=summary.decisions||[];
 const seen=new Set();
 for(const info of [...prompts,...items]){
  if(!info.reason||seen.has(info.reason))continue;
  seen.add(info.reason);
  const row=element('div','');row.className='factRow';
  if(info.header)row.append(element('b',info.header));
  row.append(element('span',info.reason));
  const ids=info.source_rows||[],number=ids[0];
  const index=st.source.record_lines?.indexOf(number)??-1;
  if(index>=0){
   const link=element('button','原行 '+ids.slice(0,4).join('、')+(ids.length>4?'…':''));
   link.className='link';link.onclick=()=>viewSourcePage(Math.floor(index/40)+1,number);
   row.append(link)
  }
  facts.append(row)
 }
}
function beginGoal(s,kind,file){
 if(kind==='resume'||kind==='reload')entryGoal='';
 else entryGoal=(file||kind==='range')?homeIntent:'';
 homeIntent='';
 sourceAssistance(s)
}
function deliveryLabel(p){
 const page=layoutName(p.page),format=formatName(fromFormats(p.formats));
 return page+' · '+format
}
let savedFinish=null;
function clearFinish(){
 updateTransfer(null);
 savedFinish=null;
 $('takeFinish').checked=false;$('takeFinishRow').hidden=true;$('preferenceWarning').hidden=true
}
function inspectFinish(saved){
 updateTransfer(saved);
 if(saved.finish_issue){
  $('preferenceWarning').hidden=false;set('preferenceWarning',saved.finish_issue);return
 }
 if(!saved.finish)return;
 savedFinish={...saved.finish,id:saved.ref.sha256};
 $('takeFinishRow').hidden=false;
 set('takeFinishText','应用时同时采用 '+deliveryLabel(saved.finish))
}
function customMono(p){
 const pens=[...(p.style.series||[p.style]),...(p.style.fit_line?[p.style.fit_line]:[])];
 return p.style.preset==='mono'&&pens.some(s=>!/^#([0-9a-f]{2})\1\1$/i.test(s.color))
}
function styleCaption(p){
 const name=refStyle?refName+' v'+refStyle.version:label[p.style.preset];
 if(customMono(p))return name+'基准 · 自定义配色';
 return name+(Object.keys(overrides).length?' · 已微调':'')
}
function setPurpose(key){
 if(busy||mappingWait)return;
 const v=purposes[key];
 const previous=selectedLooks();
 rememberLook();timingStart();
 style=v.preset;formats=fromFormats(v.formats);$('pageWidth').value=v.page;
 refStyle=null;refName='';inherited='';
 const reset=previous.refStyle?'已切回内置基准。':'';
 const note=Object.keys(overrides).length?'保留了系列微调。若只要用途基准，可点“恢复基准”。':'';
 announce(v.title+' · '+v.note+' '+reset+note);
 update(0)
}
function syncComposition(){
 const view=!!anchor;
 $('work').classList.toggle('pageComparison',view&&comparisonView==='page');
 $('work').classList.toggle('penComparison',view&&comparisonView==='ink');
 $('compareMode').hidden=!view;
 set('purposePrompt',view?'B 版用途':'成品用途');
 set('purposeNote',view?'只调整 B，采用后重核':'点线、图页与文件均可单改');
 for(const btn of $('compareMode').children)btn.setAttribute('aria-pressed',String(btn.dataset.view===comparisonView));
 const cur=$('pageWidth').value;
 for(const btn of $('purposes').children){
  const item=purposes[btn.dataset.purpose];
  btn.setAttribute('aria-pressed',String(!refStyle&&item.preset===style&&fromFormats(item.formats)===formats&&item.page===cur));
  btn.disabled=busy||mappingWait
 }
 $('expandA').disabled=!view||!plan;
 $('expandB').disabled=!plan;
 $('expandB').setAttribute('aria-label',view?'放大 B 版':'放大当前草图');
 $('frameNote').hidden=!view&&cur==='origin_default';
 if(!$('frameNote').hidden){
  let text=view&&comparisonView==='ink'?'两边使用同一绘图区，仅比较点线。图幅与文件仍按所选规格保存。':
      '页框用于预估构图。单栏表示 PDF 总宽，屏幕显示不代表印刷尺寸。实际字体、边距和图例请看 Origin 成品。';
  if(view&&comparisonView==='page')text='两版共用坐标范围，各自按图页比例显示。'+text;
  if(view&&refStyle)text+=' 预设与内置基准分开核对。';
  $('frameNote').dataset.detail='';set('frameNote',text)
 }
}
function instrumentChoices(){
 for(const key of ['daily','print','paper','talk']){
  const value=purposes[key],b=element('button','');
  b.type='button';b.dataset.purpose=key;b.title=value.note;
  const tag=key==='paper'?'85 mm':key==='talk'?'16∶9':key==='print'?'黑白':'清晰';
  b.append(element('b',value.title),element('span',tag+' · '+formatName(fromFormats(value.formats))));
  b.onclick=()=>setPurpose(key);
  $('purposes').append(b)
 }
 for(const b of $('compareMode').children)b.onclick=()=>{
  if(!anchor||busy)return;
  comparisonView=b.dataset.view;syncComposition();preview()
 };
 showGallery(galleryChoice)
}
function requestedPaper(which){
 const page=which==='A'&&anchor?anchor.selection.page:$('pageWidth').value;
 return {page,layout:page==='16:9'?'wide':'standard',ratio:page==='16:9'?16/9:2400/1701}
}
function paperSpec(page){
 // Fixed SVG units for each specimen. Each visible sheet includes its own axes and legend.
 const wide=page==='16:9';
 return {width:wide?960:760,height:wide?540:538.65,wide,single:page==='85mm'}
}
function inkMark(el,style,kind,x,y){
 if(kind!=='scatter')svg(el,'path',{d:'M'+(x-14)+' '+y+'h28',stroke:style.color,fill:'none',
    'stroke-width':style.line_width||1.5,'stroke-dasharray':({dash:'6 4',dot:'2 4'})[style.line]||'none'});
 if(kind!=='line')marker(el,style,x,y,Math.min(9,Math.max(4.2,style.symbol_size*.86)))
}
function countUnits(text){return [...text].reduce((a,v)=>a+(v.charCodeAt(0)>255?1:.58),0)}
function trimToUnits(text,limit){
 if(countUnits(text)<=limit)return text;
 let a='',k=0;
 for(const v of text){k+=countUnits(v);if(k>limit-1)break;a+=v}
 return a+'…'
}
function physicalPlot(p,el,legend,option,inside){
 const framed=inside||(anchor?comparisonView==='page':option.page!=='origin_default');
 if(framed){
  el.dataset.paper=option.layout;el.style.setProperty('--page-ratio',String(option.ratio));
  el.setAttribute('preserveAspectRatio','xMidYMid meet');
 }else{
  delete el.dataset.paper;el.style.removeProperty('--page-ratio')
 }
 legend.hidden=framed;
 renderPlot(p,el,legend,framed?paperSpec(option.page):null)
}
function paperLegend(p,el,frame,left,right,top,bottom){
 const keys=penEntries(p);
 const big=frame.wide,scale=big?1.13:1;
 const title=chartHeading(p,'').replace(/\s*·\s*$/,'');
 function tag(text,x,y,size,max,align){
  const title=trimToUnits(text,max);
  const obj=svg(el,'text',{x,y,'text-anchor':align||'start','font-size':size,fill:'#183139'},title);
  if(title!==text)svg(obj,'title',{},text)
 }
 const captionSize=Math.max(15,Math.min(frame.single?26:20*scale,(right-left-6)/Math.max(countUnits(title),1)));
 if(frame.highKey){
  tag(title,frame.width/2,36,captionSize,(frame.width-90)/captionSize,'middle');
  const len=Math.max(...keys.map(e=>countUnits(e.name)));
  const x=frame.width/2-len*10-10;
  keys.forEach((entry,i)=>{
   const y=71+i*33;
   inkMark(el,entry.pen,entry.kind,x,y);
   tag(entry.name,x+31,y+7,20,20)
  });
  return
 }
 tag(title,(left+right)/2,top-16,captionSize,(right-left)/captionSize,'middle');
 if(keys.length<2)return;
 const x=right+36;
 for(const [i,entry] of keys.entries()){
  const y=top+42+i*38*scale;
  inkMark(el,entry.pen,entry.kind,x,y);
  const labelSize=Math.max(13,Math.min(frame.single?22:16*scale,(frame.width-x-34)/Math.max(countUnits(entry.name),1)));
  tag(entry.name,x+24,y+6,labelSize,(frame.width-x-32)/labelSize)
 }
}
function frameNotes(p){
 $('inkNotice').hidden=!customMono(p);
 if(!anchor&&$('pageWidth').value==='origin_default')return;
 const note=$('frameNote');if(note.hidden)return;
 const flags=[];
 if(!!p.errors||p.error)flags.push(p.replicates?'小误差棒可能被点形遮挡':'短半宽可能被点形遮挡');
 if(p.rows.length>2400)flags.push('数据密集，请放大并核对重合记录');
 const labels=[axisCaption(p.x),axisCaption(p.y),...penEntries(p).map(e=>e.name)];
 if(labels.some(v=>countUnits(v)>9))flags.push('有长标签，请放大核对文字和留白');
 if((requestedPaper('A').page==='85mm'||requestedPaper('B').page==='85mm')&&
    penEntries(p).length>1&&penEntries(p).some(e=>countUnits(e.name)>8)){
  flags.push('单栏长图例可能移到绘图区上方，位置由实绘宽度决定')
 }
 if(flags.length&&note.dataset.detail!==flags.join()){
  note.dataset.detail=flags.join();note.append(element('span','　'+flags.join('。')+'。'))
 }
}
function expanded(){
 if(!$('reviewZoom').open||!plan)return;
 const side=zoomSide==='A'&&anchor?'A':'B',source=plan.job?jobPlot(plan,jobSide==='corrected'?'corrected':'raw'):plan;
 const q=side==='A'?{...source,style:anchor.style}:source,option=requestedPaper(side);
 physicalPlot(q,$('zoomChart'),$('zoomLegend'),option,true);
 set('zoomName',(anchor?side+' · ':'')+layoutName(option.page)+' · 页面草图');
 set('zoomCaption','X　'+axisCaption(q.x)+'　／　Y　'+axisCaption(q.y)+'　／　'+
    penEntries(q).map(item=>item.name+' '+penText(item.pen,item.kind)).join('　／　')+
    '。仅用于放大检查点线和图例，请以最终导出为准。')
}
function openZoom(which){
 if(!plan||busy||which==='A'&&!anchor)return;
 zoomSide=which;$('reviewZoom').showModal();expanded()
}
$('expandA').onclick=()=>openZoom('A');
$('expandB').onclick=()=>openZoom('B');
$('closeZoom').onclick=()=>$('reviewZoom').close();
$('inkReset').onclick=()=>{
 if(!plan||busy||!customMono(plan))return;
 rememberLook();
 for(const pen of penEntries(plan)){
  const k=pen.key;
  if(refStyle)overrides[k]={...overrides[k],color:'#000000'};
  else if(overrides[k]){
   delete overrides[k].color;
   if(!Object.keys(overrides[k]).length)delete overrides[k]
  }
 }
 announce('已恢复单色基准的黑色，保留原有点形、线型和尺寸。');update(0)
};
for(const id of ['chart','refChart','correctedChart']){
 $(id).addEventListener('click',event=>{
  if(event.target.dataset.levelIndex!==undefined){
   selectLevel(Number(event.target.dataset.levelIndex));return
  }
  const row=Number(event.target.dataset.recordLine);
  if(!row||!plan||busy)return;
  const index=st.source.record_lines.indexOf(row);
  if(index>=0)viewSourcePage(Math.floor(index/40)+1,row)
 })
}
// Build the complete list only when requested. Screen position is deliberately
// excluded. Near values, error limits and fitted coordinates are not duplicates.
function sameCoordinates(p){
 const entries=[],n=p.rows.length;
 const pages=p.corrected_rows?[p.rows,p.corrected_rows]:[p.rows];
 const words=p.legend?.map(x=>x.label)||[p.y.quantity];
 const bySeries=p.traces||p.segments;
 for(const [k,rows] of pages.entries()){
  const first=new Map(),groups=new Map();
  for(let i=0;i<words.length;i++){
   const part=bySeries?.[i],start=part?part.first-1:0,end=part?part.last:n;
   const yi=p.ys?i+2:2;
   for(let j=start;j<end;j++){
    const row=rows[j],key=row[1]+'|'+row[yi],ix=i*n+j;
    if(!first.has(key)){first.set(key,ix);continue}
    if(!groups.has(key))groups.set(key,[first.get(key)]);
    groups.get(key).push(ix)
   }
  }
  for(const group of groups.values())for(const ix of group)entries.push([k,ix])
 }
 return entries.map(([k,ix])=>{
  const i=Math.floor(ix/n),j=ix%n,row=pages[k][j],sample=p.job_rows?.[j];
  const page=p.job?(k?'ΔA · ':'A · '):'';
  const reading=p.replicates?.mode==='raw'?p.replicates.axes[j%p.replicates.axes.length]:null;
  if(p.replicates&&p.error){
   const group=p.replicates.levels[j];
   return {label:levelName(p.replicates,group),x:row[1],y:row[2],index:j,
           fullRows:group.source_rows.join('、'),origin:' · n = '+group.n}
  }
  return {label:page+words[i],x:row[1],y:row[p.ys?i+2:2],row:row[0],
   origin:sample?' · 样号 '+sample.sample+' · 配方行 '+sample.recipe_row:reading?' · 原列 '+reading.column:''}
 })
}
function showOverlaps(){
 if(!plan||busy)return;
 const p=plan,session=st.session,records=sameCoordinates(p);
 if(!records.length)return;
 const size=30,dialog=$('overlapDialog'),out=$('overlapRows'),pages=Math.ceil(records.length/size);
 set('overlapAbout','共 '+records.length+' 条记录处在重合坐标。按图页和数值逐一比对，近似重合、半宽端点和拟合线另核对。点原行可回查本表。');
 function show(page){
  out.replaceChildren();
  for(const item of records.slice(page*size,(page+1)*size)){
   const row=element('tr','');
   for(const v of [item.label,item.x,item.y])row.append(element('td',String(v)));
   const loc=element('td',''),link=element('button','原行 '+(item.fullRows||item.row));
   link.className='link';
   link.setAttribute('aria-label',item.label+' · 原行 '+(item.fullRows||item.row));
   link.onclick=()=>{
    if(item.fullRows){dialog.close();if(p===plan){selectLevel(item.index);seekLevel?.(item.index)}return}
    const at=st.source?.record_lines?.indexOf(item.row)??-1;
    if(plan!==p||session!==st.session||at<0){dialog.close();return}
    viewSourcePage(Math.floor(at/40)+1,item.row)
   };
   loc.append(link,item.origin);row.append(loc);out.append(row)
  }
  out.closest('.sheet').scrollTop=0;
  $('overlapPrev').disabled=page===0;$('overlapNext').disabled=page===pages-1;
  $('overlapPrev').onclick=()=>show(page-1);$('overlapNext').onclick=()=>show(page+1);
  set('overlapPage','第 '+(page+1)+' / '+pages+' 页')
 }
 dialog.onclose=()=>{out.replaceChildren();$('overlapPrev').onclick=$('overlapNext').onclick=null};
 show(0);dialog.showModal()
}
$('overlapRecords').onclick=showOverlaps;
$('overlapClose').onclick=()=>$('overlapDialog').close();
let waitingFirst=null;
function startFrameTimer(loaded){
 waitingFirst=loaded;firstElapsed=null;
 for(const id of ['firstSketch','elapsedLook','readyLook'])set(id,'')
}
function firstFrameReady(p){
 if(waitingFirst===null)return;
 const elapsed=Math.round(performance.now()-waitingFirst);firstElapsed=elapsed;
 waitingFirst=null;
 set('firstSketch','请求载入至首张已核对草图就绪 '+elapsed+' ms，包含手动补选时间。计至完成草图绘制逻辑，不含浏览器呈现时间。');
 if(p.rows.length>=2400)$('speed').hidden=false
}
instrumentChoices();
