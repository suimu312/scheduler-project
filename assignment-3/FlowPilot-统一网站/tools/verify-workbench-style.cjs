const {chromium}=require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert/strict');
const base=(process.env.FLOWPILOT_URL||'http://127.0.0.1:8880').replace(/\/$/,'');

(async()=>{
  const out=path.resolve(__dirname,'..'),browser=await chromium.launch({channel:'msedge',headless:true});
  const errors=[],blocked=[],page=await browser.newPage();
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/*',route=>{
    const request=route.request();
    if(new URL(request.url()).origin!==new URL(base).origin||request.method()!=='GET'){
      blocked.push(request.method()+' '+request.url());return route.abort();
    }
    return route.continue();
  });
  try{
    const online=JSON.parse(fs.readFileSync(path.join(out,'runs/online-assignment1.json'),'utf8'));
    const list=await (await page.request.get(base+'/assignment-1/api/runs')).json();
    const source=list.items.find(item=>item.run_id===online.summary.run_id);
    assert.ok(source,'saved A1 online run is listed');
    const styles={};
    for(const width of [1600,1280,390]){
      await page.setViewportSize({width,height:1050});
      for(const assignment of [1,2]){
        const run=assignment===1?source.id:'130438-945f';
        await page.goto(base+'/assignment-'+assignment+'/?run='+encodeURIComponent(run));
        await page.waitForFunction(a=>a===1?document.querySelector('#dashboard:not(.hidden)')&&document.querySelector('[data-flow-node="proposal-S1"]'):document.querySelector('.task-node'),assignment);
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'page overflow '+assignment+'/'+width);
        const overflow=await page.locator('.task-node').evaluateAll(nodes=>nodes.filter(node=>node.scrollHeight>node.clientHeight+1||node.scrollWidth>node.clientWidth+1).map(node=>node.textContent));
        assert.deepEqual(overflow,[],'node overflow '+assignment+'/'+width);
        if(width===1600)styles[assignment]=await page.evaluate(()=>{
          const css=selector=>getComputedStyle(document.querySelector(selector));
          return {blue:css('body').getPropertyValue('--blue').trim(),ink:css('body').color,bg:css('body').backgroundColor,font:css('body').fontFamily,sidebar:css('.sidebar').width,topbar:css('.topbar').height,heading:css('h1').fontSize,nodeWidth:css('.task-node').width,nodeHeight:css('.task-node').height};
        });
        if(assignment===1){
          assert.equal(await page.locator('#input-panel').isVisible(),true);
          assert.equal(await page.locator('#btn-config,.replay-controls,[id^="replay-"]').count(),0);
          assert.equal(await page.locator('#pipeline .stage.done').count(),6);
          assert.equal(await page.locator('#flow-round option').count(),2,'only actual saved discussion rounds');
          assert.ok(await page.locator('#event-focus .proposal').count()>0,'actual candidate visible');
          await page.locator('#flow-round').selectOption('1');
          await page.locator('[data-flow-node="proposal-S1"]').click();
          assert.ok((await page.locator('#event-focus').innerText()).length>150,'round one actual candidate visible');
          for(const [key,filename] of [['requirements','requirement-spec.json'],['design','design-spec.json'],['review','review-report.json']]){
            await page.locator('[data-flow-node="'+key+'"].done').click();
            await page.locator('#event-focus [data-file="'+filename+'"]').click();
            await page.waitForFunction(()=>document.getElementById('artifact-dialog').open);
            await page.waitForFunction(()=>document.getElementById('artifact-content').textContent.trim().startsWith('{'));
            assert.equal(await page.locator('#artifact-name').innerText(),filename);
            await page.locator('#close-artifact').click();
          }
          await page.locator('#flow-round').selectOption('2');
          await page.locator('[data-flow-node="moderator"]').click();
          assert.match(await page.locator('#flow-detail-title').innerText(),/主持人/);
          assert.ok((await page.locator('#event-focus').innerText()).length>150,'actual merged draft visible');
          await page.locator('#flow-round').selectOption('1');
          await page.locator('[data-flow-node="proposal-S1"]').click();
          await page.evaluate(()=>scrollTo(0,0));
        }
        await page.screenshot({path:path.join(out,'preview-style-a'+assignment+'-'+width+'.png'),fullPage:false});
      }
    }
    assert.deepEqual(styles[1],styles[2],'shared visual foundation');
    assert.deepEqual(blocked,[]);assert.deepEqual(errors,[]);
    console.log(JSON.stringify({result:'PASS',widths:[1600,1280,390],styles:styles[1],checks:'historical discussion/draft; visible input; six circular stages; no replay; final artifacts accessible in every round; no page or node overflow; no JavaScript errors; GET only'},null,2));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exit(1);});
