/* Explicit first-order model. All conversions, fits and row decisions come from the planner. */
const kinetic=()=>$('analysis').value==='arrhenius';
const arrTransform='ln_k_over_1s_vs_1_over_T';
function chartHeading(p,appearance){
 return (p.replicates?statName(p.replicates.mode):p.arrhenius?'Arrhenius 线性拟合':p.y.quantity+' 与 '+p.x.quantity)+'　·　'+appearance
}
function resetKinetics(){
 $('thermalChange').hidden=true;
 for(const k of ['sameReaction','firstOrder','naturalLog'])$(k).checked=false;
 for(const k of ['thermalScope','lowerK','upperK'])$(k).value='';
 $('energyResult').hidden=true
}
function syncKinetics(){
 const active=kinetic();
 $('kineticFields').hidden=!active;
 $('calibrationScope').hidden=active;
 $('thermalBounds').hidden=$('thermalScope').value!=='selected';
 $('fitReason').placeholder=active?'请说明采用该模型与温区的依据':'请写明校准方法及适用范围';
 set('fitHintText',active?'至少三点、两种温度。保留重复测量，不自动剔除离群点。':'无权最小二乘，截距自由。仅在标准范围内画拟合线，不反算未知样。');
 if(active)set('reactionBindings','温度　'+($('x').value||'请指定 X 列')+'\n速率常数　'+($('y')?.value||'请指定 Y 列'))
}
function loadKinetics(a){
 $('analysis').value='arrhenius';
 $('sameReaction').checked=a.same_reaction===true;
 $('firstOrder').checked=a.reaction_order==='first';
 $('naturalLog').checked=a.transform===arrTransform;
 $('thermalScope').value=a.all_temperatures?'all':a.temperature_range_k?'selected':'';
 if(a.temperature_range_k&&!a.all_temperatures){
  $('lowerK').value=String(a.temperature_range_k[0]);$('upperK').value=String(a.temperature_range_k[1])
 }
 $('fitReason').value=a.reason||a.fit_reason||''
}
function thermalNumber(id){
 const s=$(id).value.trim();
 return /^(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+\-]?\d+)?$/.test(s)?Number(s):NaN
}
function kineticChoice(c){
 c.fit='arrhenius';c.fit_reason=$('fitReason').value.trim();
 if($('sameReaction').checked)c.same_reaction=true;
 if($('firstOrder').checked)c.reaction_order='first';
 if($('naturalLog').checked)c.transform=arrTransform;
 if($('thermalScope').value==='all')c.all_temperatures=true;
 else if($('thermalScope').value==='selected')c.temperature_range_k=[thermalNumber('lowerK'),thermalNumber('upperK')]
}
function kineticIssue(c){
 if(!c.same_reaction||!c.reaction_order||!c.transform)return '请依据实验材料确认同一反应、一级动力学和对数变换。';
 if(!c.all_temperatures){
  if(!c.temperature_range_k)return '请选择明确温区或全表。';
  const [lo,hi]=c.temperature_range_k;
  if(!Number.isFinite(hi)||!Number.isFinite(lo)||!(lo>0&&lo<hi))return '请输入有效的开尔文温度上下限，且下限必须小于上限。'
 }
 if(!c.fit_reason)return $('thermalChange').hidden?'请提供拟合模型和温度范围的依据。':'温区已改变，请根据当前区间重新填写拟合依据。';
 return ''
}
function energyText(f){
 return 'Eₐ = '+numberLabel(f.Ea/1000)+' kJ/mol　·　A = '+numberLabel(f.A)+' s⁻¹'
}
function kineticResults(p){
 const f=p.arrhenius,rows=p.source_rows;
 $('fitReview').hidden=false;
 set('energyResult',energyText(f));
 set('fitEquation',fitSummary(f));
 set('fitCounts',f.temperature_range_k.join(' – ')+' K　·　纳入 '+f.n+' 点　·　排除 '+f.excluded_rows.length+' 行　·　自由度 '+f.degrees_of_freedom);
 set('fitAction','核对原始值、换算、纳入范围与残差');
 set('fitUnits','X = 1/T（K⁻¹），Y = ln[k/(1 s⁻¹)]。斜率单位 K，截距无量纲，残差为 Y 减拟合 Y。Eₐ = −斜率 × R，R = '+f.R+' '+f.R_unit+'。'+(f.r_squared_reason||'')+' 适用温区和反应级数仍需按方法核实。');
 const positions=new Map(f.included_rows.map((n,i)=>[n,i]));
 const size=40,pages=Math.ceil(rows.length/size),table=$('fitTable');
 function page(index){
  const add=(items,tag='td')=>{
   const tr=element('tr','');for(const value of items)tr.append(element(tag,value));table.append(tr);return tr
  };
  table.replaceChildren();
  add(['原行','状态','温度 / '+p.temperature.unit,'k / '+p.rate.unit,'T / K','k / s⁻¹','1/T / K⁻¹','ln 比值','拟合 Y','残差'],'th');
  const why=[];
  for(const row of rows.slice(index*size,(index+1)*size)){
   const i=positions.get(row.source_row);
   const tr=add([row.source_row,row.included?'纳入':'排除',row.temperature_text,row.rate_text,
    numberLabel(row.temperature_k),numberLabel(row.rate_s),numberLabel(row.x),numberLabel(row.y),
    row.included?numberLabel(f.fitted[i]):'—',row.included?numberLabel(f.residuals[i]):'—']);
   if(!row.included){tr.className='omitted';why.push('第 '+row.source_row+' 行 · '+row.exclusion_reason)}
  }
  table.parentElement.scrollTop=0;table.parentElement.scrollLeft=0;
  $('fitNav').hidden=pages===1;$('fitPrev').disabled=!index;$('fitNext').disabled=index===pages-1;
  set('fitPage',(index+1)+' / '+pages);
  set('excluded',(pages===1?'':'本页')+'排除记录　'+(why.join('　')||'无'));
  $('fitPrev').onclick=()=>page(index-1);$('fitNext').onclick=()=>page(index+1)
 }
 page(0)
}
function reviewKinetics(show,p){
 const f=p.arrhenius;
 show.find(pair=>pair[0]==='数据')[1]='纳入 '+f.n+' 点 · 原行 '+rowList(f.included_rows);
 show.push(['原始温度',columnName(p.temperature)+' '+p.temperature.header+' → K'],
           ['速率常数',columnName(p.rate)+' '+p.rate.header+' → s⁻¹'],
           ['方法','同一反应 · 一级动力学 · ln[k/(1 s⁻¹)] 对 1/T · 无权自由截距'],
           ['温区',(f.all_temperatures?'全表 ':'闭区间 ')+f.temperature_range_k.join(' – ')+' K'],
           ['排除原行',rowList(f.excluded_rows.map(r=>r.source_row))],
           ['依据',f.reason],['计划复算',fitSummary(f)],['派生结果',energyText(f)],
           ['编辑说明','OPJU 保留原值和列公式。修改数据后请重算工作表和 FitLinear。变更温区、行集或单位需重新生成计划。'])
}
function reviseTemperature(){
 const field=$('fitReason');
 if(field.value.trim()){
  set('thermalChange','温区已修改，请重新填写。上次依据为“'+field.value.trim()+'”');
  $('thermalChange').hidden=false;field.value=''
 }
 update()
}
function changedInput(){
 // Keep the selected model visible. A new physical column needs a new decision.
 if(!kinetic())return false;
 if($('fitReason').value.trim()||$('sameReaction').checked||$('firstOrder').checked||$('naturalLog').checked){
  const previous=$('fitReason').value.trim();
  resetKinetics();$('fitReason').value='';
  set('thermalChange','输入列或单位已改变。请重新核对实验、温区与依据。'+(previous?'上次依据为“'+previous+'”':''));
  $('thermalChange').hidden=false
 }
 return true
}
for(const id of ['sameReaction','firstOrder','naturalLog'])$(id).onchange=()=>update(0);
$('thermalScope').onchange=reviseTemperature;
for(const id of ['lowerK','upperK'])$(id).oninput=reviseTemperature;
$('fitReason').addEventListener('input',()=>{if($('fitReason').value.trim())$('thermalChange').hidden=true});
