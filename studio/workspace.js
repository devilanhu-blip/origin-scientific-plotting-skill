/* A result can be inspected without loading its original. Relinking is a new choice. */
let archiveAvailable=false,scope='current',offset=0,drawerSeq=0,focusedVersion=null;
let transferText='',transferPreview=null,changingLink=false;
const part=(tag,text,css='')=>{const n=element(tag,text);if(css)n.className=css;return n};
function timeText(value){
 if(!value)return '';
 const text=String(value);
 if(/(?:Z|[+-]\d{2}:\d{2})$/.test(text)){
  const stamp=new Date(text.replace(/(\.\d{3})\d+/,'$1'));
  if(Number.isFinite(stamp.getTime())){
   const two=n=>String(n).padStart(2,'0');
   return stamp.getFullYear()+'-'+two(stamp.getMonth()+1)+'-'+two(stamp.getDate())+' '+two(stamp.getHours())+':'+two(stamp.getMinutes())
  }
 }
 return text.replace('T',' ').slice(0,16)
}
function versionChanges(row){
 const changes=(row.changed||[]).map(k=>k==='data_analysis'?(row.data_relocated?'仅来源位置或名称':'来源、数据或分析'):changeKey[k]||'其他设置');
 const precise=(row.changed_pens||[]).slice(0,4).map(formatPenChange);
 if((row.changed_pens||[]).length>4)precise.push('另有 '+(row.changed_pens.length-4)+' 项');
 return changes.length?'相较上版 · '+[...changes,...precise].join('、'):''
}
function formatPenChange(item){
 const fields={color:'颜色',symbol:'点形',fill:'填充',symbol_size:'点径',line:'线型',line_width:'线宽'};
 const values={circle:'圆点',square:'方形',triangle:'三角',open:'空心',dot:'点线',dash:'虚线'};
 const display=v=>v==='solid'?(item.field==='line'?'实线':'实心'):(values[v]||v);
 const target=String(item.slot).replace(/^s([0-9]+)$/,'第$1段').replace(/^y([0-9]+)$/,'第$1组')
     .replace(/^series\[([0-9]+)\]$/,'第$1组').replace('fit_line','拟合线');
 return target+' '+(fields[item.field]||item.field)+' '+display(item.before)+' → '+display(item.after)
}
function styleTags(item){
 const container=part('div','','lookTags');
 for(const pen of item.pens||[]){
  const tag=part('span',''),sample=part('i','');
  sample.style.setProperty('--pen-color',pen.color);
  sample.className=(pen.symbol||'line')+(pen.fill==='open'?' hollow':'');
  const info=[pen.symbol_size?pen.symbol_size+' pt':'',pen.line_width?'线 '+pen.line_width+' pt':''].filter(Boolean);
  tag.append(sample,part('span',info.join(' · ')));
  tag.title=pen.color+'　'+info.join('　');
  tag.setAttribute('aria-label',tag.title);
  container.append(tag)
 }
 return container
}
function workspaceSetup(data){
 archiveAvailable=!!data.has_archive;
 $('pastScope').hidden=!archiveAvailable;
 $('startupSummary').hidden=true;
 if(data.startup){
  const bar=$('startupSummary');bar.replaceChildren();
  bar.append(part('strong',data.startup.version));
  for(const item of data.startup.sections)
   bar.append(part('span',item.name+' · '+(item.status==='BLOCKED'?'条件未齐':item.status==='AVAILABLE'?'可用':'预检通过'),
      item.status==='BLOCKED'?'blocked':''));
  const action=part('button','查看条件与目录','link');
  action.onclick=openCheck;bar.append(action);
  bar.hidden=false
 }
}
function sourceMetadataOnly(data,digests){
 const r=data.proposal?.rebinding;
 return !!((r?.location_only||r?.data_relocated)&&r.data_sha256&&r.data_sha256===digests?.data_analysis)
}
function sourceRevision(data,current=null){
 const node=$('sourceRenewed');node.replaceChildren();
 const relink=data.proposal?.rebinding;node.hidden=!relink;
 if(!relink)return;
 const changes=[];
 if(relink.source_changed)changes.push('文件位置或名称');
 if(relink.location_changed)changes.push('结果目录');
 if(relink.mode_changed)changes.push('选入方式');
 if(relink.style_replaced)changes.push('改用内置基准');
 const only=current&&sourceMetadataOnly(data,current.digests);
 const note=relink.changed.map(v=>changeKey[v]||'选项');
 const proof=only?'原件字节一致，数据与分析相同。来源名称或位置已更新。':
   (current&&relink.data_sha256&&current.digests.data_analysis!==relink.data_sha256?
     '本次输入或分析已调整，请核对当前选项与原行。':
     relink.data_sha256?'已按同一份原件重新计算。'+(note.length?'请核对以下类别的差异　'+note.join('、')+'。':''):
     '原表字节一致，仍有科学条件需要重新确认。');
 const archived=data.proposal.from_snapshot;
 node.append(part('strong',archived?'继续归档版':'从旧版重新关联'));
 if(archived){
  node.append(part('span',relink.notice));
  const modified=current&&relink.data_sha256&&current.digests.data_analysis!==relink.data_sha256;
  if(modified||!relink.data_sha256)node.append(part('span',modified?'当前分析已调整，请按本表核对。':'方法仍需重新核对。'))
 }else{
  node.append(part('span',changes.length?'这次已改变 '+changes.join('、')+'。':'原件位置与选入方式相同。'),
   part('span',proof+relink.notice))
 }
 if(relink.pen_changes?.length&&(!current||current.plan_id===data.proposal.plan_id)){
  const list=part('ul','');
  for(const item of relink.pen_changes){
   list.append(part('li',formatPenChange(item)))
  }
  node.append(list)
 }
}
function linkFor(f,caption){
 const a=part('a',caption);
 a.href=f.url;a.target='_blank';a.rel='noreferrer';
 if(f.path.endsWith('.opju'))a.download='project.opju';
 watchResultLink(a,f);
 return a
}
function shortFile(file){
 const labels={'delivery/project.opju':'可编辑工程 · OPJU','delivery/graph.png':'主图 · PNG',
  'delivery/graph.pdf':'主图 · PDF','delivery/corrected.png':'校正图 · PNG',
  'delivery/corrected.pdf':'校正图 · PDF','rows.csv':'绘图数据 · CSV','plan.json':'计划 · JSON',
  'evidence.json':'验证记录','graph.png':'主图 PNG','graph.pdf':'主图 PDF',
  'corrected.png':'校正图 PNG','corrected.pdf':'校正图 PDF',
  'calibration.json':'拟合参数与残差','job.txt':'连续变化法报告','arrhenius.txt':'活化能报告',
  'replicates.txt':'重复与统计报告','replicates.json':'原始记录与各水平明细',
  'optical.txt':'透光率与吸光度换算表','optical.json':'原始读数与换算公式',
  'inverse.txt':'未知样反算和质控结果','inverse.json':'标准、未知样和条件明细'};
 return labels[file.path]||file.name||file.path
}
function groupFiles(out,files,active){
 out.replaceChildren();
 for(const [id,title] of [['delivery','本次交付'],['analysis','分析报告与明细'],['review','额外核验图 · 未选作交付'],['record','数据与记录']]){
  const items=files.filter(f=>(f.purpose==='record'&&!['plan.json','rows.csv','evidence.json'].includes(f.path)
    &&!f.path.endsWith('layout.json')?'analysis':f.purpose)===id);
  if(!items.length)continue;
  const sub=id==='delivery'||id==='analysis'?part('div',''):part('details','');
  sub.className='resultGroup '+id;
  sub.append(part(sub.tagName==='DETAILS'?'summary':'strong',title));
  const panel=part('div','','itemLine');
  for(const f of items){
   const n=active&&f.url?linkFor(f,shortFile(f)):part('span',f.path);
   n.title=f.path+' · SHA-256 '+f.sha256;panel.append(n)
  }
  sub.append(panel);out.append(sub)
 }
}
async function copyLocation(){
 const input=$('indexPath');
 try{await navigator.clipboard.writeText(input.value);set('indexHint','已复制。请在文件资源管理器或本机浏览器打开。')}
 catch{input.focus();input.select();set('indexHint','路径已选中，按 Ctrl+C 复制后在文件资源管理器中打开。')}
}
$('copyIndex').onclick=copyLocation;
function showDelivery(r){
 const box=$('takeaway');box.hidden=!r.index;
 if(!r.index)return;
 const sep=r.folder.includes('\\')?'\\':'/';
 $('indexPath').value=r.folder+sep+r.index.path;
 $('indexPath').scrollLeft=$('indexPath').scrollWidth;
 set('indexTail',r.folder.split(/[\\/]/).pop()+sep+r.index.path);
 set('indexHint',(once?'会话结束后仍可打开索引。':'可直接打开下列文件，也可保留索引路径。')+
    '移动时保留整个任务目录，含原件副本。对外分享前请单独选择允许提供的文件。');
 groupFiles($('itemLinks'),r.files,!once);
 if(!once)collectionAction($('itemLinks'),r,false);
 shareNote($('itemLinks'),r.action==='native',r.files,isWorkbook(),true);
 $('checkList').append(part('dt','本机索引　result.html'),part('dd',r.index.sha256))
}
async function openCheck(){
 if(busy)return;
 const pop=$('checker'),out=$('environmentList');if(!pop.open)pop.showModal();
 $('retryCheck').disabled=true;
 out.replaceChildren(part('p','正在核对解释器、依赖和未关闭的会话…'));
 try{
  const report=await api('environment',{}),info=report.startup;
  out.replaceChildren(part('p','Studio '+info.version+'　·　'+info.python.implementation+' '+
    info.python.version+'　·　'+info.python.bits+' 位'));
  for(const section of info.sections){
   const row=part('section','','conditionCard');
   row.append(part('strong',section.name),part('span',section.status==='BLOCKED'?'条件未齐':
     section.status==='AVAILABLE'?'可离线使用':'预检通过',section.status==='BLOCKED'?'blocked':'good'));
   for(const why of section.issues)row.append(part('p',why));
   out.append(row)
  }
  const meta=part('details','');meta.append(part('summary','核对版本和会话'));
  const o=info.origin;
  meta.append(part('p','Origin '+(o.file_version||'版本未知')+'　·　注册 '+o.registration+
    '　·　已有会话 '+(o.existing_session==null?'未知':o.existing_session?'有':'无')));
  for(const [name,x] of Object.entries(info.dependencies))
   meta.append(part('p',name+'　'+(x.version||'未检出')+'　/　受测 '+x.tested_version));
  out.append(meta,part('h3','当前工作区'),part('p',report.workspace,'mono'));
  if(report.archive)out.append(part('h3','只读旧目录'),part('p',report.archive,'mono'));
  out.append(part('p','浏览器选入的 CSV 或整本工作簿副本保存在 imports，任务内还有输入快照。若要换位置，请重新打开启动向导或使用 --workspace。','dim'));
 }catch(e){out.replaceChildren(part('p',e.message,'blocked'))}
 finally{$('retryCheck').disabled=false}
}
$('environment').onclick=$('retryCheck').onclick=openCheck;
$('closeChecker').onclick=$('continueStart').onclick=()=>$('checker').close();

