/* Same-source suggestions and full-page alternatives use the real preview route.
   No choice, approval or execution token is taken from an example or preview. */
let structureEpoch=0,finishEpoch=0,finishReference=null;
function resetStructureCards(){
 ++structureEpoch;$('structureChoices').replaceChildren();$('structureChoices').hidden=true
}
const makePart=(tag,cls,text)=>{const el=element(tag,text||'');el.className=cls;return el};
function drawSpecimen(parent,p,page,what){
 const sheet=makePart('div','miniSheet');parent.append(sheet);
 const el=svg(sheet,'svg',{role:'img','aria-label':what,preserveAspectRatio:'xMidYMid meet'});
 const frame=paperSpec(page);
 el.style.aspectRatio=frame.width+'/'+frame.height;
 renderPlot(p,el,element('div',''),frame)
}
function candidateColumns(c){
 return c.x+' → '+[c.y].flat().join('、')
}
function structureCaption(item){
 const c=item.choice||{};
 if(item.truncated)return '已检查前 '+item.checked_rows+' 条，需另核完整原表。';
 if(item.missing?.length)return item.reason;
 if(c.phases)return '共用 '+c.phases.column+'　·　'+c.phases.values.join(' / ');
 if(c.partition)return [c.partition.sample_column,c.partition.condition_column,c.partition.cycle_column].filter(Boolean).join(' × ');
 return '不加阶段、分组或分析'
}
function showStructureCards(src,s,given){
 if(!s.structures?.length||plan||anchor||refStyle||chartKind!=='scatter'||hasScreen()||
    $('useWidth').checked||$('segmentMode').value||st.proposal&&!st.proposal.draft||
    given.kind&&given.kind!=='scatter'||given.connect===true||
    Object.keys(given).some(k=>!['x','y','formats','page','preset','data_kind','x_unit','y_unit','y_quantity',
      'kind','connect','requirements'].includes(k)))return false;
 const selectedX=$('x').value,selectedY=ys().map(s=>s.value);
 const cards=s.structures.filter(v=>{
  const c=v.choice;
  if(!c||v.truncated||v.missing?.length||!c.x||!c.y)return false;
  const intent=given.requirements;
  if(intent?.errors==='dual'||intent?.structure&&intent.structure!==(v.mode==='raw'?'shared':v.mode))return false;
  if(v.sha256!==src.sha256||v.range_sha256&&v.range_sha256!==src.range_sha256)return false;
  if(selectedX&&selectedX!==c.x)return false;
  return selectedY.every((header,i)=>!header||header===[c.y].flat()[i])
 });
 if(!cards.some(v=>v.mode!=='raw'))return false;
 const session=st.session,cycle=structureEpoch;
 const box=$('structureChoices');box.hidden=false;
 for(const item of cards.slice(0,3)){
  const c=copyValue(item.choice),panel=makePart('article','structureCard');
  const tracks=item.tracks||[],hasTracks=item.mode!=='raw';
  const count=tracks.length;
  const title=hasTracks?count+' 条轨迹 · '+item.title:item.title;
  const page=makePart('div','candidateThumb');
  const info=makePart('div','candidateInfo');
  const caption=makePart('p','candidateAxes',candidateColumns(c));
  const proof=makePart('small','candidateReason',structureCaption(item));
  info.append(element('h3',title),caption,proof);
  if(hasTracks){
   const ids=makePart('div','trackChips');
   for(const track of tracks){
    const chip=element('span',track.label+'　'+track.n+' 点');
    chip.title='原行 '+rowList(track.source_rows);ids.append(chip)
   }
   info.append(ids)
  }
  if(hasTracks){
   const origin=makePart('details','candidateEvidence');
   origin.append(element('summary','查看各组的原列和原行'));
   for(const t of tracks){
    origin.append(element('p',t.label+'　X 第 '+t.x_column+' 列　Y 第 '+t.y_column+' 列　原行 '+rowList(t.source_rows)))
   }
   info.append(origin)
  }
  const b=makePart('button',hasTracks?'primary':'',hasTracks?'采用坐标与分组':'只看原始点');
  b.type='button';
  const safe=()=>cycle===structureEpoch&&src===st.source&&session===st.session&&!anchor&&panel.isConnected;
  b.onclick=()=>{
   if(!safe()||busy||plan)return;
   if(chartKind!=='scatter'||hasScreen()||$('useWidth').checked||segments().length||refStyle||
      grouped()||paired()||studyMode()||jobMode()){
    guideVisible(false);announce('已手动改变数据或分析，请按当前设置核对。未替换为建议。',true);return
   }
   if($('x').value!==selectedX||JSON.stringify(ys().map(v=>v.value))!==JSON.stringify(selectedY)){
    suggestTable(true);return
   }
   const xu=explicitUnits.x_unit,yu=explicitUnits.y_unit;
   clearBindings();guideVisible(false);resetWidths();resetFit();selectAxes(c);
   chooseKind('scatter');$('reason').value='';$('connect').checked=false;
   if(xu)$('x_unit').value=xu;if(yu)$('y_unit').value=yu;
   if(given.y_quantity)$('yQuantity').value=given.y_quantity;
   showPanel('data');resetStructureCards();update(0);
   announce(hasTracks?'已带入坐标和分组。请核对原表、各组邻点及连接设置。':'已采用原值坐标。未从建议中带入分组、连接或拟合。');
   $('work').scrollIntoView({block:'start'})
  };
  panel.append(info,b,page);box.append(panel);
  if(!$('dataKind').value||src.row_count>2400){
   page.textContent=src.row_count>2400?'采用后核对全部观测':'请先核实数据类别';continue
  }
  const q={...c,data_kind:$('dataKind').value,preset:style};
  for(const key of ['x_unit','y_unit','y_quantity'])if(given[key])q[key]=given[key];
  page.textContent='核对本表…';
  api('preview',{session,choice:q,known:[]}).then(p=>{
   if(!safe())return;
   if(p.token||p.kind!=='scatter'||p.connect||p.calibration||p.arrhenius)throw Error('不能自动采用分析选项');
   page.replaceChildren();drawSpecimen(page,p,'origin_default',title+' · 仅散点建议')
  }).catch(e=>{
   if(!safe())return;
   page.textContent='需手动核对';proof.textContent=e.message;b.disabled=true
  })
 }
 return true
}
function proposalForPurpose(selection,purpose){
 const request=copyValue(selection);
 delete request.style_ref;
 request.preset=purpose.preset;
 request.formats=purpose.formats.slice();
 if(purpose.page==='origin_default')delete request.page;else request.page=purpose.page;
 return request
}
function purposeFacts(p,item){
 const names=penEntries(p);
 const top=item.page==='85mm'&&names.length>1&&names.some(e=>countUnits(e.name)>8);
 const tips=[];
 if(names.length>1)tips.push(top?'长图例预计移到上方':'图例预计在右侧');
 if(names.some(e=>countUnits(e.name)>13)||[axisCaption(p.x),axisCaption(p.y)].some(s=>countUnits(s)>17))
  tips.push('长文字请检查留白');
 if(p.errors||p.error)tips.push('短误差棒可能与点形重合');
 if(cachedStats?.overlaps)tips.push('重合点保留，须核原行');
 if(customMono(p))tips.push('含彩色微调');
 return tips.join('。')||'图页比例按目标预估'
}
function finishText(page){
 if(page==='85mm')return 'PDF 总宽 85 mm · 出图核 ≥7 pt';
 if(page==='16:9')return '2400 × 1350 · 出图核 ≥12 pt';
 return 'Origin 默认页 · 核对实际排版'
}
function closeFinish(key){
 const panel=$('finishPanel');
 if(!panel.open)return;
 ++finishEpoch;panel.close();$('finishChoices').replaceChildren();finishReference=null;
 if(key)setPurpose(key);else if(!busy)update(0)
}
async function renderFinishes(alsoDaily=false){
 const target=finishReference;
 if(!target||!$('finishPanel').open)return;
 const {current,choice,session}=target;
 const box=$('finishChoices');box.replaceChildren();
 const cycle=++finishEpoch;
 const safe=()=>cycle===finishEpoch&&finishReference===target&&session===st.session&&$('finishPanel').open;
 const keys=alsoDaily?['daily','print','paper','talk']:['print','paper','talk'];
 box.classList.toggle('four',alsoDaily);
 $('dailyFinish').textContent=alsoDaily?'只看三种常用规格':'也看日常双格式';
 const seen=new Set();let total=0;
 set('finishStatus','正在逐版复核原件与图形含义…');
 const entries=keys.map(k=>{
  const item=purposes[k],panel=makePart('article','finishCard');
  const head=makePart('div','finishCardHead');
  head.append(element('h3',item.title),makePart('span','finishBadge',formatName(fromFormats(item.formats))));
  panel.append(head,makePart('div','finishSpec',finishText(item.page)),makePart('div','finishGraph','正在核对本表…'));
  box.append(panel);return {k,item,panel}
 });
 for(const {k,item,panel} of entries){
  const plot=panel.querySelector('.finishGraph');
  if(!safe())return;
  try{
   const next=await api('preview',{session,choice:proposalForPurpose(choice,item),known:core(current)});
   if(!safe())return;
   if(next.token||core(next).join()!==core(current).join()||!next.reuse_rows||
      next.delivery.page!==item.page||next.delivery.formats.join()!==item.formats.join()){
    throw Error('本表、分析或交付已变化。请重新核对。')
   }
   const p={...current,style:next.style,delivery:next.delivery,requirement_check:next.requirement_check};
   const key=JSON.stringify([signature(p),item.page,item.formats]);
   if(seen.has(key)){panel.remove();continue}
   seen.add(key);
   plot.replaceChildren();
   const graphs=p.job&&p.corrected_rows?[jobPlot(p,'raw'),jobPlot(p,'corrected')]:[p];
   for(const g of graphs)drawSpecimen(plot,g,item.page,item.title+' · '+g.y.quantity+'试排');
   const zoom=makePart('button','link finishZoom','放大'+item.title+'试排');
   zoom.type='button';zoom.onclick=()=>{
    if(!safe())return;
    set('specimenTitle',item.title+' · '+deliveryLabel(item));
    set('specimenNote',purposeFacts(p,item)+'。'+finishText(item.page)+'。此处只预估排版，正式文件以 Origin 导出为准。');
    const box=$('specimenPages');box.replaceChildren();
    for(const g of graphs)drawSpecimen(box,g,item.page,g.y.quantity);
    $('specimenZoom').showModal();$('specimenZoom').scrollTop=0
   };
   panel.append(zoom,makePart('p','finishDesc',purposeFacts(p,item)));
    if(p.requirement_check){
     const fits=p.requirement_check.matched;
     panel.append(makePart('div',fits?'goal-match':'goal-conflict',fits?'符合当前图件要求':'可比较 · '+goalDiffText(p.requirement_check,p)))
    }
    const pens=penEntries(p);
    const widths=p.errors?'　·　两组误差棒':p.error?'　·　含误差棒':'　·　无误差棒';
    panel.append(makePart('p','finishDesc',pens.map(v=>v.name+' '+v.pen.color).join('　')+widths));
   const hold=st.native&&next.native_issue;
   const cap=hold?'原生条件待核实':st.native?'确认后含 OPJU · '+graphs.length+' 个图页':'当前只存计划 · 拟出 '+graphs.length+' 个图页';
   panel.append(makePart('p','finishFiles',cap));
    panel.append(makePart('p','finishDesc',(st.native?'交付　':'拟出　')+p.delivery.files.join('、')+
      (item.formats.length===1?'。'+(item.formats[0]==='pdf'?'PNG':'PDF')+' 仅供核验。':'')));
   if(hold)panel.append(makePart('small','finishBlocked',next.native_issue));
   const take=makePart('button','primary','采用'+item.title);
   take.disabled=!!hold;
   take.onclick=()=>{if(safe()&&!busy&&!hold)closeFinish(k)};
   panel.append(take);total++
  }catch(e){
   if(!safe())return;
   plot.replaceChildren(makePart('p','finishBlocked',e.message))
  }
 }
 if(safe())set('finishStatus',total+' 版已核对同一组数据。'+(choice.style_ref?'采用后将换成内置基准。':'')+
    (choice.style_overrides?'保留本表的手动微调。':'')+'返回不改当前选项。')
}
async function openFinish(){
 if(!plan||busy||anchor||mappingWait)return;
 const {token,run,target,...current}=plan;
 const choice=choose(),session=st.session;
 clearTimeout(timer);++sequence;lock(true);
 try{await api('cancel',{})}catch(e){problem(e.message);return}finally{lock(false)}
 plan=null;$('save').disabled=$('draw').disabled=true;$('chooseFinish').disabled=true;
 finishReference={current,choice,session};
 set('finishSource',st.source.name+'　·　'+$('facts').textContent);
 const dlg=$('finishPanel');dlg.showModal();dlg.scrollTop=0;
 await renderFinishes()
}
$('showRouteTable').onclick=()=>{
 if(!plan||(!plan.phases&&!plan.partition))return;
 const d=$('traceDetails');d.open=true;d.scrollIntoView({block:'start'});
 d.querySelector('summary').focus({preventScroll:true})
};
$('shrinkSpecimen').onclick=()=>$('specimenZoom').close();
$('specimenZoom').onclose=()=>$('specimenPages').replaceChildren();
$('chooseFinish').onclick=openFinish;
$('dailyFinish').onclick=()=>renderFinishes(!$('finishChoices').classList.contains('four'));
$('backFinish').onclick=()=>closeFinish();
$('finishPanel').oncancel=e=>{e.preventDefault();closeFinish()};

