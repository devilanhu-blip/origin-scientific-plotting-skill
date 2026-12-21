/* Keep validation and chart decisions tied to the current local source. */
function bindingKey(c){
 const job=c.job;
 return JSON.stringify([c.x,c.y,c.labels,c.segments,c.group_by,c.group_values,
   c.error_column,c.error_columns?.map(e=>e.header),job?.groups,job?.reading,job?.recipe,
   job?.recipe_sheet,job?.recipe_range,job?.fraction,job?.baseline,c.partition,c.replicates,c.phases]);
}
// Identity is private to one verified source, never a legend label or a library slot.
function sampleKeys(c){
 const single=Array.isArray(c.y)?c.y:[c.y];
 if(c.phases)return c.y.flatMap(y=>c.phases.values.map(value=>JSON.stringify(['phase',c.x,y,c.phases.column,value])));
 if(c.partition)return c.partition.groups.map(g=>JSON.stringify(['partition',c.x,c.y,
   c.partition.sample_column,c.partition.condition_column,c.partition.cycle_column,g.sample,g.condition,g.cycle]));
 if(c.replicates)return [JSON.stringify(['repeat',c.x,...[...single].sort(),c.replicates.level_column,c.replicates.unit_column])];
 if(c.job)return c.job.groups.map(g=>JSON.stringify(['job',c.job.recipe_sheet,c.job.recipe_range,
     c.job.reading.group,c.job.reading.sample,c.job.reading.absorbance,c.job.recipe.group,c.job.recipe.sample,g]));
 if(c.group_by)return (c.group_values||[]).map(g=>JSON.stringify(['group',c.group_by,g,c.x,c.y]));
 if(c.segments?.length)return c.segments.map(s=>JSON.stringify(['segment',c.x,c.y,s.start,s.end]));
 return single.map((y,i)=>JSON.stringify([Array.isArray(c.x)?'pair':'shared',Array.isArray(c.x)?c.x[i]:c.x,y]));
}
function slotOrder(previous,next){
 if(previous.length!==next.length||!next.length||new Set(next).size!==next.length||
    new Set(previous).size!==previous.length)return null;
 const indexes=next.map(id=>previous.indexOf(id));
 return indexes.includes(-1)?null:indexes
}
function transferablePen(pen,kind){
 const keep=['color'];
 if(kind!=='line')keep.push('symbol','fill','symbol_size');
 if(kind!=='scatter')keep.push('line','line_width');
 return Object.fromEntries(keep.filter(k=>Object.hasOwn(pen,k)).map(k=>[k,pen[k]]))
}
function remapBase(current,order){
 const positions=order.map(i=>current?.[i]??i+1);
 return positions.every((v,i)=>v===i+1)?null:positions
}
function relocatedLook(order,prefix,old){
 const result={};
 if(old.fit_line)result.fit_line={...old.fit_line};
 order.forEach((src,i)=>{
  const value=old[prefix+(src+1)];
  if(value)result[prefix+(i+1)]={...value}
 });
 return result
}
let committedBindings='',confirmedSeries=null,mappingWait=false;
function clearBindings(){
 committedBindings='';confirmedSeries=null;mappingWait=false;
 $('moveDecision').hidden=true;$('moveTargets').replaceChildren()
}
function rememberSeries(p){
 const c=choose(),pens=p.style.series||[p.style];
 committedBindings=boundSlots;
 confirmedSeries={
  ids:sampleKeys(c), names:pens.map((_,i)=>p.legend?.[i]?.label||p.y.quantity),
  pens:copyValue(pens),kind:p.kind,prefix:c.segments?.length?'s':'y',
  labels:c.labels?.slice(),widths:c.error_columns?copyValue(c.error_columns):null
 }
}
function movePens(c,order,previous){
 const prefix=c.segments?.length?'s':'y';
 overrides=relocatedLook(order,prefix,overrides);
 styleOrder=remapBase(styleOrder,order);
 if(styleOrder)c.style_order=styleOrder.slice();else delete c.style_order;
 if(activePen&&activePen!=='fit_line'){
  const pos=order.indexOf(Number(activePen.slice(1))-1);
  activePen=pos<0?'':prefix+(pos+1)
 }
 inherited='';savedMap=null;clearHistory();
 if(Object.keys(overrides).length)c.style_overrides=copyValue(overrides);
 else delete c.style_overrides;
 confirmedSeries={...previous,ids:sampleKeys(c),prefix,pens:order.map(i=>previous.pens[i]),
    names:order.map(i=>previous.names[i]),labels:c.labels?.slice(),widths:c.error_columns?copyValue(c.error_columns):null};
 committedBindings=bindingKey(c)
}
function resolvePenMapping(c,previous){
 const box=$('moveTargets');box.replaceChildren();
 const targets=sampleKeys(c);
 const sourceNames=c.phases?.labels||c.partition?.groups.map(item=>item.label)||c.job?.groups||c.group_values||c.segments?.map(s=>s.label+' · '+s.start+'–'+s.end)||
   (Array.isArray(c.y)?c.y:[c.y]);
 $('moveDecision').hidden=false;
 const complete=targets.length===previous.ids.length&&new Set(targets).size===targets.length&&sourceNames.every(Boolean);
 $('applyMove').disabled=!complete;
 set('moveHelp',complete?'有系列无法按原列对应。请逐项指定要沿用的外观，或明确恢复基准。':
   '当前样品或坐标尚未选齐或重复。请完成换序，原始点线会跟随可核实的样品。');
 const controls=[];
 if(complete)targets.forEach((id,i)=>{
  const label=element('label','当前 '+(Array.isArray(c.x)?c.x[i]+' / ':'')+sourceNames[i]);
  const select=element('select','');select.add(new Option('请选择原版外观',''));
  previous.names.forEach((name,k)=>select.add(new Option(name+' · '+previous.pens[k].color,String(k))));
  select.selectedIndex=previous.ids.indexOf(id)+1;
  label.append(select);box.append(label);controls.push(select)
 });
 $('applyMove').onclick=()=>{
  if(!complete||bindingKey(choose())!==bindingKey(c))return;
  const values=controls.map(el=>el.value);
  if(values.includes('')||new Set(values).size!==values.length){
   set('moveHelp','请为每个系列选择一个不同的原版外观。');return
  }
  movePens(c,values.map(Number),previous);
  announce('已按你指定的对应关系迁移点线，正在重新核对。');update(0)
 };
 $('discardMove').onclick=()=>{
  clearBindings();inherited='';clearHistory();resetLook();
  announce('已按你的选择恢复内置基准。');update(0)
 }
}
function protectLook(c){
 const slots=bindingKey(c),prev=confirmedSeries;
 mappingWait=false;$('moveDecision').hidden=true;
 if(prev&&committedBindings&&committedBindings!==slots&&prev.kind===(c.kind||'scatter')){
  const next=sampleKeys(c),order=slotOrder(prev.ids,next);
  if(order&&order.some((src,i)=>src!==i)){
   movePens(c,order,prev);
   if(prev.labels&&c.labels&&!c.phases){
    const names=c.labels.map((_,i)=>prev.labels[order[i]]);
    const labels=c.job?names.map((_,i)=>$('jobLabel'+i)):c.group_by?
      [...$('groupRows').querySelectorAll('input')]:names.map((_,i)=>$('tag'+i));
    labels.forEach((el,i)=>{if(el)el.value=names[i]});c.labels=names;
    confirmedSeries.labels=names.slice();committedBindings=bindingKey(c)
   }
   announce('已按原列或原组保持图例和点线。切换风格时会更新基准色，手工微调仍跟随样品。')
  }else if(!order&&(refStyle||styleOrder||Object.keys(overrides).length)&&prev.ids.length===next.length){
   mappingWait=true;resolvePenMapping(c,prev)
  }
 }
 return bindingKey(c)
}
function issueText(value,max=250){
 if(value===null||value===undefined)return '';
 let s=String(typeof value==='object'?JSON.stringify(value):value);
 return s.length>max?s.slice(0,max)+'…':s
}
function issueLocation(d){
 const line=issueText(d.location,140);
 return line.replace(/^row\[(\d+)\]\.column\[(\d+)\]$/,(_,n,i)=>
   (n==='1'?'表头':'原行 '+n)+' · 第 '+i+' 列')
}
function diagnosticTarget(d){
 const key=d.field||d.location||'';
 if(/^optical(?:\.|$)/.test(key))return ['analysis',({'optical.reason':'lightReason','optical.reference':'lightReference','optical.blank':inverseMode()?'inverseBlank':'lightBlank','optical.confirmed':'lightConfirmed'})[key]||'opticalMode'];
 if(/^segments/.test(key))return ['analysis','segmentMode'];
 if(key==='connect_reason')return ['analysis','reason'];
 if(key==='temperature_range_k')return ['analysis','lowerK'];
 if(/^partition/.test(key))return ['data','sampleKey'];
 if(/^inverse\./.test(key))return ['analysis',inverseFields[key.slice(8)]||'inverseLow'];
 if(/^replicates/.test(key))return /reason|independent/.test(key)?['analysis','studyReason']:['data','dataShape'];
 if(key==='job.species_basis'||d.code==='JOB_SPECIES_REQUIRED')return ['data','jobSpecies'];
 const input=/^job\.(recipe|reading)\.(\w+)$/.exec(key);
 if(input)return ['data','cv-'+input[1]+'-'+input[2]];
 if(/^job\.(reason|confirm_baseline|fraction|baseline)/.test(key))return ['analysis','jobReason'];
 if(/^job\./.test(key))return ['data','recipeArea'];
 const width=/^error_columns\[(0|1)\](?:\.(source|definition|unit|header))?$/.exec(key);
 if(width){
  const id=({source:'widthSource',definition:'widthMeaning',unit:'widthUnit'})[width[2]]||'widthColumn';
  return ['analysis',id+(width[1]==='1'?'2':'')]
 }
 const label=/^labels\[(\d+)\]$/.exec(key);
 if(label)return ['data','tag'+label[1]];
 if(/^error/.test(key))return ['analysis','widthColumn'];
 if(/standard|^role/.test(key))return ['analysis','fitScope'];
 if(/connect|segments/.test(key))return ['analysis','reason'];
 if(/fit|reaction|temp|transform/.test(key))return ['analysis','fitReason'];
 return ['data',key==='x'?'x':'y']
}
function scientificIssues(diagnostics){
 const list=diagnostics.filter(d=>d.recovery||d.operation||d.observed!==undefined||d.consequence||d.expected_segments);
 if(!list.length)return;
 const box=$('reviewIssues');box.replaceChildren();box.hidden=false;
 const title=element('h3',list.every(d=>d.level==='needs_review')?'请补充实验依据':'先核对实验条件');box.append(title);
 const selected=list.slice(0,6);
 for(const d of selected){
  const item=element('div','');item.className='checkIssue';
  const place=issueLocation(d);
  const line=element('b',d.operation&&d.header?d.operation+' · '+d.header:issueText(d.reason,360));
  item.append(line);
  if(d.operation&&d.header&&d.reason&&(!d.observed||!d.expected||!d.consequence)){
   item.append(element('p',issueText(d.reason,360)))
  }
  const sample=d.code==='SAMPLE_WIDTH'||d.code==='SAMPLE_LABEL';
  const facts=[['位置',place],['当前',issueText(d.observed)],[sample?'对应响应':'需要',issueText(d.expected)],
    [d.basis_field==='fit_reason'?'拟合依据':'方法依据',issueText(d.basis,500)]];
  if(d.sample_ids?.length)facts.push(['涉及样号',d.sample_ids.slice(0,8).map(v=>issueText(v,64)).join('、')+
       (d.sample_ids.length>8?' 等 '+d.sample_ids.length+' 份':'')]);
  for(const [name,v] of facts)if(v){
   const row=element('div','');row.append(element('span',name),element('strong',v));item.append(row)
  }
  if(d.consequence)item.append(element('strong',issueText(d.consequence)));
  if(d.expected_segments?.length)item.append(element('p','原表阶段　'+segmentEvidence(d.expected_segments)));
  const edges=d.blocked_edges||d.edges;
  if(edges?.length)item.append(element('p','不应相连　'+edges.slice(0,6).map(v=>v.join(' → ')).join('、')));
  if(d.recovery)item.append(element('p',issueText(d.recovery)));
  if(d.source_rows?.length>1)item.append(element('p','涉及原行 '+rowList(d.source_rows)));
  if(isWorkbook()&&d.cells?.length>1)item.append(element('p','涉及单元格 '+rowList(d.cells)));
  if(d.code==='SAMPLE_WIDTH'||d.code==='SAMPLE_LABEL'){
   const group=String(d.field).match(/\[(\d+)\]/);
   const control=diagnosticTarget(d)[1];
   const role=control.startsWith('tag')?'图例':control.startsWith('widthSource')?'半宽来源':
     control.startsWith('widthMeaning')?'半宽定义':'半宽列';
   if(group){
    const fix=element('button','检查第 '+(1+Number(group[1]))+' 组'+role);
    fix.type='button';fix.onclick=()=>focusIssue(d);item.append(fix)
   }
  }
  box.append(item)
 }
 if(list.length>selected.length)box.append(element('p','共 '+list.length+' 处待核对，先处理以上各项。'));
 const d=selected[0],row=d.source_rows?.[0];
 const commands=element('div','');commands.className='row checkActions';
 function focusIssue(problem){
  const [section,id]=diagnosticTarget(problem);
  showPanel(section);const control=$(id);
  const target=control&&!control.disabled&&control.getClientRects().length?control:$('formNav');
  target.scrollIntoView({block:'center'});target.focus({preventScroll:true})
 }
 if(d.code!=='SAMPLE_WIDTH'&&d.code!=='SAMPLE_LABEL'){
  const [section]=diagnosticTarget(d);
  const edit=element('button',section==='data'?'检查选列':'检查分析设置');
  edit.onclick=()=>focusIssue(d);commands.append(edit)
 }
 const proposed=list.find(item=>item.expected_segments?.length)?.expected_segments;
 if(proposed&&seriesCount===1&&!studyMode()&&!jobMode()&&[2,3].includes(proposed.length)){
  const src=st.source.columns.filter(c=>{
   const parts=c.segment_candidates||[];
   return parts.length===proposed.length&&parts.every((p,i)=>p.start===proposed[i].start&&
     p.end===proposed[i].end&&p.label===proposed[i].label)
  });
  if(src.length===1){
   const propose=element('button','按「'+src[0].header+'」重填分段');
   propose.onclick=()=>{
    if(busy||anchor||box.hidden)return;
    showPanel('analysis');$('segmentMode').value=String(src[0].column);renderSegments();
    $('connect').checked=false;update(0);
    const target=$('segmentMode');target.scrollIntoView({block:'center'});target.focus({preventScroll:true})
   };
   commands.append(propose)
  }
 }
 if(chartKind!=='scatter'&&!studyMode()&&!jobMode()&&!fitEnabled()&&!$('useWidth').checked&&
    /^(segments|connect)/.test(d.field||d.location||'')){
  const scatter=element('button','先看不连线的原始点');
  scatter.onclick=()=>{
   if(busy||anchor||box.hidden)return;
   $('segmentMode').value='';renderSegments();$('reason').value='';
   chooseKind('scatter');update(0);announce('已按你的选择只看原始点。请核对图例和原行后再确认。')
  };
  commands.append(scatter)
 }
 const recipe=String(d.field||'').startsWith('job.recipe');
 if(!recipe){
  const pos=st.source.record_lines?.indexOf(row)??-1;
  const original=element('button',pos>=0?'定位原行 '+row:'核对原表');
  original.onclick=()=>viewSourcePage(pos>=0?Math.floor(pos/40)+1:1,pos>=0?row:null);
  commands.append(original)
 }
 box.append(commands);
 const jump=$('showConflict');jump.hidden=false;
 jump.textContent=list.every(d=>d.level==='needs_review')?'查看待补条件 ↑':'查看冲突与修正方法 ↑';
 jump.onclick=()=>{
  if(box.hidden)return;
  box.scrollIntoView({block:'center'});box.focus({preventScroll:true})
 };
 $('empty').hidden=true;
 set('chartTitle','已暂停当前方案');
 set('kindHint','核对前不生成图件或估计值');
 set('facts','不删除记录，不自动更改计算方法');
 set('detail',issueText(d.recovery||d.reason,140));
}
function describeFailure(r){
 const phase={verify_confirmation:'核对确认记录',native_worker:'原生执行或回执核验',publish:'核对交付文件'};
 const hint=r.native_execution==='UNKNOWN'?'原生执行状态不明。请先核对本次目录与 Origin 会话，勿直接重试。':
 r.native_execution==='FINISHED'?'原生程序已返回，但交付未通过，请勿使用本次图件。':'本次未启动 Origin。';
 return [phase[r.stage]||'本次任务',r.message,hint].join('　')
}
function resetConflictView(){
 $('reviewIssues').hidden=true;$('reviewIssues').replaceChildren();
 $('showConflict').hidden=true;$('showConflict').onclick=null;
 clearScienceSummary()
}

