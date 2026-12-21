/* Explicit chart requirements stay separate from style presets and scientific evidence. */
let userGoal=null,homeShape='',borrowOnly=false,openGalleryPairs=false,seedGoal=null,activePairs=[],pairSwap=null;
let unfinishedWidths=false,implicitPairGoal=false;
const errorCaption={none:'不加误差棒',single:'单列半宽',dual:'双组绝对半宽',stat:'统计误差',pending:'半宽待补'};
const shapeCaption={shared:'共用 X',partitioned:'样品分轨',phased:'双列分段',grouped:'按样品分组',paired:'独立 X / Y',segments:'原序分段'};
const goalPart=(g,key)=>{
 const value=g?.[key];if(value===undefined)return '';
 switch(key){
 case 'kind':return kinds[value]||value;
 case 'structure':return shapeCaption[value]||value;
 case 'series':return value+' 组';
 case 'connect':return value?'按原序连线':'仅点';
 case 'errors':return errorCaption[value];
 case 'black':return value?'全黑':'彩色';
 case 'page':return layoutName(value);
 case 'formats':return formatName(fromFormats(value));
 case 'opju':return value?'可编辑工程':'不要求工程';
 case 'next_edition':return value==='talk'?'另需彩色宽屏':'另需黑白单栏';
 default:return ''
 }
};
function goalDescription(g,other){
 if(!g)return '';
 const showConnection=!g.kind||(other&&other.connect!==g.connect);
 return ['structure','series','kind',...(showConnection?['connect']:[]),'errors','black','page','formats','opju','next_edition']
  .map(k=>goalPart(g,k)).filter(Boolean).join(' · ')
}
function goalCopy(g){
 if(!g)return {};
 const {previous,...base}=g;return copyValue(base)
}
function reviseGoal(goal,origin='user'){
 const previous=goalCopy(userGoal),result={...goalCopy(goal),origin};
 if(userGoal&&JSON.stringify({...previous,origin})===JSON.stringify(result))return;
 if(seedGoal||userGoal)result.previous=seedGoal||previous;
 userGoal=result
}
function resetRequirements(data,kind,file){
 const seed=data.proposal;
 const q=seed?.choice||seed;
 const active=data.retained_requirements||q?.requirements;
 userGoal=active?copyValue(active):null;
 unfinishedWidths=!!data.pending_widths||!!seed?.missing?.some(k=>k.startsWith('error_columns['));
 implicitPairGoal=!!(seed?.draft&&!q.requirements&&Array.isArray(q.error_columns));
 if(!userGoal&&implicitPairGoal)userGoal={errors:'dual'};
 if(!userGoal&&seed?.draft&&q.kind==='scatter'&&!q.partition&&!q.job&&!q.fit&&!q.y)
  userGoal={kind:'scatter',connect:false,origin:'agent'};
 if(!seed&&(file||kind==='range')&&homeShape==='dual')userGoal={origin:'gallery',errors:'dual',structure:'shared',series:2,kind:'scatter',connect:false};
 borrowOnly=!!(!seed&&(file||kind==='range')&&homeShape==='look');
 openGalleryPairs=!!(!seed&&(file||kind==='range')&&homeShape==='dual');
 activePairs=seed?.suggestions?.dual_widths||data.suggestions?.dual_widths||[];
 if(!activePairs.length&&data.suggestions?.dual_widths?.length)activePairs=data.suggestions.dual_widths;
 homeShape='';pairSwap=null;seedGoal=userGoal?goalCopy(userGoal):null;
 clearEditionView();
 $('brief').hidden=false
}
function requestGoals(c){
 // The draft protects paired columns even without a serialized goal. Keep
 // that local reminder off the plan when those columns are already present.
 const reminder=implicitPairGoal&&Array.isArray(c.error_columns)&&userGoal?.errors==='dual'&&
  Object.keys(userGoal).length===1;
 if(userGoal&&!reminder)c.requirements=copyValue(userGoal);
 return c
}
function widthTaskName(key){
 const part=/^error_columns\[([01])\](?:\.(\w+))?$/.exec(key);
 if(!part)return '';
 return '第 '+(Number(part[1])+1)+' 组'+({source:'半宽来源',header:'半宽列',definition:'半宽定义',unit:'半宽单位'}[part[2]]||'半宽资料')
}
function goalTodo(c){
 const todo=[];
 if((unfinishedWidths&&userGoal?.errors!=='none')||userGoal?.errors==='dual'||Array.isArray(c.error_columns)){
  if(!Array.isArray(c.y)||c.y.length!==2||!c.y.every(Boolean)){
   todo.push(['选两组响应','data','y']);return todo
  }
  if(!Array.isArray(c.error_columns)){todo.push(['核实两组半宽','analysis','useWidth']);return todo}
  for(const [i,e] of c.error_columns.entries()){
   for(const [field,name,id] of [['header','半宽列','widthColumn'],['source','来源','widthSource'],['definition','定义','widthMeaning']]){
    if(!e[field]?.trim()||/^(?:待补|待确认|待核实|未知)$/.test(e[field].trim()))
     todo.push([(c.labels?.[i]||'第 '+(i+1)+' 组')+' · '+name,'analysis',id+(i?'2':'')])
   }
  }
 }
 return todo
}
function requestBadge(g){
 return g?.origin==='gallery'?'来自样图':g?.origin==='agent'?'来自预填':g?.origin==='user'?'已明确':''
}
function goalDiffText(check,p){
 if(!check||check.matched)return '';
 return check.differences.map(d=>{
  const g=d.field;
  if(g==='black'){
   if(!d.expected)return '当前全部是黑色';
   const affected=d.slots.map(id=>id==='fit_line'?'拟合线':p.legend?.find(s=>s.id===id)?.label||
     (id==='y1'&&p.y?.quantity)||id);
   return affected.join('、')+' 仍有颜色'
  }
  return (goalPart({[g]:d.actual},g)||'尚未选定')+'，要求 '+goalPart({[g]:d.expected},g)
 }).join('。')
}
function goalColor(p,black){
 const current=p.style.series||[p.style];
 const slots=current.map((s,i)=>s.id||'y'+(i+1));
 if(p.style.fit_line)slots.push('fit_line');
 rememberLook();
 const next=copyValue(overrides);
 for(const id of slots){
  const pen=next[id]||{};
  if(black)pen.color='#000000';else delete pen.color;
  if(Object.keys(pen).length)next[id]=pen;else delete next[id]
 }
 if(!black){style='talk';refStyle=null;refName=''}
 overrides=next;inherited='';
 announce(black?'已将各支点线与误差棒改用黑色，保留其余微调。':'已切到汇报基准，移除手动颜色覆盖。');
 update(0)
}
function goalTrack(c,p=null){
 if(!st?.source||$('work').hidden)return;
 const goal=userGoal,box=$('brief'),text=$('briefText'),fix=$('repairGoal');
 const check=p?.requirement_check;
 const tasks=goalTodo(c),groups=$('briefSteps');groups.replaceChildren();
 const canPair=pairAvailable(c);
 const pendingPair=canPair&&(goal?.errors==='dual'||unfinishedWidths&&goal?.errors!=='none')&&!c.error_columns;
 $('pairLaunch').hidden=!canPair||!!anchor||goal?.errors==='none';
 $('pairLaunch').textContent=c.error_columns?'逐组核对半宽':'核对双组误差棒';
 $('onlyResponse').hidden=!!anchor||!canPair||!!c.error_columns||goal?.errors==='dual'||unfinishedWidths||!!p;
 $('editGoal').disabled=!!anchor||mappingWait;
 $('editGoal').textContent=goal?'调整要求':'设置要求';
 box.dataset.tone=tasks.length||check&&!check.matched?'hold':'';
 const status=tasks.length?'还有 '+tasks.length+' 项待补':!p?'核对中':
  check&&!check.matched?'仅可试排 · 请核对差异':
  goal?.opju&&!st.native?'仅可存计划 · 工程待生成':goal?'选择与要求相符':'未限定用途';
 set('briefTitle',goal?'本次要求':p?.errors?'已核对双组误差棒':canPair?'两组响应可选误差棒':'本次作图');
 set('briefStatus',status);
 const now=p?((p.errors?'双组误差棒':p.error?'已含误差棒':p.traces?p.traces.length+' 条轨迹':'无误差棒')+
  ' · '+layoutName(p.delivery.page)+' · '+formatName(fromFormats(p.delivery.formats))):'';
 let summary=goalDescription(goal);
 if(borrowOnly&&!summary)summary='只借外观，未从样图带入误差或拟合';
 if(unfinishedWidths&&goal?.errors!=='dual'&&goal?.errors!=='none')summary=['双组半宽待核',summary].filter(Boolean).join(' · ');
 if(!summary)summary=p?.errors?'请对照原行和每组的来源、定义。':canPair?'原表有独立半宽列。采用误差棒前请逐组核对。':'图幅、格式、用色与工程可单独指定。';
 text.textContent=summary+(now?'　当前　'+now:'')+(pendingPair?'　已有两组候选，核对原表、重合和端点后再采用。':'');
 if(check&&!check.matched){
  const info=element('strong',goalDiffText(check,p));groups.append(info)
 }
 if(tasks.length&&!pendingPair){
  for(const [caption,section,id] of tasks){
   const button=element('button','补 '+caption);button.type='button';
   button.onclick=()=>{
    if(busy||anchor)return;
    showPanel(section);const target=$(id);
    if(!target?.getClientRects().length){openGoals();return}
    target.scrollIntoView({block:'center'});target.focus({preventScroll:true})
   };
   groups.append(button)
  }
 }
 fix.hidden=true;fix.onclick=null;
 const fields=check?.differences.map(d=>d.field)||[];
 if(!anchor&&fields.includes('black')){
  fix.hidden=false;fix.textContent=goal.black?'全部改为黑色':'改用彩色画笔';
  fix.onclick=()=>{if(!busy&&plan===p)goalColor(p,goal.black)}
 }else if(!anchor&&fields.some(k=>k==='page'||k==='formats')){
  fix.hidden=false;fix.textContent='按要求恢复图幅与格式';
  fix.onclick=()=>{
   if(busy||plan!==p)return;
   rememberLook();if(goal.page)$('pageWidth').value=goal.page;
   if(goal.formats)formats=fromFormats(goal.formats);
   update(0)
  }
 }
}
function auditPartial(c,seq,delay){
 const current=st.session;
 const next=async()=>{
  if(busy||seq!==sequence||current!==st?.session)return;
  const req={session:current,choice:c};
  try{
   if(st.browser_import)req.browser_sha256=await originalDigest();
   if(seq!==sequence||busy)return;
   await api('check-widths',req)
  }catch(e){
   if(busy||seq!==sequence||current!==st?.session)return;
   if(e.diagnostics?.length)scientificIssues(e.diagnostics);
   else problem(e.message);
   set('briefStatus','请先核对已填的半宽资料')
  }
 };
 timer=setTimeout(()=>{
  pictureQueue=pictureQueue.then(next,next)
 },Math.max(0,delay))
}
function conflictNotice(c){
 if(!st?.source)return;
 goalTrack(c);
 const text=pairAvailable(c)&&userGoal?.errors==='dual'&&!c.error_columns?'已有两组候选':
  goalTodo(c).length?'待补齐 · 可以另存草稿':'等待核对 · 尚不可提交';
 set('briefStatus',text)
}
function openGoals(){
 if(busy||anchor||mappingWait)return;
 const g=userGoal||{};
 $('wantShape').value='';$('wantColor').value=g.black===undefined?'':g.black?'black':'color';
 $('wantPage').value=g.page||'';$('wantFiles').value=g.formats?fromFormats(g.formats):'';
 $('wantProject').checked=!!g.opju;
 $('wantNext').value=g.next_edition||'';
 set('priorGoal',g.origin?(requestBadge(g)+'　'+(goalDescription(g)||'只借样图外观')):'此处只记录必须满足的条件。没有指定的部分可自由比较。');
 set('wantProjectNote',st.native?'实际绘图时仍需另行确认。':'离线模式可存计划，不能生成工程。可在支持 Origin 的电脑取回。');
 set('wantNextNote',once?'本次为单任务模式。第二份需从非单任务入口重新核实。':'每版分别确认、另建目录。关闭第二版不会撤销第一版。');
 $('clearGoal').hidden=unfinishedWidths||!g.origin&&!goalDescription(g);$('clearGoal').textContent='解除全部要求';
 set('goalWarning',unfinishedWidths?'已有两组半宽待核。仅修改颜色或文件格式会保留半宽，若不要误差请明确改为两个响应、只画原始散点。':'');
 $('goalDialog').showModal()
}
$('editGoal').onclick=openGoals;
$('cancelGoal').onclick=()=>$('goalDialog').close();
$('clearGoal').onclick=()=>{
 if($('clearGoal').dataset.armed!=='yes'){
  $('clearGoal').dataset.armed='yes';$('clearGoal').textContent='确认解除全部要求';
  set('goalWarning','只取消要求，不会清空已填数据、方法或半宽。');return
 }
 delete $('clearGoal').dataset.armed;reviseGoal({});
 $('goalDialog').close();update(0)
};
$('goalDialog').onclose=()=>{delete $('clearGoal').dataset.armed};
function assignShape(target,selection){
 for(const key of ['structure','errors','kind','connect','series'])delete target[key];
 if(selection==='partitioned')Object.assign(target,{structure:'partitioned',kind:'scatter',connect:false});
 if(selection==='dual'||selection==='raw')Object.assign(target,{
  structure:'shared',series:2,kind:'scatter',connect:false,errors:selection==='dual'?'dual':'none'})
}
function setDesiredPage(g){
 if(g.page)$('pageWidth').value=g.page;
 if(g.formats)formats=fromFormats(g.formats)
}
$('applyGoal').onclick=()=>{
 if(busy||anchor)return;
 const record=goalCopy(userGoal),shape=$('wantShape').value,previous=userGoal;
 if(unfinishedWidths&&shape&&shape!=='raw'&&shape!=='dual'){
  set('goalWarning','两组半宽仍待核对。请先补齐，或明确改为只画两个原始响应。');return
 }
 if(shape)assignShape(record,shape);
 const page=$('wantPage').value,files=$('wantFiles').value;
 if(page==='85mm'&&files==='png'){
  set('goalWarning','85 mm 单栏需要 PDF。请一并选择 PDF，或更换图幅。');return
 }
 const next=$('wantNext').value;
 if((next==='talk'&&page==='16:9'&&files==='png')||(next==='paper'&&page==='85mm'&&files==='pdf')){
  set('goalWarning','第一版已经是这一规格。请只保留一版，或另选不同的第二版。');return
 }
 for(const k of ['page','formats','opju','next_edition','black'])delete record[k];
 if(page)record.page=page;
 if(files)record.formats=files==='both'?['png','pdf']:[files];
 if($('wantProject').checked)record.opju=true;
 if(next)record.next_edition=next;
 if($('wantColor').value)record.black=$('wantColor').value==='black';
 if(!goalDescription(record)&&!previous){set('goalWarning','当前没有指定必须满足的条件。可返回自由选图。');return}
 reviseGoal(record);$('goalDialog').close();
 setDesiredPage(record);
 if(shape==='raw'){
  unfinishedWidths=false;
  const c=choose();
  if(pairAvailable(c))return takeResponses(c,false);
  if(!jobMode()&&!studyMode()&&!hasScreen())resetWidths();
  chooseKind('scatter')
 }
 if(shape==='partitioned')chooseKind('scatter');
 if(shape==='dual'||record.errors==='dual')guideVisible(false);
 update(0)
};
function briefApproval(p,show){
 if(p.requirements){
  show.push(['本版要求',goalDescription(p.requirements,p.requirements.previous)||'已解除原要求']);
  if(p.requirements.previous&&goalDescription(p.requirements.previous,p.requirements)!==goalDescription(p.requirements,p.requirements.previous)){
   if(p.requirement_changes)show.push(['已调整',p.requirement_changes]);
   show.push(['调整前',goalDescription(p.requirements.previous,p.requirements)||'未限定图件规格'])
  }
  if(p.requirements.next_edition)show.push(['另一版','首版完成后另行核对并确认，本次只生成当前版。'])
 }
 if(p.width_additions?.length)show.push(['补齐草稿',widthAdditionsText(p.width_additions)])
}
function widthAdditionsText(changes){
 const names={header:'半宽列',source:'来源',definition:'定义'};
 return changes.map(c=>'第 '+c.slot+' 组'+c.fields.map(f=>names[f]).join('和')).join('，')
}
function goalReceipt(r,submitted){
 const box=$('receiptGoal');box.hidden=true;box.replaceChildren();
 if(r.status!=='done'||submitted?.plan_id!==r.plan_id||!submitted.requirements&&!r.width_additions?.length)return;
 const g=submitted.requirements||{};
 const native=r.action==='native'&&r.native_execution==='FINISHED';
 box.append(element('strong','本次要求　'+(goalDescription(g,g.previous)||'未限定图件规格')));
 if(g.previous){
  const older=goalDescription(g.previous,g),now=goalDescription(g,g.previous);
  if(older!==now){
   if(r.requirement_changes)box.append(element('p','已调整　'+r.requirement_changes));
   box.append(element('p','调整前　'+(older||'未限定图件规格')))
  }
 }
 if(r.width_additions?.length){
  box.append(element('p','补齐草稿　'+widthAdditionsText(r.width_additions)+'。逐组原文及端点见下方明细。'))
 }
 if(submitted.style){
  const pens=submitted.style.series||[submitted.style];
  const detail=pens.map((p,i)=>(submitted.legend?.[i]?.label||'第 '+(i+1)+' 组')+' '+p.color);
  if(submitted.style.fit_line)detail.push('拟合线 '+submitted.style.fit_line.color);
  box.append(element('p','生效颜色　'+detail.join('　·　')))
 }
 box.append(element('p',native?'工程已生成，图件仍需目检。':g.opju?'仍需生成 OPJU。已存选择供继续，未运行 Origin。':'只保存了计划，没有生成工程或图件。'));
 box.hidden=false
}
function rememberExchange(c,stacks){
 if(!c.error_columns||!plan||anchor)return;
 pairSwap=stacks||{before:[...historyBefore,{swap:true}].slice(-35),after:[]}
}
function applyExchangeHistory(){
 if(!pairSwap)return;
 historyBefore=pairSwap.before;historyAfter=pairSwap.after;pairSwap=null;lastEdit=''
}
function travelExchange(from,to){
 if(!from.at(-1)?.swap)return false;
 if(!plan||anchor||!choose().error_columns)return true;
 const undo=from===historyBefore,rest=from.slice(0,-1),pile=[...to,{swap:true}];
 exchangeSeries(0,{before:undo?rest:pile,after:undo?pile:rest});
 announce(undo?'已撤销整组调换。请复核原列和半宽。':'已重做整组调换。请复核原列和半宽。');
 return true
}
