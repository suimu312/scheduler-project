/* Manual decisions create a revision only after the user presses Save. */
(() => {
  'use strict';
  const base = location.pathname.startsWith('/assignment-1/') ? '/assignment-1' : '';
  const byId = id => document.getElementById(id);
  const escape = value => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const elements = Object.fromEntries(['btn-confirm','confirmation-dialog','confirmation-list','confirmation-error',
    'confirmation-conflicts','confirmation-status','confirmation-save','confirmation-accept-all','confirmation-close',
    'confirmation-revision','confirmation-review-note','confirmation-feedback','confirmation-latest','confirmation-open-latest'].map(id => [id, byId(id)]));
  const view = {snapshot:null,run:'',data:null,drafts:new Map(),original:new Map(),errors:new Map(),loading:false,saving:false,loadError:'',ticket:0,key:''};
  const cache = new Map();
  const actions = new Set(['accept','reject','modify']);
  const visible = (element, show) => element?.classList.toggle('hidden', !show);
  const clean = value => typeof value === 'string' ? value.trim() : '';
  const runId = snapshot => String(snapshot?.history_id || snapshot?.summary?.history_id || '');
  const items = () => Array.isArray(view.data?.items) ? view.data.items : [];
  const stale = () => !!view.data?.latest_history_id && view.data.latest_history_id !== view.run;
  function proposal(item) {
    const value = item.proposal;
    if (typeof value === 'string') return value;
    if (value && typeof value === 'object') return String(value.fix || value.text || value.content || '');
    return '';
  }
  function decision(value) {
    return {action:actions.has(value?.action) ? value.action : '',text:clean(value?.text),note:clean(value?.note)};
  }
  function signature(map) {
    return JSON.stringify(items().map(item => [item.id, decision(map.get(item.id))]));
  }
  function changed() {return signature(view.drafts) !== signature(view.original);}
  function needsText(item, draft) {return !!item.requires_text || draft.action === 'modify';}
  function needsNote(item, draft) {return !!item.requires_note || draft.action === 'reject';}
  function validation(item, draft) {
    if (!draft.action) return draft.text || draft.note ? '请选择采纳、拒绝或修改。' : '';
    if (needsText(item,draft) && !clean(draft.text)) return item.requires_text ? '请填写明确结论。' : '请填写修改后的内容。';
    if (needsNote(item,draft) && !clean(draft.note)) return draft.action === 'reject' ? '拒绝此项时，请说明理由。' : '请填写处理说明。';
    return '';
  }
  function requiredPending() {
    return items().filter(item => item.required && (!view.drafts.get(item.id)?.action || validation(item,view.drafts.get(item.id)))).length;
  }
  function label(item) {
    if (item.category === 'review' || String(item.source).includes('review')) return '评审建议';
    if (String(item.source).includes('design')) return '设计待办';
    return '未决需求';
  }
  function updateRevision() {
    const human = view.snapshot?.summary?.human_confirmation;
    const revised = !!human || view.snapshot?.summary?.mode === 'manual';
    visible(elements['confirmation-revision'],revised);
    visible(elements['confirmation-review-note'],revised);
    const status = view.data?.status || human?.status;
    elements['confirmation-revision'].textContent = status === 'draft' ? '人工修订草稿' : '人工修订';
  }
  function updateButton() {
    const button = elements['btn-confirm'];
    const count = Number(view.data?.counts?.pending ?? items().filter(item => item.required && !view.original.get(item.id)?.action).length);
    const conflicts = (view.data?.conflicts?.length || 0) + (view.data?.blockers?.length || 0);
    visible(button,!!view.run && !view.snapshot?.running && (!!items().length || conflicts || view.loading || !!view.loadError));
    button.disabled = view.loading || view.saving;
    button.innerHTML = view.loading ? '正在读取…' : (count || conflicts || view.loadError ? '人工确认' : '确认记录')
      + (count ? ' <span class="confirmation-count">'+count+'</span>' : '');
    updateRevision();
  }
  function updateStatus(message) {
    const selected = items().filter(item => view.drafts.get(item.id)?.action).length;
    const pending = requiredPending();
    elements['confirmation-status'].textContent = message || (view.loading ? '正在读取确认事项…' : stale() ? '当前为旧版本，打开最新确认版后可继续处理。' :
      selected+' / '+items().length+' 项已选择'+(pending ? ' · '+pending+' 项必确认待处理' : ''));
    elements['confirmation-save'].disabled = view.loading || view.saving || stale() || !changed();
    elements['confirmation-save'].textContent = view.saving ? '正在更新…' : '保存并更新规格';
    elements['confirmation-accept-all'].disabled = view.loading || view.saving || stale() || !items().length;
    elements['confirmation-close'].disabled = view.saving;
    elements['confirmation-open-latest'].disabled = view.loading || view.saving;
  }
  function showError(message) {
    elements['confirmation-error'].textContent = message || '';
    visible(elements['confirmation-error'],!!message);
  }
  function renderItem(item,index) {
    const draft = view.drafts.get(item.id) || decision(null);
    const error = view.errors.get(item.id);
    const textShown = needsText(item,draft);
    const noteShown = needsNote(item,draft) || !!draft.note;
    const suggestion = proposal(item);
    return '<article class="confirmation-item '+(error?'invalid':'')+'" data-confirmation-id="'+escape(item.id)+'">'
      +'<div class="confirmation-item-head"><span class="confirmation-item-number">'+(index+1)+'</span><span class="confirmation-kind">'+label(item)+'</span>'
      +(item.required?'<span class="confirmation-required">必确认</span>':'<span class="confirmation-advisory">建议</span>')+'</div>'
      +'<p class="confirmation-question">'+escape(item.text)+'</p>'
      +(suggestion?'<div class="confirmation-proposal"><span>建议处理</span><p>'+escape(suggestion)+'</p></div>':'')
      +'<div class="confirmation-edit"><label class="confirmation-action"><span>处理方式</span><select id="confirmation-action-'+index+'" data-field="action" aria-label="第 '+(index+1)+' 项处理方式" '+(view.saving||view.loading||stale()?'disabled':'')+'>'
      +'<option value="" '+(!draft.action?'selected':'')+' '+(view.original.get(item.id)?.action?'disabled':'')+'>待决定</option>'
      +[['accept','采纳'],['reject','拒绝'],['modify','修改']].map(([value,text])=>'<option value="'+value+'" '+(draft.action===value?'selected':'')+'>'+text+'</option>').join('')+'</select></label>'
      +'<label class="confirmation-field '+(textShown?'':'hidden')+'"><span>'+(item.requires_text?'明确结论（必填）':'修改后的内容（必填）')+'</span>'
      +'<textarea data-field="text" rows="3" aria-label="第 '+(index+1)+' 项明确结论" '+(view.saving||view.loading||stale()?'disabled':'')+' placeholder="填写确认后的具体需求或处理结论">'+escape(draft.text)+'</textarea></label>'
      +'<label class="confirmation-field '+(noteShown?'':'hidden')+'"><span>说明'+(needsNote(item,draft)?'（必填）':'')+'</span>'
      +'<textarea data-field="note" rows="2" aria-label="第 '+(index+1)+' 项处理说明" '+(view.saving||view.loading||stale()?'disabled':'')+' placeholder="说明处理理由">'+escape(draft.note)+'</textarea></label></div>'
      +(error?'<p class="confirmation-item-error" role="alert">'+escape(error)+'</p>':'')+'</article>';
  }
  function renderList() {
    const list = elements['confirmation-list'];
    const scroll = list.parentElement.scrollTop;
    if (view.loading && !view.data) list.innerHTML = '<p class="confirmation-empty">正在读取确认事项…</p>';
    else if (!items().length) list.innerHTML = '<p class="confirmation-empty">当前没有需要确认的事项。</p>';
    else {
      const groups = [{title:'待确认事项',rows:items().filter(item=>item.required)},
        {title:'评审建议',rows:items().filter(item=>!item.required)}];
      list.innerHTML = groups.filter(group=>group.rows.length).map(group=>'<section class="confirmation-group"><h3>'+group.title+' <span>'+group.rows.length+'</span></h3>'
        +group.rows.map(item=>renderItem(item,items().indexOf(item))).join('')+'</section>').join('');
    }
    const conflicts = Array.isArray(view.data?.conflicts) ? view.data.conflicts : [];
    const blockers = Array.isArray(view.data?.blockers) ? view.data.blockers : [];
    elements['confirmation-conflicts'].innerHTML = (conflicts.length ? '<strong>已保存版本中仍有冲突</strong><ul>'+conflicts.map(conflict=>'<li>'+escape(conflict.message)+'</li>').join('')+'</ul>' : '')
      + (blockers.length ? '<strong>规格校验待处理</strong><ul>'+blockers.map(blocker=>'<li>'+escape(blocker.message)+(blocker.fix?'；'+escape(blocker.fix):'')+'</li>').join('')+'</ul>' : '');
    visible(elements['confirmation-conflicts'],!!(conflicts.length || blockers.length));
    visible(elements['confirmation-latest'],stale());
    list.parentElement.scrollTop = scroll;
    updateStatus();
  }
  async function request(path,options) {
    const response = await fetch(base+path,{cache:'no-store',...options});
    let data = {};
    try {data = await response.json();} catch { /* A network error is reported below. */ }
    if (!response.ok || data.ok === false) {
      const error = new Error(data.error || data.message || '确认事项读取失败（'+response.status+'）');
      error.status = response.status;
      throw error;
    }
    return data;
  }
  function acceptCatalog(data) {
    view.data = data;view.loadError='';
    const saved = new Map();
    for (const value of Array.isArray(data.decisions) ? data.decisions : []) saved.set(value.id,decision(value));
    for (const item of items()) if (item.decision) saved.set(item.id,decision(item.decision));
    view.original = new Map(items().map(item=>[item.id,saved.get(item.id)||decision(null)]));
    const local = cache.get(view.run);
    view.drafts = local?.version === data.version ? new Map(local.decisions) : new Map([...view.original].map(([id,value])=>[id,{...value}]));
    view.errors.clear();
    cache.set(view.run,{version:data.version,decisions:new Map(view.drafts)});
  }
  async function loadCatalog() {
    const run = view.run,ticket = ++view.ticket;
    if (!run) return;
    view.loading = true;view.loadError='';showError('');updateButton();renderList();
    try {
      const data = await request('/api/confirmations?run='+encodeURIComponent(run));
      if (ticket !== view.ticket || run !== view.run) return;
      acceptCatalog(data);
    } catch (error) {
      if (ticket !== view.ticket || run !== view.run) return;
      view.loadError=error.message;showError(error.message);
      if (!elements['confirmation-dialog'].open) visible(elements['btn-confirm'],true);
    } finally {
      if (ticket === view.ticket && run === view.run) {
        view.loading = false;updateButton();renderList();
      }
    }
  }
  function update(snapshot) {
    view.snapshot = snapshot || {};
    const docs = snapshot?.artifacts?.json;
    const ready = docs?.['requirement-spec.json'] && docs?.['design-spec.json'];
    const run = !snapshot?.running && ready ? runId(snapshot) : '';
    const human = snapshot?.summary?.human_confirmation;
    const key = run+'|'+String(human?.revision_id || human?.version || snapshot?.summary?.finished || '');
    updateRevision();
    if (key !== view.key) {
      view.key = key;view.run = run;view.data = null;view.loadError='';view.original = new Map();view.drafts = new Map();view.errors.clear();++view.ticket;
      visible(elements['confirmation-feedback'],false);
      if (run) loadCatalog();
      else {view.loading=false;updateButton();if(elements['confirmation-dialog'].open&&!view.saving)elements['confirmation-dialog'].close();}
    } else updateButton();
  }
  async function open(itemId) {
    if (!view.run || view.snapshot?.running || view.saving) return;
    showError('');
    if (!elements['confirmation-dialog'].open) elements['confirmation-dialog'].showModal();
    await loadCatalog();
    if (itemId) {
      const index = items().findIndex(item=>item.id===itemId);
      if (index >= 0) byId('confirmation-action-'+index)?.focus();
    }
  }
  function remember() {cache.set(view.run,{version:view.data?.version,decisions:new Map(view.drafts)});}
  function edit(event) {
    const field = event.target.dataset.field;
    const row = event.target.closest('[data-confirmation-id]');
    if (!row || !['action','text','note'].includes(field) || view.saving || stale()) return;
    const id = row.dataset.confirmationId,item = items().find(value=>value.id===id);
    if (!item) return;
    const draft = {...(view.drafts.get(id)||decision(null)),[field]:event.target.value};
    if (field==='action' && draft.action==='modify' && !draft.text && !item.requires_text) draft.text=proposal(item);
    view.drafts.set(id,draft);view.errors.delete(id);remember();showError('');
    if (field==='action') {
      const holder = document.createElement('div'),index = items().indexOf(item);
      holder.innerHTML = renderItem(item,index);row.replaceWith(holder.firstElementChild);byId('confirmation-action-'+index)?.focus();
    } else {
      row.classList.remove('invalid');row.querySelector('.confirmation-item-error')?.remove();
    }
    updateStatus();
  }
  async function save() {
    if (view.saving || view.loading || stale() || !view.data || !changed()) return;
    view.errors.clear();
    for (const item of items()) {
      const error = validation(item,view.drafts.get(item.id)||decision(null));
      if (error) view.errors.set(item.id,error);
    }
    if (view.errors.size) {
      renderList();showError('请补全已选择事项的结论或说明。');
      elements['confirmation-list'].querySelector('.invalid textarea:not([disabled]),.invalid select')?.focus();return;
    }
    const run=view.run,version=view.data.version;
    const decisions=items().filter(item=>view.drafts.get(item.id)?.action).map(item=>({id:item.id,...decision(view.drafts.get(item.id))}));
    if (!decisions.length) return;
    view.saving=true;showError('');updateButton();renderList();
    let saved=false;
    try {
      const result=await request('/api/confirmations',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({run,version,decisions})});
      saved=true;cache.delete(run);
      if (result.snapshot && typeof window.onConfirmationSaved==='function') await window.onConfirmationSaved(result.snapshot);
      else if (result.snapshot) update(result.snapshot);
      const catalog=result.confirmation || result.confirmations || result.catalog;
      if (catalog?.items && (!result.snapshot || view.run===runId(result.snapshot))) acceptCatalog(catalog);
      else if (view.run) await loadCatalog();
      elements['confirmation-dialog'].close();
      const count=Number(view.data?.counts?.pending || 0),conflicts=view.data?.conflicts?.length||0,blockers=view.data?.blockers?.length||0;
      elements['confirmation-feedback'].textContent=view.data?.status==='draft'
        ? '已保存人工修订草稿'+(count?'，仍有 '+count+' 项待确认':conflicts?'，仍有 '+conflicts+' 项冲突待处理':blockers?'，仍有 '+blockers+' 项规格校验待处理':'')+'。'
        : '需求与设计规格已更新，原评审待复核。';
      visible(elements['confirmation-feedback'],true);
    } catch (error) {
      if (saved) {
        elements['confirmation-dialog'].close();
        elements['confirmation-feedback'].textContent='人工修订版已保存，刷新后可查看。';visible(elements['confirmation-feedback'],true);
      } else showError(error.status===409 ? '规格版本已更新。请关闭后重新打开，核对最新事项再保存。' : error.message);
    } finally {view.saving=false;updateButton();if(elements['confirmation-dialog'].open)renderList();else updateStatus();}
  }
  elements['btn-confirm'].onclick=()=>open();
  elements['confirmation-close'].onclick=()=>elements['confirmation-dialog'].close();
  elements['confirmation-dialog'].addEventListener('cancel',event=>{if(view.saving)event.preventDefault();});
  elements['confirmation-list'].addEventListener('input',event=>{if(event.target.dataset.field!=='action')edit(event);});
  elements['confirmation-list'].addEventListener('change',event=>{if(event.target.dataset.field==='action')edit(event);});
  elements['confirmation-accept-all'].onclick=()=>{
    if(view.loading||view.saving||stale())return;
    for(const item of items())view.drafts.set(item.id,{...(view.drafts.get(item.id)||decision(null)),action:'accept'});
    view.errors.clear();remember();showError('');renderList();
    const unanswered=items().filter(item=>item.requires_text&&!clean(view.drafts.get(item.id)?.text)).length;
    updateStatus('已选择全部采纳，尚未保存'+(unanswered?' · '+unanswered+' 项需填写结论':''));
  };
  elements['confirmation-open-latest'].onclick=async()=>{
    if(!stale()||view.loading||view.saving)return;
    const latest=view.data.latest_history_id;
    elements['confirmation-open-latest'].disabled=true;showError('');
    try{
      const snapshot=view.data.latest_snapshot || await request('/api/runs/'+encodeURIComponent(latest));
      if(typeof window.onConfirmationSaved==='function')await window.onConfirmationSaved(snapshot);
      else update(snapshot);
      if(view.run)await loadCatalog();
    }catch(error){showError(error.message);}
    finally{updateStatus();}
  };
  elements['confirmation-save'].onclick=save;
  document.addEventListener('click',event=>{
    const trigger=event.target.closest('[data-confirm]');
    if(trigger){event.preventDefault();open(trigger.dataset.confirmId);}
  });
  window.confirmationView={update,open};
})();
