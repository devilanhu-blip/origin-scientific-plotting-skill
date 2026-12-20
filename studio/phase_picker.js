/* Two measurement columns, each kept in the acquisition order of its own phase. */
let phaseRows=[],phaseEpoch=0,phaseTitles=new Map();
function resetPhaseControls(){
 ++phaseEpoch;phaseRows=[];phaseTitles.clear();
 $('phaseOptions').hidden=!phasedMode();$('phaseNames').replaceChildren();
 if(!phasedMode())return;
 optionList($('phaseKey'));$('phaseKey').value='';
 set('phaseNote','选择标明连续阶段的原列。每个样品和阶段有独立图例。');
 set('shapeHint','两个样品共用 X 与阶段列。只在对应样品和阶段内按采集顺序连线。');
 set('connectText','已核对两个样品的阶段。段内按原序连接，段间断开。')
}
function phaseNames(){
 const items=[];
 for(const [i,column] of ys().entries()){
  const sample=$('tag'+i).value.trim();
  for(const piece of phaseRows){
   const key=JSON.stringify([column.value,piece.value]);
   items.push({key,sample,header:column.value,piece,label:phaseTitles.get(key)??(sample?sample+'·'+piece.value:'')})
  }
 }
 return items
}
function refreshPhaseLabels(changed=false){
 if(!phasedMode())return;
 const box=$('phaseNames');box.replaceChildren();
 if(changed)$('connect').checked=false;
 const items=phaseNames();
 if(!items.length)return;
 set('phaseNote',phaseRows.map(v=>v.value+(v.first?' '+v.first+'–'+v.last:'')).join('　·　')+
  '。同段的两列读数不会彼此连接。');
 const valid=items.every(t=>t.sample&&t.header)&&new Set(items.map(t=>t.key)).size===items.length;
 for(const [i,t] of items.entries()){
  const line=element('label',(i+1)+'　'+(t.header||'待选 Y')+' · '+t.piece.value);
  const input=element('input','');input.type='text';input.maxLength=20;input.value=t.label;
  input.disabled=!valid;input.setAttribute('aria-label','分段图例 '+(i+1));
  input.oninput=()=>{phaseTitles.set(t.key,input.value);update()};
  line.append(input);box.append(line)
 }
}
function restorePhaseControls(c){
 const p=c.phases;
 $('phaseKey').value=p.column||'';
 const facts=lookup(p.column)?.segment_candidates||[];
 phaseRows=(p.values||[]).map(value=>{
  const r=facts.find(v=>v.label===value);return {value,first:r?.start,last:r?.end}
 });
 for(const [i,t] of phaseNames().entries()){
  if(p.labels?.[i]!==undefined)phaseTitles.set(t.key,p.labels[i])
 }
 refreshPhaseLabels();
 if(!phaseRows.length&&p.column)queueMicrotask(readPhases)
}
function phaseChoice(){
 return {column:$('phaseKey').value,values:phaseRows.map(v=>v.value),labels:phaseNames().map(t=>t.label)}
}
async function readPhases(){
 if(!phasedMode()||busy)return;
 const n=++phaseEpoch,session=st.session,header=$('phaseKey').value;
 phaseRows=[];phaseTitles.clear();$('phaseNames').replaceChildren();
 $('connect').checked=false;
 set('phaseNote',header?'正在核对阶段列的全部原行…':'请选择共同阶段列。');update(0);
 if(!header)return;
 try{
  const args={session,header};
  if(st.browser_import)args.browser_sha256=await originalDigest();
  const r=await api('phase-options',args);
  if(n!==phaseEpoch||session!==st.session||busy||!phasedMode())return;
  phaseRows=r.phases;refreshPhaseLabels();update(0)
 }catch(e){
  if(n===phaseEpoch&&session===st.session){set('phaseNote',e.message);update(0)}
 }
}
$('phaseKey').onchange=readPhases;
function exchangePhaseSamples(){
 if(!phasedMode()||busy||anchor||mappingWait||ys().length!==2)return;
 for(const [a,b] of [ys(),[$('tag0'),$('tag1')]])[a.value,b.value]=[b.value,a.value];
 refreshPhaseLabels(true);updateCommon();update(0);
 announce('已调换两列样品。每个阶段的图例与样式按原样品列保留，请核实后再连线。')
}
function earlyVariableHint(c){
 const node=$('variableWarning');node.hidden=true;node.replaceChildren();
 const selected=c.job?c.job.reading?.absorbance:c.y;
 const headers=[selected].flat().filter(v=>typeof v==='string'&&v);
 const rate=c.fit==='arrhenius'||kinetic();
 const wrong=rate?headers.find(h=>/采样频率|采集频率|频率|帧率|采样率|sampling[ _-]*(?:rate|frequency)|frequency/i.test(h)):
     c.job&&!c.optical?headers.find(h=>/透光率|透射率|透过率|transmittance|已校正|ΔA/i.test(h)):
     c.phases?headers.find(h=>/误差|半宽|error[ _-]*bar|half[ _-]*width/i.test(h)):null;
 if(!wrong)return;
 const note=rate?'需要一级反应速率常数 k。仪器采样频率即使同为每秒也不能替代 k。':
  c.job?'请核原始吸光度 A，透光率和已校正信号不能直接代替。':'请核对两列读数，误差列不能作为第二个样品的响应。';
 node.hidden=false;node.append(element('b','先核对「'+wrong+'」'),element('p',note));
 const button=element('button','回到选列');button.type='button';button.className='link';
 button.onclick=()=>{
  showPanel('data');const target=c.job?jobField('reading','absorbance'):ys().find(sel=>sel.value===wrong);
  if(target){target.scrollIntoView({block:'center'});target.focus({preventScroll:true})}
 };
 node.append(button)
}
