/* Explicit inverse calibration. No inferred sample roles, statistical assumptions or dilution. */
const inverseMode=()=>$('analysis').value==='inverse';
const intervalLabels={in_range:'范围内',below_range:'低于下限',above_range:'高于上限'};
const blankNames={none:'方法无需扣空白',already_corrected:'全表已在上游统一扣空白'};
function inverseNumber(text){
 const s=String(text).trim();
 if(!/^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(s))return null;
 const n=Number(s);
 if(!Number.isFinite(n)||n===0&&/[1-9]/.test(s.split(/e/i)[0]))return null;
 // Reject digits that would silently change when the form is sent. This is
 // value comparison, not display rounding, and never applies to sample IDs.
 const decimal=value=>{
  const [m,p='0']=value.toLowerCase().split('e');
  const [a,b='']=m.replace(/^[+-]/,'').split('.');
  const raw=(a+b).replace(/^0+/,'');
  if(!raw)return '0';
  const digits=raw.replace(/0+$/,'');
  return (m.startsWith('-')?'-':'')+digits+'e'+(Number(p)-b.length+raw.length-digits.length)
 };
 if(decimal(s)!==decimal(String(n)))return null;
 return n
}
function inverseSummary(v){
 const inside=v.unknowns.filter(r=>r.status==='in_range').length;
 return {inside,held:v.unknowns.length-inside,uncertain:v.uncertainty_status!=='estimated'}
}
function nearPrintedEdge(v){
 return v.unknowns.some(r=>r.status!=='in_range'&&
     v.y_range.some(y=>inverseDisplay(r.y)===inverseDisplay(y)))
}
function inverseLocation(text){
 const names={id_column:'样号列',unknown_value:'未知样的原文',blank:'空白处理',blank_value:'空白角色',
  x_range:'测液范围',min_abs_slope:'最小绝对斜率',dilution:'统一稀释倍数',dilution_column:'稀释倍数列',
  qc_value:'质控角色',qc_tolerance:'质控允许偏差',reason:'反算依据',independent:'独立性',homoscedastic:'同方差'};
 return String(text||'').replace(/(![A-Z]+\d+)\s+row\[\d+\]\.column\[\d+\]/g,'$1')
  .replace(/inverse\.(\w+)/g,(_,key)=>names[key]||'反算设置')
  .replace(/^inverse$/,'反算设置').replace(/row\[(\d+)\]\.column\[(\d+)\]/g,(_,r,c)=>
    isWorkbook()&&st.source.column_letters[Number(c)-1]?st.source.sheet+'!'+st.source.column_letters[Number(c)-1]+r:
    '原行 '+r+' · 第 '+c+' 列')
}
function inverseDiagnostic(d){
 if(!d||d.recovery)return d;
 const code=d.code||'',loc=String(d.location||'');
 const origin=loc.match(/row\[(\d+)\]/)||loc.match(/![A-Z]+(\d+)(?:\s|$)/);
 const fields={INVERSE_QC:'inverse.qc_tolerance',INVERSE_DUPLICATE:'inverse.id_column',INVERSE_ID:'inverse.id_column',
  INVERSE_ROLE:'role_column',INVERSE_DILUTION:'inverse.dilution_column',INVERSE_BLANK:'inverse.blank',
  INVERSE_CONDITION:'inverse.reason',INVERSE_UNIT:'x',INVERSE_KNOWN_X:'x'};
 const recovery=code==='INVERSE_QC'?'先检查质控响应、已知浓度和方法允许的偏差。质控通过后再反算。':
   code==='INVERSE_DILUTION'?'请按原始记录核实每份未知样的稀释倍数。':
   code==='INVERSE_CONDITION'?'请逐行核对本批样品、标准和质控的测量条件。':
   '请核对输入原文与方法。全部条件通过后才显示反算结果。';
 return {...d,location:inverseLocation(loc),field:fields[code]||d.field||loc,
    source_rows:d.source_rows|| (origin?[Number(origin[1])]:[]),recovery}
}
function inverseDisplay(number){
 return number===null?'—':Number(number.toPrecision(10)).toString()
}
function responseUnit(v){
 return v.y_unit==='1'?'（无量纲）':' '+v.y_unit
}
function inverseNote(v){
 const {inside,held,uncertain}=inverseSummary(v);
 return inside+' 份范围内 · '+held+' 份超限，仅标方向。'+(uncertain?'残差接近零，u 不可估。':'u 为一阶标准不确定度。')
}
const inverseFields={id_column:'inverseId',unknown_value:'inverseUnknown',blank:'inverseBlank',blank_value:'inverseBlankValue',
 qc_value:'inverseQc',qc_tolerance:'inverseTolerance',min_abs_slope:'inverseSlope',dilution:'inverseFactor',
 dilution_column:'inverseCol',reason:'inverseReason'};
