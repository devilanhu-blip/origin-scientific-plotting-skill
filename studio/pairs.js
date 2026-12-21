/* A candidate is read-only until the user adopts the columns. Method fields come from the user. */
let openedPair=null,pairSerial=0;
function currentPair(c){
 if(!st?.source||!activePairs.length||grouped()||paired()||studyMode()||c.job||c.replicates||c.inverse||c.standards_only||c.fit||c.phases||
    c.group_by||c.partition||c.segments?.length||Array.isArray(c.x)||seriesCount>2||c.error_column)return null;
 const chosen=[c.y].flat().filter(Boolean),given=c.error_columns;
 const choices=[];
 for(const hint of activePairs){
  if(!hint.x||c.x&&hint.x!==c.x||hint.pairs?.length!==2||chosen.length===1)continue;
  const desired=chosen.length?chosen:hint.y;
  const order=desired.map(v=>hint.y.indexOf(v));
  if(new Set(order).size!==2||order.includes(-1))continue;
  if(given?.some((e,i)=>e.header&&e.header!==hint.pairs[order[i]].header))continue;
  if(c.y_unit&&chosen.length&&c.y_unit!==hint.pairs[0].unit)continue;
  const pairs=order.map(n=>hint.pairs[n]);
  if(!pairs.every(p=>p.rows?.length&&p.unit&&p.rows.length===pairs[0].rows.length))continue;
  const labels=order.map((n,i)=>c.labels?.[i]||hint.labels[n]);
  const errors=pairs.map((a,i)=>({...given?.[i],header:a.header}));
  choices.push({x:hint.x,y:desired,labels,y_quantity:c.y_quantity||hint.y_quantity,pairs,errors})
 }
 return choices.length===1?choices[0]:null
}
function pairAvailable(c){return !!currentPair(c)}
function pairBound(low,high,y){
 const a=numberLabel(low),b=numberLabel(high);
 if(low===high)return [String(y),String(y)];
 return Number(a)<y&&Number(b)>y?[a,b]:[String(low),String(high)]
}
function pairPoint(n,raw){
 const y=raw.y_text,h=raw.h_text,[a,b]=pairBound(raw.lower,raw.upper,raw.y);
 return '原行 '+n+'　'+y+' ± '+h+'　['+a+', '+b+']'
}
function fillPairColumns(chosen,error){
 const prior=choose();
 resetWidths();resetFit();
 if(!prior.x){$('x').value=chosen.x;unit('x')}
 setCount(2,{headers:chosen.y,labels:chosen.labels,quantity:chosen.y_quantity});
 if(explicitUnits.y_unit)$('y_unit').value=explicitUnits.y_unit;
 if(explicitUnits.x_unit)$('x_unit').value=explicitUnits.x_unit;
 if(!error||!prior.kind||prior.kind==='scatter'){
  chooseKind('scatter');$('reason').value='';$('connect').checked=false
 }else{
  // New axes have no reviewed edges, even if a draft proposed a line.
  $('connect').checked=false
 }
 if(error)restoreErrors(chosen.errors,true);
 guideVisible(false);
 if(inherited)applyGallery()
}
function takeResponses(c,record=true){
 if(busy||anchor)return;
 const selected=currentPair(c);if(!selected)return;
 if(record){
  const goals=goalCopy(userGoal);assignShape(goals,'raw');reviseGoal(goals)
 }
 fillPairColumns(selected,false);update(0);
 announce('已选两列原始响应，未加误差棒或连线。')
}
function missingPairParts(){
 const info=openedPair;
 if(!info)return [];
 const todo=[];
 info.controls.forEach((work,i)=>{
  const label=info.choice.labels[i];
  for(const [key,name] of [['source','来源'],['definition','定义']]){
   const v=work[key].value.trim();
   if(!v||/^(待补|待确认|待核实|未知)$/.test(v))todo.push(label+'的'+name)
  }
 });
 return todo
}
function showPairTasks(){
 if(!openedPair)return;
 const todo=missingPairParts();
 set('pairState',todo.length?'待补　'+todo.join('、'):'两组资料已填，采用后按原表逐项复核。');
 set('acceptPairs',todo.length?'先保留已填内容':'采用两组并复核')
}
function pairControls(v,i){
 const item=v.choice.pairs[i],err=v.choice.errors[i],label=v.choice.labels[i];
 const container=element('section',''),header=element('div','');container.className='pair-fields';header.className='pair-head';
 const y=item.y_header_cell||'第 '+item.y_column+' 列',h=item.header_cell||'第 '+item.column+' 列';
 header.append(element('b',label+' · '+item.unit),element('span',(isWorkbook()?'表头 ':'')+y+' ± '+h));
 const spot=element('div',item.y_header+' ± '+item.header);spot.className='pair-obs';
 spot.append(element('span',pairPoint(item.source_row,item)+(isWorkbook()?'　'+item.rows[0].y_cell+' ± '+item.rows[0].h_cell:'')));
 container.append(header,spot);
 const inputs={};
 for(const [key,title] of [['source','半宽来源'],['definition','半宽定义']]){
  const input=element('input',''),name=element('label',''),line=element('div','');
  name.htmlFor=input.id='pair-'+i+'-'+key;
  name.textContent='第 '+(i+1)+' 组'+title;line.className='pair-sub';line.append(name);
  input.maxLength=300;
  input.placeholder=key==='source'?'填写这列数据的实际出处':'说明是独立给定的对称绝对 Y 半宽';
  input.value=err[key]||'';input.oninput=()=>{
   if(key==='definition')$('bothSymmetric').hidden=true;
   showPairTasks()
  };inputs[key]=input;
  if(key==='definition'){
   const action=element('button','确认是对称绝对半宽');action.className='link';action.type='button';
   action.onclick=()=>{
    if(input.value.trim()&&action.textContent!=='替换这组定义'){
     action.textContent='替换这组定义';return
    }
    input.value=label+'的逐点对称绝对 Y 半宽';action.textContent='已填写，可修改';
    $('bothSymmetric').hidden=true;showPairTasks();input.focus()
   };line.append(action)
  }
  container.append(line,input)
 }
 $('pairColumns').append(container);v.controls.push(inputs)
}
async function pairPage(page){
 const v=openedPair;if(!v)return;
 const table=$('pairsTable'),seq=++pairSerial;
 const chosen=v.choice;
 $('pairPrev').disabled=$('pairNext').disabled=true;
 set('pairsAudit','正在重读原表…');table.replaceChildren();
 try{
  const data={session:v.session,page};
  if(st.browser_import)data.browser_sha256=await originalDigest();
  if(openedPair===v){v.checked=false;$('acceptPairs').disabled=true}
  const raw=await api('source-page',data);
  if(openedPair!==v||seq!==pairSerial)return;
  if(st.session!==v.session||raw.sha256!==v.sha)throw Error('所选原表已变化。');
  const x=st.source.headers.indexOf(chosen.x);
  const rows=raw.rows,traces=chosen.pairs;
  const append=(pieces,heading=false)=>{
   const tr=element('tr','');
   for(const val of pieces){
    const cell=element(heading?'th':'td',val);if(heading)cell.scope='col';tr.append(cell)
   }
   table.append(tr);return tr
  };
  append(['原行',chosen.x,...chosen.labels.flatMap(n=>[n+'　Y ± h','下端','上端']),'同坐标记录',
   ...st.source.headers.map((h,i)=>isWorkbook()?st.source.column_letters[i]+st.source.header_row+' '+h:(i+1)+' '+h)],true);
  const prior=v.overlap;
  for(const row of rows){
   const n=row[0],point=[n,row[x+1]],ties=new Set();
   for(const [i,p] of traces.entries()){
    const rec=v.keys[i].get(n);
    if(!rec||rec.y_text!==row[p.y_column]||rec.h_text!==row[p.column])throw Error('当前的原行与半宽候选不一致。请重新读取。');
    point.push(rec.y_text+' ± '+rec.h_text,...pairBound(rec.lower,rec.upper,rec.y));
    const siblings=prior.get(n+':'+i)||[];
    for(const other of siblings)ties.add(other)
   }
   const tr=append([...point,ties.size?[...ties].join('、'):'—',...row.slice(1)]);
   if(ties.size)tr.children[8].className='pair-overlap'
  }
  set('pairsAudit',raw.count+' 个原行，'+(2*raw.count)+' 个观测。'+v.ties+' 个坐标有重合，'+v.zero+' 个零半宽。右侧为原列原文。');
  $('pairPager').hidden=raw.pages===1;set('pairIndicator',page+' / '+raw.pages);
  $('pairPrev').disabled=page<=1;$('pairNext').disabled=page>=raw.pages;
  $('pairPrev').onclick=()=>pairPage(page-1);$('pairNext').onclick=()=>pairPage(page+1);
  table.parentElement.scrollTop=table.parentElement.scrollLeft=0;
  v.checked=true;$('acceptPairs').disabled=false
 }catch(e){
  if(openedPair!==v||seq!==pairSerial)return;
  v.checked=false;$('acceptPairs').disabled=true;set('pairsAudit',e.message);
  set('pairState','原表无法复核。返回重新读表后再选。')
 }
}
function pairOverlap(v){
 const xs=st.source.headers.indexOf(v.choice.x),same=new Map();v.zero=0;
 const original=new Map(st.source.preview_rows.map((n,i)=>[n,st.source.preview[i]?.[xs]]));
 for(const [i,pair] of v.choice.pairs.entries())for(const row of pair.rows){
  if(!row.h)v.zero++;
  const x=row.x??row.x_text??original.get(row.source_row);
  if(x===undefined)continue;
  const key=JSON.stringify([Number(x),row.y]),list=same.get(key)||[];
  list.push([i,row.source_row]);same.set(key,list)
 }
 v.ties=0;v.overlap=new Map();
 for(const set of same.values()){
  if(set.length<2)continue;
  v.ties++;
  const names=set.slice(0,8).map(([i,n])=>v.choice.labels[i]+' '+n);
  if(set.length>8)names.push('等 '+set.length+' 条');
  for(const [i,n] of set)v.overlap.set(n+':'+i,names)
 }
}
function reviewPair(){
 if(!st?.source||busy||anchor)return;
 const choice=currentPair(choose());if(!choice)return;
 const v=openedPair={choice,controls:[],session:st.session,sha:st.source.sha256,checked:false,
  keys:choice.pairs.map(p=>new Map(p.rows.map(r=>[r.source_row,r])))};
 pairOverlap(v);
 set('pairsIntro','X　'+choice.x+'　·　'+st.source.row_count+' 行。下列端点是假定 h 为绝对半宽时的试算。请按真实记录核对来源和定义。');
 $('pairsDialog').showModal();$('pairsDialog').scrollTop=0;$('pairColumns').replaceChildren();
 $('acceptPairs').disabled=true;$('pairRecords').open=st.source.row_count<=12;
 for(const i of [0,1])pairControls(v,i);
 $('bothSymmetric').hidden=v.controls.some(row=>row.definition.value.trim());
 $('pairPaper').checked=userGoal?.black===true&&userGoal?.page==='85mm'&&userGoal?.formats?.join()==='pdf';
 v.hadPaper=$('pairPaper').checked;
 $('pairProject').checked=!!userGoal?.opju;
 $('pairTalk').checked=userGoal?.next_edition==='talk';
 set('pairNotice',(st.native?'实际图件另行确认。':'当前只存计划，工程需在本机绘制模式另行确认。')+
  (once?'一次性会话只保存一版。':'比较不会自动生成第二版。'));
 showPairTasks();pairPage(1)
}
$('bothSymmetric').onclick=()=>{
 if(!openedPair)return;
 const missing=openedPair.controls.filter(row=>!row.definition.value.trim());
 if(!missing.length){set('pairState','已有两组定义，请直接核实各自的文字。');return}
 for(const [i,r] of openedPair.controls.entries()){
  if(r.definition.value.trim())continue;
  r.definition.value=openedPair.choice.labels[i]+'的逐点对称绝对 Y 半宽'
 }
 $('bothSymmetric').hidden=true;showPairTasks()
};
$('pairLaunch').onclick=reviewPair;
$('onlyResponse').onclick=()=>takeResponses(choose());
$('exitPairs').onclick=()=>$('pairsDialog').close();
$('pairsDialog').onclose=()=>{openedPair=null;++pairSerial};
function pairDecision(existing,choice,goal,options){
 // Filling an already selected pair adds evidence without expanding the user's
 // requirements. Keep absent options absent, including an optional project.
 const sameAxes=existing.x===choice.x&&Array.isArray(existing.y)&&existing.y.length===2&&
  existing.y.every((y,i)=>y===choice.y[i]);
 const same=sameAxes&&Array.isArray(existing.error_columns)&&existing.error_columns.length===2&&
  existing.error_columns.every((column,i)=>column?.header===choice.errors[i].header);
 const req=goalCopy(goal);
 if(!same||(req.errors&&req.errors!=='dual')){
  assignShape(req,'dual');
  if(existing.kind==='line'||existing.kind==='linesymbol'){
   req.kind=existing.kind;req.connect=true
  }
 }
 if(options.hadPaper&&!options.paper){delete req.page;delete req.formats;delete req.black}
 const selectPaper=options.paper&&!options.hadPaper;
 if(selectPaper)Object.assign(req,{page:'85mm',formats:['pdf'],black:true});
 if(options.project)req.opju=true;
 else if(req.opju===true)delete req.opju;
 if(options.talk)req.next_edition='talk';
 else if(req.next_edition==='talk')delete req.next_edition;
 return {sameAxes,same,req,selectPaper}
}
$('acceptPairs').onclick=()=>{
 const v=openedPair;
 if(!v?.checked||busy||anchor||v.session!==st.session||v.sha!==st.source.sha256)return;
 const existing=choose();
 const {sameAxes,req,selectPaper}=pairDecision(existing,v.choice,userGoal,{
  hadPaper:v.hadPaper,paper:$('pairPaper').checked,project:$('pairProject').checked,talk:$('pairTalk').checked
 });
 // Adding two error plots does not change either parent response. Keep the
 // current pens. A fixed preset must still pass the backend compatibility check.
 const addedToParents=sameAxes&&!existing.error_columns&&styleScope===lookContext();
 if(selectPaper){
  style='mono';refStyle=null;refName='';formats='pdf';$('pageWidth').value='85mm';inherited=''
 }
 const partial=missingPairParts();
 v.controls.forEach((row,i)=>Object.assign(v.choice.errors[i],{source:row.source.value.trim(),definition:row.definition.value.trim()}));
 if(userGoal||Object.keys(req).length)reviseGoal(req);
 $('pairsDialog').close();
 if(sameAxes){
  restoreErrors(v.choice.errors,true);
  if(addedToParents)styleScope=lookContext();
  guideVisible(false)
 }else fillPairColumns(v.choice,true);
 showPanel(partial.length?'analysis':'data');
 announce(partial.length?'半宽与已填资料已带入。补全前请用“存为草稿”。':'已保留两组来源文字，仍需通过列归属和端点核对。');
 update(0)
};
$('tryPairs').onclick=()=>{clearHomeChoice();galleryIntent='dual';homeShape='dual';chooseLocal()};
