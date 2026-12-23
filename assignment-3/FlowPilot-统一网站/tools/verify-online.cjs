const {chromium}=require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const assert=require('assert/strict'),fs=require('fs'),path=require('path');
const base=(process.env.FLOWPILOT_URL||'http://127.0.0.1:8880').replace(/\/$/,'');

(async()=>{
  const root=path.resolve(__dirname,'..');
  const a1=JSON.parse(fs.readFileSync(path.join(root,'runs/online-assignment1.json'),'utf8'));
  const a2=JSON.parse(fs.readFileSync(path.join(root,'runs/online-assignment2.json'),'utf8'));
  const browser=await chromium.launch({channel:'msedge',headless:true});
  const page=await browser.newPage({viewport:{width:1600,height:1050}}),errors=[],blocked=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>{
    const request=route.request();
    if(new URL(request.url()).origin!==new URL(base).origin||request.method()!=='GET'){
      blocked.push(request.method()+' '+request.url());return route.abort();
    }
    return route.continue();
  });
  try{
    const response=await page.request.get(base+'/assignment-1/api/runs');
    assert.equal(response.ok(),true);
    const source=(await response.json()).items.find(item=>item.run_id===a1.summary.run_id);
    assert.ok(source,'saved A1 online run is listed');
    await page.goto(base+'/assignment-1/?run='+encodeURIComponent(source.id));
    await page.locator('#dashboard').waitFor({state:'visible'});
    await page.locator('[data-run="'+source.id+'"].selected').waitFor();
    assert.equal(await page.locator('#cfg-mode').inputValue(),'live');
    assert.match(await page.locator('#status-pill').innerText(),/真实模型/);
    assert.ok(await page.locator('#panel-consistency .solution-card').count()>=6);
    assert.ok((await page.locator('#kpis').innerText()).includes('10 次'));
    assert.equal(await page.locator('#input-panel').isVisible(),true);
    assert.equal(await page.locator('#pipeline .stage.done').count(),6);
    assert.equal(await page.locator('.replay-controls,[id^="replay-"]').count(),0);
    await page.locator('#flow-round').selectOption('1');
    await page.locator('[data-flow-node="proposal-S1"]').click();
    assert.ok(await page.locator('#event-focus .solution-card').count()>0);
    for(const key of ['requirements','design','review']){
      await page.locator('[data-flow-node="'+key+'"].done').click();
      assert.equal(await page.locator('#event-focus [data-file]').count(),1,'completed '+key+' remains accessible in round one');
    }
    await page.locator('[data-flow-node="proposal-S1"]').click();
    await page.screenshot({path:path.join(root,'preview-online-assignment1.png'),fullPage:false});

    await page.goto(base+'/assignment-2/?run='+encodeURIComponent(a2.id));
    await page.waitForFunction(id=>document.getElementById('runId').textContent.includes(id),a2.id);
    assert.equal(await page.locator('#modeSelect').inputValue(),'live');
    assert.equal(await page.locator('.task-node').count(),3);
    await page.locator('[data-task="T2"]').click();
    assert.match(await page.locator('.source-pill').innerText(),/大模型生成/);
    await page.locator('#inspector .file-button').first().click();
    await page.waitForFunction(()=>document.getElementById('editorDialog').open);
    assert.ok((await page.locator('#fileEditor').inputValue()).includes('contextlib'));
    await page.locator('#editorDialog .dialog-head button').click();
    await page.screenshot({path:path.join(root,'preview-online-assignment2.png'),fullPage:false});
    await page.locator('.tab[data-view="artifacts"]').click();
    assert.equal(await page.locator('.check-card.failed').count(),0);
    assert.ok(await page.locator('.check-card').count()>=4);
    assert.deepEqual(blocked,[]);assert.deepEqual(errors,[]);
    console.log('PASS saved online results: A1 historical run/ten calls/six proposals/six stages/artifacts accessible in round one; A2 live run/model-generated test file/four acceptance checks; GET only, no JavaScript errors');
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
