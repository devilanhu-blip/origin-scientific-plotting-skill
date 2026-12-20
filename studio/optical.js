/* The browser shows confirmed source tokens and server-computed A; it never creates a data series. */
const isCalibration=()=>['calibration','inverse'].includes($('analysis').value);
const lightMode=()=>jobMode()||isCalibration();
const inputIsT=h=>/(透[光过射][比率]|透[过射]比|transmittance|^%?T(?:%|[\s\[(（]|$))/i.test(h||'');
function opticalLabel(v){
 return v.input==='percent'?'百分数 ÷ 100 → T　·　A = −log₁₀(T)':'比例 T　·　A = −log₁₀(T)'
}
function clearLightReview(all=false){
 for(const id of (all?['savedLight','lightReview']:['lightReview'])){
  $(id).replaceChildren();$(id).hidden=true
 }
}
function resetOptical(){
 for(const id of ['opticalMode','lightBlank','lightReference','lightReason'])$(id).value='';
 $('lightConfirmed').checked=false;$('lightNotice').hidden=true;$('lightChecks').hidden=true;clearLightReview()
}
function restoreOptical(value){
 resetOptical();
 if(!value)return;
 $('opticalMode').value=value.input||'pending';
 $('lightReference').value=value.reference||'';
 $('lightReason').value=value.reason||'';
 $('lightBlank').value=value.blank||'';
 if(inverseMode()&&value.blank&&!$('inverseBlank').value)$('inverseBlank').value=value.blank;
 $('lightConfirmed').checked=value.confirmed===true;
 if(!jobMode()&&value.source_axis)$('y_unit').value=value.source_axis.unit;
 syncOptical()
}
function syncOptical(){
 clearLightReview();
 const active=lightMode(),holder=$(jobMode()?'jobLight':'fitLight'),panel=$('lightPanel');
 if(panel.parentElement!==holder)holder.append(panel);
 const mode=$('opticalMode').value,on=active&&!!mode;
 panel.hidden=!active;
 $('lightFields').hidden=!on;
 $('lightBlankBox').hidden=inverseMode();
 $('sameBlank').hidden=$('scaleEvidence').hidden=!inverseMode();
 const list=$('jobBaseline').options;
 list[0].textContent=on?'仅换算吸光度 A':'仅原始吸光度 A';
 list[1].textContent=on?'换算 A 与校正 ΔA 两张图':'原始 A 与校正 ΔA 两张图';
 for(const b of $('jobSwitch').children)if(b.dataset.metric==='raw')b.textContent=on?'换算 A':'原始 A';
 set('lightHint',on?'确认透光率单位和参比。原表不会被改写。已有 A 不应再次转换。':
  '已有吸光度 A 时请保留不换算。仅当原表为透光率时才选择转换。');
 set('lightFormula',mode==='percent'?'0 < 原值 ≤ 100。先除以 100 得 T，再算 A = −log₁₀(T)。':
                     mode==='fraction'?'0 < T ≤ 1。直接算 A = −log₁₀(T)，不再除以 100。':'请先核实输入的物理量。')
}
function addOpticalChoice(c){
 const mode=$('opticalMode').value;
 if(!lightMode()||!mode)return c;
 c.optical={reference:$('lightReference').value,reason:$('lightReason').value,
    blank:inverseMode()?$('inverseBlank').value:$('lightBlank').value,confirmed:$('lightConfirmed').checked};
 if(mode!=='pending')c.optical.input=mode;
 return c
}
function opticalIssue(c){
 const v=c.optical;
 if(!v.input)return '请先核实本表是比例 T 还是百分透光率。';
 const source=c.job?c.job.reading.absorbance:c.y;
 if(!source)return '请在数据列选择透光率原列。';
 const unit=lookup(source)?.unit;
 if(unit==='%'&&v.input==='fraction'||unit==='1'&&v.input==='percent')
  return '「'+source+'」与输入尺度冲突。请核对比例和百分数，不能仅更改单位标注。';
 if(!v.reference.trim())return '请按实验记录填写实际参比。';
 if(!v.blank)return inverseMode()?'请在下方反算设置确认统一的空白处理。':'请按测量方法确认空白处理。';
 if(!v.reason.trim())return '请说明为什么能把所选读数换算为吸光度。';
 if(!v.confirmed)return '还需核实原列是未换算的透光率，参比基准一致。';
 return ''
}
function guideLightChecks(c,header){
 const panel=$('lightChecks');
 panel.replaceChildren();panel.hidden=true;
 if(!c.optical)return;
 const modes={'%':'percent','1':'fraction'},unit=lookup(header)?.unit;
 const entries=[['lightConfirmed','同一参比和原始量']];
 if(c.inverse)entries.push(['inverseIndependent','独立性'],['inverseEqual','同方差']);
 if(c.job?.baseline==='endpoints')entries.push(['jobApproval','两组各自的端点']);
 const pending=entries.filter(([id])=>!$(id).checked);
 const mismatch=!!modes[unit]&&c.optical.input&&c.optical.input!==modes[unit];
 if(!pending.length&&!mismatch)return;
 panel.hidden=false;
 panel.append(part('span','还需确认 '+pending.length+' 项'));
 const action=part('button',mismatch?(unit==='%'?'改用百分透光率':'改用比例透光率'):'定位到'+pending[0][1],'link');
 action.type='button';
 action.onclick=()=>{
  if(busy)return;
  if(mismatch){
   const input=$('opticalMode');
   input.value=modes[unit];
   input.dispatchEvent(new Event('change',{bubbles:true}));
   input.focus();return
  }
  const field=$(pending[0][0]);
  field.scrollIntoView({block:'center'});field.focus({preventScroll:true})
 };
 panel.append(action)
}
function lightFeedback(c){
 const el=$('lightNotice'),header=c.job?c.job.reading?.absorbance:c.y;
 el.replaceChildren();el.hidden=true;
 guideLightChecks(c,header);
 if(!st?.source||!c.optical&&(!inputIsT(header)||Array.isArray(header)))return;
 const v=c.optical;
 const title=v?(v.input?opticalLabel(v):'光学换算 · 待确认尺度'):'透光率原列 · 未换算';
 const detail=v?opticalIssue(c)||'原值保留。核验后可在下方逐个查看原格、T 和 A。':
  '本次仍按原始读数理解。校准或连续变化法若要求使用 A，须明确选择换算方式。';
 el.append(part('strong',title),part('span',detail));
 if(!studyMode()&&!grouped()&&!paired()&&(jobMode()||isCalibration()||!hasScreen()&&seriesCount===1)){
  const b=part('button',v?'核对换算设置':'选择分析与换算','link');
  b.onclick=()=>{
   if(busy)return;
   showPanel('analysis');
   const focus=lightMode()?$('opticalMode'):$('analysis');
   focus.scrollIntoView({block:'center'});focus.focus({preventScroll:true})
  };
  el.append(b)
 }
 el.hidden=false
}
function revokeOptical(){
 if(!$('opticalMode').value)return;
 $('lightConfirmed').checked=false
}
function editOptical(ev){
 if(ev.target.id!=='lightConfirmed'){
  $('lightConfirmed').checked=false;
  if(inverseMode())reconsiderInverse();
  if(jobMode())clearJobProof()
 }
 update(ev.target.tagName==='SELECT'||ev.target.type==='checkbox'?0:140)
}
for(const id of ['opticalMode','lightBlank','lightConfirmed'])$(id).onchange=editOptical;
for(const id of ['lightReference','lightReason'])$(id).oninput=editOptical;
for(const id of ['inverseBlank','roleColumn','fitScope','dataKind','x','jobBaseline','fraction','recipeSheet']){
 $(id).addEventListener('change',revokeOptical,true)
}
for(const id of ['fitReason','inverseReason','jobReason','standardValue','recipeArea','x_unit','y_unit']){
 $(id).addEventListener('input',revokeOptical,true)
}
for(const node of [$('yFields'),$('readingColumns'),$('recipeColumns')]){
 node.addEventListener('change',revokeOptical,true)
}
function opticalLocation(key){
 return ({'optical.input':'透光率尺度','optical.confirmed':'同一基准确认','optical.blank':'空白处理',
  'optical.reference':'实际参比','optical.reason':'透光率换算依据','job.reason':'端点校正依据',
  'fit_reason':'线性拟合依据','inverse.reason':'反算依据','optical':'光学响应'})[key]||key
}
function opticalDiagnostic(d){
 const text=String(d.location||'');
 const hit=text.match(/row\[(\d+)\]/)||text.match(/![A-Z]+(\d+)/);
 const field=d.field||(text.startsWith('optical')||['fit_reason','job.reason','inverse.reason'].includes(text)
    ?text:'optical.input');
 return {...d,location:opticalLocation(text),source_rows:d.source_rows||(hit?[Number(hit[1])]:[]),field,
    consequence:d.consequence||'本次未生成可提交的光学分析。',
    recovery:d.recovery||'核实原列、参比和计算方法。请勿通过删改原始实验说明规避核对。'}
}
function reviewOptical(show,p){
 const v=p.optical;
 show.splice(2,0,['换算原列',v.source_axis.header+' · '+(v.source_axis.header_cell||'第 '+v.source_axis.column+' 列')],
   ['换算顺序',opticalLabel(v)+'。不会自动再扣空白。'],['参比',v.reference],['换算依据',v.reason]);
 if(p.inverse)show.push(['反算响应','换算后的 A。按 A 尺度核验独立性与同方差。'])
}
function savedOpticalHighs(p){
 const rows=new Map(p.job_rows.map(row=>[row.source_row,row]));
 const panel=part('section','','lightPeaks'),metrics=[['换算 A','y']];
 if(p.job.baseline==='endpoints')metrics.push(['校正 ΔA','corrected']);
 const direction=p.job.fraction==='ligand'?'配体':'金属';
 panel.setAttribute('aria-label','两组观测最高点');
 panel.append(part('p','分组观测最高点 · x 为'+direction+'物质的量分数。并列样号全部列出。'));
 for(const group of p.job.group_details){
  const block=part('div',''),title=part('b','原组别　');title.append(part('bdi',group.group));block.append(title);
  for(const [label,key] of metrics){
   const selected=group[key+'_max_rows'];
   const name=label+' 最高'+(selected.length>1?'（并列）':'');
   const full=rows.get(selected[0])[key];
   const heading=part('p','');heading.append(part('strong',name),'　'+String(full));
   const list=part('ul','');
   for(const n of selected){
    const r=rows.get(n),item=part('li','样号 ');
    item.append(part('bdi',r.sample),'　x = '+r.x+'　读数行 '+n+' ↔ 配方行 '+r.recipe_row);
    list.append(item)
   }
   block.append(heading,list)
  }
  panel.append(block)
 }
 return panel
}
function conversionTable(p,root,saved){
 const v=p.optical,rows=v.records,percent=v.input==='percent',job=!!p.job;
 const inner=part('details','','conversionTable'),caption=part('summary',saved?'查看本次保存的换算明细':'核对全部 '+rows.length+' 条透光率与吸光度');
 const scope=part('div','','lightMetrics');
 const suffix=percent?'%':'';
 const first=rows[0],num=x=>String(Number(x.toPrecision(11)));
 const before=part('span',first.raw_text+suffix),middle=part('span','T = '+num(first.fraction));
 const derived=part('strong','A = '+num(first.absorbance));
 scope.append(part('small',first.sheet?first.sheet+'!'+first.cell:'原行 '+first.source_row+' · 列 '+first.column),before,part('i','→'),middle,part('i','→'),derived);
 root.append(scope);inner.append(caption,part('p',opticalLabel(v)+'。参比　'+v.reference),
   part('p',(v.blank==='none'?'方法无需额外扣数。':'已在上游统一处理。')+'本次不再扣空白。'+
      (p.inverse?'所有拟合、反算与质控均在吸光度尺度上。':job?'换算先于任何端点校正。':'只有标准 A 进拟合。')),
   part('p','方法　'+v.reason));
 const paired=job&&saved?new Map(p.job_rows.map(r=>[r.source_row,r])):null;
 const corrected=paired&&p.job.baseline==='endpoints';
 if(paired)inner.append(savedOpticalHighs(p));
 const table=part('table',''),scroller=part('div','','sheet');
 scroller.tabIndex=0;
 scroller.setAttribute('role','region');
 scroller.setAttribute('aria-label','查看全部列，表格可左右滚动');
 inner.append(part('p','表格可左右滚动，左列始终显示原位置。','dim'));
 table.setAttribute('aria-label',saved?'已保存透光率与吸光度':'透光率与吸光度逐行表');
 const header=part('tr','');
 for(const k of ['原位置',job?'组别 / 样号':'角色 / 样号',percent?'百分数原值':'比例原值','T','换算 A',job?'配方行':'用途'])header.append(part('th',k));
 if(paired)header.append(part('th','分数 x'));
 if(corrected)header.append(part('th','基线 A₀'),part('th','校正 ΔA'));
 table.append(header);
 for(const row of rows){
  const tr=part('tr',''),td=part('td','');
  const cell=row.sheet?row.sheet+'!'+row.cell:'原行 '+row.source_row+' · 列 '+row.column;
  if(saved)td.textContent=cell;
  else{
   const b=part('button',cell,'link');b.type='button';
   b.setAttribute('aria-label','换算读数 '+cell);
   b.onclick=()=>{
    const index=st.source.record_lines.indexOf(row.source_row);
    if(index>=0)viewSourcePage(Math.floor(index/40)+1,row.source_row)
   };td.append(b)
  }
  tr.append(td);
  const id=(job?row.group:row.role||'标准')+(row.id!=null?' / '+row.id:'');
  for(const x of [id,row.raw_text,num(row.fraction),num(row.absorbance),job?String(row.recipe_row):row.included?'入模':'不入模'])tr.append(part('td',x));
  if(paired){
   const r=paired.get(row.source_row);
   for(const val of corrected?[r.x,r.baseline,r.corrected]:[r.x]){
    const entry=part('td',num(val));entry.title=String(val);tr.append(entry)
   }
  }
  tr.cells[3].title=String(row.fraction);tr.cells[4].title=String(row.absorbance);
  table.append(tr)
 }
 scroller.append(table);inner.append(scroller,part('p','原值按录入文字保留。显示的 T 和 A 为简写，完整计算值可在本机结果索引核对。','dim'));
 root.append(inner);root.hidden=false
}
function showOptical(p){
 if(p.optical)conversionTable(p,$('lightReview'),false)
}
function savedOptical(receipt,p){
 const root=$('savedLight');
 if(!p?.optical||receipt.status!=='done'||receipt.plan_id!==p.plan_id)return;
 root.replaceChildren(part('p',receipt.action==='native'?'换算报告 optical.txt 与 optical.json 是生成时快照。编辑工作表后请重算并复核。':'离线换算记录。没有绘制工程或正式图件。'));
 conversionTable(p,root,true)
}
Object.assign(actionNames,{'optical.input':'透光率尺度','optical.blank':'换算空白状态','optical.reference':'实际参比',
 'optical.reason':'换算依据','optical.confirmed':'同一基准确认'});
