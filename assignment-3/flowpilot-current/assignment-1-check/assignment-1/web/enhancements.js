/* Additional views consume the current run's artifacts and the upstream A1 services. */
window.a1Enhancements=(()=>{
  let current=null,signature='',saving=false,theme='light';
  const dialog=document.createElement('dialog');dialog.className='a1-revision-dialog';
  document.body.append(dialog);
  function activate(name){activateTab(name);document.querySelector('.details-workspace').scrollIntoView({behavior:'smooth',block:'start'});}
  function install(){
    for(const [id,label] of [['prompt','结构化简报'],['frontend','前端样式']]){
      const button=document.createElement('button');button.type='button';button.dataset.tab=id;button.textContent=label;$('tabs').append(button);
      const panel=document.createElement('div');panel.id='panel-'+id;panel.className='tab-panel hidden';document.querySelector('.tab-content').append(panel);
    }
    const bar=document.createElement('section');bar.className='workspace a1-enhancement-bar';bar.id='a1-enhancements';
    bar.innerHTML='<span>需求与样式</span><div><button class="btn small" data-a1-jump="prompt">结构化简报</button><button class="btn small" data-a1-jump="requirements">编辑 / 追加需求</button><button class="btn small" data-a1-jump="frontend">前端样式契约</button></div><button class="btn small" id="a1-resume" hidden>从中断处继续</button>';
    document.querySelector('.process-panel').before(bar);
    bar.querySelectorAll('[data-a1-jump]').forEach(b=>b.onclick=()=>activate(b.dataset.a1Jump));
    $('a1-resume').onclick=resume;
  }
  function briefView(data){
    if(!data?.brief_id)return '<p class="subtle">本次运行未生成结构化简报。旧运行记录保留原有产物；新运行将生成 prompt-spec.json。</p>';
    const list=items=>'<ul>'+arr(items).map(x=>'<li>'+esc(typeof x==='string'?x:x.text||x.title||x.name||JSON.stringify(x))+'</li>').join('')+'</ul>';
    return '<div class="round-card"><div class="round-head"><h4>结构化简报</h4><span class="badge info">'+esc(data.brief_id)+'</span></div><p class="subtle">'+esc(data.intent||data.goal||'')+'</p><div class="a1-contract-grid"><section><h4>使用角色</h4>'+list(data.actors||data.roles)+'<h4>能力项</h4>'+list(data.capabilities)+'</section><section><h4>约束</h4>'+list(data.constraints)+'<h4>歧义与待确认问题</h4>'+list([...arr(data.ambiguities),...arr(data.questions)])+'</section></div><button class="btn small" data-file="prompt-spec.json">查看原始简报</button></div>';
  }
  function styleView(data){
    if(!data?.id)return '<p class="subtle">本次运行未生成前端样式契约，不能用其他项目的样式补齐。</p>';
    return '<div class="round-card"><div class="round-head"><h4>'+esc(data.name||data.id)+'</h4><span class="badge info">'+esc(data.version||'')+'</span></div><p class="subtle">契约指纹 '+esc(data.fingerprint)+' · 样式资产 '+esc(data.asset||'frontend-style.css')+'</p><p class="subtle">此处预览生成网页的样式，工作台布局和配色保持原样。</p><div class="a1-contract-grid"><section><h4>组件与规则</h4>'+listHtml(data.components)+'<h4>约束</h4>'+listHtml(data.rules)+'<button class="btn small" id="a1-preview-theme">切换预览主题</button><button class="btn small" data-file="frontend-spec.json">查看原始契约</button></section><section><iframe id="a1-contract-frame" title="本次前端样式契约预览" sandbox=""></iframe><p id="a1-style-state" class="subtle" role="status">正在读取本次样式资产…</p></section></div></div>';
  }
  async function loadPreview(token,expected){
    try{
      if(!arr(current.artifacts?.files).includes('frontend-style.css'))throw Error('本次样式资产缺失，无法预览。');
      const response=await fetch(appUrl('/api/file/frontend-style.css?run='+encodeURIComponent(token)),{cache:'no-store'});
      if(!response.ok)throw Error('样式资产读取失败。');
      const css=await response.text();
      if(signature!==expected)return;
      const data=current.artifacts.json['frontend-spec.json'];
      const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(css));
      const actual=[...new Uint8Array(digest)].map(n=>n.toString(16).padStart(2,'0')).join('');
      const matches=data.asset_sha256?actual===data.asset_sha256:null;
      $('a1-style-state').textContent=matches===true?'样式资产 SHA-256 与本次契约一致。':matches===false?'样式资产指纹不一致，请核对原始文件。':'本契约未记录资产指纹。';
      const frame=$('a1-contract-frame');
      const paint=()=>{frame.srcdoc='<!doctype html><html data-theme="'+theme+'"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src &#39;none&#39;; style-src &#39;unsafe-inline&#39;"><style>'+css.replace(/<\/style/gi,'<\\/style')+'</style><style>body{padding:18px;margin:0;min-height:260px}.card{padding:18px;margin:12px 0}</style></head><body><h2>组件样式预览</h2><p>样式来自本次运行的 frontend-style.css</p><article class="card"><span class="badge">示例组件</span><h3>待办事项</h3><p>使用本次契约的卡片、文字和按钮。</p><button class="btn btn-primary">确认</button></article></body></html>';};
      paint();$('a1-preview-theme').onclick=()=>{theme=theme==='light'?'dark':'light';paint();};
    }catch(e){if(signature===expected&&$('a1-style-state'))$('a1-style-state').textContent=e.message;}
  }
  function attachEditor(snapshot){
    const panel=$('panel-requirements');if(panel.querySelector('.a1-edit-toolbar'))return;
    const head=document.createElement('div');head.className='a1-edit-toolbar';
    const has=!!snapshot.artifacts?.json?.['requirement-spec.json'];
    head.innerHTML='<span>需求修订 <small>原运行保留，保存为新版本</small></span><button class="btn small" id="a1-add-requirement" '+(!has||running?'disabled':'')+'>＋ 追加需求</button>';panel.prepend(head);
    $('a1-add-requirement').onclick=()=>edit(null);
    panel.querySelectorAll('tbody tr').forEach(row=>{const cells=row.querySelectorAll('td');if(cells.length<2)return;const id=cells[0].textContent.trim();if(!arr(snapshot.artifacts.json['requirement-spec.json'].requirements).some(r=>r.id===id))return;const cell=document.createElement('td');const button=document.createElement('button');button.className='btn small';button.textContent='编辑';button.disabled=!!running;button.onclick=()=>edit(id);cell.append(button);row.append(cell);});
  }
  async function edit(id){
    if(saving||running)return;
    const token=current?.history_id||selectedHistoryId;if(!token)return showError('请先选择已生成需求规格的运行记录。','requirement','');
    try{
      const catalog=await api('/api/requirements?run='+encodeURIComponent(token));
      if(token!==(current?.history_id||selectedHistoryId))return;
      const item=id?arr(catalog.items).find(r=>r.id===id):{title:'',ears:'',priority:'must',acceptance:[]};
      if(!item)throw Error('需求已变更，请刷新后重试。');
      if(item.editable===false)throw Error('此项是组一固定的前端样式约束，不能手动改写。');
      dialog.innerHTML='<header><h2>'+(id?'编辑需求 · '+esc(id):'追加需求')+'</h2><button class="btn small" id="a1-cancel">关闭</button></header><p class="subtle">修改后由作业一原生服务校验，生成设计与评审的新修订。</p><label class="field">标题<input id="a1-edit-title"></label><label class="field">EARS 需求<textarea rows="3" id="a1-edit-ears"></textarea></label><label class="field">优先级<select id="a1-edit-priority"><option>must</option><option>should</option><option>could</option></select></label><label class="field">验收标准（每行一条）<textarea rows="4" id="a1-edit-acceptance"></textarea></label><p id="a1-edit-status" role="status" class="subtle"></p><footer><button class="btn primary" id="a1-save-requirement">保存修订</button></footer>';
      $('a1-edit-title').value=item.title||'';$('a1-edit-ears').value=item.ears||'';$('a1-edit-priority').value=item.priority||'must';$('a1-edit-acceptance').value=arr(item.acceptance).join('\n');
      $('a1-cancel').onclick=()=>dialog.close();
      $('a1-save-requirement').onclick=async()=>{
        const revision={title:$('a1-edit-title').value.trim(),ears:$('a1-edit-ears').value.trim(),priority:$('a1-edit-priority').value,acceptance:$('a1-edit-acceptance').value.split('\n').map(s=>s.trim()).filter(Boolean)};
        if(!revision.title)return $('a1-edit-status').textContent='请填写需求标题。';
        saving=true;$('a1-save-requirement').disabled=true;$('a1-edit-status').textContent='正在校验并生成修订设计与评审…';
        try{
          const result=await api('/api/requirements',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run:catalog.run,version:catalog.version,edits:id?[{id,...revision}]:[],additions:id?[]:[revision]})});
          dialog.close();await window.onConfirmationSaved(result.snapshot);activateTab('requirements');
        }catch(e){$('a1-edit-status').textContent=e.message;}
        finally{saving=false;if($('a1-save-requirement'))$('a1-save-requirement').disabled=false;}
      };
      dialog.showModal();
    }catch(e){showError(e.message,'requirement','');}
  }
  async function resume(){
    const token=current?.can_resume;if(!token||running||saving)return;
    running=true;updateControls();$('a1-resume').disabled=true;clearError();
    try{await api('/api/resume',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run_id:token})});await selectHistory(token);}
    catch(e){showError(e.message,e.kind,e.traceback);}
    finally{await pollStatus();await loadHistory();updateControls();$('a1-resume').disabled=false;}
  }
  function update(snapshot){
    if(!$('a1-enhancements'))install();
    current=snapshot;const docs=snapshot.artifacts?.json||{};
    const token=snapshot.history_id||selectedHistoryId||'';
    const next=token+':'+JSON.stringify([docs['prompt-spec.json'],docs['frontend-spec.json']]);
    if(signature!==next){signature=next;$('panel-prompt').innerHTML=briefView(docs['prompt-spec.json']);$('panel-frontend').innerHTML=styleView(docs['frontend-spec.json']);if(docs['frontend-spec.json']&&token)loadPreview(token,next);}
    attachEditor(snapshot);
    $('a1-resume').hidden=!snapshot.can_resume;$('a1-resume').disabled=!!running;
  }
  return {update};
})();
