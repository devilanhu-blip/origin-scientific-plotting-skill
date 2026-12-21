/* Read-only second edition preview. A second explicit click is required. */
let editionBase=null,editionRequest=null,editionSeq=0;
function reviewDelivery(receipt,holder,history){
 holder.replaceChildren();holder.hidden=true;
 if(receipt.action!=='native'||!receipt.published_sha256)return;
 const run=history?receipt.run_id:receipt.folder.split(/[\\/]/).pop();
 const proof={run_id:run,published_sha256:receipt.published_sha256,plan_id:receipt.plan_id,scope:'current'};
 holder.hidden=false;holder.className='visualSign';
 const done=info=>{
  receipt.local_review=info;
  const archived=history&&scope==='archive';
  holder.replaceChildren(element('b',archived?'只读工作区 · 已核实该目录中的目检登记':'核验与交付完成 · 已登记本机目检'),
   element('p',(archived?'登记时间（本地时区）　':'本机目检时间　')+timeText(info.reviewed)+'。工程或图件修改后需重新核实。'));
  if(!history&&lastRun===run){
   set('status',receipt.edition_of?'第二版 · 核验与交付完成':'核验与交付完成');
   set('msg','已登记本次目检。索引保留生成时的状态。');
   set('reviseHelp','任务编号 '+run+'。已登记目检结果。另存新版需要重新检查。');
   const latest=$('receiptGoal').querySelector('p:last-child');
   if(latest)latest.textContent='本版已完成目检并核对交付文件。';
   if(st.proposal)set('proposalNote','核验与交付完成')
  }
 };
 const status=receipt.local_review;
 if(status?.complete){done(status);return}
 if(status?.issue){holder.append(element('p',status.issue));return}
 if(history?scope!=='current':once){
  holder.append(element('p',history?'这里是只读工作区。请在原工作区核对并登记目检。':
   '待目检。服务已结束，可在原工作区的“最近工作”里打开本版、检查图件并登记结果。'));return
 }
 const detail=element('details',''),report=element('p',''),save=element('button','确认完成目检');
 report.setAttribute('role','status');save.type='button';save.disabled=true;save.className='primary';
 detail.append(element('summary','我已查看实际图件，登记核验结果'),
    element('p','请先打开实际工程和所选图件逐项检查。未核实请保持待目检。'));
 const fields={};
 for(const [key,caption] of [['source','已核对原表、单位、系列归属和分析依据'],['graphics','已逐页查看实际导出图，核对坐标、图例、文字与裁切'],['files','已核对本次 OPJU 和选定图件，能与额外核验件区分']]){
  const line=element('label',''),check=element('input','');check.type='checkbox';fields[key]=check;
  line.append(check,element('span',caption));detail.append(line);
  check.onchange=()=>{save.disabled=!Object.values(fields).every(v=>v.checked)}
 }
 save.onclick=async()=>{
  if(busy||save.disabled||!Object.values(fields).every(v=>v.checked))return;
  save.disabled=true;lock(true);
  try{
   const result=await api('review-delivery',{...proof,source:true,graphics:true,files:true});
   if(!result.complete)throw Error('未核实登记。');
   done(result);
   if(history){
    if(focusedVersion===receipt&&$('workDrawer').open)await openDetails(receipt)
   }else if(run===lastRun){
    try{
     const entry=await api('open-record',{scope:'current',...recordKey({...receipt,run_id:run}),via:null});
     if(run===lastRun){
      receipt.files=entry.files;receipt.collection=entry.collection;
      showChecks(receipt);showDelivery(receipt)
     }
    }catch(e){pickupUnavailable($('itemLinks'),false,e.message)}
   }
  }catch(e){
   if(history){clearVisiblePickup('尚未登记成功。'+e.message);return}
   report.textContent='尚未登记成功。'+e.message+' 请核实本次目录后再试。';save.disabled=false
  }
  finally{lock(false)}
 };
 detail.append(save,report);holder.append(detail)
}
function clearEditionView(){
 editionBase=null;editionRequest=null;++editionSeq;
 for(const id of ['receiptGoal','nextBlock','priorReceipt','savedWidths','visualDecision'])$(id).hidden=true;
 $('savedWidths').open=false;$('savedWidthsData').replaceChildren();
 $('secondPlot').replaceChildren();$('secondChecks').replaceChildren()
}
function showSavedWidths(r,p){
 if(r.status!=='done'||r.plan_id!==p?.plan_id||!p.errors||!Array.isArray(p.error_rows))return;
 const root=$('savedWidthsData');
 root.replaceChildren();
 set('savedWidthsTitle','查看两组半宽来源与 '+p.rows.length*2+' 个观测的端点');
 $('savedWidths').hidden=false;
 for(const [i,e] of p.errors.entries()){
  const label=p.legend[i].label;
  const direct=axis=>axis.header_cell?'表头 '+axis.header_cell:'第 '+axis.column+' 列';
  const y=p.ys[i];
  root.append(element('h3',label+' · '+e.unit),element('p',direct(y)+' '+y.header+' ± '+direct(e)+' '+e.header),
    element('p','来源　'+e.source),element('p','定义　'+e.definition));
  const holder=element('div','');holder.className='paired-grid';holder.tabIndex=0;
  const table=element('table','');holder.append(table);root.append(holder);
  const pager=element('div',''),prev=element('button','前 40 行'),next=element('button','后 40 行'),where=element('span','');
  pager.className='row';pager.append(prev,where,next);if(p.rows.length>40)root.append(pager);
  const render=page=>{
   table.replaceChildren();
   const show=(vs,th=false)=>{
    const tr=element('tr','');for(const v of vs)tr.append(element(th?'th':'td',v));table.append(tr)
   };
   const address=(a,n)=>a.excel_column?a.excel_column+n:'第 '+a.column+' 列';
   show(['原行','X','响应','Y','半宽列','h','Y − h','Y + h'],true);
   for(let j=page*40;j<Math.min(page*40+40,p.rows.length);j++){
    const row=p.rows[j],h=p.error_rows[j],n=row[0];
    show([n,row[1],address(y,n),row[2+i],address(e,n),h[3*i],...pairBound(h[3*i+1],h[3*i+2],row[2+i])])
   }
   prev.disabled=!page;next.disabled=(page+1)*40>=p.rows.length;
   for(const btn of [prev,next])btn.dataset.usable=btn.disabled?'no':'yes';
   prev.onclick=()=>render(page-1);next.onclick=()=>render(page+1);
   where.textContent='第 '+(page+1)+' / '+Math.ceil(p.rows.length/40)+' 页';holder.scrollTop=0
  };
  if(p.rows.length)render(0)
 }
}
function editionReceipt(r,p){
 goalReceipt(r,p);showSavedWidths(r,p);
 const ext=r.next_edition||p.requirements?.next_edition,box=$('nextBlock');
 box.hidden=!ext;
 if(!ext)return;
 const label=ext==='talk'?'彩色宽屏 PNG':'黑白单栏 PDF';
 set('nextHeading','另一版 · '+label);
 $('previewSecond').hidden=$('skipSecond').hidden=!r.next_edition;
 if(!r.next_edition){
  set('nextHint','一次性会话已结束。本次只处理第一版。另一版未生成，请在连续模式取回这一版并另行确认。');return
 }
 editionBase={receipt:r,submitted:p,session:st.session,run_id:lastRun,plan_id:r.plan_id,edition:r.next_edition};
 set('nextHint',r.action==='native'?'第一版已单独保存。第二版需再次核对原表并确认，另建一个工程。':
     '第一份仅保存了计划，第二份也只存计划。需要工程时请在绘图模式重新确认。');
 set('previewSecond','预览第二版 · '+label)
}
function rememberFirst(r){
 const el=$('priorReceipt');
 el.replaceChildren(element('h3',(r.action==='native'?(r.local_review?.complete?'第一版 · 已完成目检':'第一版 · 工程已生成，仍需目检'):'第一版 · 仅存计划')+'　'+r.folder.split(/[\\/]/).pop()),
   element('p','下列路径仅属于第一版。第二版有独立的确认、状态与目录。'));
 const field=element('input','');field.readOnly=true;field.value=r.folder;
 field.setAttribute('aria-label','第一版目录');field.onclick=()=>field.select();el.append(field);el.hidden=false
}
function editionFacts(r){
 const p=r.preview;
 const label=r.first.edition==='talk'?'组会彩色宽屏':'论文黑白单栏';
 const actual=p.delivery.page==='16:9'?'2400 × 1350 PNG':'85 mm PDF';
 const live=r.first.action==='native';
 set('secondHeading','第二版 · '+label);
 set('secondIntro','第一版 '+r.first.run_id+' 已保留。数据和图义已重新核对。使用本版内置基准，颜色、手工点线和页面按本版另设。');
 const box=$('secondChecks');
 box.replaceChildren();
 const pages=p.corrected_rows?2:1;
 const pens=penEntries(p).map(v=>v.name+' '+v.pen.color).join('　');
 const names=p.delivery.files.join('、');
 box.append(element('p','风格　'+label+'　·　'+pens),
   element('p','图幅及图页　'+actual+'　·　'+pages+' 页'),
   element('p',(live?'另行交付　':'拟交付　')+names),
   element('p',live?'另留未选图格式供核验。完成后需目检图题、单位、图例与裁切。':'本次只存第二份计划，不会生成工程或图件。'));
 if(p.errors)for(const [i,h] of p.errors.entries()){
  box.append(element('p',p.legend[i].label+'　'+p.ys[i].header+' ± '+h.header+'　·　'+h.source+'　·　'+h.definition))
 }
 const plot=$('secondPlot');plot.replaceChildren();
 for(const g of p.job&&p.corrected_rows?[jobPlot(p,'raw'),jobPlot(p,'corrected')]:[p]){
  const el=element('div','');plot.append(el);drawSpecimen(el,g,p.delivery.page,'第二版草图 · '+g.y.quantity)
 }
 set('approveSecond',live?'确认并绘制第二版':'确认并保存第二份计划')
}
function editionMessage(error,second){
 const text=String(error?.message||'未能完成请求').trim();
 if(/expected_(range_)?sha256|来源摘要不一致|浏览器输入已变|文件已改变/.test(text))
  return (second?'第一版保留在原目录。':'')+'原表或所选区域已经变化，请重新选表并核对方法。';
 return text.replace(/[。.!！]+$/,'')+'。'
}
async function editionParams(base){
 const {session,run_id,plan_id,edition}=base;
 if(session!==st?.session)throw Error('当前原表已经更换，请从原表重新选图。');
 const request={session,run_id,plan_id,edition};
 if(st.browser_import)request.browser_sha256=await originalDigest();
 return request
}
$('previewSecond').onclick=async()=>{
 const from=editionBase;
 if(!from||busy||once||from.session!==st.session)return;
 const seq=++editionSeq;
 editionRequest=null;$('approveSecond').disabled=true;
 set('secondHeading','核对第二版');set('secondIntro','正在重新核对原表、第一版和本次格式…');
 set('secondIssue','');$('secondPlot').replaceChildren();$('secondChecks').replaceChildren();
 const dlg=$('secondDialog');dlg.showModal();dlg.scrollTop=0;
 try{
  const req=await editionParams(from);
  const r=await api('edition-preview',req);
  if(seq!==editionSeq||!dlg.open)return;
  if(r.preview.token||r.first.run_id!==from.run_id||r.first.action!==from.receipt.action||
     r.first.edition!==from.edition||!r.preview.requirement_check?.matched||
     core(r.preview).join()!==core(from.submitted).join())throw Error('两版核对不一致，请重新选择。');
  editionFacts(r);editionRequest={from,preview:r.preview,preview_id:r.preview_id};$('approveSecond').disabled=false
 }catch(e){
  if(seq!==editionSeq)return;
  set('secondIntro','第一版已保留。未生成第二版。');set('secondIssue',editionMessage(e,true))
 }
};
async function abandonEdition(){
 if(busy)return;
 ++editionSeq;editionRequest=null;$('secondDialog').close();
 const prior=editionBase;
 if(prior)try{await api('edition-cancel',{session:prior.session})}catch(e){set('nextHint',e.message);return}
 set('nextHint','已取消第二版，未另存或执行。第一版仍在原目录。');
 $('skipSecond').hidden=true
}
$('skipSecond').onclick=async()=>{await abandonEdition();$('previewSecond').hidden=true};
$('cancelSecond').onclick=abandonEdition;
$('secondDialog').oncancel=e=>{e.preventDefault();abandonEdition()};
$('approveSecond').onclick=()=>{
 const chosen=editionRequest;if(!chosen||busy||!$('secondDialog').open)return;
 editionRequest=null;$('approveSecond').disabled=true;$('secondDialog').close();
 submit(chosen.from.receipt.action,chosen)
};