function segmentEvidence(parts){
 return parts.map(p=>p.label+' '+p.start+'–'+p.end).join('　·　')
}
function clearScienceSummary(){
 $('scienceSummary').hidden=true;$('scienceBody').replaceChildren()
}
function scienceFacts(p,c){
 const rows=[],add=(name,value)=>rows.push([name,String(value)]);
 if(p.inverse){
  const v=p.inverse;
  add('入模原列',p.x.header+' → '+p.y.header+(p.optical?'，以换算后的 A 为响应':'，使用所选响应原值，不自动换算'));
  add('测液范围',v.x_range.join(' 至 ')+' '+v.x_unit+'，先判区间再还原倍数');
  if(p.optical)add('边界核对','按原始透光率与全部入模标准的拟合端点判定，等于端点时纳入。');
  add('稀释',v.dilution_column?'逐行取「'+v.dilution_column+'」':'统一 '+v.dilution+' 倍');
  add('空白',v.blank==='none'?'方法无需扣除':'已在上游扣除，本次不再扣');
  add('质控',v.qc_value?'绝对偏差 ≤ '+v.qc_tolerance+' '+v.x_unit:'未指定质控，不作合格判定');
  add('方法',v.reason);
 }else if(p.job){
  add('读数',p.job.reading.absorbance+(p.optical?' → 换算吸光度 A':' → 原始吸光度 A，不在此处转换透光率'));
  add('配对','按组别和样号核对配方，计算'+(p.job.fraction==='ligand'?'配体':'金属')+'物质的量分数');
  add('端点',p.corrected_rows?'每组独立基线。'+p.job.reason:p.optical?'仅显示换算吸光度':'仅展示原始读数')
 }else if(p.arrhenius){
  add('入模原列',p.temperature.header+'、'+p.rate.header+' → 1/T、ln[k/(1 s⁻¹)]');
  add('适用温区',p.arrhenius.temperature_range_k.join(' 至 ')+' K');
  add('模型',p.arrhenius.reason)
 }else if(p.replicates){
  const r=p.replicates;
  add('原始读数',r.axes.map(col=>col.header).join('、'));
  add('分组',r.layout==='long'?'水平「'+r.level_column+'」，独立编号「'+r.unit_column+'」':'按原行，重复 X 不合并');
  add('统计',statName(r.mode)+(r.reason?'。'+r.reason:''))
 }else if(p.phases){
  add('按原列分阶段',p.phases.column+' · '+p.phases.values.join(' → '));
  for(const t of p.traces)add(t.label,t.y.header+'，原行 '+rowList(t.source_rows)+(p.connect?'，'+t.edges.length+' 对段内连接':'，仅点'))
 }else if(p.partition){
  add('分轨迹',[p.partition.sample_column,p.partition.condition_column,p.partition.cycle_column].filter(Boolean).join(' × '));
  for(const t of p.traces)add(t.label,'原行 '+rowList(t.source_rows)+(p.connect?'，'+t.edges.length+' 对组内连接':'，仅点'))
 }else if(p.calibration||p.standards){
  add('参与分析',p.x.header+' → '+p.y.header+'，仅标准点');
  add('方法',p.calibration?p.calibration.reason:'不计算拟合曲线')
 }else if(p.connect||p.segments?.length){
  add('原始坐标',[c.x,c.y].flat().join('、'));
  if(p.segments?.length)add('原行阶段',segmentEvidence(p.segments));
  else if(!p.traces)add('行域','按各列原序绘制，未拆阶段')
 }
 if(p.optical){
  add('换算',opticalLabel(p.optical)+' · 同一参比 '+p.optical.reference);
  add('换算依据',p.optical.reason)
 }
 if(p.errors)for(const [i,e] of p.errors.entries()){
  const label=p.legend[i].label,axis=p.ys[i],pen=p.style.series[i];
  const fill=pen.fill==='solid'?'实心':'空心';
  const shape=({circle:'圆',square:'方形',triangle:'三角',diamond:'菱形'})[pen.symbol]||pen.symbol;
  add(label,axis.header+' ± '+e.header+'　·　'+pen.color+' '+fill+shape+'　·　'+e.source+'　·　'+e.definition)
 }
 if(p.connect)add('连接依据',p.connect_reason);
 return rows
}
function showScienceSummary(p,c){
 const detail=$('scienceSummary'),facts=scienceFacts(p,c);
 detail.hidden=!facts.length||!!anchor;
 if(detail.hidden)return;
 set('scienceHeading','核对原列与实际处理 · '+facts[0][0]);
 const body=$('scienceBody');body.replaceChildren();
 for(const [name,v] of facts){
  const row=element('div','');row.append(element('b',name),element('span',v));body.append(row)
 }
}

