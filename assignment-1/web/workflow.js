// Read only emitted discussion rounds and artifacts belonging to the selected run.
window.flowView = (() => {
  let snapshot={}, roundNo=null, selected='', manualRound=false, manualSelection=false, identity='', zoom=1,nodes=[];
  let canvasWidth=1024,canvasHeight=500;
  const W=176,H=124;
  const artifacts=()=>obj(snapshot.artifacts?.json);
  function roundsFor(value) {
    const map=new Map();
    for(const row of arr(value.artifacts?.json?.['discussion-history.json']?.rounds))map.set(Number(row.round),{...row,solutions:[...arr(row.solutions)]});
    let latest=0;
    for(const ev of arr(value.events)){
      if(!['proposal','discussion'].includes(ev.stage))continue;
      const match=String(ev.actor||'').match(/^(?:round|moderator)-(\d+)$/);
      const number=Number(ev.round || match?.[1] || 0);
      if(number>0){
        latest=number;
        if(!map.has(number))map.set(number,{round:number,solutions:[],started:true});
        const row=map.get(number);
        if(ev.solution){const i=row.solutions.findIndex(s=>s.solution_id===ev.solution.solution_id);if(i<0)row.solutions.push(ev.solution);else row.solutions[i]=ev.solution;}
        if(ev.draft)row.draft=ev.draft;
        if(ev.consistency)row.consistency=ev.consistency;
        if(ev.decision)row.decision=ev.decision;
        if(ev.action==='一致性比对'&&!row.consistency){
          const mean=String(ev.result).match(/均值\s*([\d.]+)/),threshold=String(ev.result).match(/阈值\s*([\d.]+)/);
          if(mean)row.consistency={mean:Number(mean[1]),threshold:threshold?Number(threshold[1]):null};
        }
      }
      if(ev.actor==='judge'&&latest&&/^判定(?:未)?收敛$/.test(ev.action)){
        const row=map.get(latest);if(row)row.decision=ev.action==='判定收敛'?'converged':'unconverged';
      }
    }
    return [...map.values()].sort((a,b)=>a.round-b.round);
  }
  function renderStages(rows) {
    const json=artifacts(),last=rows.at(-1),st=obj(snapshot.stages),running=!!snapshot.running;
    const inputDone=arr(snapshot.events).some(e=>e.stage==='idea')||rows.length>0||Object.keys(json).length>0;
    const finalDiscussion=!!json['discussion-history.json']||arr(snapshot.events).some(e=>e.stage==='discussion'&&e.actor==='judge'&&/^判定(?:未)?收敛$/.test(e.action));
    const scoreKnown=typeof last?.consistency?.mean==='number';
    const expected=Number(snapshot.summary?.config?.candidate_count)||Number($('cfg-candidates').value)||3;
    const proposalDone=!!last&&(scoreKnown||last.solutions.length>=expected);
    const stage=(key,ready,active=false)=>ready?'done':st[key]==='failed'?'failed':active?'running':'pending';
    const statuses=[
      stage('idea',inputDone,running&&!inputDone),
      stage('discussion',proposalDone,running&&!!last&&!proposalDone),
      scoreKnown?'done':st.discussion==='failed'?'failed':running&&proposalDone&&!finalDiscussion?'running':'pending',
      stage('requirement',!!json['requirement-spec.json'],st.requirement==='running'),
      stage('design',!!json['design-spec.json'],st.design==='running'),
      stage('review',!!json['review-report.json']&&json['review-report.json'].verdict!=='needs_revalidation',st.review==='running')
    ];
    const keys=['input','proposals','score','requirements','design','review'];
    const labels=['输入需求','方案生成','一致性比对','需求规格','设计规格','设计评审'];
    const html=labels.map((label,i)=>'<button type="button" class="stage '+statuses[i]+'" data-flow-stage="'+keys[i]+'" title="'+(i===1||i===2?(last?'第 '+last.round+' 轮':'尚未开始'):label)+'"><span class="stage-icon">'+(statuses[i]==='done'?'✓':statuses[i]==='failed'?'!':statuses[i]==='running'?'◌':i+1)+'</span><span class="stage-name">'+label+'</span></button>').join('');
    if($('pipeline').innerHTML!==html)$('pipeline').innerHTML=html;
  }
  function applyZoom(){
    const canvas=$('flow-canvas'),scene=canvas.querySelector('.graph-scene');if(!scene)return;
    scene.style.transform='scale('+zoom+')';canvas.style.width=canvasWidth*zoom+'px';canvas.style.height=canvasHeight*zoom+'px';
    $('flow-zoom-label').textContent=Math.round(zoom*100)+'%';
  }
  function draw() {
    const rows=roundsFor(snapshot),round=rows.find(r=>r.round===roundNo)||{},solutions=arr(round.solutions);
    const expected=Number(snapshot.summary?.config?.candidate_count)||Number($('cfg-candidates').value)||3;
    const count=snapshot.running||!solutions.length?Math.max(expected,solutions.length):solutions.length,hasModerator=roundNo>1;
    const candidateX=hasModerator?424:224,scoreX=candidateX+200,outputX=scoreX+200;
    const middle=40+(Math.max(3,count)-1)*152/2;
    canvasWidth=outputX+W+24;canvasHeight=Math.max(500,40+Math.max(3,count)*152);
    nodes=[];
    const add=(key,title,meta,x,y,state,symbol,label)=>nodes.push({key,title,meta,x,y,state,symbol,label:label||({done:'已完成',running:'生成中',pending:'待执行',warn:'继续讨论',draft:'初稿可查看'}[state])});
    const started=arr(snapshot.events).length>0||!!snapshot.summary?.run_id||rows.length>0;
    add('input','输入需求',snapshot.summary?.title||snapshot.title||$('cfg-title').value||'项目需求',24,middle,started?'done':'pending','▤');
    if(hasModerator)add('moderator','主持人合并',round.draft?arr(round.draft.features).length+' 个功能点 · '+arr(round.draft.decisions).length+' 条裁决':'合并上一轮方案与分歧',224,middle,round.draft?'done':snapshot.running?'running':'pending','◇');
    for(let i=0;i<count;i++){
      const s=solutions[i],current=!!snapshot.running&&round.round===rows.at(-1)?.round&&i===solutions.length&&!round.consistency;
      add('proposal-'+(s?.solution_id||'pending-'+i),s?.persona||'候选方案 '+(i+1),s?arr(s.features).length+' 个功能点':current?'正在生成':'等待生成',candidateX,40+i*152,s?'done':current?'running':'pending','◈');
    }
    const known=typeof round.consistency?.mean==='number';
    add('score','一致性评估',known?'分数 '+fx(round.consistency.mean,3):'比较方案与分歧',scoreX,middle,known?(round.decision==='continue'?'warn':'done'):snapshot.running&&solutions.length>=count?'running':'pending','≋',known?(round.decision==='converged'?'已收敛':round.decision==='unconverged'?'未收敛':round.decision==='continue'?'继续讨论':'比对完成'):undefined);
    const json=artifacts(),summary=obj(snapshot.summary),req=json['requirement-spec.json'],design=json['design-spec.json'],report=json['review-report.json'];
    add('requirements','需求规格',req?arr(req.requirements).length+' 条需求':'等待生成',outputX,middle-152,req?'done':snapshot.stages?.requirement==='running'?'running':'pending','▤');
    add('design','设计规格',design?arr(design.tasks).length+' 个任务':'等待生成',outputX,middle,design?(snapshot.stages?.design==='draft'?'draft':'done'):snapshot.stages?.design==='running'?'running':'pending','⌘');
    add('review','设计评审',report?verdictInfo(summary.review?.verdict||report.verdict)[0]:'评审与修订',outputX,middle+152,report&&report.verdict!=='needs_revalidation'?'done':snapshot.stages?.review==='running'?'running':'pending','✓',report?verdictInfo(summary.review?.verdict||report.verdict)[0]:undefined);
    const find=k=>nodes.find(n=>n.key===k),paths=[];
    const edge=(from,to,vertical=false)=>{
      const a=find(from),b=find(to);if(!a||!b)return;let d;
      if(vertical)d='M'+(a.x+W/2)+' '+(a.y+H)+' V'+b.y;
      else {const x=a.x+W,y=a.y+H/2,ex=b.x,ey=b.y+H/2,mx=(x+ex)/2;d='M'+x+' '+y+' C'+mx+' '+y+' '+mx+' '+ey+' '+ex+' '+ey;}
      paths.push('<path class="flow-edge '+(a.state==='done'&&b.state==='done'?'done':'')+'" d="'+d+'" marker-end="url(#flow-arrow)"/>');
    };
    if(hasModerator)edge('input','moderator');
    nodes.filter(n=>n.key.startsWith('proposal-')).forEach(n=>{edge(hasModerator?'moderator':'input',n.key);edge(n.key,'score');});
    // Older discussion rounds never pretend to have produced the final specifications.
    if(!rows.length||roundNo===rows.at(-1)?.round)edge('score','requirements');
    edge('requirements','design',true);edge('design','review',true);
    const html='<div class="graph-scene" style="width:'+canvasWidth+'px;height:'+canvasHeight+'px"><svg aria-hidden="true"><defs><marker id="flow-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 L8 4 L0 8" fill="#adb9d5"/></marker></defs>'+paths.join('')+'</svg>'+nodes.map(n=>'<button type="button" class="task-node '+n.state+' '+(n.key===selected?'selected current':'')+'" data-flow-node="'+esc(n.key)+'" style="left:'+n.x+'px;top:'+n.y+'px" aria-pressed="'+(n.key===selected)+'"><span class="node-top"><span class="node-id">'+(n.key.startsWith('proposal-pending-')?'候选 '+(Number(n.key.split('-').at(-1))+1):n.key.startsWith('proposal-')?esc(n.key.slice(9)):(['requirements','design','review'].includes(n.key)?'阶段产物':roundNo?'第 '+roundNo+' 轮':'尚未开始'))+'</span><span class="node-status">'+esc(n.label)+'</span></span><span class="node-title"><span class="node-symbol" aria-hidden="true">'+n.symbol+'</span><strong title="'+esc(n.title)+'">'+esc(n.title)+'</strong></span><span class="node-meta" title="'+esc(n.meta)+'">'+esc(n.meta)+'</span></button>').join('')+'</div>';
    if($('flow-canvas').innerHTML!==html)$('flow-canvas').innerHTML=html;
    const options=rows.length?rows.map(r=>'<option value="'+r.round+'">第 '+r.round+' 轮</option>').join(''):'<option value="">尚未开始</option>';
    if($('flow-round').innerHTML!==options)$('flow-round').innerHTML=options;
    $('flow-round').value=roundNo||'';$('flow-round').disabled=!rows.length;
    renderStages(rows);applyZoom();
  }
  function inspect(key,manual=true){
    if(manual)manualSelection=true;
    selected=key;draw();
    const rows=roundsFor(snapshot),round=rows.find(r=>r.round===roundNo)||{},n=nodes.find(n=>n.key===key);if(!n)return;
    $('flow-detail-title').textContent=n.title;
    let detail='';
    if(key.startsWith('proposal-')){const s=arr(round.solutions).find(s=>'proposal-'+s.solution_id===key);detail=s?solutionHtml(s):'<p class="subtle">'+(n.state==='running'?'正在生成这份方案…':'该方案尚未生成。')+'</p>';}
    else if(key==='moderator')detail=round.draft?draftHtml(round.draft):'<p class="subtle">正在合并上一轮方案与分歧。</p>';
    else if(key==='score'){
      const next=rows.find(r=>r.round>roundNo),score=obj(round.consistency);
      detail=typeof score.mean==='number'?'<span class="badge '+(round.decision==='converged'?'ok':'warn')+'">'+esc(n.label)+'</span><h4>一致性 '+fx(score.mean,3)+'</h4><p>阈值 '+fx(score.threshold??snapshot.summary?.convergence?.threshold)+'</p>'+(round.decision==='continue'?'<p>本轮一致性不足，需要继续讨论。</p>':'')+(next?'<button class="btn small" data-next-round="'+next.round+'">查看第 '+next.round+' 轮</button>':'')+'<div class="proposal"><button class="btn small" data-jump="consistency">查看比对记录</button></div>':'<p class="subtle">等待方案生成后进行比对。</p>';
    }else if(key==='input'){
      const raw=snapshot.raw_input||snapshot.input;
      const lines=raw&&typeof raw==='object'?arr(raw.raw_requirements):arr(artifacts()['requirement-spec.trace.json']?.traceability).map(r=>r.line);
      detail='<h4>'+esc(snapshot.summary?.title||$('cfg-title').value)+'</h4>'+listHtml(lines.length?lines:$('ideas').value.split(/\r?\n/).filter(Boolean));
    }else{
      const filename={requirements:'requirement-spec.json',design:'design-spec.json',review:'review-report.json'}[key],ready=!!artifacts()[filename];
      detail='<p>'+esc(n.meta)+'</p>'+(ready?(n.state==='draft'?'<p class="subtle">设计初稿已生成，评审完成后会更新。</p>':'')+'<button class="btn small primary" data-file="'+filename+'">打开产物</button><div class="proposal"><button class="btn small" data-jump="'+key+'">查看详情</button></div>':'<p class="subtle">该产物尚未生成，完成后即可查看。</p>');
    }
    if($('event-focus').innerHTML!==detail)$('event-focus').innerHTML=detail;
  }
  function update(value){
    snapshot=value;const nextIdentity=value.history_id||value.summary?.run_id||value.run_id||'draft';
    const rows=roundsFor(value);
    if(identity!==nextIdentity){identity=nextIdentity;manualRound=false;manualSelection=false;selected='';roundNo=null;}
    if(!manualRound)roundNo=rows.at(-1)?.round||null;
    if(!rows.some(r=>r.round===roundNo))roundNo=rows.at(-1)?.round||null;
    if(!manualSelection){
      const current=rows.find(r=>r.round===roundNo);
      selected=current?.solutions?.length?'proposal-'+current.solutions.at(-1).solution_id:current?.draft?'moderator':'input';
    }
    draw();inspect(selected||'input',false);
  }
  function inspectEvent(ev){
    if(!ev)return;
    const match=String(ev.actor||'').match(/^(?:round|moderator)-(\d+)$/);
    const number=['proposal','discussion'].includes(ev.stage)?Number(ev.round||match?.[1]||0):0;
    if(number){roundNo=number;manualRound=true;draw();}
    const key=ev.solution?'proposal-'+ev.solution.solution_id:ev.draft?'moderator':ev.action==='一致性比对'?'score':({idea:'input',requirement:'requirements',design:'design',tasks:'design',review:'review'}[ev.stage]);
    if(key)inspect(key);
    else{$('flow-detail-title').textContent=ev.action||'事件详情';$('event-focus').innerHTML='<p>'+esc(ev.result)+'</p>';}
  }
  document.addEventListener('DOMContentLoaded',()=>{
    $('flow-canvas').onclick=e=>{const node=e.target.closest('[data-flow-node]');if(node)inspect(node.dataset.flowNode);};
    $('pipeline').onclick=e=>{const node=e.target.closest('[data-flow-stage]');if(!node)return;const key=node.dataset.flowStage==='proposals'?(nodes.find(n=>n.key.startsWith('proposal-')&&n.state==='done')?.key||nodes.find(n=>n.key.startsWith('proposal-'))?.key):node.dataset.flowStage;inspect(key);};
    $('flow-round').onchange=e=>{roundNo=Number(e.target.value)||null;manualRound=true;manualSelection=false;draw();inspect(nodes.find(n=>n.key.startsWith('proposal-')&&n.state==='done')?.key||'input',false);};
    $('flow-zoom-in').onclick=()=>{zoom=Math.min(1.5,Math.round((zoom+.1)*100)/100);applyZoom();};
    $('flow-zoom-out').onclick=()=>{zoom=Math.max(.5,Math.round((zoom-.1)*100)/100);applyZoom();};
    $('flow-fit').onclick=()=>{zoom=Math.max(.5,Math.min(1,($('flow-scroll').clientWidth-16)/canvasWidth));applyZoom();$('flow-scroll').scrollTo(0,0);};
    document.addEventListener('click',e=>{const next=e.target.closest('[data-next-round]');if(next){roundNo=Number(next.dataset.nextRound);manualRound=true;draw();inspect('moderator');}});
  });
  return {update,roundsFor,inspectEvent};
})();