function inspectInput(item){
 return {scope,run_id:item.run_id,published_sha256:item.published_sha256}
}
function brief(row){
 const native=row.action==='native';
 return [(native?'Origin 工程':'仅计划'),row.pages?(row.pages+' 页'+(native?'':'预期')):'',
  label[row.preset]||'',layoutName(row.page),formatName(fromFormats(row.formats))].filter(Boolean).join('　·　')
}
function chartImages(v,out,full){
 const figures=v.files.filter(f=>/(^|\/)(graph|corrected)\.png$/.test(f.path));
 if(!figures.length)return;
 const group=part('div','',full?'pastImages':'pastThumb');
 for(const file of figures){
  const image=document.createElement('img');image.src=file.url;
  image.alt=(file.path.includes('corrected')?'校正图':'原始图')+(file.purpose==='review'?' · 仅核验':'');
  image.onerror=()=>image.replaceWith(part('span','图件未通过复核，请刷新','blocked'));
  if(full){
   const target=linkFor(file,'');target.setAttribute('aria-label','查看 '+image.alt);target.append(image,part('span',image.alt));group.append(target)
  }else group.append(image)
 }
 out.append(group)
}
function identification(v){
 const items=[v.source_name];
 if(v.sheet)items.push(v.sheet+' '+v.cell_range);
 if(v.recipe_sheet)items.push(v.recipe_sheet+' '+v.recipe_range);
 if(v.labels?.length)items.push(v.labels.join(' / '));
 return items.filter(Boolean).join('　·　')
}
function makeCard(row,seq){
 const card=part('article','','pastCard'),ok=row.status==='verified'&&row.can_view;
 const heading=part('div','','pickupLine');
 card.dataset.review=ok?pickupState(row):'unavailable';
 card.dataset.action=ok&&!row.read_only?row.action:'';
 heading.append(part('span',row.read_only?'旧版 · 只读':ok?(row.action==='native'?'工程已生成':'仅计划'):'已隔离',ok&&!row.read_only?'pastTag':'pastTag bad'));
 if(ok&&row.action==='native'&&!row.read_only)heading.append(pickupTag(row));
 heading.append(part('time',timeText(row.confirmed)));
 card.append(heading,part('h3',row.title),part('p',row.summary));
 if(ok){
  if(row.read_only)card.append(part('p',row.issue||'本版仅核对文件完整性，不可沿用此方案。','blocked'));
  const signature=part('div','','cardPens'),medium=row.action==='native'?
   [label[row.preset],layoutName(row.page),row.pages+' 页'].filter(Boolean).join('　·　'):brief(row);
  signature.append(styleTags(row),part('p',medium,'dim'));card.append(signature);
  const bottom=part('div','','cardPickup');
  addCardFacts(bottom,row);
  const diff=versionChanges(row);if(diff)card.append(part('p',diff,'altered'));
  if($('revealPage').checked){
   const display=part('div','正在取用详情…','revealBlock');card.append(display);
   api('open-record',{...inspectInput(row),review:reviewStamp(row),via:null}).then(detail=>{
    if(seq!==drawerSeq||!$('revealPage').checked)return;
    display.replaceChildren(part('p',identification(detail)));chartImages(detail,display,false)
   }).catch(e=>{
    if(seq!==drawerSeq)return;
    card.replaceChildren(part('strong','记录已变化'),part('p',e.message,'blocked'));
    card.dataset.action='';card.dataset.review='unavailable';selectPageRecords()
   })
  }
  const choice=part('button',row.read_only?'查看旧记录':row.action==='native'?'查看工程与图件':'查看计划','showPast');
  choice.setAttribute('aria-label',choice.textContent+' · '+pickupWords[pickupState(row)]+' · '+row.title+' · '+row.summary+' · '+brief(row)+' · '+row.run_id.slice(-8));
  choice.onclick=()=>openDetails(row);bottom.append(choice);card.append(bottom)
 }else{
  card.append(part('p',row.issue,'blocked'),part('small',row.run_id))
 }
 return card
}
async function listJobs(){
 const seq=++drawerSeq,started=performance.now(),waitLabel=draftTab?'草稿':'记录';
 const focused=document.hasFocus(),visible=document.visibilityState==='visible';
 $('historyPerf').hidden=true;set('scopeCount','');
 $('pickupFilter').hidden=true;set('filterCount','');
 $('workDrawer').scrollTop=0;
 cancelBrushMap();focusedDraft=focusedVersion=null;
 $('archiveView').hidden=true;$('drawerNav').hidden=false;$('fallbackSource').hidden=draftTab;
 $('localScope').setAttribute('aria-pressed',String(scope==='current'));
 $('pastScope').setAttribute('aria-pressed',String(scope==='archive'));
 $('pastScope').hidden=!archiveAvailable;
 $('draftTab').setAttribute('aria-pressed',String(draftTab));
 $('jobTab').setAttribute('aria-pressed',String(!draftTab));
 $('manageLooks').hidden=draftTab;$('revealPage').closest('label').hidden=draftTab;
 $('jobCards').replaceChildren();$('jobsPager').hidden=true;$('jobCards').removeAttribute('aria-busy');
 set('drawerTitle',draftTab?'草稿':borrowIntent?'选择要借用点线的记录':'最近工作');
 set('drawerStatus','正在查找本页'+waitLabel+'…');
 set('archiveNote',scope==='archive'?'仅查看指定的旧工作区。取回或借用后，新版写入当前工作区。':
    draftTab?'草稿仅保留已填选项，补齐时需要同内容的原表。':'文件核对与目检登记分开。只显示当前工作区的状态，默认隐藏表名和样品。');
 try{
  const list=await api(draftTab?'draft-list':'browse',{scope,offset});
  if(seq!==drawerSeq)return;
  set('scopeCount',list.entries.length?'第 '+(offset+1)+'–'+(offset+list.entries.length)+' 条'+(list.more?'　·　还有较早记录':'　·　共 '+(offset+list.entries.length)+' 条'):'');
  const pending=[];
  for(const item of list.entries){
   if(draftTab){$('jobCards').append(draftCard(item));continue}
   if(!item.pending){$('jobCards').append(makeCard({...item,issue:'无法核对发布记录或位置。'},seq));continue}
   const slot=part('article','','pastCard verifying');
   slot.append(part('span','待核对','pastTag'),part('h3','核对中…'),part('small',item.run_id.slice(-8)));
   $('jobCards').append(slot);pending.push({item,slot})
  }
  set('jobsPage','第 '+(offset/8+1)+' 页');
  $('jobsPager').hidden=offset===0&&!list.more;
  $('newerJobs').disabled=offset===0;$('olderJobs').disabled=!list.more;
  const first=Math.round(performance.now()-started);
  if(!list.entries.length){
   set('drawerStatus',(scope==='archive'?'指定旧工作区':'当前工作区')+'没有'+(offset?'更早的':'可列出的')+waitLabel+'。请检查上方目录，或从原表开始。');
   await showWhere(true);return
  }
  $('pickupFilter').hidden=draftTab;
  selectPageRecords();
  $('jobCards').setAttribute('aria-busy',String(!!pending.length));
  if(!pending.length){set('drawerStatus',draftTab?'':'没有可核对的完整发布记录。');return}
  set('drawerStatus','已列出本页。逐项复核文件，先核完的可先打开。');
  let count=0,firstChecked;
  for(const {item,slot} of pending){
   if(seq!==drawerSeq)return;
   let checked;
   try{checked=await api('verify-card',inspectInput(item))}
   catch(e){checked={run_id:item.run_id,issue:e.message,title:'未能核对本版',summary:'本版暂不可取件或复用。'}}
   if(seq!==drawerSeq)return;
   slot.replaceWith(makeCard(checked,seq));selectPageRecords();count++;
   if(count===1)firstChecked=Math.round(performance.now()-started)
  }
  $('jobCards').setAttribute('aria-busy','false');
  const elapsed=Math.round(performance.now()-started);
  set('drawerStatus','本页核对结束。');
  recordHistory(scope,offset,pending.length,first,firstChecked,elapsed,focused,visible)
 }catch(e){if(seq===drawerSeq)set('drawerStatus',e.message)}
}
function openWork(borrow=false){
 borrowIntent=borrow===true;draftTab=false;showWhere(false);
 if(busy)return;
 if(anchor)return announce('请先采用一版或取消比较，再打开最近工作。',true);
 $('revealPage').checked=false;offset=0;scope='current';pageFilter='all';
 if(!$('workDrawer').open)$('workDrawer').showModal();
 listJobs()
}
async function openDetails(row,via=null){
 const seq=++drawerSeq;
 focusedDraft=focusedVersion=null;cancelBrushMap();
 set('drawerStatus','正在核对本版文件…');
 for(const id of ['draftActions','oldActions','drawerNav','jobsPager','fallbackSource'])$(id).hidden=true;
 $('jobCards').replaceChildren();$('archiveView').hidden=false;
 const dst=$('oldDetails');
 dst.replaceChildren(part('p','正在核对文件、目检登记和任务归属…','dim'));
 try{
  const item=await api('open-record',{scope,...recordKey(row),via:via?recordKey(via):null});
  if(seq!==drawerSeq)return;
  focusedVersion=item;
  set('drawerTitle',item.title);
  const hero=part('section','','pickupHeader'),line=part('div','','pickupLine');
  line.append(part('strong',item.action==='native'?'工程已生成':'仅保存计划'));
  if(item.action==='native')line.append(pickupTag(item));
  hero.append(line,part('p',brief(item)+'　·　'+timeText(item.confirmed)),
   part('p',identification(item),'pickedIdentity'),part('p',item.summary));
  const change=versionChanges(item);
  if(change)hero.append(part('p',change,'altered'));
  hero.append(styleTags(item));
  const state=pickupState(item);
  if(state==='not_applicable')hero.append(part('p','还未生成工程或图件。需要成品时，在支持绘制的本机取回本版并重新确认。','dim'));
  if(state==='missing')hero.append(part('p','此工作区没有目检登记。请先打开工程并逐页查看实际图件。','dim'));
  if(scope==='archive')hero.append(part('p','只读工作区。登记状态仅针对这里的记录，不能在此补登记。','dim'));
  hero.append(part('small',item.run_id+'　·　'+(item.studio_version||'旧版')+(item.has_index?'　·　索引保留生成时的状态':'')));
  dst.replaceChildren(hero);
  if(item.read_only){
   dst.append(part('p','仅限查阅。无法将此旧版作为本次实验结果重新交付。','blocked'));
   for(const d of (item.diagnostics||[]).slice(0,6)){
    const where=issueLocation(d);
    dst.append(part('p',[where,d.reason,d.reason?.includes(d.recovery)?'':d.recovery].filter(Boolean).join('　'),'blocked'))
   }
  }
  const links=part('div','','pickedLinks');
  const unavailable=state==='invalid';
  if(unavailable)links.append(part('p','交付文件已核对，目检记录无法确认。请核对时间与登记后再取件。','blocked'));
  const list=part('div','');
  groupFiles(list,item.files.filter(f=>!unavailable||f.purpose!=='delivery'),true);
  const delivery=list.querySelector('.resultGroup.delivery');
  if(delivery)links.append(delivery);
  dst.append(links);
  collectionAction(links,item,true);
  if(item.action==='native'&&!item.read_only){
   const check=part('div','');dst.append(check);reviewDelivery(item,check,true)
  }
  showEditions(item,dst,seq);
  if(item.directory){
   const area=part('details',''),location=part('input','');
   area.append(part('summary','查看本版目录'));
   location.value=item.directory;location.readOnly=true;location.setAttribute('aria-label','本版目录');
   location.onclick=()=>location.select();area.append(location);dst.append(area)
  }
  if(!unavailable)chartImages(item,dst,true);
  dst.append(list);
  $('oldActions').hidden=!!item.read_only||(!item.can_relink&&!item.missing_style);
  $('legacyFallback').hidden=!!item.read_only||!item.style_ref;$('fallbackLook').value='';
  $('useOpened').disabled=!st?.source||!st?.session;
  if(!unavailable&&!item.read_only)shareNote(dst,item.action==='native',item.files,item.source_format==='xlsx',true);
  snapshotOptions(item);
  set('drawerStatus',item.issue||(item.style_ref?'若当前工作区没有原预设，请明确指定替代外观。':''));
  $('workDrawer').scrollTop=0;$('backList').focus({preventScroll:true});
  if(borrowIntent&&!$('matchPens').disabled)await $('matchPens').onclick()
 }catch(e){if(seq===drawerSeq)clearVisiblePickup(e.message)}
}
function closeDrawer(){
 if(changingLink)return;
 $('workDrawer').close()
}
$('openWorkspace').onclick=openWork;
$('closeDrawer').onclick=closeDrawer;
$('workDrawer').oncancel=ev=>{if(changingLink)ev.preventDefault()};
$('workDrawer').onclose=()=>{
 ++drawerSeq;focusedDraft=focusedVersion=null;cancelBrushMap();$('jobCards').replaceChildren();$('oldDetails').replaceChildren();
 if(refreshAfterDrawer&&!busy&&st?.source)update(0);
 refreshAfterDrawer=false;borrowIntent=false;
 $('revealPage').checked=false
};
$('backList').onclick=$('reloadJobs').onclick=$('revealPage').onchange=listJobs;
$('olderJobs').onclick=()=>{offset+=8;listJobs()};
$('newerJobs').onclick=()=>{offset=Math.max(0,offset-8);listJobs()};
for(const id of ['localScope','pastScope'])$(id).onclick=()=>{
 scope=id==='localScope'?'current':'archive';offset=0;pageFilter='all';$('revealPage').checked=false;listJobs()
};
$('manualResume').onclick=()=>{closeDrawer();$('resumeHelp').showModal()};
$('locateOriginal').onclick=()=>{$('linkFile').value='';$('linkFile').click()};
$('linkFile').onchange=()=>{const f=$('linkFile').files[0];if(f)associate(f)};
$('useOpened').onclick=()=>associate(null);

