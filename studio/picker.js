/* State below is presentation-only. The server compiles the chosen plan again. */
const copyValue=value=>JSON.parse(JSON.stringify(value));
const actionNames={x:'X 列',y:'Y 列',labels:'系列名称',y_quantity:'共同量名',x_unit:'X 单位',y_unit:'Y 单位',sheet:'工作表',cell_range:'选区',role_column:'角色列',standard_value:'标准原文',fit_reason:'拟合依据',connect:'确认连线',connect_reason:'连线依据',error_column:'半宽列',error_source:'半宽来源',error_definition:'半宽定义',data_kind:'数据类别',acknowledge_similar_roles:'核对角色'};
const galleries=designCatalog.gallery;
let galleryChoice='widths',galleryIntent='',inherited='',lastRun='',draftBook=null;
let displayCache=null,anchor=null,originalLook=null,sketch=null,historyBefore=[],historyAfter=[],lastEdit='',lastAt=0;
let sourceKey='',cachedStats=null,boundSlots='',historyEpoch=0;
let savedMap=null;
function showMapping(saved,item){
 const entries=penEntries(plan).filter(e=>e.key!=='fit_line');
 savedMap={bound:boundSlots,digest:item.ref.sha256,slots:saved.slots,controls:[]};
 const box=$('labMap');box.replaceChildren();
 $('byPosition').hidden=entries.length<2;
 if(entries.length<2)return;
 for(const [i,s] of saved.slots.entries()){
  const label=element('label','预设位置 '+(i+1)+' → ');
  const select=element('select','');select.setAttribute('aria-label','预设位置 '+(i+1)+' 的目标');
  select.add(new Option('请选择实际目标',''));
  entries.forEach((target,j)=>{
   const part=plan.segments?.[j],col=plan.ys?.[j];
   const source=plan.traces?evidenceFor(plan.traces[j]):part?'原行 '+part.start+'–'+part.end:col?columnName(col):'';
   select.add(new Option(target.name+' · '+source,target.key))
  });
  select.onchange=()=>{set('labStatus','请确认各支画笔的目标不重不漏。');updateLabState()};
  label.append(select);box.append(label);savedMap.controls.push(select)
 }
}
$('byPosition').onclick=()=>{
 if(!savedMap||!plan||savedMap.bound!==boundSlots||selectedLook()?.ref.sha256!==savedMap.digest)return;
 savedMap.controls.forEach((control,i)=>control.selectedIndex=i+1);
 set('labStatus','已明确选择当前顺序。请核对每组目标后应用。');updateLabState()
};
function mappingReady(item){
 const targets=(savedMap?.controls||[]).map(c=>c.value);
 return savedMap&&item?.ref.sha256===savedMap.digest&&boundSlots===savedMap.bound&&
    targets.every(Boolean)&&new Set(targets).size===targets.length
}
function readMapping(){
 const targets=savedMap.controls.map(c=>c.value);
 if((new Set(targets)).size!==targets.length){
  set('labStatus','同一系列不能使用两组外观，请检查对应关系。');return null
 }
 const order=targets.map((_,i)=>targets.indexOf(slotId(i))+1);
 if(order.includes(0)){set('labStatus','目标系列已改变，请重新核对。');return null}
 return order.every((v,i)=>v===i+1)?[]:order
}
const titles={clean:'清晰',mono:'黑白打印',talk:'汇报'};
const layoutName=v=>v==='85mm'?'85 mm 单栏':v==='16:9'?'16∶9 演示宽屏':'原生默认页';
const formatName=v=>v==='both'?'PNG + PDF':v.toUpperCase();
const selectedLooks=()=>({style,formats,overrides:copyValue(overrides),refStyle:refStyle?{...refStyle}:null,refName,page:$('pageWidth').value,order:styleOrder?.slice()||null});
const fromFormats=v=>v?.length===1?v[0]:'both';
function announce(message='',warning=false){
 set('originNote',message);$('originNote').hidden=!message;
 $('originNote').classList.toggle('warning',warning)
}
function guideVisible(on){
 $('guide').hidden=!on;$('work').classList.toggle('showGuide',on)
}
function clearWorkspace(){
 clearSavedInverse();clearLightReview(true);
 clearBindings();resetConflictView();
 displayCache=null;sketch=null;sourceKey='';cachedStats=null;boundSlots='';lastRun='';inherited='';
 savedMap=null;$('labMap').replaceChildren();$('labSwatches').replaceChildren();
 resetCompare();clearHistory();clearRoleReview();guideVisible(false);announce();
 resetStructureCards();$('evidenceRows').open=true;
 $('publishedView').hidden=true;$('actual').removeAttribute('src');$('actualCorrected').removeAttribute('src');$('otherImage').hidden=true;$('work').classList.remove('finished');
 set('binding','');set('workspaceTitle','核对与选图');$('compare').disabled=true;
 $('quickFiles').value=formats='both';$('quickPage').value='origin_default';++historyEpoch
}
function applyDraft(seed){
 Object.assign(actionNames,{reaction_order:'一级动力学依据',temperature_range_k:'指定温区',same_reaction:'同一反应',transform:'对数与倒数变换',all_temperatures:'温区范围'});
 const c=copyValue(seed.choice);
 if(c.data_kind)$('dataKind').value=c.data_kind;
 if(c.job)fillJob(c.job,c.labels||[],true);
 else selectAxes(c);
 explicitUnits={};for(const key of ['x_unit','y_unit','error_unit'])if(c[key])explicitUnits[key]=c[key];
 restoreErrors(c.error_columns,true);
 if(c.x_unit)$('x_unit').value=c.x_unit;
 if(c.y_unit)$('y_unit').value=c.y_unit;
 chooseKind(c.kind||'scatter');
 if(c.segments){
  $('segmentMode').value='m'+c.segments.length;renderSegments();
  [...$('ranges').querySelectorAll('.rangeRow')].forEach((row,i)=>{
   for(const input of row.querySelectorAll('input'))input.value=c.segments[i][input.dataset.key]??''
  })
 }
 $('reason').value=c.connect_reason||'';$('connect').checked=c.connect===true;
 if(c.fit==='arrhenius')loadKinetics(c);
 if(c.standards_only||c.fit==='calibration'){
  $('analysis').value=c.standards_only?'standards':'calibration';
  $('fitScope').value=c.all_standards?'all':(c.role_column||c.standard_value||c.standards_only?'role':'');
  $('roleColumn').value=c.role_column||'';$('standardValue').value=c.standard_value||'';$('fitReason').value=c.fit_reason||''
  if(c.inverse)restoreInverse(c.inverse)
 }
 if(['error_column','error_source','error_definition','error_unit'].some(key=>key in c)){
  $('useWidth').checked=true;$('widthColumn').value=c.error_column||'';
  $('widthUnit').value=c.error_unit||lookup(c.error_column)?.unit||'';
  $('widthSource').value=c.error_source||'';$('widthMeaning').value=c.error_definition||''
 }
 restoreOptical(c.optical);
 style=c.preset||seed.preset||'clean';formats=fromFormats(c.formats);
 $('pageWidth').value=c.page||'origin_default';overrides=copyValue(c.style_overrides||{});
 styleOrder=c.style_order?.slice()||null;
 refStyle=c.style_ref||null;refName=seed.preset_name||'已存版本';styleScope=lookContext();
 $('proposalNote').hidden=false;set('proposalNote',seed.local_draft?'本机草稿 · 等待补充':'Agent 草稿 · 等待补充');
 guideVisible(true);
 let fields=seed.missing.map(k=>draftField(k));
 set('guideTitle',fields.length?'待确认 · '+fields.join('、'):'复核草稿');
 set('guideText','已带入 '+label[style]+' · '+formatName(formats)+' · '+layoutName($('pageWidth').value)+'。'+
   (c.x?'X 为 '+c.x+'。':'')+(c.y?'Y 为 '+[c.y].flat().join('、')+'。':'')+'请依据原表补齐或调整。')
}
function bindSuggestion(c){
 // Explicit controls take precedence over suggestions. Never infer an analysis.
 const manual=choose();
 if(c.x&&!manual.x){$('x').value=c.x;unit('x');if(explicitUnits.x_unit)$('x_unit').value=explicitUnits.x_unit}
 if(c.y){
  const many=Array.isArray(c.y),ysNew=many?c.y:[c.y];
  const retained=[manual.y].flat().filter(Boolean);
  if(retained.length&&JSON.stringify(retained)!==JSON.stringify(ysNew)){
   if(st.proposal?.draft&&st.proposal.choice.y)return announce('已保留草稿指定的 Y。如需更换，请在数据列里明确改选。',true);
   resetWidths();resetFit()
  }
  const same=JSON.stringify(ysNew)===JSON.stringify(retained);
  setCount(ysNew.length,{headers:ysNew,labels:(same&&manual.labels)||c.labels||[],
   quantity:manual.y_quantity||c.y_quantity||''});
  if(explicitUnits.y_unit)$('y_unit').value=explicitUnits.y_unit
 }
 if(c.stage){
  $('segmentMode').value=String(c.stage.column);renderSegments();
  showPanel('analysis');$('reason').value=manual.connect_reason||''
 }
 if(c.standards){
  $('analysis').value='standards';$('fitScope').value='role';$('roleColumn').value=c.standards;
  $('standardValue').value='标准';showPanel('analysis')
 }
 guideVisible(false);
 if(inherited)applyGallery();
 if(!c.stage&&chartKind!=='scatter'&&!$('connect').checked)showPanel('analysis');
 update(0)
}
function suggestTable(auto){
 resetStructureCards();
 $('guideEvidence').replaceChildren();
 if(studyMode()){
  guideVisible(false);
  if(!auto){showPanel('data');$('dataShape').scrollIntoView({block:'center'});$('dataShape').focus({preventScroll:true})}
  return
 }
 if(jobMode()){
  guideVisible(false);showPanel('data');$('jobInputs').scrollIntoView({block:'nearest'});return
 }
 const src=st.source,s=plan?.selection_guide||(st.proposal?.draft?st.proposal.suggestions:st.suggestions);
 if(!src||!s)return;
 const buttons=$('suggestButtons');buttons.replaceChildren();
 showFacts(s);
 const reasons=$('guideReasons');reasons.replaceChildren();
 const given=plan?choose():st.proposal?.draft?st.proposal.choice:{},c=s.choice||{};
 function add(txt,payload){
  const b=element('button',txt);b.onclick=()=>bindSuggestion(payload);buttons.append(b)
 }
 const why=[];
 if(grouped()||paired()){
  set('guideTitle',grouped()?'按原表样品标识分组':'按样品一一配对');
  set('guideText',grouped()?'选择一个样品列，再按需要的图例顺序选择各组原文。所有组使用同一列 X 和同一列 Y。':
   '按顺序选择 X1 与 Y1、X2 与 Y2。确认各横轴列单位相同，各纵轴列单位也相同。');
  reasons.append(element('p',grouped()?'先核对不同组有无多余空格。只在组内连接，未指明的组会暂停绘制。':
   '每个样品独立保留原行和重复坐标。成对空白会列出，单边缺失需先核对原表。'));
  const tbl=$('sampleRows');tbl.replaceChildren();
  [['原行',...src.headers],...src.preview.slice(0,4).map((row,i)=>[src.preview_rows[i],...row])].forEach((row,i)=>{
   const tr=element('tr','');for(const cell of row)tr.append(element(i?'td':'th',cell));tbl.append(tr)
  });
  if(auto)guideVisible(true);
  return
 }
 const joined=showStructureCards(src,s,given);
 const knownX=given.x||$('x').value||c.x;
 const selectedY=given.y;
 let mixed=false;
 if(!plan&&(!st.proposal||st.proposal.draft&&!Object.keys(given).some(k=>!['formats','page','preset','data_kind'].includes(k)))&&
    !selectedY&&!hasScreen()&&!$('useWidth').checked&&!segments().length&&
    !refStyle&&!Object.keys(overrides).length&&chartKind==='scatter'){
  if(!joined)suggestReadings(src,buttons,why);
  if(seriesCount===1&&!$('x').value&&!$('y').value)mixed=inverseSuggestion(src,s,buttons,why)
 }
 for(const group of (s.groups||[])){
  if(selectedY||hasScreen()||$('useWidth').checked||segments().length||group.choice.y.includes(knownX))continue;
  const opt=group.choice;
  const what=opt.y_quantity?'路'+opt.y_quantity:'列同单位读数';
  add('比较 '+opt.y.length+' '+what+' · '+group.unit,{...opt,x:knownX});
  why.push(opt.y.join('、')+'。'+group.reason)
 }
 const y=given.y||c.y;
 if(c.x||c.y){
  const opt={x:knownX,y};
  if(selectedY)delete opt.y;
  const caption=[!given.x&&knownX,!given.y&&y].filter(Boolean);
  if(caption.length)add('采用 '+caption.join(' → '),opt);
  if(c.x){let col=lookup(c.x);why.push(columnName(col)+' '+c.x+' 可能是自变量，已核对数值列。')}
 }
 if(!selectedY&&!c.y&&knownX&&s.y.length<=5){
  for(const cand of s.y)if(cand.header!==knownX)add('单独看 '+cand.header,{x:knownX,y:cand.header})
 }
 if(!knownX&&s.x.length<=5)for(const cand of s.x){
  if(![selectedY].flat().includes(cand.header))add('X 选 '+cand.header,{x:cand.header})
 }
 for(const g of s.stages||[]){
  if(hasScreen()||seriesCount!==1||given.segments)continue;
  const lines=g.segments.map(s=>s.label+' '+s.start+'–'+s.end).join('、');
  const n=src.row_count;
  why.push(g.header+' 为连续记录。'+lines+'。若按段连线，将连接 '+(n-g.segments.length)+' 对，相比整列少 '+(g.segments.length-1)+' 对。');
  add('按「'+g.header+'」分为 '+g.segments.length+' 段',{x:knownX,...(given.y?{}:{y:c.y}),stage:g})
 }
 const roleCol=src.columns.find(a=>a.quantity==='角色'&&src.preview.some(row=>row[a.column-1]==='标准'));
 const concentration=src.columns.find(a=>a.quantity==='浓度'),absorbance=src.columns.find(a=>a.quantity==='吸光度');
 if(!mixed&&roleCol&&concentration&&absorbance&&!given.x&&!given.y&&!given.fit&&!given.standards_only&&chartKind==='scatter'&&!$('useWidth').checked){
  add('仅看标准点 · 不拟合',{x:concentration.header,y:absorbance.header,standards:roleCol.header});
  why.push('依据“角色”列选择原文为“标准”的行。用于预览，未指定拟合方法。')
 }
 if(s.excluded?.length)why.push('未自动分配 '+s.excluded.slice(0,5).map(item=>item.header).join('、')+'。'+
    (s.excluded.length>5?'其余请核对原表。':'')+'编号、备注、分组、缺值或待核实单位不会直接作为坐标。');
 for(const line of why)reasons.append(element('p',line));
 const tbl=$('sampleRows');tbl.replaceChildren();
 const columnNames=src.headers.map((h,i)=>isWorkbook()?src.column_letters[i]+src.header_row+' · '+h:h);
 [['原行',...columnNames],...src.preview.slice(0,4).map((row,i)=>[src.preview_rows[i],...row])].forEach((row,i)=>{
   const tr=element('tr','');for(const cell of row)tr.append(element(i?'td':'th',cell));tbl.append(tr)
 });
 if(joined){
  buttons.replaceChildren();$('evidenceRows').open=false;
  set('guideTitle','先选本表的读法');set('guideText','先看原值散点。采用后仍可改列，拟合、统计和连接需要另行选择。');
  if(auto)guideVisible(true);
  return
 }
 const ok=buttons.childElementCount;
 if(plan){
  set('guideTitle','核对本次选择');
  set('guideText',$('binding').textContent+'。如需换列或改分析，请回到数据设置。')
 }else if(!st.proposal?.draft){
  set('guideTitle',mixed?'标准样和未知样如何处理':ok?'根据原表选一组坐标':'请选择坐标和用途');
  set('guideText',mixed?'先核对角色与变量。只有明确选择反算并补齐方法时才计算未知样。':ok?'下列为候选。核对变量和单位后再采用，默认不连线或拟合。':'暂时没有唯一建议。请对照下方原行，手动选择变量和单位。')
 }
 if(auto)guideVisible(true)
}
$('suggest').onclick=()=>{if(jobMode()||studyMode()){suggestTable(false);return}if($('guide').hidden){suggestTable(true);$('guide').scrollIntoView({block:'nearest'})}else guideVisible(false)};
$('hideGuide').onclick=()=>{guideVisible(false);showPanel('data')};
$('detailsButton').onclick=()=>viewSourcePage(1);
function applyGallery(){
 if(!inherited)return;
 const sample=galleries[inherited];style=sample.preset;
 const slots=segments().length||sampleCount();
 if(inherited==='mono'&&slots>1&&chartKind!=='line'){
  const id=segments().length?'s2':'y2';
  overrides[id]={...sample.overrides.second};
  if(chartKind==='linesymbol')Object.assign(overrides[id],sample.overrides.connected)
 }
 const detail=inherited==='mono'&&slots===1?'尚未选择第二组，不套用回程点形。':sample.borrow.join('、')+'。';
 announce('借用“'+sample.title+'”的外观。'+detail+'本表需再核对'+sample.recheck.join('、')+'。未带入模拟数值和方法。')
}
$('tryGallery').onclick=()=>{clearHomeChoice();galleryIntent=galleryChoice;if(galleryChoice==='dual')homeShape='look';chooseLocal()};
$('csvfile').oncancel=clearHomeChoice;

