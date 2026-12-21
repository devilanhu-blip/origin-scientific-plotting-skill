/* The list describes the selected workspace. Only full records can yield files. */
const pickupWords={
 verified:'已登记目检',missing:'未见目检登记',invalid:'登记无法核实',
 not_applicable:'仅计划',read_only:'仅限查阅',pending:'待核对'
};
let pageFilter='all';
function reviewStamp(item){
 const proof=item.local_review;
 if(!proof||!Object.hasOwn(pickupWords,proof.state))return '';
 return proof.state+':'+(proof.sha256||'')
}
function pickupState(item){
 if(item.read_only)return 'read_only';
 if(!item.can_view||item.status!=='verified')return 'pending';
 if(item.action!=='native')return 'not_applicable';
 return reviewStamp(item)?item.local_review.state:'invalid'
}
function pickupTag(item){
 const state=pickupState(item);
 const badge=part('span',pickupWords[state],'reviewTag '+state);
 if(item.action==='native'&&!item.read_only){
  badge.title=(scope==='archive'?'只读旧工作区':'当前工作区')+' · '+badge.textContent+
   (state==='verified'?' · '+timeText(item.local_review.reviewed):'')
 }
 return badge
}
function pickupNames(list){
 const known={
  'project.opju':'OPJU','graph.pdf':'PDF','graph.png':'PNG',
  'corrected.pdf':'校正 PDF','corrected.png':'校正 PNG',
  'origin-original.pdf':'原页 PDF','corrected-origin-original.pdf':'校正原页 PDF'
 };
 return (list||[]).map(f=>known[f]).filter(Boolean).join(' + ')
}
function pickupSummary(row){
 if(row.read_only)return '保留原记录，不能据此重新交付';
 if(row.action==='plan')return '未生成工程或图件';
 const files=pickupNames(row.delivery_names);
 return files?'本版文件　'+files:'本版文件未核实'
}
function addCardFacts(out,row){
 const info=part('div','','pickupFacts');
 info.append(part('strong',pickupSummary(row)));
 const extra=pickupNames(row.review_names);
 if(extra)info.append(part('span','另作核验　'+extra));
 if(row.local_review?.state==='invalid')info.append(part('span','请先核对登记，暂缓取件。','blocked'));
 out.append(info)
}
function selectPageRecords(){
 if(draftTab)return;
 const cards=Array.from($('jobCards').children);
 let shown=0,pending=0;
 for(const card of cards){
  const state=card.dataset.review;
  if(!state||state==='pending')pending++;
  const eligible=pageFilter==='all'||pageFilter==='native'&&card.dataset.action==='native'||
   pageFilter==='plan'&&card.dataset.action==='plan'||pageFilter==='reviewed'&&state==='verified';
  card.hidden=!eligible;
  if(eligible)shown++
 }
 for(const b of $('pickupFilter').querySelectorAll('button'))b.setAttribute('aria-pressed',String(b.dataset.filter===pageFilter));
 set('filterCount',pageFilter==='all'?'':pending?'本页已匹配 '+shown+' 条，尚有 '+pending+' 条待核。':
   shown?'本页符合 '+shown+' / '+cards.length+' 条。':'本页没有符合的记录。可切换筛选或翻页核对。')
}
for(const btn of $('pickupFilter').querySelectorAll('button')){
 btn.onclick=()=>{pageFilter=btn.dataset.filter;selectPageRecords()}
}
function clearVisiblePickup(message){
 ++drawerSeq;focusedVersion=null;focusedDraft=null;cancelBrushMap();
 for(const el of ['oldActions','draftActions','drawerNav','jobsPager','fallbackSource'])$(el).hidden=true;
 $('jobCards').replaceChildren();$('archiveView').hidden=false;
 const retry=part('button','重新核对列表','primary');
 retry.type='button';retry.onclick=listJobs;
 $('oldDetails').replaceChildren(part('h3','本次核对已失效'),part('p',message,'blocked'),retry);
 set('drawerTitle','请重新核对');set('drawerStatus','未提供原链接中的文件。');
 $('workDrawer').scrollTop=0;retry.focus({preventScroll:true})
}
function recordKey(item){
 return {run_id:item.run_id,published_sha256:item.published_sha256,review:reviewStamp(item)}
}
async function showEditions(item,box,seq){
 if(item.action!=='native'||item.read_only)return;
 const sec=part('section','','siblingPanel'),line=part('p','','dim');
 sec.append(part('h3','配套版本'),line);box.append(sec);
 const req=item.requirements||{};
 if(!req.next_edition&&!req.previous?.next_edition){
  line.textContent='本版没有可核对的配套要求。';return
 }
 const goal=req.next_edition;
 line.textContent='正在核对同一工作区内的版本关系和文件…';
 try{
  const verified=await api('related-editions',{scope,...recordKey(item)});
  if(seq!==drawerSeq||item!==focusedVersion)return;
  if(!verified.items?.length){
   line.textContent=(goal?'要求另出'+(goal==='paper'?'论文单栏':'组会宽屏')+'。':'')+
    '在此工作区未能核实配套成品。请以本次交付为准。';
   return
  }
  line.textContent='数据和图义相同，文件已分别核对。每版的交付和目检登记各自独立。';
  for(const other of verified.items){
   const parent=other.relation==='parent';
   const entry=part('div','','siblingEntry');
   const title=(parent?'首版':'配套版')+' · '+layoutName(other.page)+' · '+formatName(fromFormats(other.formats));
   const description=part('div','');
   description.append(part('strong',title),part('small',pickupNames(other.delivery_names)+'　·　'+other.run_id.slice(-8)));
   const go=part('button',parent?'查看首版':'查看配套版','quiet');
   go.type='button';
   go.setAttribute('aria-label','查看'+title+' · '+pickupWords[other.local_review.state]+' · '+other.run_id.slice(-8));
   go.onclick=()=>{if(seq===drawerSeq&&focusedVersion===item)openDetails(other,item)};
   entry.append(description,pickupTag({...other,status:'verified',can_view:true,action:'native'}),go);sec.append(entry)
  }
 }catch(e){
  if(seq!==drawerSeq||item!==focusedVersion)return;
  clearVisiblePickup(e.message)
 }
}
function runName(receipt){
 return receipt.run_id||receipt.folder?.split(/[\\/]/).pop()
}
function pickupUnavailable(out,detail,message){
 if(!out.isConnected)return;
 if(detail){clearVisiblePickup(message);return}
 out.replaceChildren(part('p',message,'blocked'));
 $('visualDecision').hidden=true;$('nextBlock').hidden=true;
 $('fileChecks').hidden=true;$('publishedImage').hidden=true;
 $('folder').hidden=true;$('revise').hidden=true;$('receiptGoal').hidden=true;
 $('indexPath').value='';$('copyIndex').disabled=true;
 set('status','任务记录需要重新核对');set('summary','待重新核对');
 set('msg','请到最近工作重新核对本版文件及目检记录。')
}
function collectionAction(out,item,detail){
 if(!item.collection||item.action!=='native'||!runName(item))return;
 const area=part('div','','collectArea'),hint=part('p','','small');
 const count=item.files.filter(f=>f.purpose==='delivery').length;
 const name=runName(item)+'-delivery.zip';
 const button=part('button','下载本版工程与图件 · ZIP','primary');
 button.type='button';
 const context=detail?drawerSeq:runName(item);
 const current=()=>area.isConnected&&(detail?drawerSeq===context&&focusedVersion===item:
  lastRun===context&&!$('takeaway').hidden&&$('itemLinks').contains(area));
 const words=()=>count+' 件 · 仅含本次交付。工程可能含原始读数和样品名，不会自动发送。';
 hint.setAttribute('role','status');hint.textContent=words();
 button.onclick=async()=>{
  if(busy||button.disabled||!current())return;
  button.disabled=true;hint.textContent='正在重新核对本版记录、同组文件和登记…';
  try{
   const reply=await fetch('collect-run',{method:'POST',headers:{'Content-Type':'application/json','X-Studio':token},
    body:JSON.stringify({collection:item.collection})});
   if(!reply.ok)throw Error((await reply.json()).error);
   const type=reply.headers.get('Content-Type'),header=reply.headers.get('Content-Disposition');
   if(type!=='application/zip'||!header?.endsWith("''"+name))throw Error('本次文件与所选任务不一致。');
   const blob=await reply.blob();
   if(!current())return;
   const link=part('a','');link.download=name;link.href=URL.createObjectURL(blob);
   document.body.append(link);
   try{link.click()}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(link.href),60000)}
   hint.textContent='已请求浏览器下载 '+name+'。'+words()
  }catch(e){
   if(current())pickupUnavailable(out,detail,e.message||'取件失败，请先核对记录。')
  }finally{if(current())button.disabled=false}
 };
 area.append(button,hint);
 const delivery=out.querySelector('.resultGroup.delivery');
 if(delivery)delivery.append(area)
}