async function associate(file,useSnapshot=false){
 if(busy||(!focusedVersion&&!focusedDraft)||changingLink||focusedVersion?.read_only)return;
 const choice=focusedDraft||focusedVersion,drawer=$('workDrawer');
 const req=focusedDraft?{scope,draft_id:focusedDraft.draft_id}:
     {...inspectInput(choice),replacement_preset:$('fallbackLook').value||null};
 if(useSnapshot){
  if(!choice.can_use_snapshot||!$('allowSnapshot').checked)return;
  req.use_snapshot=true
 }
 refreshAfterDrawer=false;cancelBrushMap();
 $('backList').disabled=$('closeDrawer').disabled=true;
 changingLink=true;clearTimeout(timer);++sequence;plan=null;lock(true);
 $('save').disabled=$('draw').disabled=true;
 set('drawerStatus','核对原件、选区、画笔与原始记录…');$('archiveView').inert=true;
 let imported=null;
 try{
  if(file){
   imported=await sendTable(file);
   if(!imported.browser_import)throw Error('请选择本机文件');
   browserFile=file
  }
  const current=imported||st;
  const args={...req,session:current.session};
  if(!useSnapshot&&current.browser_import)args.browser_sha256=await originalDigest(current.source);
  const result=await api(focusedDraft?'restore-draft':useSnapshot?'from-snapshot':'relink',args);
  if(useSnapshot)browserFile=null;
  drawer.close();lock(false);clearHomeChoice();
  await load('resume',null,{...result.state,proposal:result.proposal});
  $('work').scrollIntoView({block:'start'})
 }catch(e){
  set('drawerStatus',e.message);
  lock(false);
  const why=(focusedDraft?'草稿':'旧版')+'未取回。'+e.message;
  announce(why,true);
  if(imported){
   await load('import',file,imported)
  }else if(st?.source)unavailable(why,true)
 }finally{
  $('archiveView').inert=false;changingLink=false;lock(false);$('useOpened').disabled=!st?.source;
  $('backList').disabled=$('closeDrawer').disabled=false;
  if(focusedDraft)$('draftHere').disabled=!st?.source;
  if(focusedVersion&&st?.source?.sha256!==focusedVersion.source_digest)$('useOpened').disabled=true;
 }
}

