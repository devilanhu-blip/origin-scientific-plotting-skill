/* Drafts hold choices only. Source bytes, plan authority and output are rechecked separately. */
let draftTab=false,focusedDraft=null,mapState=null,refreshAfterDrawer=false,borrowIntent=false;
let memoWriting=false;

function noteTask(message){
 const n=$('sourceBasis');n.hidden=!message;n.textContent=message||''
}
function restoredSource(data){
 const p=data.proposal;
 noteTask(p?.local_draft?'已按同内容原件复核草稿。'+(p.draft_note?'备注　'+p.draft_note+'。':'')+'生成前请核对列、单位和方法。':'')
}
function draftOptions(){
 const q=copyValue(choose());
 for(const k of ['similar_roles_sha256','acknowledge_similar_roles'])delete q[k];
 function clean(obj){
  for(const [k,v] of Object.entries(obj)){
   if(k==='requirements')continue;
   if(v==null||v===''||v===false){delete obj[k];continue}
   if(Array.isArray(v)){
    if(v.every(x=>x===''||x==null)){delete obj[k];continue}
    if(v.some(x=>x===''||x==null))throw Error('有一组选项只填了一部分。请填齐这一组或清空后留待下次填写。');
    for(const item of v)if(item&&typeof item==='object')clean(item)
   }else if(typeof v==='object')clean(v)
  }
 }
 clean(q);
 // Invalid numbers are never silently reinterpreted as absent numeric fields.
 const numeric=q.inverse?['inverseLow','inverseHigh','inverseSlope','inverseFactor','inverseTolerance']:
  q.fit==='arrhenius'?['lowerK','upperK']:[];
 for(const id of numeric){
  const f=$(id);
  if(f&&!f.disabled&&f.value.trim()&&f.getClientRects().length&&!Number.isFinite(q.inverse?inverseNumber(f.value):thermalNumber(id)))
   throw Error('数值有误，请核实输入，或清空后下次填写。')
 }
 return q
}
function draftField(k){
 if(k.startsWith('requirements.'))return '要求 · '+({errors:'误差棒',black:'颜色',formats:'文件',structure:'分组',kind:'图型',page:'图幅',connect:'连线',series:'组数'})[k.slice(13)];
 return widthTaskName(k)||actionNames[k]||({'inverse':'反算方法','inverse.blank':'空白处理','inverse.reason':'反算依据','inverse.x_range':'测液区间',
  'inverse.dilution':'稀释倍数','inverse.independent':'响应独立性','inverse.homoscedastic':'同方差条件',
  'inverse.min_abs_slope':'最小绝对斜率','inverse.id_column':'样号列','inverse.unknown_value':'未知样角色',
  'inverse.qc_tolerance':'质控容差','job.species_basis':'物种依据','phases.column':'阶段列','phases.values':'阶段',
  'phases.labels':'各轨迹名称','partition.groups':'组别','replicates.reason':'重复依据','replicates.independent':'重复独立性'})[k]||k
}
$('park').onclick=()=>{
 if(!st?.source||busy)return;
 if(anchor||mappingWait)return announce('请先退出并排比较或完成样品对应。',true);
 set('draftDesc',st.source.name+'　·　'+layoutName($('pageWidth').value)+'　·　'+formatName(formats));
 $('draftLabelText').value=st.proposal?.draft_note||'';set('draftReport','');
 $('storeDraft').disabled=false;$('draftForm').showModal();$('draftLabelText').focus()
};
$('closeDraft').onclick=()=>{if(!memoWriting)$('draftForm').close()};
$('draftForm').oncancel=e=>{if(memoWriting)e.preventDefault()};
$('storeDraft').onclick=async()=>{
 if(memoWriting||busy||anchor||!st?.session)return;
 let args;
 try{args={session:st.session,choice:draftOptions(),note:$('draftLabelText').value.trim()}}
 catch(e){set('draftReport',e.message);return}
 memoWriting=true;$('storeDraft').disabled=true;clearTimeout(timer);++sequence;plan=null;lock(true);
 set('draftReport','正在检查已填项目和原表…');
 try{
  if(st.browser_import)args.browser_sha256=await originalDigest();
  const saved=await api('save-draft',args);
  set('draftReport','已另存草稿。'+(saved.pending?'仍待核对　'+saved.missing.map(draftField).join('、'):'下次使用仍需重新确认。'));
  announce('草稿已另存。可从“最近工作 → 草稿”取回。此次未保存计划或启动 Origin。')
 }catch(e){set('draftReport',e.message);$('storeDraft').disabled=false}
 finally{memoWriting=false;lock(false);update(0)}
};
function draftFacts(v){
 const mode=errorCaption[v.error_mode]||'核对误差';
 const method=[v.series?v.series+' 组':'系列待选',kinds[v.kind]||'图型待选',mode];
 const finish=[layoutName(v.page),v.formats?.length?formatName(fromFormats(v.formats)):'格式待选',label[v.preset]||'基准待核'];
 return {content:method.join(' · '),delivery:finish.join(' · ')}
}
function draftCard(v){
 const a=part('article','','pastCard');
 if(v.status!=='draft'){
  a.append(part('h3','草稿已隔离'),part('p','内容或位置发生变化。请保留文件并核对。','blocked'));return a
 }
 const stamp=timeText(v.saved),pending=v.pending?v.pending+' 项待补':'待复核';
 const facts=draftFacts(v);
 a.append(part('span','草稿 · '+pending,'pastTag'),part('h3',v.method),
  part('p',v.format.toUpperCase()+' · '+facts.content),part('p',facts.delivery),
  part('small',stamp+' · '+v.draft_id.slice(-6)));
 const b=part('button','查看草稿','showPast');b.onclick=()=>viewDraft(v.draft_id);
 b.setAttribute('aria-label','查看草稿 · '+v.method+' · '+facts.content+' · '+facts.delivery+' · '+stamp+' · '+v.draft_id.slice(-6));
 a.append(b);return a
}
async function viewDraft(draft_id){
 const seq=++drawerSeq;
 try{
  const info=await api('draft-info',{scope,draft_id});
  if(seq!==drawerSeq)return;
  focusedVersion=null;focusedDraft=info;cancelBrushMap();
  $('jobCards').replaceChildren();
  for(const k of ['drawerNav','jobsPager','fallbackSource','oldActions'])$(k).hidden=true;
  $('archiveView').hidden=$('draftActions').hidden=false;
  $('draftHere').disabled=!st?.source;
  set('drawerTitle','继续草稿 · '+info.method);
  const src=info.source;
  const name=[src.name,src.sheet,src.cell_range].filter(Boolean).join('　·　');
  const axes=[info.x,info.y].map(x=>x?[x].flat().join(' / '):'待选');
  $('oldDetails').replaceChildren(part('h3',name),part('p',axes.join(' → ')),
    part('p',draftFacts(info).content+'　·　'+draftFacts(info).delivery),
    part('p',info.note||'没有附加备注','dim'),part('p',info.pending?'仍需补充　'+info.missing.map(draftField).join('、'):'选项已填，仍需重新核对。','returnNote'),
    part('small','草稿编号　'+info.draft_id),part('p',src.original_sha256?'请按原有整理目录加载受管值表。':'仅保存原表摘要，不含工作簿或表格副本。','dim'));
  set('drawerStatus','草稿从未授权绘制。请核对原表和选区。');
  $('workDrawer').scrollTop=0;$('backList').focus({preventScroll:true})
 }catch(e){set('drawerStatus',e.message)}
}
$('draftPick').onclick=()=>{$('linkFile').value='';$('linkFile').click()};
$('draftHere').onclick=()=>associate(null);
function whereDialog(location){
 const info=$('whereAmI');info.replaceChildren();
 const locationRow=(title,path)=>{
  const name=part('label',title),field=part('input','');
  field.readOnly=true;field.value=path;field.onclick=()=>field.select();
  name.append(field);info.append(name)
 };
 locationRow('本次写入 · '+location.label,location.workspace);
 if(location.archive)locationRow('另接旧目录 · 只读',location.archive);
 info.append(part('p','直接启动默认查包内 runs，启动向导默认查解压目录旁的 OriginStudio-workspace。指定工作区时以所选位置为准。','dim'),
  part('p','换目录请重开向导，选 3 设当前工作区，选 4 接入一个只读旧目录。命令行也可分别用 --workspace 和 --archive。不会在其他目录搜索。','dim'))
}
async function showWhere(show=true){
 $('viewLocation').setAttribute('aria-expanded',String(show));$('whereAmI').hidden=!show;
 if(!show)return;
 try{whereDialog(await api('locations',{}))}
 catch(e){set('whereAmI',e.message)}
}
$('viewLocation').onclick=()=>showWhere($('whereAmI').hidden);
function chooseCollection(scratch){
 draftTab=scratch;offset=0;pageFilter='all';$('revealPage').checked=false;borrowIntent=false;listJobs()
}
$('jobTab').onclick=()=>chooseCollection(false);
$('draftTab').onclick=()=>chooseCollection(true);