// Use the very bytes that passed rechecking. A late response cannot replace a newer view.
function watchResultLink(a,f){
 a.addEventListener('click',async event=>{
  if(event.button||event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
  const detail=a.closest('#oldDetails'),live=a.closest('#itemLinks');
  if(!detail&&!live)return;
  event.preventDefault();
  if(busy||a.getAttribute('aria-busy')==='true')return;
  const owner=detail||live,seq=drawerSeq,version=lastRun;
  const current=()=>a.isConnected&&(detail?seq===drawerSeq:version===lastRun&&!$('takeaway').hidden);
  a.setAttribute('aria-busy','true');
  try{
   const res=await fetch(f.url,{cache:'no-store'});
   if(!res.ok)throw Error('这组文件或登记已变化，请重新核对。');
   const data=await res.blob();
   if(!current())return;
   const open=part('a','');open.href=URL.createObjectURL(data);open.rel='noreferrer';
   if(a.download||data.type==='application/octet-stream')open.download=f.path.split('/').pop();
   else open.target='_blank';
   document.body.append(open);
   try{open.click()}finally{open.remove();setTimeout(()=>URL.revokeObjectURL(open.href),60000)}
  }catch(e){
   if(current())pickupUnavailable(owner,!!detail,'未能核实这组文件和登记。请从最近工作重新选择。')
  }finally{a.removeAttribute('aria-busy')}
 })
}
function checkRecordOnReturn(){
 if(!$('workDrawer').open||busy||changingLink||mapBusy||!focusedVersion)return;
 const item=focusedVersion,seq=drawerSeq;
 api('verify-card',inspectInput(item)).then(row=>{
  if(seq===drawerSeq&&item===focusedVersion&&reviewStamp(row)!==reviewStamp(item))
   clearVisiblePickup('当前目检登记已变化，请重新核对。')
 }).catch(e=>{
  if(seq===drawerSeq&&item===focusedVersion)clearVisiblePickup(e.message)
 })
}
window.addEventListener('focus',checkRecordOnReturn);
