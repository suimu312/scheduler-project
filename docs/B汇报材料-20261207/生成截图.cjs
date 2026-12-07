const fs = require('fs');
const path = require('path');
const { pathToFileURL } = require('url');
const { chromium } = require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');

const output = __dirname;
const root = path.resolve(output, '../..');
const source = path.join(root, 'examples/results/B-MAIN-REAL-20261207-03');
const read = name => JSON.parse(fs.readFileSync(path.join(source, name), 'utf8').replace(/^\uFEFF/, ''));
const minutes = read('discussion_minutes.json');
const votes = read('vote_matrix.json');
const audit = read('runtime-audit.json');
const acceptance = read('acceptance.json');
const escape = value => String(value).replace(/[&<>"']/g, x => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const names = { A1:'产品经理', A2:'用户代表', A3:'架构师', A4:'质量评审员' };
const style = `*{box-sizing:border-box}body{margin:0;background:#edf1f6;color:#182536;font-family:'Microsoft YaHei',sans-serif}.sheet{width:1500px;padding:44px 52px;background:#fff}header{border-bottom:2px solid #d9e2ed;padding-bottom:20px;margin-bottom:22px}.eyebrow{font-size:18px;color:#385b80;letter-spacing:1px}h1{font-size:36px;margin:10px 0 12px}p{margin:8px 0;line-height:1.75}.meta{color:#526479;font-size:17px}.issue{font-size:21px;background:#eef4fb;border-left:5px solid #527ca7;padding:15px 20px;margin-bottom:22px}.cards{display:grid;grid-template-columns:1fr 1fr;gap:22px}.card{border:1px solid #d9e2ed;border-radius:10px;padding:22px}h2{font-size:23px;margin:0 0 14px}.tag{display:inline-block;background:#eef2f6;font-size:16px;border-radius:5px;padding:4px 10px;margin-left:10px}.claim{font-size:21px;line-height:1.85;text-align:justify}.refs{font-size:15px;color:#526479;overflow-wrap:anywhere;border-top:1px solid #e0e7ef;margin-top:18px;padding-top:12px}.note{font-size:18px;background:#fff5df;padding:13px 18px;margin-top:20px}footer{font-size:15px;color:#617185;border-top:1px solid #d9e2ed;margin-top:24px;padding-top:14px;line-height:1.7;overflow-wrap:anywhere}table{border-collapse:collapse;width:100%;font-size:20px}th,td{padding:16px;text-align:left;border:1px solid #dce4ee;vertical-align:top;line-height:1.8}th{background:#edf3fa}td:first-child{white-space:nowrap}td:last-child{font-size:19px}pre{background:#f5f7fa;border:1px solid #dce4ee;border-radius:9px;padding:22px;font:20px/1.65 Consolas,'Microsoft YaHei',monospace;white-space:pre-wrap;overflow-wrap:anywhere}.green{color:#176248}`;
function document(title, file, body) {
  return `<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>${escape(title)}</title><style>${style}</style><body><main class="sheet"><header><div class="eyebrow">B 模块 · 已保存的真实运行证据</div><h1>${escape(title)}</h1><div class="meta">运行 ID：${escape(audit.run_id)}　｜　数据日期：2026-12-07　｜　mode = ${escape(audit.mode)}</div></header>${body}<footer>来源：examples/results/B-MAIN-REAL-20261207-03/${escape(file)}<br>本页由原始记录排版生成；本次未重新调用模型或执行验收。仅覆盖 B P3 及闸门函数检查；闸门放行 ≠ 进入 P4。</footer></main></body></html>`;
}
const statements = minutes.data.statements.slice(0,2).map(s => `<article class="card"><h2>${escape(s.agent_id)} · ${names[s.agent_id]}<span class="tag">${escape(s.position)}</span></h2><p class="claim">${escape(s.claim)}</p><div class="refs">记录：${escape(s.id)}<br>证据引用：${s.source_refs.map(escape).join('、')}</div></article>`).join('');
const first = document('01 角色独立陈述 · 第三轮原文节选', 'discussion_minutes.json', `<div class="issue">议题：${escape(minutes.data.issue.description)}</div><div class="cards">${statements}</div><p class="note">展示 A1、A2 的完整陈述；A3、A4 的原文保留在源文件中。本次运行未产生对立冲突。</p>`);
const voteRows = votes.data.map(v => `<tr><td>${escape(v.agent_id)}<br>${names[v.agent_id]}</td><td>${escape(v.ballot)}</td><td>${escape(v.reason)}</td></tr>`).join('');
const second = document('02 结构化投票 · 第三轮完整票型与理由', 'vote_matrix.json / acceptance.json', `<table><thead><tr><th style="width:140px">角色</th><th style="width:150px">票型</th><th>原始理由</th></tr></thead><tbody>${voteRows}</tbody></table><p class="note">验收状态：${escape(acceptance.status)}　｜　真实模型调用尝试：${acceptance.actual_model_attempts}（三轮合计）　｜　离线调用：${acceptance.fixture_attempts}　｜　验收错误：${escape(JSON.stringify(acceptance.errors))}</p>`);
const selected = {run_id:audit.run_id,mode:audit.mode,actual_model_attempts:audit.actual_model_attempts,fixture_attempts:audit.fixture_attempts,model_errors:audit.model_errors,rounds:audit.rounds,acceptance_status:audit.acceptance_status,readonly_verification:audit.readonly_verification,contract_check:audit.contract_check,P3_P4_gate:audit.P3_P4_gate,conflict_count:audit.conflict_count,conflict_trace_branch_exercised:audit.conflict_trace_branch_exercised,scope:audit.scope};
const third = document('03 三轮一致与闸门函数检查', 'runtime-audit.json', `<p class="meta">以下为 runtime-audit.json 的原始字段节选，保留原值。</p><pre>${escape(JSON.stringify(selected,null,2))}</pre><p class="note">第 1 轮 agreement 已为 1.0；最少 3 轮限制使第 3 轮才放行，未验证分歧收敛。闸门放行 ≠ 进入 P4。未执行 P4–P7。</p>`);

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'});
  try {
    const page = await browser.newPage({viewport:{width:1500,height:1000},deviceScaleFactor:1});
    for (const [name, html] of [['01-真实讨论',first],['02-投票验收',second],['03-多轮收敛',third]]) {
      const htmlPath = path.join(output, name+'.html');
      fs.writeFileSync(htmlPath, html, 'utf8');
      await page.goto(pathToFileURL(htmlPath).href);
      await page.evaluate(() => document.fonts.ready);
      await page.locator('.sheet').screenshot({path:path.join(output,name+'.png')});
      console.log(name + '.png');
    }
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exit(1)});
