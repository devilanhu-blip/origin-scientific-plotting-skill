/* A condition/cycle key defines a trace. Equal X values alone never define replicates. */
let routes=[],routeEpoch=0,selectedLevel=null,levelIdentity='',seekLevel=null;
const partitionMode=()=>$('dataShape').value==='partitioned';
const wideReadings=()=>$('dataShape').value==='wide-readings';
const repeated=()=>wideReadings()||$('dataShape').value==='long-readings';
const phasedMode=()=>$('dataShape').value==='phased';
const studyMode=()=>repeated()||partitionMode()||phasedMode();
const statMode=()=>$('statMode').value;
const statError=()=>repeated()&&statMode()!=='raw';
const statName=code=>({raw:'原始观测与 n',mean_sd:'均值 ± 样本 SD',mean_sem:'均值 ± SEM'})[code];
const roleElements={sample:'sampleKey',condition:'conditionKey',cycle:'cycleKey'};
// Suggest a layout on explicit headings only. Equal coordinates carry no design information.
function readingLayouts(columns){
 const find=pattern=>{
  const a=columns.filter(c=>pattern.test(c.quantity));
  return a.length===1?a[0].header:''
 };
 const sample=find(/^(?:样品|样品编号|样品标识|sample(?: id)?)$/i);
 const cycle=find(/^(?:循环|圈次|循环编号|循环号|cycle(?: id)?)$/i);
 const condition=find(/^(?:条件|条件编号|实验条件|condition(?: id)?)$/i);
 const level=find(/^(?:水平|水平编号|水平标识|实验水平|level(?: id)?)$/i);
 const unit=find(/^(?:独立编号|独立单元编号|重复编号|独立单元|unit id|replicate id)$/i);
 const cols=columns.filter(c=>/^(?:独立读数|重复|平行读数|replicate)[ _-]*[甲乙丙一二三A-C1-3]$/i.test(c.quantity));
 const list=[];
 if(sample&&(cycle||condition))list.push({shape:'partitioned',fields:{sampleKey:sample,conditionKey:condition,cycleKey:cycle},
   text:'按'+[sample,condition,cycle].filter(Boolean).join(' × ')+' 分轨迹',
   hint:'表中有分组标识。逐组检查原行，默认不连线。'});
 if(level&&unit)list.push({shape:'long-readings',fields:{levelKey:level,repeatKey:unit},
   text:'按「'+level+'」和「'+unit+'」核对原始点',
   hint:'水平按原文分开，先列读数和 n。汇总前须另核独立性。'});
 if(cols.length>=2&&cols.length<=3&&cols.every(c=>c.unit&&c.unit===cols[0].unit))list.push({
   shape:'wide-readings',columns:cols.map(c=>c.header),text:'每行核对 '+cols.length+' 个重复读数',
   hint:cols.map(c=>c.header).join('、')+'。先选择共同量名，保留原值。'});
 return list
}
function suggestReadings(src,buttons,why){
 for(const item of readingLayouts(src.columns)){
  const go=element('button',item.text);
  go.onclick=()=>{
   if(busy||src!==st.source||plan||anchor)return;
   $('dataShape').value=item.shape;$('dataShape').onchange();
   if(item.columns)setCount(item.columns.length,{headers:item.columns,labels:item.columns,quantity:''});
   for(const [id,value] of Object.entries(item.fields||{}))$(id).value=value;
   showPanel('data');
   const focus=$(partitionMode()?'readSets':wideReadings()?'yQuantity':'levelKey');
   focus.scrollIntoView({block:'center'});focus.focus({preventScroll:true});
   announce(item.hint);update(0)
  };
  buttons.append(go);why.push(item.hint)
 }
}
const describeKey=key=>Object.entries({sample:'样品',condition:'条件',cycle:'循环',phase:'阶段'})
 .filter(([k])=>key[k]!==undefined).map(([k,name])=>name+'「'+groupText(key[k])+'」').join(' · ');
