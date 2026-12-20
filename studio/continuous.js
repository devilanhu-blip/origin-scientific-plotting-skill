/* Fe(III) continuous variation. No worksheet formulas or statistics run in the browser. */
const jobMode=()=>$('dataShape').value==='job';
const jobFields={
 reading:{
  group:['读数组别','组别'],sample:['读数样号','样号'],absorbance:['吸光度 A 或原始透光率','A [1]'],
  wavelength:['波长','波长 [nm]'],reference:['参比条件','参比']
 },
 recipe:{
  group:['配方组别','组别'],sample:['配方样号','样号'],metal_volume:['金属体积','Fe体积 [mL]'],
  ligand_volume:['配体体积','配体体积 [mL]'],metal_concentration:['金属储液浓度','Fe浓度 [mmol/L]'],
  ligand_concentration:['配体储液浓度','配体浓度 [mM]'],final_volume:['定容体积','定容体积 [mL]']
 }
};
let recipeMeta=null,recipeEpoch=0,sampleEpoch=0,jobSide='both',jobStart=false;
const jobField=(section,key)=>$('cv-'+section+'-'+key);
const unitTags={metal_volume:'mL',ligand_volume:'mL',metal_concentration:'mol/L、mmol/L 或 mM',
 ligand_concentration:'mol/L、mmol/L 或 mM',final_volume:'mL',wavelength:'nm',absorbance:'吸光度或比例透光率用 1，百分透光率用 %'};