function snapshotOptions(item){
 $('takeSnapshot').hidden=!item.can_use_snapshot;
 $('allowSnapshot').checked=false;$('openSnapshot').disabled=true;
 const missing=item.missing_here;
 if(item.prepared_source)$('oldDetails').append(part('p','本版用的是整理值表。如要复用，请核对原件、行号对照和值表三件套。单独的快照不能证明整理来源。','returnNote'));
 if(missing)$('oldDetails').append(part('p','当前工作区缺少固定预设 v'+item.style_ref.version+'。上方展示该版实际的点线。请恢复完全匹配的版本，或明确选择内置基准并核对变化。','blocked'));
 if(!item.read_only&&st?.source&&st.source.sha256!==item.source_digest){
  $('oldDetails').append(part('p','当前表与这版的文件内容不同，不能直接套用分析。只想沿用外观时，请逐组核对点线。','returnNote'));
  $('useOpened').disabled=true
 }
 const mustSelect=()=>missing&&!$('fallbackLook').value;
 const match=()=>!!st?.source&&st.source.sha256===item.source_digest;
 function enable(){
  $('openSnapshot').disabled=!$('allowSnapshot').checked||mustSelect();
  $('useOpened').disabled=!match()||mustSelect();
  $('locateOriginal').disabled=mustSelect()
 }
 $('fallbackLook').onchange=()=>{enable();set('drawerStatus',mustSelect()?'请明确选择替代基准，或恢复预设。':'取回时会显示实际画笔变化。')};
 $('openSnapshot').textContent=st.native?'从快照继续，复核后可绘制':'从快照继续补改';
 $('lookSection').hidden=!!item.read_only;
 $('matchPens').disabled=!st?.source||!plan||!!anchor||!!mappingWait;
 set('lookHelp',$('matchPens').disabled?'先打开另一张表，完成选列和分析核对，再来借用本版点线。':
  '目标是 '+st.source.name+'。保留它的原值、分析、图页和格式。仅核对并带入旧版的有效点线。');
 $('allowSnapshot').onchange=enable;enable()
}
$('openSnapshot').onclick=()=>{if($('allowSnapshot').checked)associate(null,true)};

