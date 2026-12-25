/* Exercises the installed A1/A2 services and current-run UI without model calls. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
let playwright;try{playwright=require('playwright')}catch{playwright=require('../../release-check/组员电脑 实验室v7/FlowPilot/runtime/node/node_modules/playwright')}
const base=process.env.FLOWPILOT_URL||'http://127.0.0.1:8895';
const out=path.resolve(__dirname,'../../界面参考-保留原版');
const report={checks:[],errors:[],runs:{}};
(async()=>{
 const browser=await playwright.chromium.launch({channel:'msedge',headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1500,height:1100}});
  page.setDefaultTimeout(20000);page.on('pageerror',e=>report.errors.push(e.message));
  const get=async url=>{const r=await page.request.get(base+url);assert(r.ok(),url+' '+r.status());return r.json()};
  const post=async(url,data)=>{const r=await page.request.post(base+url,{data,timeout:120000});const value=await r.json();assert(r.ok(),url+' '+JSON.stringify(value));return value;};
  const fresh=await post('/assignment-1/api/run',{title:'接口联调 · 待办清单',ideas:'开发一个个人待办网页\n支持新增、编辑、删除和完成任务\n可以按状态筛选任务\n刷新后保留记录',mode:'offline',threshold:0.6,candidate_count:3,max_rounds:4,review_score:7});
  const status=await get('/assignment-1/api/status');report.runs.assignment1=status.history_id;
  assert(status.artifacts.json['prompt-spec.json']);assert(status.artifacts.json['frontend-spec.json']);
  assert(status.artifacts.files.includes('frontend-style.css'));report.checks.push('A1 latest pipeline emits prompt and frontend artifacts');
  await page.goto(base+'/assignment-2/workbench.html#page=discuss&project='+encodeURIComponent('a1:'+status.history_id));
  await page.locator('#connection.ready').waitFor();
  const frame=page.frameLocator('#frames iframe:not([hidden])');
  await frame.locator('#a1-enhancements').waitFor();
  await page.screenshot({path:path.join(out,'后端接入-作业1.png'),fullPage:true});
  await frame.locator('[data-a1-jump="prompt"]').click();
  assert(!(await frame.locator('#panel-prompt').innerText()).includes('旧运行记录'));report.checks.push('A1 brief reads selected run');
  await frame.locator('[data-tab="frontend"]').click();
  await frame.getByText('样式资产 SHA-256 与本次契约一致。',{exact:true}).waitFor();
  await frame.locator('#a1-preview-theme').click();
  await page.screenshot({path:path.join(out,'后端接入-作业1样式.png'),fullPage:true});
  report.checks.push('A1 selected-run CSS fingerprint and sandboxed theme preview');
  const before=await get('/assignment-1/api/runs/'+status.history_id);
  const firstReq=before.artifacts.json['requirement-spec.json'].requirements.find(x=>x.origin!=='frontend-contract');
  await frame.locator('[data-tab="requirements"]').click();
  const row=frame.locator('#panel-requirements tbody tr').filter({has:page.locator('td').filter({hasText:new RegExp('^'+firstReq.id+'$')})});
  await row.getByRole('button',{name:'编辑',exact:true}).click();
  await frame.locator('#a1-edit-title').fill(firstReq.title+'（已核对）');
  await frame.locator('#a1-save-requirement').click();
  await frame.locator('.a1-revision-dialog').waitFor({state:'hidden'});
  const revision=await get('/assignment-1/api/status');report.runs.revision=revision.history_id;
  assert.notEqual(revision.history_id,status.history_id);
  assert((await get('/assignment-1/api/runs/'+status.history_id)).artifacts.json['requirement-spec.json'].requirements.find(x=>x.id===firstReq.id).title===firstReq.title);
  assert(revision.artifacts.json['requirement-spec.json'].requirements.some(x=>x.title.endsWith('（已核对）')));
  report.checks.push('UI requirement save creates real revision; original remains unchanged');
  const items=(await get('/assignment-2/api/assignment-1/specs')).items;
  const item=items.find(x=>x.run_id===revision.run_id);
  assert(item,'Revised specification must remain discoverable');
  const imported=await get('/assignment-2/api/assignment-1/specs/'+item.id);
  assert(imported.frontend?.verified);assert.equal(createHash('sha256').update(imported.frontend.css).digest('hex'),imported.frontend.spec.asset_sha256);
  const invalid=await page.request.post(base+'/assignment-2/api/web/validate',{data:{spec_json:imported.spec,frontend:{...imported.frontend,css:'bad css'}}});assert.equal(invalid.status(),400);
  report.checks.push('Handoff uses exact revision CSS; tampered CSS rejected');
  const run=await post('/assignment-2/api/run/web-premium',{mode:'offline',review_mode:'test',slow:false,spec_json:imported.spec,frontend:imported.frontend});report.runs.assignment2=run.id;
  let state;for(let i=0;i<100;i++){
   state=await get('/assignment-2/api/run/'+run.id);
   if(state.gate?.ready||['done','failed'].includes(state.status))break;
   await page.waitForTimeout(350);
  }
  assert(state.gate?.ready||['done','failed'].includes(state.status),'A2 must reach a review or finish');
  const cssFile=path.resolve(__dirname,'../backend/assignment-2/outputs/workbench',run.id,'workspace/styles.css');
  assert(fs.existsSync(cssFile),'A2 must generate CSS');assert.equal(createHash('sha256').update(fs.readFileSync(cssFile)).digest('hex'),imported.frontend.spec.asset_sha256);
  report.checks.push('Actual A2 execution uses handed-off CSS bytes');
  if(state.gate?.ready){
   if(state.gate.stage==='test'){
    const draft=await post('/assignment-2/api/run/'+run.id+'/acceptance-tests',{gate_id:state.gate.task_id});
    assert(draft.edit.content.includes('unittest'));assert(draft.edit.sha256);
    assert.equal(draft.source,'assignment-2/tools/gen_web_acceptance_tests.py');
    report.checks.push('Latest A2 tool prepares reviewable requirement tests without overwriting files');
   }
   const command={action:state.gate.failed?'reject':'approve',gate_id:state.gate.task_id};
   await post('/assignment-2/api/run/'+run.id+'/gate',command);
   for(let i=0;i<100;i++){state=await get('/assignment-2/api/run/'+run.id);if(['done','failed','stopped'].includes(state.status))break;await page.waitForTimeout(350);}
  }
  report.finalStatus=state.status;report.acceptanceVerdict=state.acceptance?.verdict;
  assert(state.verification?.stages?.length,'Real stage receipts must be returned');
  report.checks.push('A2 real receipts and acceptance reports read from run directory');
  await page.goto(base+'/assignment-2/workbench.html#page=execute&project='+encodeURIComponent('a2:'+run.id));
  await page.reload();
  const exec=page.frameLocator('#frames iframe:not([hidden])');await exec.locator('#execution-enhancements').waitFor();
  await exec.locator('[data-enhance="styles"]').click();assert((await exec.locator('.execution-evidence-dialog').innerText()).includes(imported.frontend.spec.asset_sha256));
  await exec.locator('[data-evidence-close]').click();await exec.locator('[data-enhance="evidence"]').click();
  assert((await exec.locator('.execution-evidence-dialog').innerText()).includes('验证回执'));await exec.locator('[data-evidence-close]').click();
  await exec.locator('[data-enhance="acceptance"]').click();await page.screenshot({path:path.join(out,'后端接入-逐需求验收.png'),fullPage:true});await exec.locator('[data-evidence-close]').click();
  await page.screenshot({path:path.join(out,'后端接入-作业2.png'),fullPage:true});
  assert.deepEqual(report.errors,[]);report.checks.push('Integrated UI dialogs use real reports; no browser script errors');
  report.ok=true;
 }catch(e){report.ok=false;report.failure=e.stack;throw e;}
 finally{fs.writeFileSync(path.join(out,'后端接入验证.json'),JSON.stringify(report,null,2));await browser.close();console.log(JSON.stringify(report,null,2));}
})();
