/* Column layout, exact group labels and parent-specific absolute half-widths.
   Sources always pass through the Python planner before any operation. */
const paired=()=>$('dataShape').value==='paired';
const grouped=()=>$('dataShape').value==='grouped';
const groupFields=()=>[...$('groupRows').querySelectorAll('select')];
const sampleCount=()=>jobMode()?2:phasedMode()?phaseRows.length*2:partitionMode()?routes.length:repeated()?1:grouped()?groupFields().length:seriesCount;
const samplesIn=p=>p.traces?.length||p.segments?.length||p.ys?.length||1;
const observedCount=p=>p.rows.length*(p.ys?.length||1);
const xs=()=>paired()?Array.from({length:seriesCount},(_,i)=>$('x'+(i||''))):[$('x')];
const traceRange=(p,i)=>p.traces?.[i]||p.segments?.[i];
const halfWidths=()=>['',...(seriesCount===2?['2']:[])];
const groupText=v=>visibleRole(v);
let groupEpoch=0;
function pairedUnit(){
 const cols=xs().map(c=>lookup(c.value));
 $('x_unit').value=explicitUnits.x_unit||(cols.every(c=>c?.unit)?cols[0].unit:'')
}
function showShape(shape){
 ++groupEpoch;
 $('dataShape').value=shape;
 jobControls(shape==='job');
 $('groupControls').hidden=!grouped();$('groupRows').replaceChildren();$('groupHeader').value='';
 set('groupHint','选择包含全部样品标识的列，按原文列出各组。');
 $('seriesCount').hidden=$('seriesHeading').hidden=grouped();
 $('xQuantity').value='';$('xQuantityLabel').hidden=!paired();
 set('xLabel',paired()?'X1 数据列':'X 轴列');
 set('orderText',paired()?'一一配对，组内原序':'同一横轴，按原行序');
 set('connectText',shape==='shared'?'按原序连接，分段时不跨段':'只在每个样品内部按原序连接');
 set('shapeHint',paired()?'每组各选一对坐标列。允许整对空白，单边缺值会暂停。':grouped()?'同一对坐标列，按原文分成 2–3 个样品。':'需要各自的误差棒时选两系列，再打开图型分析。');
 resetStudy(shape)
}
function groupChoices(options,chosen=[],labels=[]){
 const box=$('groupRows');box.replaceChildren();
 const values=options.map(o=>o.value);
 set('groupHint',options.map(o=>'「'+groupText(o.value)+'」'+(o.count?' '+o.count+' 行':'')).join(' · ')+'。请核对每组的顺序与图例。');
 for(const [i,option] of options.entries()){
  const row=element('div','');row.className='seriesRow';
  const label=element('label','第 '+(i+1)+' 组原文'),sel=element('select','');
  sel.add(new Option('请选择组值',''));
  // Index values avoid HTML normalizing whitespace in a group identifier.
  for(const [j,v] of values.entries())sel.add(new Option('「'+groupText(v)+'」',String(j)));
  sel.value=chosen[i]===undefined?'':String(values.indexOf(chosen[i]));
  sel.exactValue=()=>sel.value===''?'':values[Number(sel.value)];
  const lab=element('label','图例 '+(i+1)),input=element('input','');
  input.maxLength=20;input.placeholder='样品名称';input.value=labels[i]||'';
  sel.onchange=()=>{
   input.value=sel.exactValue().trim();$('connect').checked=false;update(0)
  };
  input.oninput=()=>update();label.append(sel);lab.append(input);row.append(label,lab);box.append(row)
 }
}
$('groupHeader').onchange=async()=>{
 const header=$('groupHeader').value,n=++groupEpoch;
 $('groupRows').replaceChildren();$('connect').checked=false;
 set('groupHint',header?'正在核对整列原文…':'请选择样品列');update(0);
 if(!header)return;
 try{
  const reply=await api('group-options',await sourceBound({header}));
  if(n!==groupEpoch)return;
  groupChoices(reply.groups);update(0)
 }catch(e){if(n===groupEpoch)set('groupHint',e.message)}
};
$('dataShape').onchange=()=>{
 const shape=$('dataShape').value;
 const x=$('x').value,y=$('y').value;
 showShape(shape);guideVisible(false);resetWidths();resetFit();resetLook();
 if(jobMode()||studyMode()){chooseKind('scatter');$('reason').value='';$('connect').checked=false}
 explicitUnits={};$('connect').checked=false;$('reason').value='';
 const count=paired()||wideReadings()||phasedMode()?2:1;
 setCount(count,{headers:[y],labels:[],quantity:'',xs:[x]});
 $('x').value=x;pairedUnit();update(0)
};
$('xQuantity').oninput=()=>{$('connect').checked=false;update()};
function addXSelector(row,i,header){
 const label=element('label','X'+(i+1)+' 数据列'),sel=element('select','');
 sel.id='x'+i;optionList(sel);sel.value=header||'';
 sel.onchange=()=>{delete explicitUnits.x_unit;pairedUnit();$('connect').checked=false;update(0)};
 label.append(sel);label.className='pairX';row.append(label)
}
function selectAxes(c){
 showShape(c.phases?'phased':c.partition?'partitioned':c.replicates?(c.replicates.layout==='wide'?'wide-readings':'long-readings'):
    Array.isArray(c.x)||c.x_quantity?'paired':c.group_by||c.group_values?'grouped':'shared');
 const names=Array.isArray(c.y)?c.y:[c.y||''];
 const columns=Array.isArray(c.x)?c.x:[c.x||''];
 $('x').value=columns[0];unit('x');
 const size=phasedMode()?2:paired()||wideReadings()?Math.max(2,names.length,columns.length):names.length;
 setCount(size,{headers:names,labels:c.labels||[],quantity:c.y_quantity||'',xs:columns});
 if(paired()){$('xQuantity').value=c.x_quantity||'';pairedUnit()}
 fillStudy(c);
 if(grouped()){
  $('groupHeader').value=c.group_by||'';
  if(c.group_values?.length)groupChoices(c.group_values.map(value=>({value})),c.group_values,c.labels||[]);
  else if(c.group_by)queueMicrotask(()=>$('groupHeader').onchange())
 }
}
function seedAxes(seed){
 if(seed.phases)return selectAxes({phases:seed.phases,x:seed.x.header,y:seed.phases.axes.map(a=>a.header),
   labels:seed.phases.samples,y_quantity:seed.y.quantity});
 if(seed.replicates||seed.partition)return selectAxes(studySeed(seed));
 const pairedSeed=seed.trace_mode==='paired';
 selectAxes({
  x:pairedSeed?seed.traces.map(t=>t.x.header):seed.x.header,
  y:pairedSeed?seed.traces.map(t=>t.y.header):seed.ys?seed.ys.map(y=>y.header):seed.y.header,
  x_quantity:pairedSeed?seed.x.quantity:'',y_quantity:seed.y.quantity,
  group_by:seed.group_by,group_values:seed.group_values,labels:seed.legend.map(i=>i.label)
 })
}
function restoreErrors(errors,draft=false){
 if(!errors)return;
 $('useWidth').checked=true;
 for(const [i,e] of errors.entries()){
  const k=i?'2':'';
  $('widthColumn'+k).value=e.header||'';
  $('widthUnit'+k).value=e.unit||lookup(e.header)?.unit||'';
  $('widthSource'+k).value=e.source||'';$('widthMeaning'+k).value=e.definition||'';
  if(draft?!!e.unit:e.unit_source==='request')explicitUnits['width'+k]=e.unit
 }
}
function chosenErrors(){
 return halfWidths().map(k=>{
  const header=$('widthColumn'+k).value,unit=$('widthUnit'+k).value.trim();
  const e={header,source:$('widthSource'+k).value.trim(),definition:$('widthMeaning'+k).value.trim()};
  if(unit&&(unit===explicitUnits['width'+k]||unit!==lookup(header)?.unit))e.unit=unit;
  return e
 })
}
function updateParents(){
 const dual=seriesCount===2;
 $('widthOther').hidden=$('widthParent').hidden=!dual;
 if(dual)for(const [i,s] of ys().entries()){
  set('widthParent'+(i?'2':''),'Y'+(i+1)+' · '+($('tag'+i).value||'系列 '+(i+1))+'　'+(s.value||'待选列'))
 }
}
function axesChoice(c){
 if(grouped()){
  c.group_by=$('groupHeader').value;c.group_values=groupFields().map(e=>e.exactValue());
  c.labels=[...$('groupRows').querySelectorAll('input')].map(e=>e.value.trim())
 }else if(paired()){
  c.x=xs().map(e=>e.value);c.x_quantity=$('xQuantity').value.trim()
 }
}
function sampleRows(p,i){
 if(p.errors)return p.rows.map((row,j)=>[row[0],row[1],row[i+2],...p.error_rows[j].slice(i*3,i*3+3)]);
 const part=traceRange(p,i);
 return part?p.rows.slice(part.first-1,part.last):p.rows
}
function sampleAxis(p,i){return p.errors||traceRange(p,i)?2:i+2}
function evidenceFor(t){
 if(t.key)return describeKey(t.key)+'　·　'+t.source_rows.length+' 点';
 const what=t.group_value!==undefined?'原文「'+groupText(t.group_value)+'」':columnName(t.x)+' → '+columnName(t.y);
 return what+'　·　'+t.source_rows.length+' 点'
}
function traceDisplay(p){
 const box=$('traceCheck');box.hidden=!p.traces;
 if(!p.traces)return;
 $('traceDetails').querySelector('summary').textContent=p.phases?'核对双列分段的原列、原行与连接':p.partition?'核对样品、条件与循环的原行及邻点':'核对每个样品的列、原行与空白';
 const count=p.rows.length;
 set('traceCaption',p.traces.map(t=>t.label+' '+t.source_rows.length+' 点').join(' · ')+
  (p.connect?'　／　组内 '+(count-p.traces.length)+' 对连接，组间 0 对':'　／　独立散点'));
 const body=$('traceMappings');body.replaceChildren();
 if(p.group_by)body.append(element('p','分组列为「'+p.group_by+'」，逐字匹配。空格显示为 ␠。'));
 if(p.phases)body.append(part('p','共同阶段列「'+p.phases.column+'」。原样品列不变，阶段和样品之间均不连接。'));
 if(p.partition)body.append(part('p','组合原列　'+['sample','condition','cycle'].map(k=>p.partition[k+'_column']).filter(Boolean).join(' / ')+'。连接限同一组合内相邻记录，原行号可不连续。'));
 for(const t of p.traces){
  const item=element('p',t.label+' · '+evidenceFor(t)+'　'+t.x.header+' → '+t.y.header);
  item.append(element('small','原行 '+rowList(t.source_rows)+(t.blank_rows?.length?'　整对空白 '+rowList(t.blank_rows):'')));
  if(t.key)item.append(element('small',t.edges.length?t.edges.length+' 对连接 · '+t.edges.slice(0,10).map(e=>e.join('→')).join('，')+(t.edges.length>10?'… 逐行详见下表':''):'独立点 · 无连线'));
  body.append(item)
 }
 const table=$('traceTable'),size=40,pages=Math.ceil(count/size);
 function page(index){
  const add=(items,tag='td')=>{const tr=element('tr','');for(const v of items)tr.append(element(tag,v));table.append(tr)};
  table.replaceChildren();add(['样品','原行','X','Y','工程行',...(p.partition||p.phases?['接至原行']:[])],'th');
  for(let j=index*size;j<Math.min(count,(index+1)*size);j++){
   const t=p.traces.find(s=>j>=s.first-1&&j<s.last);
   add([t.label,...p.rows[j],j+1,...(p.partition||p.phases?[t.edges[j-t.first+1]?.[1]??'断开']:[])])
  }
  table.parentElement.scrollTop=0;$('tracePrev').parentElement.hidden=pages===1;
  $('tracePrev').disabled=!index;$('traceNext').disabled=index===pages-1;
  set('tracePage',(index+1)+' / '+pages);$('tracePrev').onclick=()=>page(index-1);$('traceNext').onclick=()=>page(index+1)
 }
 page(0)
}