function clearJobProof(){
 $('jobApproval').checked=false
}
function buildFields(section,table,chosen={}){
 const host=$(section+'Columns');host.replaceChildren();
 for(const [k,[title]] of Object.entries(jobFields[section])){
  const label=element('label',title),node=element('select','');
  node.id='cv-'+section+'-'+k;
  const optional=k==='wavelength'||k==='reference';
  node.add(new Option(optional?'未指定':'请选择列',''));
  for(const [i,v] of table.headers.entries()){
   node.add(new Option(table.column_letters[i]+'　'+v,v))
  }
  node.value=chosen[k]||'';
  node.onchange=()=>{
   clearJobProof();
   if(section==='recipe')$('jobSpecies').value='';
   if(k==='group'&&section==='reading')loadGroupNames();
   update(0)
  };
  if(unitTags[k])label.title='原表单位须为 '+unitTags[k];
  label.append(node);host.append(label)
 }
}
function bindNamed(section){
 const source=section==='reading'?st.source:recipeMeta;
 if(!source)return;
 let count=0;
 for(const [k,[,name]] of Object.entries(jobFields[section])){
  const node=jobField(section,k);
  if(!node.value&&source.headers.includes(name)){node.value=name;count++}
 }
 clearJobProof();
 if(section==='reading'&&jobField('reading','group').value)loadGroupNames();
 set(section==='reading'?'readingArea':'recipeHint',source.sheet+' · '+source.cell_range+
   (count?'　按完整表头匹配了 '+count+' 列，请核对。':'　未改动选择，请核对列名和单位。'));
 update(0)
}
$('mapReading').onclick=()=>bindNamed('reading');
$('mapRecipe').onclick=()=>bindNamed('recipe');
function drawGroupControls(groupList,values=[],labels=[]){
 const host=$('jobGroups');host.replaceChildren();
 for(let i=0;i<2;i++){
  const label=element('label','第 '+(i+1)+' 组原文'),select=element('select','');
  select.add(new Option('指定组别',''));
  groupList.forEach((value,j)=>select.add(new Option('「'+groupText(value)+'」',String(j))));
  select.id='jobGroup'+i;select.groupName=()=>select.value===''?'':groupList[Number(select.value)];
  if(groupList.includes(values[i]))select.value=String(groupList.indexOf(values[i]));
  label.append(select);
  const caption=element('label','图例 '+(i+1)),input=element('input','');
  input.id='jobLabel'+i;input.maxLength=20;input.placeholder='样品组名称';
  input.value=labels[i]||select.groupName().trim();
  input.oninput=()=>update();
  select.onchange=()=>{input.value=select.groupName().trim();clearJobProof();update(0)};
  caption.append(input);host.append(label,caption)
 }
}
async function loadGroupNames(chosen=[],labels=[]){
 const h=jobField('reading','group').value,epoch=++sampleEpoch;
 drawGroupControls([]);set('sampleHint',h?'读取整列…':'先选择读数组别列。');
 if(!h)return;
 try{
  const result=await api('group-options',await sourceBound({header:h}));
  if(epoch!==sampleEpoch||!jobMode())return;
  if(result.groups.length!==2)throw Error('该实验需两组。请确认读数组别列与选区。');
  const names=result.groups.map(v=>v.value);
  drawGroupControls(names,chosen.length?chosen:names,labels);
  set('sampleHint',result.groups.map(g=>groupText(g.value)+' '+g.count+' 行').join('、')+'。可调整显示顺序。');
  update(0)
 }catch(e){if(epoch===sampleEpoch)set('sampleHint',e.message)}
}
function clearRecipe(){
 $('jobSpecies').value='';
 ++recipeEpoch;recipeMeta=null;clearJobProof();$('mapRecipe').disabled=true;
 $('recipeColumns').replaceChildren();$('recipeSample').hidden=true;
 const sheet=st.source.sheets.find(s=>s.name===$('recipeSheet').value);
 set('recipeHint',sheet?'记录范围 '+sheet.range+'，请指定含表头的区域。':'请选择同一工作簿的另一张表。');
 $('readRecipe').disabled=!sheet||!$('recipeArea').value.trim()
}
function loadRecipe(source,mapping={}){
 recipeMeta=source;
 $('recipeArea').value=source.cell_range;$('recipeSheet').value=source.sheet;
 $('readRecipe').disabled=$('mapRecipe').disabled=false;
 const n=source.row_count??source.source_rows?.length??0;
 set('recipeHint',source.sheet+' · '+source.cell_range+'　'+n+' 行 · 已核对原工作簿');
 buildFields('recipe',source,mapping);
 const table=$('recipeTable');table.replaceChildren();
 const items=source.source_rows?.slice(0,5).map(r=>[r.source_row,...r.cells])||
    source.preview.slice(0,5).map((r,i)=>[source.preview_rows[i],...r]);
 [['原行',...source.headers],...items].forEach((r,i)=>{
  const tr=element('tr','');for(const text of r)tr.append(element(i?'td':'th',text));table.append(tr)
 });
 set('recipeTitle','配方原文 · 前 '+items.length+' 行，共 '+n+' 行');
 set('recipeNote','完整配对表可逐行查看配方与原始读数。');
 $('recipeSample').hidden=false
}
async function readRecipe(mapping={},draft=false){
 const epoch=++recipeEpoch;
 const sheet=$('recipeSheet').value,cell_range=$('recipeArea').value.trim();
 if(!draft){recipeMeta=null;clearJobProof();update(0)}
 $('readRecipe').disabled=true;set('recipeHint','正在核对原件和区域…');
 try{
  const result=await api('recipe-area',await sourceBound({sheet,cell_range}));
  if(epoch!==recipeEpoch||!jobMode())return;
  loadRecipe(result,mapping);update(0)
 }catch(e){
  if(epoch!==recipeEpoch)return;
  clearRecipe();set('recipeHint',e.message);update(0)
 }
}
$('readRecipe').onclick=()=>readRecipe();
$('recipeSheet').onchange=()=>{$('recipeArea').value='';clearRecipe();update(0)};
$('recipeArea').oninput=()=>{clearRecipe();update(0)};
function jobControls(active){
 ++recipeEpoch;++sampleEpoch;recipeMeta=null;jobSide='both';
 $('work').classList.toggle('jobs',active);
 $('jobOption').disabled=!isWorkbook();
 $('jobInputs').hidden=!active;$('ordinaryAxes').hidden=active;
 $('jobReview').hidden=$('jobBar').hidden=$('correctedPanel').hidden=true;
 $('choicesView').classList.remove('bothGraphs');
 $('jobDetails').open=false;
 if(!active)return;
 guideVisible(false);
 $('jobReason').value='';$('jobSpecies').value='';clearJobProof();$('fraction').value='';
 $('jobBaseline').value='none';$('jobConfirm').hidden=true;
 set('readingArea',region());buildFields('reading',st.source);
 $('recipeSheet').replaceChildren(new Option('请选择配方表',''));
 for(const s of st.source.sheets){
  if(s.name!==st.source.sheet&&!s.hidden&&s.range)$('recipeSheet').add(new Option(s.name,s.name))
 }
 $('recipeArea').value='';clearRecipe();drawGroupControls([]);
 set('sampleHint','选择读数组别列后，在此核对两个组值。');
 set('jobLocation','当前读数表　'+region());syncJobRule()
}
function syncJobRule(){
 const side=$('fraction').value;
 set('fractionRule',side?'n = c × V　·　x = '+(side==='ligand'?'n 配体':'n 金属')+' / (n 金属 + n 配体)':'按浓度和体积计算物质的量。请核对横轴代表哪一方。');
 $('jobConfirm').hidden=$('jobBaseline').value!=='endpoints'
}
$('fraction').onchange=()=>{syncJobRule();clearJobProof();update(0)};
$('jobBaseline').onchange=()=>{syncJobRule();clearJobProof();jobSide='both';update(0)};
$('jobReason').oninput=()=>{clearJobProof();update()};
$('jobSpecies').oninput=()=>{clearJobProof();update()};
$('jobApproval').onchange=()=>update(0);
$('jobSettings').onclick=$('nextJob').onclick=()=>{showPanel('analysis');$('formNav').scrollIntoView({block:'nearest'})};
$('backMap').onclick=()=>{showPanel('data');$('formNav').scrollIntoView({block:'nearest'})};
function fillJob(spec,labels,draft=false){
 showShape('job');chooseKind('scatter');setCount(1,{headers:[''],labels:[],quantity:''});
 $('swap').hidden=true;
 buildFields('reading',st.source,spec.reading);
 $('recipeSheet').value=spec.recipe_sheet||'';
 $('recipeArea').value=spec.recipe_range||'';
 if(spec.recipe_source)loadRecipe(spec.recipe_source,spec.recipe);
 else if(draft&&spec.recipe_sheet&&spec.recipe_range)queueMicrotask(()=>readRecipe(spec.recipe,true));
 if(spec.groups?.length===2){
  drawGroupControls(spec.groups,spec.groups,labels);
  set('sampleHint',spec.groups.map(groupText).join('、')+'。请对照配方表中的组别原文。')
 }else if(spec.reading?.group)queueMicrotask(()=>loadGroupNames([],labels));
 $('fraction').value=spec.fraction||'';$('jobBaseline').value=spec.baseline||'none';
 $('jobReason').value=spec.reason||'';$('jobApproval').checked=spec.confirm_baseline===true;
 $('jobSpecies').value=spec.species_basis||'';
 syncJobRule()
}
function jobChoices(){
 function mapping(role){
  return Object.fromEntries(Object.keys(jobFields[role]).map(k=>[k,jobField(role,k)?.value]).filter(([,v])=>!!v))
 }
 const job={recipe_sheet:$('recipeSheet').value,recipe_range:$('recipeArea').value.trim(),
            reading:mapping('reading'),recipe:mapping('recipe'),
            groups:[0,1].map(i=>$('jobGroup'+i).groupName()),fraction:$('fraction').value,
            baseline:$('jobBaseline').value};
 if(recipeMeta)job.expected_recipe_sha256=recipeMeta.range_sha256;
 const species=$('jobSpecies').value;if(species.trim())job.species_basis=species;
 if(job.baseline==='endpoints'){job.confirm_baseline=$('jobApproval').checked;job.reason=$('jobReason').value}
 const c={data_kind:$('dataKind').value,preset:style,formats:formats==='both'?['png','pdf']:[formats],
          labels:[0,1].map(i=>$('jobLabel'+i).value.trim()),job};
 if($('pageWidth').value!=='origin_default')c.page=$('pageWidth').value;
 applyAppearance(c);return c
}
function missingJob(c){
 const j=c.job;
 if(!c.data_kind)return '请核对实验数据类别。';
 if(!isWorkbook())return '请选入同时包含读数和配方的工作簿。';
 if(!(j.reading.group&&j.reading.sample&&j.reading.absorbance))return '请选择读数表的组别、样号及吸光度或透光率列。';
 if(!recipeMeta)return '请选择配方工作表，指定包含表头的区域，点击“读取配方”。';
 for(const [key,[label]] of Object.entries(jobFields.recipe))if(!j.recipe[key])return '请在配方区域中选择'+label+'列。';
 if(!j.groups.every(Boolean)||!c.labels.every(Boolean))return '请核对两组样品的原始组别和图例。';
 if(!j.fraction)return '配对列已选。请在“图型分析”选择横坐标方向。';
 if(j.baseline==='endpoints'){
  if(!j.reading.wavelength||!j.reading.reference)return '校正前请回到“数据列”选择波长和参比列。也可明确改选不做端点校正。';
  if(!j.reason?.trim())return '请先填入校正依据，再确认同一波长、参比和每组端点基线。';
  if(!j.confirm_baseline)return '已保留校正依据。请核对同一波长、参比和各组实测端点后勾选确认。'
 }
 return ''
}
function jobPlot(p,which){
 if(!p?.job)return p;
 const use=which==='corrected'&&!!p.corrected_rows;
 return {...p,rows:use?p.corrected_rows:p.rows,
  x:{...p.x,job_axis:true},y:{quantity:use?'校正吸光度 ΔA':p.optical?'换算吸光度 A':'吸光度 A',unit:'1',job_axis:true}}
}
function samplePreview(p){
 const both=!!p?.corrected_rows;
 $('jobBar').hidden=!both;
 const side=anchor&&jobSide==='both'?'raw':jobSide;
 const twin=both&&side==='both';
 // The same source and method apply to both graphs. Keep their plot areas aligned
 // even while the source summary is expanded.
 const summary=$('scienceSummary');
 if(twin&&summary.parentElement!==$('choicesView'))$('choicesView').prepend(summary);
 if(!twin&&summary.parentElement!==$('currentPlot'))$('reviewIssues').after(summary);
 $('choicesView').classList.toggle('bothGraphs',twin);
 $('correctedPanel').hidden=!twin;
 for(const b of $('jobSwitch').children){
  b.hidden=!!anchor&&b.dataset.metric==='both';b.setAttribute('aria-pressed',String(b.dataset.metric===side))
 }
 if(!p?.job)return p;
 const view=jobPlot(p,side);
 set('chartTitle',view.y.quantity+' · '+$('presetBadge').textContent);
 if(twin){
  set('correctedTitle','校正吸光度 ΔA · '+$('presetBadge').textContent);
  physicalPlot(jobPlot(p,'corrected'),$('correctedChart'),$('correctedLegend'),requestedPaper('B'),false)
 }
 if(anchor)set('refTitle',view.y.quantity+' · '+anchor.caption);
 return view
}
for(const button of $('jobSwitch').children)button.onclick=()=>{
 if(!plan?.job||busy)return;
 jobSide=button.dataset.metric;drawCards(jobPlot(plan,jobSide));preview()
};
function peakValue(row,applied){
 const v=applied?row.corrected:row.y;
 const digits=(String(row.y_text).trim().split('.')[1]||'').length;
 if(digits>0&&digits<=9&&Number(v.toFixed(digits))===v)return v.toFixed(digits);
 return numberLabel(v)
}
function jobDisplay(p){
 $('jobReview').hidden=!p.job;
 $('jobOpenAll').hidden=!p.job;$('jobSpot').hidden=true;
 if(!p.job)return;
 const j=p.job,rows=p.job_rows,applied=j.baseline==='endpoints';
 const wave=j.conditions.wavelength_nm;
 const metric=p.x.quantity;
 const groups=$('groupSummary');groups.replaceChildren();
 set('jobCaption','双表配对 '+rows.length+' 条　·　'+(p.optical?(applied?'换算与校正共两页':'仅换算吸光度'):(applied?'原始与校正共两页':'仅原始吸光度')));
 set('jobConditions',metric+'　／　'+(wave?numberLabel(wave)+' nm':'波长未核实')+'　／　参比 '+(j.conditions.reference||'未核实'));
 $('jobWarnings').hidden=!j.warnings.length;
 set('jobWarnings',j.warnings.join(' '));
 for(const [i,g] of j.group_details.entries()){
  const card=element('div',''),s=p.style.series[i];
  const title=element('b',p.legend[i].label+' · '+g.n+' 点');
  title.style.borderLeftColor=s.color;card.append(title);
  card.append(element('span','总量 '+numberLabel(g.total_mol*1e6)+' μmol · 定容 '+numberLabel(g.final_volume)+' mL'));
  const ends=j.endpoints[i];
  if(applied)card.append(element('span','A(0) = '+numberLabel(ends.x0.A)+'　A(1) = '+numberLabel(ends.x1.A)));
  for(const delta of (applied?[true,false]:[false])){
   const selected=new Set(delta?g.corrected_max_rows:g.y_max_rows);
   const peaks=rows.filter(r=>r.group===g.group&&selected.has(r.source_row));
   const note=peaks.length>1?'并列最高':peaks.some(v=>v.x===0||v.x===1)?'最高在端点':'观测最高';
   card.append(element('span',(delta?'ΔA ':'A ')+note+' = '+peakValue(peaks[0],delta)));
   const buttons=element('div','');buttons.className='jobPeaks';
   for(const row of peaks.slice(0,5)){
    const b=element('button','「'+groupText(row.sample)+'」x='+numberLabel(row.x));
    b.setAttribute('aria-label','核对'+p.legend[i].label+(applied&&!delta?(p.optical?'换算样号 ':'原始样号 '):'样号 ')+groupText(row.sample));
    b.title='定位至读数行 '+row.source_row+'，配方行 '+row.recipe_row;
    b.onclick=()=>focusRow(row);buttons.append(b)
   }
   if(peaks.length>5)buttons.append(element('span','共 '+peaks.length+' 个并列点，见下表'));
   card.append(buttons)
  }
  groups.append(card)
 }
 const columns=j.recipe_source.axes,read=j.reading_source.axes;
 const tag=c=>c.header_cell||c.header;
 set('jobUnitNote',(p.optical?'A 由透光率原列换算，来源 ':'A 来自 ')+tag(read.absorbance)+'。金属和配体体积为 mL，浓度按表头计，物质的量用 μmol。x 使用浓度与体积的乘积。'+
      (applied?'两组校正端点均为 0，会相互遮挡。':'')+'观测最大值仅描述离散点，不推断配比、光谱峰或稳定常数。');
 const table=$('jobJoined'),size=40,pages=Math.ceil(rows.length/size);
 const readingText=new Map(j.reading_source.source_rows.map(r=>[r.source_row,r.cells]));
 const recipeText=new Map(j.recipe_source.source_rows.map(r=>[r.source_row,r.cells]));
 const raw=(meta,row,name)=>row[meta.axes[name].column-1];
 function focusRow(row){
  const index=rows.indexOf(row);
  if(index<0)return;
  $('jobDetails').open=true;
  page(Math.floor(index/size));
  const target=table.rows[index%size+1];
  target.classList.add('marked');target.tabIndex=-1;
  target.focus({preventScroll:true});
  set('jobSpot',groupText(row.group)+' · 样号 '+groupText(row.sample)+'　读数行 '+row.source_row+' ↔ 配方行 '+row.recipe_row+
     '　x = '+numberLabel(row.x)+(p.optical?'　原值 '+row.raw_y_text+(p.optical.input==='percent'?'%':''):'')+'　A = '+row.y_text+(applied?'　A₀ = '+numberLabel(row.baseline)+'　ΔA = '+peakValue(row,true):''));
  $('jobSpot').hidden=false;
  target.scrollIntoView({block:'center',inline:'nearest'});
  table.parentElement.scrollLeft=0;
  $('jobSpot').scrollIntoView({block:'nearest'})
 }
 $('jobOpenAll').onclick=()=>{
  $('jobDetails').open=true;page(0);
  $('jobSheet').focus({preventScroll:true});
  $('jobDetails').scrollIntoView({block:'center'})
 };
 function page(index){
  $('jobSpot').hidden=true;
  table.replaceChildren();
  const add=(items,head=false)=>{
   const tr=element('tr','');for(const item of items)tr.append(element(head?'th':'td',item));table.append(tr)
  };
  add(['组别','样号','读数行','配方行',j.fraction==='ligand'?'x 配体':'x 金属',...(p.optical?['透光率原值 ['+p.optical.source_axis.unit+']']:[]),'A',...(applied?['A₀','ΔA']:[]),
      'n 金属','n 配体',columns.metal_volume.header,columns.ligand_volume.header,columns.metal_concentration.header,
      columns.ligand_concentration.header,columns.final_volume.header,'波长 nm','参比'],true);
  for(const row of rows.slice(index*size,(index+1)*size)){
   const recipe=recipeText.get(row.recipe_row);
   add([groupText(row.group),groupText(row.sample),row.source_row,row.recipe_row,numberLabel(row.x),
        ...(p.optical?[raw(j.reading_source,readingText.get(row.source_row),'absorbance'),row.y_text]:[raw(j.reading_source,readingText.get(row.source_row),'absorbance')]),
        ...(applied?[numberLabel(row.baseline),numberLabel(row.corrected)]:[]),
        numberLabel(row.metal_mol*1e6),numberLabel(row.ligand_mol*1e6),
        ...['metal_volume','ligand_volume','metal_concentration','ligand_concentration','final_volume'].map(k=>raw(j.recipe_source,recipe,k)),
        row.wavelength??'—',row.reference??'—'])
  }
  $('jobPager').hidden=pages===1;set('jobPage',(index+1)+' / '+pages);
  table.parentElement.scrollTop=table.parentElement.scrollLeft=0;
  $('jobPrev').disabled=index===0;$('jobNext').disabled=index===pages-1;
  $('jobPrev').onclick=()=>page(index-1);$('jobNext').onclick=()=>page(index+1)
 }
 page(0)
}
function reviewJob(show,p){
 const j=p.job;
 show.find(v=>v[0]==='数据')[1]=p.rows.length+' 个样品　·　组别 + 样号逐字配对';
 show.find(v=>v[0]==='图形')[1]=(p.corrected_rows?'两图 · ':'一图 · ')+(p.optical?'换算 A':'原始 A')+(p.corrected_rows?' 和校正 ΔA':'')+'，分组散点';
 show.push(['配方表',j.recipe_sheet+' · '+j.recipe_range],['方向',p.x.quantity+'。n = cV，按物质的量计算。'],
   ['条件',(j.conditions.wavelength_nm?j.conditions.wavelength_nm+' nm':'波长未核实')+'　参比 '+(j.conditions.reference||'未核实')]);
 for(const section of ['reading','recipe']){
  const meta=j[section+'_source'];
  const columns=Object.entries(j[section]).map(([k,h])=>jobFields[section][k][0]+' = '+meta.axes[k].header_cell+' '+h);
  show.push([section==='reading'?'读数列':'配方列',columns.join('　／　')])
 }
 for(const [i,t] of p.traces.entries()){
  const ends=j.endpoints[i],s=p.style.series[i];
  show.push(['组别 '+(i+1),'「'+groupText(t.group_value)+'」→ '+t.label+'，'+t.source_rows.length+' 点 · '+penText(s,'scatter')],
    ['读数原行',rowList(t.source_rows)],['配方原行',rowList(t.recipe_rows)]);
  if(p.corrected_rows)show.push(['基线端点',[0,1].map(n=>{
    const e=ends['x'+n];return 'x='+n+'　样号「'+groupText(e.sample)+'」A='+numberLabel(e.A)
  }).join(' ／ ')])
 }
 if(j.species_basis)show.push(['试剂代号与物种对应',j.species_basis]);
 if(p.corrected_rows)show.push(['校正','每组用自身实测纯端点，ΔA = A − A₀'],['方法依据',j.reason]);
 if(j.warnings.length)show.push(['注意',j.warnings.join(' ')]);
 show.push(['限制','保留散点及重合记录，不作唯一整数配比或稳定常数推断。'])
}
function showCorrectedResult(r){
 const img=$('actualCorrected'),entry=r.files.find(f=>f.path==='delivery/corrected.png'||f.path==='corrected.png');
 const hasJob=r.files.some(f=>f.path==='job.txt');
 set('rawImageTitle',hasJob?(r.files.some(f=>f.path==='optical.txt')?'换算吸光度 · Origin 核验图':'原始吸光度 · Origin 核验图'):'本次 Origin 导出 · PNG 核验图');
 $('otherImage').hidden=!entry;
 if(entry){
  img.onerror=()=>{$('otherImage').hidden=true;set('reviseHelp','校正核验图加载失败，请核查任务目录。')};
  img.src='preview-image/'+entry.sha256
 }else img.removeAttribute('src');
 if(hasJob)$('selectedFiles').append(element('span','配方、样号和吸光度记录见 job.txt 与 job.json。'))
}
