/* Supplemental desktop acceptance tests for the bundled DailyTodo example.
   Each case has a fresh storage partition. No test traffic leaves the browser. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createHash}=require('node:crypto');
const {chromium}=require('playwright');
const root=path.resolve(__dirname,'../backend/assignment-2/outputs/交付样例-网页');
const assets={'index.html':'text/html','app.js':'text/javascript','styles.css':'text/css'};
const files={},hashes={};
for(const name of Object.keys(assets)){
  files[name]=fs.readFileSync(path.join(root,'deliverables',name));
  hashes[name]=createHash('sha256').update(files[name]).digest('hex');
}
const title='周三整理实验报告';
const card=p=>p.locator('#board .card').filter({hasText:title});
const count=async p=>Number(await p.locator('#stat-total').innerText());
async function add(p,text=title){
  await p.click('#new-task');
  await p.fill('#f-title',text);
  await p.selectOption('#f-priority','high');
  await p.click('#editor-form button[type=submit]');
}
const tests=[
  ['基础功能','新增待办','提交后总数增加一条，看板显示完整标题。',async p=>{
    const n=await count(p);await add(p);assert.equal(await count(p),n+1);
    assert.equal(await card(p).count(),1);
  }],
  ['基础功能','编辑待办','修改标题后仅保留新标题，任务总数不变。',async p=>{
    await add(p);const n=await count(p);await card(p).locator('[data-act=edit]').click();
    await p.fill('#f-title','交付演示材料');await p.click('#editor-form button[type=submit]');
    assert.equal(await card(p).count(),0);assert.equal(await count(p),n);
    assert.equal(await p.locator('#board').getByText('交付演示材料').count(),1);
  }],
  ['基础功能','删除待办','删除指定任务后，列表不再显示该项，总数回到原值。',async p=>{
    const n=await count(p);await add(p);await card(p).locator('[data-act=del]').click();
    assert.equal(await card(p).count(),0);assert.equal(await count(p),n);
  }],
  ['输入边界','纯空格标题','提交空格时不创建空白任务。',async p=>{
    const n=await count(p);await add(p,'   ');assert.equal(await count(p),n);
  }],
  ['输入边界','标题长度上限','输入 121 个汉字，输入框只保留允许的 120 个。',async p=>{
    await p.click('#new-task');await p.fill('#f-title','测'.repeat(121));
    assert.equal((await p.inputValue('#f-title')).length,120);
  }],
  ['状态流转','完成与撤销','勾选任务后完成数加一，再次点击恢复原值。',async p=>{
    await add(p);const done=async()=>Number(await p.locator('#stat-done').innerText());
    const n=await done();const toggle=card(p).locator('[data-act=toggle]');
    await toggle.click();assert.equal(await done(),n+1);await toggle.click();assert.equal(await done(),n);
  }],
  ['查询筛选','关键词搜索','输入标题片段后只显示匹配项，清空搜索后恢复全部任务。',async p=>{
    await add(p);const n=await count(p);await p.fill('#search','整理实验');
    assert.equal(await p.locator('#board .card').count(),1);assert.equal(await card(p).count(),1);
    await p.fill('#search','');assert.equal(await p.locator('#board .card').count(),n);
  }],
  ['查询筛选','优先级筛选','紧急任务在普通筛选中隐藏，切换至紧急后重新显示。',async p=>{
    await add(p);await p.selectOption('#filter-priority','medium');assert.equal(await card(p).count(),0);
    await p.selectOption('#filter-priority','high');assert.equal(await card(p).count(),1);
  }],
  ['数据持久化','刷新保留任务状态','新增任务并标为完成，刷新后标题和完成状态均保留。',async p=>{
    await add(p);await card(p).locator('[data-act=toggle]').click();await p.reload();
    assert.equal(await card(p).count(),1);assert.match(await card(p).getAttribute('class'),/\bdone\b/);
  }],
  ['视图一致性','看板与列表切换','切换到列表后可见新增任务，返回看板后仍只显示一条。',async p=>{
    await add(p);await p.click('[data-layout=list]');
    assert(await p.locator('#list').getByText(title).isVisible());
    await p.click('[data-layout=board]');assert(await card(p).isVisible());assert.equal(await card(p).count(),1);
  }]
];
(async()=>{
  const browser=await chromium.launch({channel:process.env.FLOWPILOT_BROWSER||'msedge',headless:true});
  const cases=[];
  try{
    for(const [group,name,expectation,check] of tests){
      const page=await browser.newPage({viewport:{width:1440,height:900}});
      page.setDefaultTimeout(4000);
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      const base='http://127.0.0.1:8765/';
      await page.route('**/*',route=>{
        const url=route.request().url();
        const file=url.slice(base.length);
        return url.startsWith(base)&&Object.hasOwn(assets,file)?
          route.fulfill({contentType:assets[file]+'; charset=utf-8',body:files[file]}):route.abort();
      });
      try{
        await page.goto(base+'index.html');
        await check(page);assert.deepEqual(errors,[]);
        cases.push({group,name,expectation,passed:true});
        console.log('PASS',name);
      }catch(error){
        console.error('FAIL',name,error.message);process.exitCode=1;
        cases.push({group,name,expectation,passed:false,error:error.message.slice(0,300)});
      }finally{await page.close()}
    }
    const report={script:path.basename(__filename),generated_at:new Date().toISOString(),
      browser:'Chromium '+browser.version(),hashes,cases};
    fs.writeFileSync(path.join(root,'desktop-tests.json'),JSON.stringify(report,null,2)+'\n');
  }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});

