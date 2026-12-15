/* Keep validation and chart decisions tied to the current local source. */
function bindingKey(c){
 const job=c.job;
 return JSON.stringify([c.x,c.y,c.labels,c.segments,c.group_by,c.group_values,
   c.error_column,c.error_columns?.map(e=>e.header),job?.groups,job?.reading,job?.recipe,
   job?.recipe_sheet,job?.recipe_range,job?.fraction,job?.baseline,c.partition,c.replicates]);
}
// Identity is private to one verified source, never a legend label or a library slot.
function sampleKeys(c){
 const single=Array.isArray(c.y)?c.y:[c.y];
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
 const sourceNames=c.partition?.groups.map(item=>item.label)||c.job?.groups||c.group_values||c.segments?.map(s=>s.label+' · '+s.start+'–'+s.end)||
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
   if(prev.labels&&c.labels){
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
 if(/^partition/.test(key))return ['data','sampleKey'];
 if(/^inverse\./.test(key))return ['analysis',inverseFields[key.slice(8)]||'inverseLow'];
 if(/^replicates/.test(key))return /reason|independent/.test(key)?['analysis','studyReason']:['data','dataShape'];
 if(key==='job.species_basis'||d.code==='JOB_SPECIES_REQUIRED')return ['data','jobSpecies'];
 const input=/^job\.(recipe|reading)\.(\w+)$/.exec(key);
 if(input)return ['data','cv-'+input[1]+'-'+input[2]];
 if(/^job\.(reason|confirm_baseline|fraction|baseline)/.test(key))return ['analysis','jobReason'];
 if(/^job\./.test(key))return ['data','recipeArea'];
 if(/^error_columns\[1\]/.test(key))return ['analysis','widthColumn2'];
 if(/^error/.test(key))return ['analysis','widthColumn'];
 if(/standard|^role/.test(key))return ['analysis','fitScope'];
 if(/connect|segments/.test(key))return ['analysis','reason'];
 if(/fit|reaction|temp|transform/.test(key))return ['analysis','fitReason'];
 return ['data',key==='x'?'x':'y']
}
function scientificIssues(diagnostics){
 const list=diagnostics.filter(d=>d.recovery||d.operation||d.observed!==undefined);
 if(!list.length)return;
 const box=$('reviewIssues');box.replaceChildren();box.hidden=false;
 const title=element('h3','先核对实验条件');box.append(title);
 const selected=list.slice(0,6);
 for(const d of selected){
  const item=element('div','');item.className='checkIssue';
  const place=issueLocation(d);
  const line=element('b',d.operation&&d.header?d.operation+' · '+d.header:issueText(d.reason,360));
  item.append(line);
  const facts=[['位置',place],['当前',issueText(d.observed)],['需要',issueText(d.expected)]];
  for(const [name,v] of facts)if(v){
   const row=element('div','');row.append(element('span',name),element('strong',v));item.append(row)
  }
  if(d.recovery)item.append(element('p',issueText(d.recovery)));
  if(d.source_rows?.length>1)item.append(element('p','涉及原行 '+rowList(d.source_rows)));
  if(isWorkbook()&&d.cells?.length>1)item.append(element('p','涉及单元格 '+rowList(d.cells)));
  box.append(item)
 }
 if(list.length>selected.length)box.append(element('p','共 '+list.length+' 处待核对，先处理以上各项。'));
 const d=selected[0],row=d.source_rows?.[0];
 const commands=element('div','');commands.className='row checkActions';
 const [section,id]=diagnosticTarget(d);
 const edit=element('button',section==='data'?'检查选列':'检查分析设置');
 edit.onclick=()=>{
  showPanel(section);const control=$(id);
  const target=control&&!control.disabled&&control.getClientRects().length?control:$('formNav');
  target.scrollIntoView({block:'center'});target.focus({preventScroll:true})
 };
 commands.append(edit);
 const recipe=String(d.field||'').startsWith('job.recipe');
 if(!recipe){
  const pos=st.source.record_lines?.indexOf(row)??-1;
  const original=element('button',pos>=0?'定位原行 '+row:'核对原表');
  original.onclick=()=>viewSourcePage(pos>=0?Math.floor(pos/40)+1:1,pos>=0?row:null);
  commands.append(original)
 }
 box.append(commands);
 $('empty').hidden=true;
 set('chartTitle','已暂停当前方案');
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
}

function moveWidths(previous,order){
 delete explicitUnits.width;delete explicitUnits.width2;
 restoreErrors(order.map(i=>previous.widths[i]),true);
 updateParents()
}
function exchangeSeries(i){
 if(busy||anchor||mappingWait)return;
 const j=i+1,c=choose(),ids=sampleKeys(c),order=ids.map((_,k)=>k);
 if(j>=ids.length||new Set(ids).size!==ids.length)return;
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