function updateTransfer(item){
 $('exportLook').disabled=!item;
 $('exportFinish').hidden=!item?.finish
}
async function exportLook(finish){
 const current=selectedLook();if(!current||busy)return;
 try{
  const record=await api('export-style',{ref:current.ref,include_finish:finish});
  downloadStyle(record,'labStatus')
 }catch(e){set('labStatus',e.message)}
}
$('exportLook').onclick=()=>exportLook(false);
$('exportFinish').onclick=()=>exportLook(true);
$('loadPortable').onclick=$('importLook').onclick=e=>{
 const input=$('styleFile');input.value='';
 // A modal makes the rest of the document inert, including other file inputs.
 e.currentTarget.parentElement.append(input);input.click()
};
$('styleFile').onchange=async()=>{
 const file=$('styleFile').files[0];if(!file||busy)return;
 try{
  if(file.size>16384||!file.name.toLowerCase().endsWith('.json'))throw Error('请选择不超过 16 KiB 的外观 JSON');
  transferText=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
  const item=await api('inspect-style',{text:transferText});
  transferPreview=item;
  set('describeImport',label[item.preset]+' · '+item.count+' 系列'+kinds[item.kind]+(item.has_fit?' · 拟合':'')+(item.has_error?' · 带误差棒':''));
  $('importSwatches').replaceChildren();
  for(const [i,pen] of [...item.slots,...(item.fit_line?[item.fit_line]:[])].entries()){
   const line=part('div','','dotBox'),mark=part('i','');
   mark.style.background=pen.color;
   line.append(mark,part('span',(i===item.count?'拟合线':'位置 '+(i+1))+'　'+penText(pen,i===item.count?'line':item.kind)));
   $('importSwatches').append(line)
  }
  $('importName').value='';$('finishChoice').hidden=!item.finish;$('withPage').checked=false;
  if(item.finish)set('incomingPage','同时导入 '+deliveryLabel(item.finish));
  set('exchangeIssue','仅追加新版本。请在应用时重新核对目标系列。');
  $('importDrawer').showModal()
 }catch(e){set($('chooseLooks').open?'portableMessage':'labStatus',e.message)}
};
$('cancelTransfer').onclick=()=>$('importDrawer').close();
$('importDrawer').onclose=()=>{transferText='';transferPreview=null};
$('confirmTransfer').onclick=async()=>{
 const name=$('importName').value.trim();if(!transferPreview||busy)return;
 if(!name)return set('exchangeIssue','请填写新的本机版本名。');
 const include_finish=$('withPage').checked;
 $('confirmTransfer').disabled=true;
 try{
  const record=await api('import-style',{name,text:transferText,include_finish});
  $('importDrawer').close();
  if($('chooseLooks').open){
   if(scope==='current')await readLooks(record.ref.sha256);
   set('portableMessage','已导入到当前工作区　'+record.name+' · v'+record.ref.version+'。原目录未改动。');
   return
  }
  await listLab(record);
  set('labStatus','已导入 '+record.name+' · v'+record.ref.version+'。当前图尚未改变，请核对系列后再点应用版本。')
 }catch(e){set('exchangeIssue',e.message)}
 finally{$('confirmTransfer').disabled=false}
};

