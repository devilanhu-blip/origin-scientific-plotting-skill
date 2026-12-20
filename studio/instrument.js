/* The original is read only. A value copy becomes a new input only on explicit confirmation. */
const tableTools=(()=>{
 let picked=null,preview=null,epoch=0,working=false;
 const by=id=>document.getElementById(id);
 const panel=by('preparePanel');
 const msg=value=>{by('tableStatus').textContent=value};
 function reset(){
  ++epoch;preview=null;by('tablePreview').replaceChildren();
  by('acceptTable').disabled=true;by('acceptTable').hidden=true;
  by('rulesConfirmed').checked=false;by('checkRules').hidden=true;
  msg('查看整理预览后，再确认是否创建副本。')
 }
 const short=s=>s.length>320?s.slice(0,320)+'…':s;
 const rules=()=>({encoding:by('tableEncoding').value,separator:by('tableSeparator').value,
    header:Number(by('tableHeader').value),units:by('tableUnits').checked,
    decimal_columns:by('decimalColumns').value.trim()?by('decimalColumns').value.trim().split(/[\s,，、]+/).map(Number):[]});
 function showRaw(){
  if(!picked)return;
  try{
   const encoding={utf8:'utf-8',utf16:'utf-16le',gb18030:'gb18030'}[by('tableEncoding').value];
   const bytes=picked.head;
   const codec=encoding==='utf-16le'&&bytes[0]===254&&bytes[1]===255?'utf-16be':encoding;
   const text=new TextDecoder(codec,{fatal:true}).decode(bytes,{stream:true});
   const lines=text.split(/\r\n|\r|\n/);
   const raw=by('rawLines');raw.replaceChildren();
   lines.slice(0,Math.min(100,Math.max(10,Number(by('tableHeader').value)+4))).forEach((s,i)=>{
    const n=element('button',String(i+1));n.type='button';n.title='将原行 '+(i+1)+' 设为表头';
    n.setAttribute('aria-label',n.title);
    n.onclick=()=>{by('tableHeader').value=String(i+1);reset();showRaw()};
    const r=element('div','');if(i+1===Number(by('tableHeader').value))r.className='chosenLine';
    r.append(n,element('span',short(s)||'（空行）'));raw.append(r)
   })
  }catch{
   by('rawLines').replaceChildren();msg('首段文字无法按当前编码读取，请切换编码再检查。')
  }
 }
 function paint(v){
  const dst=by('tablePreview');
  dst.replaceChildren(element('h3','将保留 '+v.n+' 条记录、'+v.original_headers.length+' 个原列'));
  dst.append(element('p','表头在原行 '+v.options.header+'。'+(v.units?'下一行用作单位。':'')+
   '跳过 '+v.skipped+' 条前置说明，替换 '+v.changed_decimal_marks+' 个小数逗号。末列记录原始物理行号。'));
  if(v.skipped){
   const lines=element('details','');lines.append(element('summary','检查未纳入数据区的前置说明'));
   v.preface.forEach(([n,t])=>lines.append(element('p',n+'　'+t)));dst.append(lines)
  }
  const scroll=element('div','');scroll.className='tableScroll';
  const table=element('table',''),head=element('tr','');
  for(const h of ['副本行',...v.headers])head.append(element('th',h));table.append(head);
  for(const a of v.preview){
   const row=element('tr','');row.append(element('td',String(a.prepared)));
   a.after.forEach((t,i)=>{
    const cell=element('td',short(t)||'（空）');
    if(t!==a.before[i]){cell.className='converted';cell.textContent=short(a.before[i])+' → '+short(t)}
    row.append(cell)
   });
   row.append(element('td',String(a.source)));table.append(row)
  }
  scroll.append(table);dst.append(scroll);
  msg('以上为前 '+v.preview.length+' 条。全部原列按原顺序保留。空值和未检出不作补零。');
  by('checkRules').hidden=by('acceptTable').hidden=false;
  by('acceptTable').disabled=true;
  by('rulesConfirmed').focus()
 }
 async function start(file){
  if(busy||working||anchor||!file)return;
  if(!/\.(csv|tsv|txt)$/i.test(file.name)||!file.size||file.size>16777216){
   problem('请选择不超过 16 MiB 的 CSV、TSV 或 TXT 文件。');return
  }
  problem();reset();const id=epoch;
  try{
   const head=new Uint8Array(await file.slice(0,65536).arrayBuffer());if(id!==epoch)return;
   picked={file,head};by('tableName').textContent=file.name;
   let encoding='utf8';
   if(head[0]===255&&head[1]===254||head[0]===254&&head[1]===255)encoding='utf16';
   else try{new TextDecoder('utf-8',{fatal:true}).decode(head,{stream:true})}catch{encoding='gb18030'}
   by('tableEncoding').value=encoding;
   by('tableHeader').value='1';by('tableUnits').checked=false;by('decimalColumns').value='';
   const hints=new TextDecoder(encoding==='utf16'?(head[0]===254?'utf-16be':'utf-16le'):encoding==='utf8'?'utf-8':'gb18030').decode(head);
   const rows=hints.split(/\r\n|\n|\r/).slice(0,50);
   const candidates=[['tab','\t'],['semicolon',';'],['comma',',']].map(([name,d])=>{
     const fields=rows.map(s=>s.split(d).length);
     const score=Math.max(0,...fields.filter(n=>n>=2).map(n=>fields.filter(v=>v===n).length));
     return {name,score}
   }).sort((a,b)=>b.score-a.score);
   by('tableSeparator').value=candidates[0].score?candidates[0].name:'comma';
   showRaw();if(!panel.open)panel.showModal();panel.scrollTop=0
  }catch{problem('无法读取文件。请确认文件仍在原位，或先导出 UTF-8 的字面值表。')}
 }
 async function run(accept){
  if(!picked||working||busy||anchor)return;
  const item=picked,proof=preview?.proof;
  if(accept&&(!proof||!by('rulesConfirmed').checked))return;
  if(!accept)reset();
  working=true;const id=epoch;
  by('tableControls').disabled=true;by('viewTable').disabled=by('acceptTable').disabled=true;
  by('exitPrepare').disabled=true;msg(accept?'正在重读原件并另存…':'正在检查完整表格…');
  try{
   const headers={'Content-Type':'application/octet-stream','X-Studio':token,
     'X-CSV-Name':encodeURIComponent(item.file.name),'X-Table-Rules':encodeURIComponent(JSON.stringify(rules()))};
   if(accept)headers['X-Table-Proof']=proof;
   const response=await fetch(accept?'prepare-table':'preview-table',{method:'POST',headers,body:await item.file.arrayBuffer()});
   const data=await response.json();if(id!==epoch)return;
   if(!response.ok)throw Error(data.error||'无法整理本表');
   if(!accept){preview=data;paint(data);return}
   panel.close();clearHomeChoice();await load('prepared',null,data);
   if(st?.prepared)announce('正在使用已确认的值表副本。请按原记录行核对来源，原件和规则留在整理目录。')
  }catch(e){
   reset();msg(e.message+'　请核实读取方式后重新预览。');
   if(accept&&st?.source){plan=null;$('draw').disabled=$('save').disabled=true}
  }finally{
   by('tableControls').disabled=false;by('exitPrepare').disabled=by('viewTable').disabled=false;working=false
  }
 }
 function choose(){if(!busy&&!anchor){by('instrumentFile').value='';by('instrumentFile').click()}}
 by('openPrepare').onclick=choose;by('retryPrepare').onclick=()=>start(by('retryPrepare').pending);
 by('instrumentFile').onchange=()=>start(by('instrumentFile').files[0]);
 by('viewTable').onclick=()=>run(false);by('acceptTable').onclick=()=>run(true);
 by('exitPrepare').onclick=()=>panel.close();panel.oncancel=e=>{if(working)e.preventDefault()};
 panel.onclose=()=>{picked=null;reset()};
 by('rulesConfirmed').onchange=()=>by('acceptTable').disabled=!by('rulesConfirmed').checked||!preview;
 by('tableControls').oninput=()=>{reset();showRaw()};
 return {choose,start}
})();