// A short original can be checked in one place. Large tables retain the
// complete, paginated source and trace views rather than a partial ledger.
let reviewedTrace=null;
function traceShortcut(p){
 const enabled=!anchor&&(p.partition||p.phases)&&st.source.row_count<=40;
 $('traceBar').hidden=!enabled;
 if(enabled){
  const pairs=p.traces.reduce((n,t)=>n+Math.max(0,t.source_rows.length-1),0);
  set('traceStats',p.traces.length+' 条轨迹 · '+p.rows.length+' 点 · '+
      (p.connect?'已连 '+pairs+' 对':'仅点，'+pairs+' 对组内邻点待核'));
 }
}
function traceLedger(p,original){
 const cells=new Map(original.map(([n,...items])=>[n,items]));
 const addresses=new Map();
 const entries=[];
 for(const t of p.traces){
  for(const [i,n] of t.source_rows.entries()){
   const raw=cells.get(n),v=p.rows[t.first-1+i];
   if(!raw||v[0]!==n||Number(raw[t.x.column-1])!==v[1]||Number(raw[t.y.column-1])!==v[2]){
    throw Error('原行与图上的读数不一致，请重新核对原件。')
   }
   const point=JSON.stringify([v[1],v[2]]),key=n+' / '+t.y.column;
   const next=t.source_rows[i+1];
   if(p.connect&&next!==undefined&&
      (t.edges[i]?.[0]!==n||t.edges[i]?.[1]!==next))throw Error('相邻记录发生变化，请重新选择。');
   const rec={n,key,t,raw,point,next};
   if(!addresses.has(point))addresses.set(point,[]);
   addresses.get(point).push(rec);entries.push(rec)
  }
 }
 if(entries.length!==p.rows.length||p.connect&&
    p.traces.some(t=>t.edges.length!==t.source_rows.length-1))throw Error('观测或邻接数量变化。');
 return {entries,addresses}
}
function paintLedger(p,original){
 const {entries,addresses}=traceLedger(p,original);
 const table=$('traceLedger');table.replaceChildren();
 const tr=element('tr','');
 const h=element('thead',''),body=element('tbody','');
 const xls=isWorkbook(),id=st.source.headers.findIndex(a=>a.startsWith('原记录行'));
 const labels=['轨迹',xls?'原表行':id<0?'CSV 原行':'值表行',...(id<0?[]:['仪器原行']),
   'X 原值','Y 原值',id>=0?(p.connect?'接至值表行':'下一值表行'):p.connect?'接到行':'下一原行',xls?'重合的 Y 原格':id>=0?'重合值表行 / Y 列':'重合原行 / Y 列',...st.source.headers];
 for(const name of labels)tr.append(element('th',name));h.append(tr);table.append(h,body);
 let pos=0;
 for(const e of entries){
  const {n,t,raw,point,next}=e;
  const same=addresses.get(point);
  const row=element('tr','');
  if(same.length>1)row.classList.add('overlapped');
  if(!next)row.classList.add('breakAfter');
  const position=axis=>xls?axis.excel_column+n:'列 '+axis.column;
  const values=[t.label,n,...(id<0?[]:[raw[id]]),
   raw[t.x.column-1]+' ('+position(t.x)+')',raw[t.y.column-1]+' ('+position(t.y)+')',
   next===undefined?'断开':'→ '+next,same.length>1?same.filter(v=>v!==e).map(v=>xls?v.t.y.excel_column+v.n:v.key).join('、'):'—',...raw];
  for(const value of values)row.append(element('td',String(value)===''?'（空）':String(value)));
  body.append(row);if(next!==undefined)pos++
 }
 set('traceSheetCaption',st.source.name+' · '+entries.length+' 个观测，'+addresses.size+
  ' 个不同坐标。'+(p.connect?'已连 ':'待核 ')+pos+' 对组内邻点，跨组 0 对。');
 set('traceSheetNotes',(id>=0?'相邻记录对应值表行。仪器原行另列，按原记录行追溯。':'原行与两个原列逐点核对。')+'横向可看全部原文。'+
   (entries.length>addresses.size?'底色标出坐标相同的各条记录，仍逐条保留。':'')+
   (p.connect?'已按列出的相邻对连接。':'现在只画散点。下一原行表示可核对的相邻记录，未选择前不会连接。'))
}
$('auditTraces').onclick=async()=>{
 if(busy||anchor||!plan||(!plan.phases&&!plan.partition))return;
 const current=plan;lock(true);
 try{
  const packet=await api('source-page',await sourceBound({page:1}));
  if(plan!==current||packet.pages!==1||packet.sha256!==st.source.sha256)throw Error('原表已经变化，请重选来源。');
  paintLedger(current,packet.rows);
  $('traceApproval').hidden=!!current.connect;
  $('traceReason').value=$('reason').value;
  $('traceAccept').checked=false;$('traceApply').disabled=true;
  reviewedTrace=current;$('traceSheet').showModal();$('traceSheet').scrollTop=0
 }catch(e){
  plan=null;$('draw').disabled=$('save').disabled=true;
  unavailable(e.message,true);problem(e.message)
 }finally{lock(false)}
};
$('traceReason').oninput=()=>{$('traceAccept').checked=false;$('traceApply').disabled=true};
$('traceAccept').onchange=()=>{$('traceApply').disabled=!$('traceAccept').checked||!$('traceReason').value.trim()};
$('traceApply').onclick=()=>{
 if(!reviewedTrace||plan!==reviewedTrace||!$('traceReason').value.trim()||!$('traceAccept').checked||busy||anchor)return;
 const reason=$('traceReason').value.trim();
 $('traceSheet').close();chooseKind('linesymbol');$('reason').value=reason;
 $('connect').checked=true;showPanel('analysis');update(0);
 $('work').scrollIntoView({block:'start'})
};
$('closeTraceSheet').onclick=()=>$('traceSheet').close();
$('traceSheet').onclose=()=>{reviewedTrace=null;$('traceLedger').replaceChildren()};