function routeSpec(){
 const result={};
 for(const [key,field] of Object.entries(roleElements)){
  if($(field).value)result[key+'_column']=$(field).value
 }
 return result
}
function resetStudy(shape){
 resetPhaseControls();
 ++routeEpoch;routes=[];
 selectedLevel=null;levelIdentity='';seekLevel=null;$('levelCursor').hidden=true;
 $('studyReview').hidden=true;$('statDetails').open=false;
 $('routeOptions').hidden=!partitionMode();
 $('levelOptions').hidden=shape!=='long-readings';
 $('routeNames').replaceChildren();$('statMode').value='raw';
 $('independent').checked=false;$('studyReason').value='';
 $('quantityLabel').firstChild.textContent='共同 Y 量名';
 for(const id of [...Object.values(roleElements),'levelKey','repeatKey']){
  optionList($(id));$(id).value=''
 }
 if(partitionMode()){
  set('shapeHint','共用一对 X、Y。选择样品列和条件、循环中的至少一列。每个原文组合独立成图线。');
  set('routeNote','按选定原列读取 2–6 组，不按时间排序。');
  set('connectText','只在同一组合内按原行顺序连接，组与组之间断开。')
 }
 if(repeated()){
  set('shapeHint',wideReadings()?'每一行是一个独立水平。选 2–3 个同量同单位的读数列，重复位置也分行保留。':
    '每个水平按原文标识分开。核对独立单元列，同一水平出现同一编号时先核对实验设计。')
 }
 syncStudyInputs()
}
function syncStudyInputs(){
 $('repeatOptions').hidden=!repeated();
 $('regularModel').hidden=studyMode();
 $('groupScope').hidden=!(phasedMode()||partitionMode());
 if(!$('groupScope').hidden){
  set('groupReadout',phasedMode()?'两列样品按相同的阶段列分开。只在各自段内连线，不能跨样品或跨阶段拟合。':
      '按完整组合分别绘制。相同 X 或折返不会被排序或合并。');
  $('showRouteTable').disabled=true
 }
 $('studyReview').hidden=true;
 $('work').classList.toggle('repeatLayout',repeated());
 $('work').classList.toggle('partitionLayout',partitionMode());
 if(!studyMode())return;
 $('seriesCount').hidden=$('seriesHeading').hidden=!wideReadings();
 if(phasedMode()){
  set('kindHint','每个 Y 列按原表阶段独立绘制');
  set('unitHelp','两个 Y 列应为同一测量量，按原列核对样品和单位。');
  return
 }
 if(partitionMode()){
  set('kindHint',chartKind==='scatter'?'按原组合分色，保留各点':'只接同一组合内的相邻记录');
  return
 }
 for(const b of $('seriesCount').children)b.disabled=b.dataset.count==='1';
 $('independence').hidden=!statError();
 set('repeatNote',statMode()==='raw'?'只列原始读数与每水平计数，不从重复 X 推断独立性。':
  statMode()==='mean_sd'?'按 n−1 计算样本标准差，用于描述独立观测的离散程度。':'均值标准误为样本 SD / √n。请另核对系统误差、相关性和实验设计。');
 set('unitHelp',wideReadings()?'各列是同一水平的重复观测。请核对共同量名、单位和单元标识。':'物理量与单位来自 Y 列，另有量名请明确填写。');
 if($('yQuantity').parentElement?.firstChild)$('yQuantity').parentElement.firstChild.textContent=wideReadings()?'共同 Y 量名':'Y 量名（可选）';
 set('orderText','重复列数');set('kindHint',statName(statMode()));
 $('quantityLabel').hidden=false;
 if(wideReadings()){
  for(let i=0;i<seriesCount;i++){
   const input=$('tag'+i);
   if(input?.parentElement)input.parentElement.firstChild.textContent='重复标识 '+(i+1)
  }
 }
}
function studySeed(seed){
 if(seed.partition)return {partition:seed.partition,x:seed.x.header,y:seed.y.header};
 const r=seed.replicates;
 const cols=r.axes.map(c=>c.header);
 return {replicates:r,x:seed.x.header,y:r.layout==='wide'?cols:cols[0],labels:r.labels,
   y_quantity:r.layout==='wide'||seed.y.quantity_source==='request'?seed.y.quantity:''}
}
function fillStudy(c){
 if(c.phases)restorePhaseControls(c);
 if(c.partition){
  for(const [role,id] of Object.entries(roleElements))$(id).value=c.partition[role+'_column']||'';
  routes=(c.partition.groups||[]).map(({label,...key})=>({key,label}));
  paintRoutes();
  if(!routes.length&&$('sampleKey').value&&($('cycleKey').value||$('conditionKey').value))queueMicrotask(readRoutes)
 }
 if(c.replicates){
  const r=c.replicates;
  $('statMode').value=r.mode||'raw';
  if(!wideReadings()){
   $('levelKey').value=r.level_column||'';$('repeatKey').value=r.unit_column||''
  }else if(!c.labels){
   for(let i=0;i<seriesCount;i++)$('tag'+i).value=$('y'+(i||'')).value
  }
  $('independent').checked=r.independent===true;$('studyReason').value=r.reason||''
 }
 syncStudyInputs()
}
function paintRoutes(){
 const box=$('routeNames');box.replaceChildren();
 if(!routes.length)return;
 set('routeNote',routes.length+' 条轨迹。按下列顺序绘图，图例可编辑。换序时点线随原组合移动。');
 routes.forEach((item,index)=>{
  const group=part('div','','routeKey');
  const text=part('label',(index+1)+'　'+describeKey(item.key));
  const input=part('input','');input.type='text';input.maxLength=20;
  input.placeholder='本组图例';input.setAttribute('aria-label','轨迹 '+(index+1)+' 图例');input.value=item.label||'';
  input.oninput=()=>{item.label=input.value;update()};
  text.append(input);group.append(text);
  const tools=part('div','','traceTools');
  if(item.lines?.length)tools.append(part('small',item.lines.length+' 个点 · 原行 '+rowList(item.lines)));
  function move(step){
   const other=index+step;
   if(other<0||other>=routes.length||busy)return;
   [routes[index],routes[other]]=[routes[other],routes[index]];
   paintRoutes();update(0);
   $('routeNames').children[other].querySelector('input').focus()
  }
  for(const [title,step] of [['上移',-1],['下移',1]]){
   const b=part('button',title,'link');b.type='button';
   b.setAttribute('aria-label','轨迹 '+(index+1)+' '+title);
   b.disabled=index+step<0||index+step>=routes.length;
   b.onclick=()=>move(step);tools.append(b)
  }
  group.append(tools);box.append(group)
 })
}
function clearRoutes(){
 ++routeEpoch;routes=[];$('routeNames').replaceChildren();
 $('connect').checked=false;$('reason').value='';
 set('routeNote','已改变分组列，请按原文重新读取所有实际组合。');update(0)
}
async function readRoutes(){
 if(!partitionMode()||busy)return;
 const {sample_column,condition_column,cycle_column}=routeSpec();
 if(!sample_column||!(condition_column||cycle_column)){
  set('routeNote','请先指定样品列，再选条件列、循环列或两者。');return
 }
 const epoch=++routeEpoch,session=st.session;set('routeNote','正在逐行核对原文组合…');
 try{
  const r=await api('partition-options',await sourceBound({sample_column,condition_column:condition_column||null,cycle_column:cycle_column||null}));
  if(epoch!==routeEpoch||session!==st.session||busy)return;
  routes=r.groups.map(v=>({key:v.key,lines:v.source_rows,
   label:[v.key.sample,v.key.condition,v.key.cycle===undefined?'':v.key.cycle+'圈'].filter(Boolean).join('·')}));
  $('connect').checked=false;paintRoutes();update(0)
 }catch(e){
  if(epoch!==routeEpoch||session!==st.session)return;
  routes=[];paintRoutes();set('routeNote',e.message);update(0)
 }
}
for(const id of Object.values(roleElements))$(id).onchange=clearRoutes;
$('readSets').onclick=readRoutes;
function applyStudy(c){
 if(phasedMode()){c.phases=phaseChoice();return}
 if(partitionMode()){
  c.partition={...routeSpec(),groups:routes.map(({key,label})=>({...key,label:label||''}))};
  return
 }
 if(!repeated())return;
 const r={layout:wideReadings()?'wide':'long',mode:statMode()};
 if(wideReadings()){
  const original=st?.proposal?.replicates;
  const explicit=original?.layout==='wide'&&original.labels?.length===c.y.length&&
    original.axes?.length===c.y.length&&original.axes.every((a,i)=>
      a.header===c.y[i]&&original.labels[i]===c.labels?.[i]);
  if(!explicit&&c.labels?.every((text,i)=>text===c.y[i]))delete c.labels
 }else{
  r.level_column=$('levelKey').value;r.unit_column=$('repeatKey').value;
  if($('yQuantity').value.trim())c.y_quantity=$('yQuantity').value.trim()
 }
 if(statError()){
  r.independent=$('independent').checked;
  r.reason=$('studyReason').value
 }
 c.replicates=r
}
function studyGap(c){
 if(c.phases){
  if(!c.phases.column||!c.phases.values.length)return $('phaseNote').textContent||'请选择共同阶段列。';
  if(c.phases.labels.some(s=>!s))return '请为每个样品的每个阶段填写图例。'
 }
 if(c.partition){
  if(!routes.length)return '请选择样品与条件或循环，按原文核对所有组合。';
  if(chartKind==='line'&&routes.length>3)return '超过三条轨迹时，请用点线或散点，以点形区分组合。'
 }
 if(c.replicates){
  if(!wideReadings()&&(!c.replicates.level_column||!c.replicates.unit_column))return '请分开指定水平标识和独立单元编号。';
  if(statError()&&(!c.replicates.independent||!c.replicates.reason?.trim()))return '请在图型分析中填写独立重复的依据并确认，或先按原始值查看。'
 }
 return ''
}
function reconsiderUnits(){
 if(repeated())$('independent').checked=false
}
for(const id of ['levelKey','repeatKey','statMode'])$(id).onchange=()=>{reconsiderUnits();update(0)};
$('studyReason').oninput=()=>{reconsiderUnits();update()};
$('independent').onchange=()=>update(0);
for(const id of ['yFields','x','yQuantity','x_unit','y_unit']){
 $(id).addEventListener('input',reconsiderUnits,true)
}
function levelName(r,v){
 return r.layout==='wide'?'原行 '+v.source_rows[0]:'水平「'+groupText(v.level)+'」'
}
function observationCaption(p,j){
 const a=p.replicates.axes[j%p.replicates.axes.length],row=p.rows[j];
 const where=a.excel_column?a.excel_column+row[0]:'原行 '+row[0]+' 列 '+a.column;
 return where+' · '+a.header+' · X = '+row[1]+' · Y = '+row[2]
}
function levelCaption(p,j){
 const r=p.replicates,group=r.levels[j],y=p.rows[j],metric=r.mode==='mean_sem'?'SEM':'SD';
 return levelName(r,group)+' · X = '+group.x_text+' · n = '+group.n+
   ' · 均值 '+numberLabel(group.mean)+' '+p.y.unit+' · '+metric+' '+numberLabel(y[3])+' '+p.y.unit+
   (y[3]===0?'（零宽）':'')+' · 来源原行 '+group.source_rows.join('、')
}
function cursorText(){
 if(!plan?.replicates||!plan.error)return;
 const choice=$('levelPicker');
 $('toOrigins').disabled=selectedLevel===null;
 choice.value=selectedLevel===null?'':String(selectedLevel);
 const extra=choice.dataset.hasTies==='yes'?'存在 X 相同的不同水平。':'';
 set('levelHint',selectedLevel===null?extra+'可选择水平，定位环只在草图中显示，不改变坐标。':
    levelCaption(plan,selectedLevel)+'。定位环不会导出。')
}
function markReading(list,selection){
 for(const node of list.children){
  const active=selection!==null&&node.dataset.level===String(selection);
  node.classList.toggle('focusedReading',active);
  if(active)node.setAttribute('aria-current','true');
  else node.removeAttribute('aria-current')
 }
}
function selectLevel(j,scroll=false){
 if(!plan?.replicates||!plan.error||busy||j!==null&&!plan.rows[j])return;
 selectedLevel=j;cursorText();markReading($('levelStats'),j);preview();
 if(scroll)$('choicesView').scrollIntoView({block:'center'})
}
$('levelPicker').onchange=()=>selectLevel($('levelPicker').value===''?null:Number($('levelPicker').value));
$('toOrigins').onclick=()=>{if(seekLevel&&selectedLevel!==null)seekLevel(selectedLevel)};
function populateLevels(p){
 const options=$('levelPicker'),key=p.digests.data_analysis;
 $('levelCursor').hidden=!(p.replicates&&p.error);
 if($('levelCursor').hidden){selectedLevel=null;levelIdentity='';seekLevel=null;return}
 if(key!==levelIdentity){
  selectedLevel=null;levelIdentity=key;
  const r=p.replicates,xs=r.levels.map(a=>a.x);
  options.replaceChildren(new Option('全部水平',''));
  options.dataset.hasTies=xs.length===new Set(xs).size?'no':'yes';
  const picks=document.createDocumentFragment();
  for(const [i,g] of r.levels.entries())
   picks.append(new Option(levelName(r,g)+' · X '+g.x_text+' · n '+g.n+' · 均值 '+numberLabel(g.mean),String(i)));
  options.append(picks)
 }
 cursorText()
}
function studyDetails(p){
 populateLevels(p);
 if(p.partition||p.phases){
  const pairs=p.traces.reduce((n,trace)=>n+trace.edges.length,0);
  set('groupReadout',p.traces.length+' 条独立轨迹，'+p.rows.length+' 个观测。'+
    (p.connect?'共 '+pairs+' 对组内连接，组间 0 对。':'仅显示散点，未连线。'));
  $('showRouteTable').disabled=false
 }
 if(p.partition){
  if(routes.length===p.traces.length)for(const [i,t] of p.traces.entries()){
   routes[i].lines=t.source_rows;
   const tools=$('routeNames').children[i]?.querySelector('.traceTools');
   if(tools&&!tools.querySelector('small'))tools.prepend(part('small',t.source_rows.length+' 个点 · 原行 '+rowList(t.source_rows)))
  }
  return
 }
 if(!p.replicates)return;
 const r=p.replicates,rows=r.levels;
 const size=8,pages=Math.ceil(rows.length/size);
 $('studyReview').hidden=false;set('studyTitle',statName(r.mode));
 set('studyCount',rows.length+' 个水平 · '+rows.reduce((v,item)=>v+item.n,0)+' 个读数');
 set('studyMeaning',r.mode==='raw'?'n 仅表示原始记录数。未计算均值或误差。':
    (r.mode==='mean_sd'?'误差棒为样本 SD，分母为 n−1。':'误差棒为均值标准误 SEM，等于样本 SD / √n。')+
    '未计系统误差。独立性依据　'+r.reason);
 function page(index){
  const list=$('levelStats');list.replaceChildren();
  for(const [local,item] of rows.slice(index*size,(index+1)*size).entries()){
   const line=part('article','','levelRecord');
   const group=levelName(r,item),i=index*size+local;
   line.dataset.level=String(i);
   line.append(part('b',group+' · X = '+item.x_text+' · n = '+item.n));
   if(r.mode!=='raw'){
    const target=part('button','在图中定位','link');target.setAttribute('aria-label','在图中定位 '+group);
    target.onclick=()=>selectLevel(i,true);line.append(target)
   }
   if(item.conditions&&Object.keys(item.conditions).length)line.append(part('small',Object.entries(item.conditions)
       .map(([name,v])=>name+' '+v).join('　'),'levelCondition'));
   if(r.mode!=='raw')line.append(part('p','均值 '+numberLabel(item.mean)+'　SD '+numberLabel(item.sd)+'　SEM '+numberLabel(item.sem)+
        '　自由度 '+item.df+'　·　'+p.y.unit));
   else if(item.n===1)line.append(part('p','单次观测，样本 SD、SEM 不可估计。'));
   const buttons=part('div','','observationLinks');
   for(const v of item.observations){
    const loc=v.cell&&v.x_cell?v.x_cell+' / '+v.cell:'原行 '+v.source_row+' 列 '+v.column;
    const b=part('button',groupText(v.unit_id)+'　'+v.y_text+'　·　'+loc,'link');
    b.onclick=()=>{const i=st.source.record_lines.indexOf(v.source_row);if(i>=0)viewSourcePage(Math.floor(i/40)+1,v.source_row)};
    buttons.append(b)
   }
   line.append(buttons);list.append(line)
  }
  markReading(list,selectedLevel);
  $('levelBack').disabled=index===0;$('levelNext').disabled=index+1>=pages;
  $('levelBack').parentElement.hidden=pages<=1;set('levelPage',(index+1)+' / '+pages);
  $('levelBack').onclick=()=>page(index-1);$('levelNext').onclick=()=>page(index+1)
 }
 seekLevel=j=>{
  if(p!==plan||j<0||j>=rows.length)return;
  page(Math.floor(j/size));$('statDetails').open=true;
  const item=$('levelStats').children[j%size];item.tabIndex=-1;
  item.scrollIntoView({block:'center'});item.focus({preventScroll:true})
 };
 page(Math.floor((selectedLevel||0)/size))
}
function reviewReplicates(show,p){
 const r=p.replicates;
 show.push(['实验结构',(r.layout==='wide'?'每行一个水平':'按水平列「'+r.level_column+'」与独立单元列「'+r.unit_column+'」')+
     '　·　'+r.axes.map(a=>columnName(a)+' '+a.header).join('、')],
   ['显示',statName(r.mode)+' · '+r.levels.length+' 个水平 · '+r.levels.reduce((n,v)=>n+v.n,0)+' 个读数'],
   ['重复数 n',rowList(r.levels.map(v=>v.n))]);
 if(r.mode!=='raw')show.push(['独立性依据',r.reason],['误差棒',p.error.definition+'　·　单位 '+p.error.unit]);
 show.push(['报告','另存逐水平来源和原始读数，报告记录生成时的结果。'])
}