function downloadStyle(record,status){
 const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
 const item=part('a','保存外观文件');item.download='studio-'+record.preset+'-'+record.content_sha256.slice(0,10)+'.json';
 item.href=url;$(status).parentElement.append(item);item.click();item.remove();
 setTimeout(()=>URL.revokeObjectURL(url),30000);
 set(status,'已请求保存 '+item.download+'。只含有效画笔和适用条件'+(record.finish?'，另含图页与格式':'')+'。')
}
let portability=[],portableEpoch=0;
function syncLook(){
 const choice=portability.find(item=>item.ref.sha256===$('portableList').value);
 $('withFinish').checked=false;$('portableExtra').hidden=!choice?.finish;
 $('downloadLook').disabled=!choice;
 set('portableSummary',choice?choice.count+' 系列 · '+kinds[choice.kind]+' · '+label[choice.preset]+(choice.finish_issue?' · '+choice.finish_issue:''):'');
 if(choice?.finish)set('portablePage','同时导出 '+deliveryLabel(choice.finish))
}
async function readLooks(value){
 const seq=++portableEpoch,list=$('portableList');
 list.replaceChildren();portability=[];syncLook();
 set('lookRegion',(scope==='archive'?'从只读旧目录':'从当前工作区')+'导出。只交换点线和明确选择的图页、格式，不传递名称、样品、数据和授权。');
 set('portableMessage','核对中…');
 try{
  const result=await api('scope-styles',{scope});
  if(seq!==portableEpoch)return;
  portability=result.styles;
  for(const item of portability)list.add(new Option(item.name+' · v'+item.ref.version,item.ref.sha256));
  if(value)list.value=value;
  syncLook();
  set('portableMessage',(portability.length?'可在不同工作区重新命名和导入。':'尚无可用外观版本。')+
      (result.isolated?'已隔离 '+result.isolated+' 组异常记录。':''))
 }catch(e){set('portableMessage',e.message)}
}
$('manageLooks').onclick=()=>{$('chooseLooks').showModal();readLooks()};
$('closeLooks').onclick=()=>$('chooseLooks').close();
$('chooseLooks').onclose=()=>{++portableEpoch;portability=[];$('portableList').replaceChildren()};
$('portableList').onchange=syncLook;
$('downloadLook').onclick=async()=>{
 const item=portability.find(v=>v.ref.sha256===$('portableList').value);if(!item)return;
 const seq=portableEpoch;
 try{
  const value=await api('portable-style',{scope,ref:item.ref,include_finish:$('withFinish').checked});
  if(seq===portableEpoch)downloadStyle(value,'portableMessage')
 }catch(e){set('portableMessage',e.message)}
};
