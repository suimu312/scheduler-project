(() => {
  const badge = document.createElement('small');
  badge.id = 'release-status';
  badge.style.cssText = 'display:block;padding:8px 14px;color:#58627b;font-size:11px;line-height:1.6';
  const host = document.querySelector('#side') || document.body;
  host.append(badge);
  fetch('/api/health', {cache:'no-store'}).then(r=>r.json()).then(data=>{
    badge.textContent = '版本 '+(data.release?.version || '未识别')+' / '+(data.provider || '未配置')+' / '+(data.model || '未配置模型');
    badge.title = data.source_root || '';
  }).catch(()=>{badge.textContent='未识别工作台版本，请检查启动入口';});
})();