function moveWidths(previous,order){
 delete explicitUnits.width;delete explicitUnits.width2;
 restoreErrors(order.map(i=>previous.widths[i]),true);
 updateParents()
}
function exchangeSeries(i,stacks){
 if(busy||anchor||mappingWait)return;
 if(phasedMode()){exchangePhaseSamples();return}
 const j=i+1,c=choose(),ids=sampleKeys(c),order=ids.map((_,k)=>k);
 if(j>=ids.length||new Set(ids).size!==ids.length)return;
 rememberExchange(c,stacks);
 [order[i],order[j]]=[j,i];
 const exchange=fields=>{
  const a=fields[i],b=fields[j];
  [a.value,b.value]=[b.value,a.value]
 };
 if(c.job){
  exchange([$('jobGroup0'),$('jobGroup1')]);exchange([$('jobLabel0'),$('jobLabel1')]);
  clearJobProof()
 }else if(grouped()){
  exchange(groupFields());exchange([...$('groupRows').querySelectorAll('input')])
 }else{
  exchange(ys());if(paired())exchange(xs());
  exchange(ys().map((_,n)=>$('tag'+n)));
  if(c.error_columns)moveWidths({widths:c.error_columns},order)
 }
 if(chartKind!=='scatter')$('connect').checked=false;
 if(!confirmedSeries&&inherited)inherited='';
 announce('顺序已调换。请核对图例、原列和分析条件。');update(0)
}
function refreshReorder(c){
 const box=$(c.job?'jobReorder':'seriesReorder');
 if(c.replicates||c.partition){box.hidden=true;return}
 const labels=c.job?.groups||c.group_values||(Array.isArray(c.y)?c.y:[]);
 const count=labels.length;
 box.hidden=count<2;
 const ready=labels.every(Boolean)&&new Set(labels).size===count&&
     (!Array.isArray(c.x)||c.x.every(Boolean)&&new Set(c.x).size===count);
 if(box.childElementCount!==count-1){
  box.replaceChildren();
  for(let i=0;i<count-1;i++){
   const button=element('button',count===2?'⇅ 调换两个样品':'⇅ 调换第 '+(i+1)+'、'+(i+2)+' 组');
   button.type='button';button.onclick=()=>exchangeSeries(i);box.append(button)
  }
 }
 for(const b of box.children)b.disabled=!ready
}