function resetInverse(){
 for(const id of [...Object.values(inverseFields),'inverseDSource','inverseLow','inverseHigh'])$(id).value='';
 $('inverseIndependent').checked=$('inverseEqual').checked=false;
 $('inverseChange').hidden=true;$('inverseResult').hidden=true;$('inverseDetails').open=false
 $('toInverse').hidden=true
}
function restoreInverse(v){
 $('analysis').value='inverse';$('fitScope').value='role';
 for(const [k,id] of Object.entries(inverseFields))$(id).value=v[k]??'';
 $('inverseDSource').value=v.dilution_column?'column':v.dilution!==undefined?'common':'';
 $('inverseLow').value=v.x_range?.[0]??'';$('inverseHigh').value=v.x_range?.[1]??'';
 $('inverseIndependent').checked=v.independent===true;
 $('inverseEqual').checked=v.homoscedastic===true
}
function syncInverse(){
 const yes=inverseMode();
 $('inverseFields').hidden=!yes;$('inverseResult').hidden=true;
 $('toInverse').hidden=true;
 if(!yes)return;
 $('fitScope').value='role';
 $('inverseFactorBox').hidden=$('inverseDSource').value!=='common';
 $('inverseColBox').hidden=$('inverseDSource').value!=='column';
 $('inverseToleranceBox').hidden=!$('inverseQc').value;
 set('fitHintText','只对标准点作无权、自由截距拟合。未知样、空白与质控均不入模。');
 set('inverseUnits','测液上下限与质控偏差按 X 单位 '+($('x_unit').value||'（待核对）')+' 填写，须在标准跨度内。')
}
function collectInverse(){
 const v={id_column:$('inverseId').value,unknown_value:$('inverseUnknown').value,blank:$('inverseBlank').value,
   x_range:[$('inverseLow'),$('inverseHigh')].map(input=>inverseNumber(input.value)),
   min_abs_slope:inverseNumber($('inverseSlope').value),independent:$('inverseIndependent').checked,
   homoscedastic:$('inverseEqual').checked,reason:$('inverseReason').value};
 if($('inverseBlankValue').value)v.blank_value=$('inverseBlankValue').value;
 if($('inverseQc').value){v.qc_value=$('inverseQc').value;v.qc_tolerance=inverseNumber($('inverseTolerance').value)}
 if($('inverseDSource').value==='column')v.dilution_column=$('inverseCol').value;
 if($('inverseDSource').value==='common')v.dilution=inverseNumber($('inverseFactor').value);
 return v
}
function inverseIssue(v){
 if(!v.id_column||!v.unknown_value.trim())return '请选择样号列并填写代表未知样的原文。';
 if(!v.blank)return '请核对空白处理方式。原表中的空白不会再次扣除。';
 if(!v.x_range.every(Number.isFinite)||v.x_range[0]<0||v.x_range[1]<=v.x_range[0])return '请填写测液的有效浓度下限和上限。须非负，且下限小于上限。不会自动舍入无法保留的有效数字。';
 if(!(v.min_abs_slope>0))return '请按实验方法填写最小绝对斜率。不能用 R² 代替。';
 if(!v.dilution_column&&!(v.dilution>=1))return '请选择逐样稀释倍数列，或填写统一倍数。未稀释填 1。';
 if(v.qc_value&&(!Number.isFinite(v.qc_tolerance)||v.qc_tolerance<0))return '请按 X 的单位填写质控允许的绝对偏差。';
 if(!v.reason?.trim())return '请提供反算、空白与稀释条件的实验依据。';
 if(!v.independent||!v.homoscedastic)return '请核实单次独立响应与同方差假设。若方法不适用，可选仅拟合标准曲线。';
 return ''
}
function reconsiderInverse(resetAxes=false){
 if(!inverseMode())return;
 const prior=$('inverseEqual').checked||$('inverseIndependent').checked;
 $('inverseIndependent').checked=$('inverseEqual').checked=false;
 if(resetAxes){
  for(const id of ['inverseLow','inverseHigh','inverseSlope','inverseTolerance','fitReason','inverseReason'])$(id).value=''
 }
 if(prior||resetAxes){
  $('inverseChange').hidden=false;
  set('inverseChange',resetAxes?'列或单位已变化，请重新填写范围、判据和方法依据。':'来源或方法有变化，请重新核对独立性和同方差。')
 }
}
for(const id of ['roleColumn','standardValue','fitReason','inverseDSource','inverseLow','inverseHigh',...Object.values(inverseFields)]){
 const control=$(id);
 const event=control.tagName==='SELECT'?'change':'input';
 control.addEventListener(event,()=>{
   if(!inverseMode())return;
   reconsiderInverse();
   if(id==='inverseDSource')$('inverseCol').value=$('inverseFactor').value='';
   if(id==='inverseQc'&&!control.value)$('inverseTolerance').value='';
   if(!['roleColumn','standardValue','fitReason'].includes(id))update(event==='input'?140:0)
 },true)
}
for(const id of ['inverseIndependent','inverseEqual'])$(id).onchange=()=>{
 if($('inverseIndependent').checked&&$('inverseEqual').checked)$('inverseChange').hidden=true;
 update(0)
};
function inverseRows(v,qc){
 const fmt=inverseDisplay;
 return (qc?v.qc:v.unknowns).map(row=>{
  const shared=[row.id||'（无样号）',String(row.source_row),fmt(row.raw_y)];
  if(qc)return [...shared,fmt(row.x),fmt(row.x_measured),fmt(row.abs_error),'通过'];
  const u=val=>row.uncertainty_status==='not_estimable'?'不可估':fmt(val);
  return [...shared,fmt(row.dilution),fmt(row.x_measured),u(row.u_measured),fmt(row.x_original),u(row.u_original),intervalLabels[row.status]]
 })
}
function inverseTable(container,p,qc,saved=false){
 const v=p.inverse,rows=inverseRows(v,qc);
 const titles=['样号','原行',p.optical?'吸光度 A':v.y_unit==='1'?'响应':'响应 / '+v.y_unit,...(qc?['已知 X','回算 X','绝对偏差','质控']:
              ['稀释倍数','测液 X','测液 u','原样浓度','原样 u','测液范围'])];
 const size=saved?Math.max(rows.length,1):12,pages=Math.ceil(rows.length/size);
 const nav=element('div','');nav.className='row';
 const prev=element('button','上一页'),next=element('button','下一页'),counter=element('span','');
 const box=element('div','');box.className='sheet';
 const table=element('table','');box.append(table);box.tabIndex=0;
 const what=qc?'质控':'未知样';
 table.setAttribute('aria-label',(saved?'已保存':'')+what+'逐行结果');
 nav.hidden=pages<=1;
 prev.setAttribute('aria-label',what+'上一页');next.setAttribute('aria-label',what+'下一页');
 counter.setAttribute('aria-live','polite');
 if(!saved){nav.append(prev,counter,next);container.append(nav)}
 container.append(box);
 function page(idx){
  counter.textContent=what+'　'+(idx+1)+' / '+pages;
  prev.disabled=idx===0;next.disabled=idx+1>=pages;
  prev.onclick=()=>page(idx-1);next.onclick=()=>page(idx+1);
  const head=element('tr','');table.replaceChildren(head);
  for(const name of titles){
   const th=element('th',name);th.scope='col';head.append(th)
  }
  for(const row of rows.slice(idx*size,idx*size+size)){
   const line=element('tr','');
   const id=element('td',groupText(row[0]));id.className='sourceId';line.append(id);
   const cell=element('td',''),link=element('button',row[1]);
   link.className='link';link.setAttribute('aria-label',what+'「'+groupText(row[0])+'」 原行 '+row[1]);
   link.onclick=()=>{
    if(p!==plan||busy)return;
    const i=st.source.record_lines.indexOf(Number(row[1]));
    if(i>=0)viewSourcePage(Math.floor(i/40)+1,Number(row[1]))
   };
   if(saved)cell.textContent=row[1];else cell.append(link);
   line.append(cell);
   for(const value of row.slice(2)){
    const td=element('td',value);
    if(['低于下限','高于上限','不可估'].includes(value))td.className='hold';
    line.append(td)
   }
   [...line.children].forEach((td,n)=>{td.dataset.title=titles[n]});
   table.append(line)
  }
  box.scrollTop=0;box.scrollLeft=0
 }
 if(rows.length)page(0)
}
function showInverse(p){
 const box=$('inverseResult'),v=p.inverse;
 box.hidden=!v;$('toInverse').hidden=!v;
 if(!v)return;
 const fmt=inverseDisplay,{inside,held,uncertain}=inverseSummary(v);
 const status=$('inverseCounts');status.replaceChildren();
 const chip=(text,warn=false)=>{const span=element('span',text);if(warn)span.className='hold';status.append(span)};
 chip('范围内 '+inside);if(held)chip('超限 '+held,true);
 if(uncertain)chip('u 不可估',true);
 chip(v.qc.length?'质控通过 '+v.qc.length:'无质控记录',!v.qc.length);
 const xu=v.x_unit,yu=responseUnit(v);
 set('inverseRange','测液 X　'+v.x_range.join(' – ')+' '+xu+'　·　拟合响应　'+v.y_range.map(fmt).join(' – ')+yu);
 set('inversePolicy','仅标准点入图。浓度与 u 均为 '+xu+'。原样浓度 = 测液 X × 稀释倍数。'+
   (held?'超限不外推。':'')+(uncertain?'残差接近零，无法可靠估计 u。':'u 仅计响应波动，非置信区间。')+
   (p.optical?'按原始透光率和拟合端点判定，含两端。':'')+
   (nearPrintedEdge(v)?'有超限读数与端点在显示精度下相同，不能用显示值重算。':'')+'点原行可查输入。');
 const grid=$('inverseGrid');grid.replaceChildren();inverseTable(grid,p,false);
 const checks=$('inverseControls');checks.replaceChildren();
 checks.append(element('p',blankNames[v.blank]+'。本次没有再扣除。'+
   (v.blank_row===null?'未指定空白行。':'保留空白原行 '+v.blank_row+'，响应 '+fmt(v.blank_y)+yu+'。')));
 if(v.qc.length){
  checks.append(element('p','按已知浓度核对，允许的绝对偏差 ≤ '+fmt(v.qc_tolerance)+' '+xu+'。'));
  inverseTable(checks,p,true)
 }else checks.append(element('p','本次未提供质控记录，未进行质控判定。'));
 const stats=$('inverseStats');stats.replaceChildren();
 stats.append(element('p','有效区间用于测液反算。标准点按角色原文筛选，拟合线覆盖全部入模标准。'));
 for(const text of ['每个未知样采用一次独立响应。测液 X = (响应 − 截距) / 斜率。',
       '标准数 n = '+v.n+'，残差自由度 '+v.df+'，残差标准差 '+fmt(v.sy)+yu+'。',
       '斜率绝对值须达到方法下限 '+fmt(v.min_abs_slope)+' '+v.slope_unit+'，并大于筛查值 '+fmt(v.slope_floor)+' '+v.slope_unit+'。',
       '测液 u = sᵧ / |斜率| × √(1 + 1/n + (X − 标准均值)² / Sxx)。原样 u 按稀释倍数折算。',v.reason,...v.limitations]){
   stats.append(element('p',text))
 }
}
function clearSavedInverse(){
 const box=$('savedInverse');box.open=false;box.hidden=true;$('savedInverseBody').replaceChildren()
}
function savedInverse(receipt,confirmed){
 if(!confirmed||receipt.status!=='done'||receipt.plan_id!==confirmed.plan_id)return;
 const v=confirmed.inverse,fmt=inverseDisplay,root=$('savedInverseBody'),box=$('savedInverse');
 const summary=receipt.action==='plan'?'离线计划计算值，未运行 Origin。':'原生工程生成时的确认值。';
 $('toInverse').hidden=true;
 $('inverseResult').hidden=true;
 set('savedInverseTitle','查看已保存的 '+v.unknowns.length+' 份未知样与质控结果');
 root.append(element('p',summary+' 可在本机 result.html 展开同样的逐样表。'),
     element('p','测液范围 '+v.x_range.join(' – ')+' '+v.x_unit+'。'+inverseNote(v)+
       '浓度及 u 均为 '+v.x_unit+'。表中原行为来源位置。'));
 inverseTable(root,confirmed,false,true);
 if(v.qc.length){
  root.append(element('p','质控 '+v.qc.length+' 份通过。允许绝对偏差 '+fmt(v.qc_tolerance)+' '+v.x_unit+'。'));
  inverseTable(root,confirmed,true,true)
 }else root.append(element('p','无质控记录，未进行质控判定。'));
 root.append(element('p',blankNames[v.blank]+'。'+(v.blank_row===null?'':'保留空白原行 '+v.blank_row+'。')+
       (confirmed.optical?'已按原始透光率核对拟合端点，包含两端。':'取未舍入的拟合结果判定范围。')+
        '原样浓度按给定的倍数折算。'),
    element('p',v.limitations.join(' ')),
    element('p','完整明细在 plan.json 的 data_analysis.inverse。rows.csv 仅含标准点。'));
 box.hidden=false
}
function inverseReview(show,v){
 show.push(['反算结果',inverseNote(v)],
  ['未知样',v.unknown_value+' · '+v.id_column+' · 每份一个响应'],
  ['空白',blankNames[v.blank]+' · 不再扣除'+(v.blank_row!==null?' · 保留原行 '+v.blank_row:'')],
  ['测液范围',v.x_range.join(' – ')+' '+v.x_unit+'，先判断范围再乘倍数'],
  ['稀释',v.dilution_column?'逐样读取「'+v.dilution_column+'」':'统一倍数 '+v.dilution],
  ['质控',v.qc.length?v.qc.length+' 份通过 · 允许绝对偏差 '+v.qc_tolerance+' '+v.x_unit:'未提供，未核验'],
  ['反算依据',v.reason],['方法限制','独立、单次、同方差。只计算响应引起的标准不确定度。'],
  ['报告','反算表与计算依据为生成时快照。修改标准后请重算并核实质控。'])
}
$('toInverse').onclick=()=>{
 if(!plan?.inverse||busy||anchor)return;
 const box=$('inverseResult');
 box.scrollIntoView({block:'start'});box.focus({preventScroll:true})
};
// Offer all three routes without filling in any scientific criterion or consent.
function calibrationHeadings(src,s){
 const fact=s.evidence?.find(v=>v.kind==='calibration_scope');
 if(!fact)return;
 const entries=src.selection_facts?.find(v=>v.column===fact.column&&v.role==='role')?.items||[];
 const unique=items=>items.length===1?items[0]:null;
 const one=re=>unique(src.columns.filter(c=>re.test(c.quantity.trim())));
 const value=re=>unique(entries.filter(item=>re.test(item.value)))?.value;
 const standard=value(/^(标准|标液|标准样|标准溶液|标准样品|std|standard(?: (?:sample|solution))?)$/i);
 const unknown=value(/^(?:未知|待测)(?:样|样品|样本|液)?$|^unknown(?: sample)?$/i);
 const id=one(/^(?:样号|样品编号|试样编号|试样号|样品号|样本号|样本编号|样品ID|样本ID|sample[ _-]?(?:id|no|number|code))$/i);
 const x=one(/(?:浓度|concentration)$/i);
 const y=one(/(?:吸光度|absorbance)$|^(?:响应(?:信号|值|电压|电流)?|电压响应|电流响应|峰高|峰面积|信号电压|信号电流|response(?: voltage| current)?|peak area|peak height)$/i);
 if(!standard||!unknown||!id||!x||!y)return;
 return {x:x.header,y:y.header,role:fact.header,standard,unknown,id:id.header,
  qc:value(/^(?:质控|质控样|核查|核查样|QC|control|quality control)$/i),
  blank:value(/^(?:空白|空白样|blank)$/i),
  dilution:one(/^(?:稀释倍数|稀释因子|dilution(?: factor)?)$/i)?.header}
}
function inverseSuggestion(src,s,buttons,why){
 const f=calibrationHeadings(src,s);
 if(!f)return false;
 for(const [mode,title] of [['standards','仅看标准点 · 不拟合'],['calibration','拟合标准曲线'],['inverse','反算未知样 · 核对编号与范围']]){
  const button=element('button',title);
  button.onclick=()=>{
   if(busy||anchor||src!==st.source||plan)return;
   const current=choose();
   if(current.x&&current.x!==f.x||current.y&&current.y!==f.y||current.fit||current.standards_only){
    announce('已保留手选坐标和方法。请在图型分析中直接调整。',true);return
   }
   $('x').value=f.x;unit('x');$('y').value=f.y;updateCommon();resetFit();
   $('analysis').value=mode;$('fitScope').value='role';
   $('roleColumn').value=f.role;$('standardValue').value=f.standard;
   if(mode==='inverse')restoreInverse({id_column:f.id,unknown_value:f.unknown,dilution_column:f.dilution,
        qc_value:f.qc,blank_value:f.blank});
   guideVisible(false);showPanel('analysis');update(0);
   $('roleFields').scrollIntoView({block:'center'});$('roleColumn').focus({preventScroll:true});
   announce(mode==='inverse'?'已按原文填入候选列和角色。请核对样号、空白与质控，再按方法填写范围和判据。':
      '已选择「'+f.standard+'」作为标准，请逐行核对。')
  };
  buttons.append(button)
 }
 why.push('按「'+f.role+'」区分标准和未知样，建议 X 用 '+f.x+'，Y 用 '+f.y+'。未知样不参与拟合。');
 return true
}