// A is a display snapshot only. No token or output path enters history.
function pictureKey(c){
 const state={...c};for(const k of ['preset','style_ref','style_order','style_overrides','page','formats'])delete state[k];
 return JSON.stringify([st.session,state])
}
const core=p=>[p.digests.data_analysis,p.digests.chart_semantics];
function syncTools(){
 syncComposition();
 $('quickFiles').value=formats;$('quickPage').value=$('pageWidth').value;
 $('quickPage').options[1].disabled=formats==='png'&&$('quickPage').value!=='85mm';
 $('undo').disabled=!historyBefore.length;$('redo').disabled=!historyAfter.length;
 $('baseLook').disabled=!refStyle&&!styleOrder&&!Object.keys(overrides).length;
 $('adoptB').disabled=!plan||!anchor;$('adoptA').disabled=!anchor;
 $('pinB').disabled=!plan||!anchor;
 $('compare').disabled=!plan||!!anchor;
 $('chooseFinish').disabled=!plan||!!anchor||busy||mappingWait;
 $('save').hidden=!!anchor;$('draw').hidden=!!anchor||!st?.native;
 $('versions').hidden=!st?.source;
 $('park').disabled=!!anchor||busy||mappingWait;
 $('borrowLook').disabled=!plan||!!anchor||busy||mappingWait;
 $('workspaceTitle').textContent=anchor?'比较两份草图':'核对与选图'
}
function clearHistory(){
 historyBefore=[];historyAfter=[];lastEdit='';lastAt=0;
}
function rememberLook(key=''){
 if(mappingWait)return;
 const now=Date.now();
 if(!key||key!==lastEdit||now-lastAt>450){
  historyBefore.push(selectedLooks());if(historyBefore.length>35)historyBefore.shift()
 }
 lastEdit=key;lastAt=now;historyAfter=[]
}
function restoreLook(v){
 styleOrder=v.order?.slice()||null;
 style=v.style;formats=v.formats;$('pageWidth').value=v.page;
 overrides=copyValue(v.overrides);refStyle=v.refStyle?{...v.refStyle}:null;refName=v.refName;
}
function travel(from,to){
 if(!from.length||busy)return;
 if(travelExchange(from,to))return;
 const undo=from===historyBefore;
 to.push(selectedLooks());restoreLook(from.pop());lastEdit='';
 announce(undo?'已撤销上一次外观或图页调整。':'已重做外观或图页调整。');
 update(0)
}
$('undo').onclick=()=>travel(historyBefore,historyAfter);
$('redo').onclick=()=>travel(historyAfter,historyBefore);
function pickStyle(id){
 if(busy||mappingWait||style===id&&!refStyle)return;
 timingStart();
 rememberLook();style=id;refStyle=null;refName='';inherited='';
 if(Object.keys(overrides).length)announce('已保留逐系列微调。若要清除，请点“恢复基准”。');
 update(0)
}
$('baseLook').onclick=()=>{
 rememberLook();inherited='';resetLook();announce('已恢复内置点线。可撤销找回刚才的微调。');update(0)
};
function changeLayout(v){
 if($('pageWidth').value===v)return;
 rememberLook();timingStart();$('pageWidth').value=v;update(0)
}
function changeFiles(v){
 if(v===formats)return;rememberLook();timingStart();formats=v;update(0)
}
$('quickPage').onchange=()=>changeLayout($('quickPage').value);
$('quickFiles').onchange=()=>changeFiles($('quickFiles').value);
function signature(p){
 return penEntries(p).map(s=>({id:s.key,name:s.name,props:penText(s.pen,s.kind)}))
}
function compareCaption(p){
 const fp=signature(p),ap=anchor.signature;
 const changes=fp.map((s,i)=>s.props===ap[i]?.props?'':s.name+'　'+ap[i].props+' → '+s.props).filter(Boolean);
 if(anchor.selection.formats!==formats)changes.push('图件 '+formatName(anchor.selection.formats)+' → '+formatName(formats));
 if(anchor.selection.page!==$('pageWidth').value)changes.push('图页 '+layoutName(anchor.selection.page)+' → '+layoutName($('pageWidth').value));
 set('difference',changes.length?'变化项　'+changes.join('　／　'):'两版当前点线和交付规格相同。可在下方调整 B 版。');
 set('bDetail',layoutName($('pageWidth').value)+' · '+formatName(formats));
}
let compareUndo=null;
function resetCompare(){
 compareUndo=null;anchor=null;$('work').classList.remove('comparing');
 $('work').classList.remove('pageComparison','penComparison');
 for(const el of ['reference','bFoot','sameSource','difference','narrowCompare'])$(el).hidden=true;
 $('refChart').replaceChildren();$('refLegend').replaceChildren();$('work').classList.remove('seeA');
 set('draftLabel','浏览器离线草图')
}
function showComparePage(id){
 $('work').classList.toggle('seeA',id==='A');
 for(const b of $('narrowCompare').children)b.setAttribute('aria-pressed',String(b.dataset.side===id));
 preview()
}
for(const b of $('narrowCompare').children)b.onclick=()=>showComparePage(b.dataset.side);
async function beginCompare(){
 if(!plan||busy||anchor)return;
 const initial=plan;
 clearTimeout(timer);++sequence;lock(true);
 try{await api('cancel',{})}catch(e){problem(e.message);return}finally{lock(false)}
 originalLook=selectedLooks();
 compareUndo={before:historyBefore.slice(),after:historyAfter.slice(),inherited};
 comparisonView='page';
 anchor={selection:selectedLooks(),signature:signature(initial),key:core(initial),
         style:copyValue(initial.style),caption:$('presetBadge').textContent};
 plan=null;guideVisible(false);announce();
 $('work').classList.add('comparing');$('work').classList.remove('seeA');
 for(const el of ['reference','bFoot','sameSource','difference','narrowCompare'])$(el).hidden=false;
 set('sameInfo',st.source.name+' · '+$('facts').textContent+'　|　固定坐标、数据、顺序和分析。只修改 B，采用后再确认。');
 set('refTitle',anchor.caption);set('refDetail',layoutName(anchor.selection.page)+' · '+formatName(anchor.selection.formats));
 set('draftLabel','B · 试选草图');
 set('chartTitle','正在准备 B 版');
 $('work').scrollIntoView({block:'start'});
 clearHistory();rememberLook();style=style==='mono'?'talk':'mono';refStyle=null;refName='';
 // The original remains in A. Keep deliberate per-series changes on the alternative as well.
 update(0);showComparePage('B')
}
function adopt(which){
 if(!anchor||busy||(which==='B'&&!plan))return;
 const from=anchor.selection;
 if(which==='A')restoreLook(from);
 const note=which==='A'?'A':'B';
 const prior=compareUndo,changed=JSON.stringify(selectedLooks())!==JSON.stringify(originalLook);
 resetCompare();clearHistory();
 historyBefore=prior.before;
 if(changed){historyBefore=[...historyBefore,originalLook].slice(-35);inherited=''}
 else{historyAfter=prior.after;inherited=prior.inherited}
 announce('已采用 '+note+' 版，正在重新核验来源和选择。未启动 Origin。');
 update(0);$('work').scrollIntoView({block:'start'})
}
$('compare').onclick=beginCompare;
$('exitCompare').onclick=()=>{
 if(busy||!anchor)return;
 const prior=compareUndo;
 restoreLook(originalLook);resetCompare();clearHistory();
 historyBefore=prior.before;historyAfter=prior.after;inherited=prior.inherited;
 announce('已取消比较，恢复进入比较前的选择和撤销记录。');update(0)
};
$('pinB').onclick=()=>{
 if(!anchor||busy||!plan)return;
 anchor={selection:selectedLooks(),signature:signature(plan),key:core(plan),style:copyValue(plan.style),caption:$('presetBadge').textContent};
 set('refTitle',anchor.caption);set('refDetail',layoutName(anchor.selection.page)+' · '+formatName(anchor.selection.formats));
 compareCaption(plan);preview()
};
$('adoptA').onclick=()=>adopt('A');
$('adoptB').onclick=()=>adopt('B');
function preview(){
 const original=plan||sketch;
 if(!original)return;
 const current=samplePreview(original);
 if(anchor&&$('reference').clientWidth>0)physicalPlot({...current,style:anchor.style},$('refChart'),$('refLegend'),requestedPaper('A'),false);
 if($('currentPlot').clientWidth>0)physicalPlot(current,$('chart'),$('legend'),requestedPaper('B'),false);
 expanded()
}
function localFrame(c){
 if(!displayCache||sourceKey!==pictureKey(c)||!displayCache.baseline?.[style])return;
 let base;
 if(refStyle){
  if(JSON.stringify(styleOrder)!==JSON.stringify(displayCache.style.style_order||null))return;
  if(displayCache.style.style_ref?.sha256!==refStyle.sha256)return;
  if(JSON.stringify(c.style_overrides||{})!==JSON.stringify(displayCache.style.style_overrides||{}))return;
  base=copyValue(displayCache.style)
 }else{
  base=copyValue(displayCache.baseline[style]);
  if(styleOrder){
   if(!base.series||base.series.length!==styleOrder.length)return;
   const original=base.series;
   base.series=styleOrder.map((position,i)=>({...original[position-1],id:original[i].id}));
   base.style_order=styleOrder.slice()
  }
 }
 for(const s of base.series||[base]){
  const key=s.id||'y1';
  Object.assign(s,overrides[key]||{});
  if(displayCache.error||displayCache.errors)s.error_color=s.color;
  if(!/^#[0-9a-f]{6}$/i.test(s.color)||s.symbol_size>20||s.symbol_size<2||s.line_width>5||s.line_width<.5)return
 }
 if(base.fit_line)Object.assign(base.fit_line,overrides.fit_line||{});
 return {...displayCache,style:base}
}
function beginRefresh(c){
 $('overlapRecords').disabled=true;
 boundSlots=protectLook(c);
 const key=pictureKey(c);
 if(sourceKey!==key){
  if(sourceKey)withdrawPreviousPicture();
  displayCache=null;sketch=null;sourceKey=key;cachedStats=null;clearHistory();
  resetReadyTiming();$('speed').hidden=true;
  if(anchor)resetCompare()
 }
 applyExchangeHistory();syncTools();
 set('binding','');
 if(displayCache){
  const next=localFrame(c);
  if(next){
   sketch=next;$('chart').removeAttribute('hidden');$('empty').hidden=true;
   set('chartTitle',chartHeading(next,styleCaption(next)));
   set('detail','正在核对设置，图形为临时预览。');set('summary','本表草图 · '+formatName(formats));
   if(anchor)compareCaption(next);preview();timingEnd()
  }
 }
}
let pictureQueue=Promise.resolve();
function withdrawPreviousPicture(){
 // An incomplete field may never reach offer(). Withdraw even if the last
 // request was already in flight when the user changed a scientific input.
 const session=st.session;
 const withdrawal=pictureQueue.then(async()=>{
  if(st?.session===session)await api('cancel',{})
 });
 pictureQueue=withdrawal.catch(()=>{problem('未能撤销上一份核对，请重新读表后再确认。')})
}
function queuePicture(c,seq){
 // Only the newest visual request may enter the single-source compiler.
 // An in-flight job completes against its own selection. Stale requests are skipped.
 const task=pictureQueue.then(()=>seq===sequence&&!busy?checkedPicture(c):null);
 pictureQueue=task.then(()=>undefined,()=>undefined);
 return task
}
async function checkedPicture(c){
 const known=displayCache?core(displayCache):[];
 const action=anchor?'preview':known.length?'refresh-look':'offer';
 const payload={session:st.session,choice:c};
 if(action!=='offer')payload.known=known;
 let p;
 try{p=await api(action,payload)}
 catch(e){
  if(!c.requirements||action==='preview'||!e.diagnostics?.some(v=>v.code==='REQUIREMENT_MISMATCH'))throw e;
  p=await api('preview',{...payload,known:[]});
  if(p.token||p.requirement_check?.matched!==false)throw Error('试排差异已过期，请重新选择。')
 }
 if(p.reuse_rows){
  if(!displayCache||sourceKey!==pictureKey(c)||core(p).join()!==core(displayCache).join())throw Error('数据核对已过期，请重新选择。');
  for(const k of ['rows','cell_refs','calibration','standards','error_bindings','error_rows','traces','source_rows','arrhenius','job','job_rows','corrected_rows','selection_guide','replicates','inverse','optical'])if(k in displayCache)p[k]=displayCache[k]
 }
 if(anchor&&(p.token||anchor.key.join()!==core(p).join()))throw Error('两份图的来源或分析不一致，已停止比较。');
 return p
}
function chartFacts(p){
 if(cachedStats&&cachedStats.rows===p.rows)return cachedStats.text;
 if(p.job){
  const overlaps=rows=>rows.length-new Set(rows.map(r=>JSON.stringify([r[1],r[2]]))).size;
  const info='两组 · '+p.rows.length+' 个样品　／　'+(p.optical?'换算图 ':'原始图 ')+overlaps(p.rows)+' 个重合点'+
    (p.corrected_rows?'，校正图 '+overlaps(p.corrected_rows)+' 个重合点':'')+'，均保留';
  cachedStats={rows:p.rows,text:info,overlaps:overlaps(p.rows)+(p.corrected_rows?overlaps(p.corrected_rows):0)};return info
 }
 const unique=new Set(),pos=new Set();
 for(const row of p.rows){
  unique.add(row[1]);
  for(let j=2;j<(p.error?3:row.length);j++)pos.add(row[1]+'|'+row[j])
 }
 const count=observedCount(p);
 const extra=(pos.size<count?'　·　'+pos.size+' 组不同坐标，重合点均保留':'')+(unique.size<p.rows.length?'　·　重复 X 已保留':'');
 const info=(p.arrhenius?'温区内':p.traces?p.traces.length+' 个样品':p.segments?.length?p.segments.length+' 个阶段':seriesCount+' 个系列 × '+p.rows.length+' 行')+'　·　'+count+' 点'+extra;
 const text=p.inverse?p.calibration.n+' 个标准点拟合 · '+p.inverse.unknowns.length+' 份未知样另列'+extra:p.partition||p.phases?info.replace('个样品','条轨迹'):p.replicates?
    statName(p.replicates.mode)+'　·　'+p.replicates.levels.length+' 个水平　·　'+count+' 点'+extra:info;
 cachedStats={rows:p.rows,text,overlaps:count-pos.size};return text
}
function recordPicture(p){
 $('overlapRecords').hidden=!cachedStats?.overlaps;
 $('overlapRecords').disabled=false;
 rememberSeries(p);
 const {token,run,target,...readonly}=p;
 displayCache=readonly;sketch=null;
 let evidence=p.arrhenius?columnName(p.temperature)+' → K　／　'+columnName(p.rate)+' → s⁻¹ · 原行 '+rowList(p.arrhenius.included_rows):
  p.traces?p.traces.map(t=>t.label+' · '+evidenceFor(t)).join('　／　'):columnName(p.x)+' → '+(p.ys||[p.y]).map(columnName).join('、');
 if(p.job)evidence=p.job.reading_source.sheet+' '+p.job.reading_source.cell_range+' ↔ '+p.job.recipe_sheet+' '+p.job.recipe_range+'　·　'+p.x.quantity;
 if(p.errors)evidence=p.errors.map((e,i)=>{
  const y=p.ys[i],first=p.cell_refs?.[0];
  const pair=first&&y.header_cell&&e.header_cell?
   '表头 '+y.header_cell+' ± '+e.header_cell+'，首个观测 '+first[y.column-1]+' ± '+first[e.column-1]:
   columnName(y)+' ± '+columnName(e);
  return p.legend[i].label+'　'+pair
 }).join('　／　');
 if(p.segments?.length)evidence=p.segments.map(s=>s.label+' '+s.start+'–'+s.end).join(' · ')+' · '+(p.connect?(p.rows.length-p.segments.length)+' 对段内连线':'未连线');
 if(p.standards||p.calibration)evidence='标准原行 '+rowList((p.standards||p.calibration).standard_rows);
 if(p.replicates)evidence=columnName(p.x)+' → '+p.replicates.axes.map(columnName).join('、')+'　·　按水平核对原始记录';
 if(refStyle)evidence+='　·　生效外观 '+signature(p).map(x=>x.name+' '+x.props).join('，');
 set('binding',(p.delivery.page==='16:9'?'16∶9 草图 · 正式版式以导出为准　':'')+evidence);
 if(!$('guide').hidden&&!p.job&&!anchor){
  if(st.proposal?.draft&&!st.proposal.missing?.length)guideVisible(false);
  else suggestTable(false)
 }
 const origin=st.proposal?.resumed_digests;
 if(st.proposal?.rebinding)sourceRevision(st,p);
 if(origin&&!anchor)announce('已取回 '+st.proposal.resumed_from+'。'+changeSummary(origin,p.digests)+'。保存将另建目录，需要重新确认。');
 syncTools();if(anchor)compareCaption(p);frameNotes(p);
 if($('originNote').textContent.includes('正在重新核验来源和选择'))announce('采用的版本已重新核验。请确认最终选择。')
}
const changeKey={data_analysis:'数据与分析',chart_semantics:'图形含义',appearance:'外观',delivery:'交付'};
function changeSummary(a,b){
 const keys=Object.keys(changeKey).filter(k=>a[k]!==b[k]);
 if(keys.length===1&&keys[0]==='appearance')return '仅变外观，数据、分析、图形含义与交付不变';
 if(keys.includes('data_analysis')&&sourceMetadataOnly(st,b)){
  const others=keys.filter(k=>k!=='data_analysis').map(k=>changeKey[k]);
  return '仅来源标识不同，数据与分析相同'+(others.length?'。另已改变 '+others.join('、'):'')
 }
 return keys.length?'已改变 '+keys.map(k=>changeKey[k]).join('、'):'各项选择尚未改变'
}

// Reopen only the actively reselected source. A past choice carries no permission.
async function sourceBound(extra={}){
 const body={session:st.session,...extra};
 if(st.browser_import)body.browser_sha256=await originalDigest();
 return body
}
async function reopenRun(id){
 if(!id||busy)return;
 const seq=++historyEpoch;clearTimeout(timer);++sequence;
 lock(true);plan=null;$('save').disabled=$('draw').disabled=true;
 try{
  const v=await api('resume',await sourceBound({run_id:id}));
  if(historyEpoch!==seq)return;
  $('historyDialog').close();
  lock(false);
  await load('resume',null,{...v.state,proposal:v.proposal});
  announce('已取回 '+id+' 的选择。修改后另存新目录，原版及其手工编辑保持不变。');
  $('work').scrollIntoView({block:'start'})
 }catch(e){
  if($('historyDialog').open)set('historyText',e.message);
  else problem(e.message);
  set('summary','旧版本未载入');set('detail','请核对原件与版本，重新选择。')
 }finally{lock(false)}
}
$('versions').onclick=async()=>{
 if(busy||anchor)return;
 const seq=++historyEpoch;
 $('historyList').replaceChildren();set('historyText','正在核对同源版本…');
 $('historyDialog').showModal();
 try{
  const r=await api('versions',await sourceBound());
  if(seq!==historyEpoch||!$('historyDialog').open)return;
  for(const v of r.versions){
   const row=element('div','');row.className='row';
   const article=element('div','');
   article.append(element('b',(v.action==='native'?'Origin 工程':'离线计划')+' · '+(v.title||kinds[v.kind]||v.kind)+' · '+label[v.preset]+
       ' · '+v.formats.join(' + ').toUpperCase()+' · '+layoutName(v.page)));
   if(v.summary)article.append(element('p',v.summary+'　'+versionChanges(v)));
   article.append(element('p',v.run_id+(v.sheet?' · '+v.sheet+' '+v.cell_range:'')));
   const button=element('button','取回选择');button.onclick=()=>reopenRun(v.run_id);
   row.append(article,button);$('historyList').append(row)
  }
  set('historyText',r.versions.length?'将按原表重新核对方法、样品和图件。':'没有可直接取回的同源版本。若改过文件名、移动了目录或改用其他方式打开，可从“最近工作”重新关联。')
 }catch(e){if(seq===historyEpoch)set('historyText',e.message)}
};
$('closeHistory').onclick=()=>{if(!busy){++historyEpoch;$('historyDialog').close()}};
$('historyDialog').oncancel=e=>{if(busy)e.preventDefault();else ++historyEpoch};
$('revise').onclick=()=>reopenRun(lastRun);
function presentResult(r){
 if(r.status!=='done')return;
 announce();$('sourceAssist').hidden=true;
 const native=r.action==='native',entries=r.files.filter(v=>v.purpose==='delivery');
 lastRun=r.folder.split(/[\\/]/).pop();$('publishedView').hidden=false;
 $('work').classList.add('finished');$('traceBar').hidden=true;
 $('publishedImage').hidden=!native;
 $('revise').hidden=once;
 $('afterPlan').hidden=native;$('afterPlan').open=false;
 if(!native){
  $('continueRoot').value=r.folder.slice(0,-lastRun.length-1);
  $('continueRoot').onclick=()=>$('continueRoot').select();
  set('continueFile',(st.prepared?'重选本次整理后的值表　':'重新核对来源　')+st.source.name+'。任务　'+lastRun)
 }
 set('selectedFiles',native?'本次交付　'+entries.map(v=>v.name).join(' · '):'仅保存选图记录，未生成图件或工程。');
 showCorrectedResult(r);
 if(native&&r.files.some(f=>f.path==='arrhenius.txt'))$('selectedFiles').append(element('span','另有 arrhenius.txt 分析报告与 JSON 明细，可在本次目录查看。'));
 if(native&&r.files.some(f=>f.path==='inverse.txt'))$('selectedFiles').append(element('span','未知样结果与限制见 inverse.txt。请结合质控与原行复核。'));
 if(r.parent)$('selectedFiles').append(element('span','基于 '+r.parent.run+'，'+
   (r.parent.changed.length?'差异为 '+r.parent.changed.map(k=>k==='data_analysis'&&r.source_metadata_only?'来源位置或名称（数据与分析相同）':changeKey[k]||k).join('、'):'条件未变')+'。'));
 set('reviseHelp','任务编号 '+lastRun+'。'+(once?'本次会话已结束。下次从“最近工作”查找这一版。':'可重核原件后另存，保留当前版本。')+(native?' 图件仍需目检。':' 原生交付需用本机 Origin 模式重新确认。'));
 if(native){
  const actual=r.files.find(v=>v.path==='delivery/graph.png'||v.path==='graph.png');
  if(!actual){$('publishedImage').hidden=true;return}
  const el=$('actual');
  el.onload=()=>{if(!$('result').hidden)$('result').scrollIntoView({block:'start'})};
  el.onerror=()=>{el.hidden=true;set('reviseHelp','原图未能重新核验，请在本次目录核对文件后再用。')};
  el.hidden=false;el.src='preview-image/'+actual.sha256;
 }
}
function acceptedSource(s,kind,file){
 clearWorkspace();style='clean';$('reason').value='';
 beginGoal(s,kind,file);
 if(file)inherited=galleryIntent;
 else if(kind==='range')inherited=galleryIntent;
 galleryIntent='';
 if(inherited&&galleries[inherited].page)$('pageWidth').value=galleries[inherited].page;
 if(inherited)applyGallery();
}
function syncLoaded(){
 if(pendingHistory&&st?.source&&!$('work').hidden&&(!isWorkbook()||st.source.cell_range)){
  pendingHistory=false;
  queueMicrotask(()=>{if(!busy&&!anchor)$('versions').click()})
 }
 if(jobMode()){guideVisible(false);return}
 if(!st?.source||$('work').hidden)return;
 const prompt=st.proposal?.draft;
 if(openGalleryPairs&&pairAvailable(choose())){
  openGalleryPairs=false;guideVisible(false);
  const active=st.session;
  queueMicrotask(()=>{if(st?.session===active&&!busy&&!$('pairsDialog').open)reviewPair()})
 }else if(prompt)suggestTable(true);
 else if(!st.proposal&&!st.source.demo&&!st.channels_demo&&!st.cycle_demo&&!st.widths_demo&&!st.calibration_demo&&!st.workbook_demo){
  suggestTable(st.source.headers.length!==2||!$('x').value||!$('y').value)
 }
 if(st.proposal?.resumed_from)announce('同一原表的新版本 · 来源 '+st.proposal.resumed_from+'。将重建工程，不沿用原生执行许可。');
 if(inherited)applyGallery()
}
// For large graphs cache raster layers only in this document, keyed by the
// verified row array, viewport and actual pens. Every source point is visited.
const layers=new WeakMap();
function drawDense(p,el,w,h,xx,yy,sx,sy,box){
 const ratio=Math.min(window.devicePixelRatio||1,2);
 const pens=p.style.series||[p.style];
 const key=JSON.stringify([w,h,ratio,p.kind,pens,box]);
 let layerCache=layers.get(p.rows);
 if(!layerCache){layerCache=new Map();layers.set(p.rows,layerCache)}
 const mount=(img)=>{
  const node=svg(el,'foreignObject',{x:0,y:0,width:w,height:h,'pointer-events':'none'});
  const canvas=document.createElement('canvas');canvas.width=img.width;canvas.height=img.height;
  canvas.style.width=w+'px';canvas.style.height=h+'px';
  canvas.getContext('2d').drawImage(img,0,0);node.append(canvas);return true
 };
 if(layerCache.has(key))return mount(layerCache.get(key));
 const scene=document.createElement('canvas');
 scene.width=Math.ceil(w*ratio);scene.height=Math.ceil(h*ratio);
 const ctx=scene.getContext('2d');if(!ctx)return false;
 ctx.scale(ratio,ratio);ctx.lineJoin='round';
 for(let i=0;i<pens.length;i++){
  const s=pens[i],part=traceRange(p,i),k=part?2:2+i;
  const start=part?part.first-1:0,end=part?part.last:p.rows.length;
  ctx.strokeStyle=s.color;ctx.setLineDash([]);
  if(p.error||p.errors){
   ctx.lineWidth=1.2;ctx.beginPath();
   for(let j=start;j<end;j++){
    const v=p.errors?p.error_rows[j]:p.rows[j],offset=p.errors?i*3:3;
    if(!v[offset])continue;
    const x=xx(sx.at(p.rows[j][1])),l=yy(sy.at(v[offset+1])),u=yy(sy.at(v[offset+2]));
    ctx.moveTo(x,l);ctx.lineTo(x,u);ctx.moveTo(x-4,l);ctx.lineTo(x+4,l);ctx.moveTo(x-4,u);ctx.lineTo(x+4,u)
   }
   ctx.stroke()
  }
  if(p.kind!=='scatter'){
   ctx.lineWidth=s.line_width||1.5;ctx.setLineDash(s.line==='dash'?[7,5]:s.line==='dot'?[2,4]:[]);ctx.beginPath();
   for(let j=start;j<end;j++){
    const v=p.rows[j],x=xx(sx.at(v[1])),y=yy(sy.at(v[k]));
    if(j===start)ctx.moveTo(x,y);else ctx.lineTo(x,y)
   }
   ctx.stroke()
  }
  if(p.kind==='line')continue;
  const r=s.symbol_size*.78,half=Math.ceil(r*1.3+2);
  const stamp=document.createElement('canvas');stamp.width=stamp.height=Math.ceil(half*2*ratio);
  const pen=stamp.getContext('2d');pen.scale(ratio,ratio);
  const path=new Path2D(shape(s,half,half,r));pen.strokeStyle=s.color;
  pen.fillStyle=s.fill==='open'?'white':s.color;pen.lineWidth=s.fill==='open'?1.5:.6;
  pen.fill(path);pen.stroke(path);
  for(let j=start;j<end;j++){
   const v=p.rows[j];
   ctx.drawImage(stamp,xx(sx.at(v[1]))-half,yy(sy.at(v[k]))-half,2*half,2*half)
  }
 }
 if(layerCache.size>=5)layerCache.delete(layerCache.keys().next().value);
 layerCache.set(key,scene);return mount(scene)
}
// Per-action timing is recorded in response.js.
function prepareDraftBook(){
 const seed=st.proposal;
 if(!seed?.draft)return;
 if(seed.sheet)$('bookSheet').value=seed.sheet;
 if(seed.cell_range)$('bookRange').value=seed.cell_range;
 updateArea()
}