function shareNote(out,native,files,book,ids){
 const details=part('details','','shareNotes');
 details.append(part('summary','要给别人看，最少选哪些文件？'));
 if(native){
  details.append(part('p','只看图片时，先核图题、图例与样品名，再从下列正式图件中选所需文件。'));
  for(const f of files)if(f.purpose==='delivery'&&/\.(png|pdf)$/.test(f.path))details.append(part('code',f.path));
  details.append(part('p','需要对方改图时再加 OPJU，内有数据、列名和图例。'))
 }else details.append(part('p','计划没有正式图件或工程。切换到本机原生模式，找回本版并重新核对才能绘制。'));
 details.append(part('p',book?'本机保留完整工作簿，可能含未选工作表及区域。':'本机保留整份 CSV 或值表，可能含未选列。'));
 if(ids)details.append(part('p','记录可能含样号、原行和拟合数据。'));
 details.append(part('p','报告与索引为生成时的快照，后改工程不会同步更新。请勿直接分享含私有记录的整个工作区。'));
 out.append(details)
}

let mapBusy=false;
function cancelBrushMap(){
 mapState=null;$('targetMap').hidden=true;$('targetRows').replaceChildren();
 $('mapConfirmed').checked=false;$('applyPens').disabled=true;$('fitTarget').replaceChildren()
}
$('discardMap').onclick=()=>{if(!mapBusy){cancelBrushMap();set('drawerStatus','未采用旧外观。关闭后继续核对当前表。')}};
function validateBrushMap(){
 if(!mapState)return;
 const ids=mapState.controls.map(el=>el.value);
 const valid=ids.every(Boolean)&&new Set(ids).size===ids.length;
 $('applyPens').disabled=mapBusy||!valid||!$('mapConfirmed').checked;
 set('drawerStatus',!ids.every(Boolean)?'有尚未确认的样品。请按原列手动选择对应。':!valid?'同一支旧画笔不能重复分配。':
  $('mapConfirmed').checked?'已逐项确认，应用后会重新核对新表。':'请逐条检查对应关系，然后勾选确认。')
}
function penDescription(slot){
 const axis=k=>{
  const n=slot[k+'_excel']||slot[k+'_column'];
  return (n?(slot[k+'_excel']?n+' 列 ':'第 '+n+' 列 '):'')+(slot[k+'_header']||'')
 };
 const key=slot.key||{},h=[axis('x'),axis('y')].filter(Boolean).join(' → ');
 return [slot.label,h,Object.values(key).filter(Boolean).join(' / '),slot.error_header?'半宽 '+slot.error_header:''].filter(Boolean).join('　·　')
}
function penView(pen){
 const bar=part('span','','penLine'),color=part('i','');
 color.style.backgroundColor=pen.color;
 bar.append(color,part('span',penText(pen,pen.symbol?pen.line?'linesymbol':'scatter':'line')));
 return bar
}
function showBrushMap(args,p){
 const state={args,controls:[],seq:drawerSeq,version:sequence};
 mapState=state;
 set('mapSource','从 '+focusedVersion.source_name+' 借点线到 '+st.source.name+'。'+(p.missing_style?'旧版缺少固定版本，只读取已核验的生效画笔。':'')+
  '同名同量只作建议，空白处须明确选择。');
 const rows=$('targetRows');
 rows.replaceChildren();
 for(const [i,t] of p.target.entries()){
  const row=part('div','','mapLine'),original=part('div','','inkColumn'),newPen=part('div','','inkColumn');
  original.append(part('strong','本表 '+(i+1)+' · '+penDescription(t)),penView(t.pen));
  const label=part('label','选择对应的旧画笔'),select=part('select','');
  select.setAttribute('aria-label','为本表 '+(i+1)+' '+t.label+' 选择旧画笔');
  select.add(new Option('按原列核对后选择',''));
  for(const s of p.source)if(p.allowed[i].includes(s.position)){
   select.add(new Option(s.position+' · '+penDescription(s),String(s.position)))
  }
  if(p.mapping[i]!=null)select.value=String(p.mapping[i]);
  label.append(select);const example=part('div','');
  const draw=()=>{
   example.replaceChildren();
   if(select.value)example.append(penView(p.source[Number(select.value)-1].pen));
   else example.append(part('span','没有明确同名对应，请手选','blocked'))
  };
  select.onchange=()=>{draw();$('mapConfirmed').checked=false;validateBrushMap()};
  state.controls.push(select);draw();newPen.append(label,example);
  row.append(original,newPen);rows.append(row)
 }
 if(p.source_fit)$('fitTarget').append(part('span','拟合线随外观单独带入，拟合值仍按当前表计算。'),penView(p.source_fit));
 $('targetMap').hidden=false;validateBrushMap();
 rows.scrollIntoView({block:'nearest'});state.controls[0]?.focus({preventScroll:true})
}
$('mapConfirmed').onchange=validateBrushMap;
function mapLock(value){
 mapBusy=value;changingLink=value;
 $('matchPens').disabled=$('backList').disabled=$('closeDrawer').disabled=value;
 $('archiveView').inert=value
}
$('matchPens').onclick=async()=>{
 if(!plan||busy||mapBusy||!st?.source||!focusedVersion||mappingWait||anchor)return;
 const item=plan,seq=drawerSeq;
 const args={...inspectInput(focusedVersion),session:st.session,known:core(item),choice:choose()};
 cancelBrushMap();mapLock(true);
 set('drawerStatus','核对两份来源和轨迹…');
 try{
  if(st.browser_import)args.browser_sha256=await originalDigest();
  refreshAfterDrawer=true;
  const p=await api('map-look',args);
  if(seq!==drawerSeq||plan!==item)throw Error('当前方案已变，请重新选择。');
  showBrushMap(args,p)
 }catch(e){set('drawerStatus',e.message)}
 finally{mapLock(false)}
};
$('applyPens').onclick=async()=>{
 const m=mapState;
 if(!m||mapBusy||busy||!$('mapConfirmed').checked)return;
 validateBrushMap();if($('applyPens').disabled)return;
 if(m.seq!==drawerSeq||m.version!==sequence||m.args.session!==st.session||!plan){
  cancelBrushMap();set('drawerStatus','本表选择已变化，请重新核对。');return
 }
 mapLock(true);
 try{
  const order=m.controls.map(c=>Number(c.value));
  const args={...m.args,order};
  if(st.browser_import)args.browser_sha256=await originalDigest();
  const result=await api('apply-map',args);
  if(!plan||m.version!==sequence||m.seq!==drawerSeq)throw Error('目标已变，未修改当前选择。');
  const next=result.choice;
  if(!next.style_overrides||next.style_ref||next.style_order)throw Error('旧画笔对应不完整。请重新核对。');
  rememberLook();resetLook();overrides=copyValue(next.style_overrides);inherited='';
  refreshAfterDrawer=false;cancelBrushMap();$('workDrawer').close();update(0);
  announce('已逐组带入点线，可撤销。本表数据、分析和交付设置不变。请核对预览后再保存。')
 }catch(e){set('drawerStatus',e.message)}
 finally{mapLock(false)}
};
$('borrowLook').onclick=()=>{
 if(!plan||mappingWait||anchor)return announce('请先完成本表数据核对。',true);
 openWork(true)
};
