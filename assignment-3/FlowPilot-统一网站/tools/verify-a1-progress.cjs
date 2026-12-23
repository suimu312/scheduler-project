const {chromium}=require('C:/Users/ASUS/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const assert=require('assert/strict'),path=require('path');
const base='http://127.0.0.1:8880/assignment-1';
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true}),context=await browser.newContext({viewport:{width:1600,height:1100}});
 const page=await context.newPage(),errors=[],posts=[];page.on('pageerror',e=>errors.push(e.message));
 const list=await (await context.request.get(base+'/api/runs')).json();
 const source=list.items.find(i=>i.run_id==='a1-20261211-112154-264327');assert.ok(source);
 const saved=await (await context.request.get(base+'/api/runs/'+source.id)).json();
 let current={running:false,status:'idle',events:[],files:[],artifacts:{json:{},files:[]},stages:{}};
 await page.route('**/*',route=>{
   const req=route.request(),url=new URL(req.url());
   if(url.hostname!=='127.0.0.1'||req.method()!=='GET'){posts.push(req.url());return route.abort();}
   if(url.pathname.endsWith('/api/status'))return route.fulfill({json:current});
   return route.continue();
 });
 const settle=async fn=>page.waitForFunction(fn);
 const state=(events,json={},stages={},finished=false)=>({
   history_id:source.id,run_id:source.run_id,title:source.title,mode:source.mode,
   running:!finished,status:finished?'finished':'running',events,stages,
   artifacts:{json,files:Object.keys(json)},raw_input:{title:source.title,raw_requirements:['登记设备借用','查询设备状态']},
   summary:finished?saved.summary:{}
 });
 try{
 await page.goto(base+'/');await page.locator('.stage').first().waitFor();await page.locator('[data-run="'+source.id+'"]').waitFor();
 assert.equal(await page.locator('#ideas').isVisible(),true);
 assert.equal(await page.locator('#btn-config,.replay-controls,[id^="replay-"]').count(),0);
 assert.equal(await page.locator('#pipeline .stage.pending').count(),6);
 assert.equal(await page.locator('#flow-round').inputValue(),'');
 assert.equal(await page.locator('#viewing-history').isVisible(),false);
 const firstStart={stage:'discussion',actor:'round-1',action:'开始讨论轮次',round:1,round_status:'started'};
 current=state([firstStart],{}, {idea:'completed',discussion:'running'});
 await page.locator('#return-current').waitFor({state:'visible'});await page.locator('#return-current').click();
 await settle(()=>document.getElementById('flow-round').value==='1');
 assert.equal(await page.locator('#flow-round option').count(),1);
 assert.equal(await page.locator('.task-node.done[data-flow-node="requirements"]').count(),0);
 const firstCandidate=saved.events.find(e=>e.solution&&e.round===1);
 current=state([firstStart,firstCandidate],{}, {idea:'completed',discussion:'running'});
 await page.locator('[data-flow-node="proposal-S1"].done').waitFor();
 await page.locator('[data-flow-node="proposal-S1"]').click();
 assert.ok((await page.locator('#event-focus').innerText()).includes(firstCandidate.solution.features[0].title));
 assert.equal(await page.locator('#flow-round option').count(),1,'one proposal must not forecast another round');
 const firstScoreIndex=saved.events.findIndex(e=>e.action==='一致性比对'&&e.actor==='round-1');
 const round1=saved.artifacts.json['discussion-history.json'].rounds[0];
 current=state([firstStart,...saved.events.slice(0,firstScoreIndex+1).map(e=>e.actor==='round-1'&&e.action==='一致性比对'?{...e,round:1,consistency:round1.consistency,decision:'continue'}:e)],{}, {idea:'completed',discussion:'running'});
 await settle(()=>document.querySelector('[data-flow-node="score"] .node-meta')?.textContent.includes('0.097'));
 assert.equal(await page.locator('#flow-round option').count(),1,'failed score alone must not fabricate started round 2');
 current=state([...current.events,{stage:'discussion',actor:'round-2',action:'开始讨论轮次',round:2,round_status:'started'}],{}, {idea:'completed',discussion:'running'});
 await settle(()=>document.querySelectorAll('#flow-round option').length===2);
 assert.equal(await page.locator('#flow-round').inputValue(),'2');
 assert.equal(await page.locator('[data-flow-node="proposal-S1"].done').count(),0,'round 2 must await its own proposals');
 const req=saved.artifacts.json['requirement-spec.json'],history=saved.artifacts.json['discussion-history.json'];
 current=state(saved.events.filter(e=>!['design','tasks','review'].includes(e.stage)),{'discussion-history.json':history,'requirement-spec.json':req}, {idea:'completed',discussion:'completed',requirement:'completed',design:'running'});
 await page.locator('[data-flow-node="requirements"].done').waitFor();
 assert.equal(await page.locator('[data-tab="requirements"]').isEnabled(),true);
 assert.equal(await page.locator('[data-tab="design"]').isDisabled(),true);
 await page.locator('[data-flow-node="requirements"]').click();await page.locator('#event-focus [data-file="requirement-spec.json"]').click();
 await page.waitForFunction(()=>document.getElementById('artifact-dialog').open);
 await page.waitForFunction(()=>document.getElementById('artifact-content').textContent.trim().startsWith('{'));
 assert.match(await page.locator('#artifact-content').innerText(),/REQ/);
 await page.locator('#close-artifact').click();
 const design=saved.artifacts.json['design-spec.json'];
 current=state(saved.events,{'discussion-history.json':history,'requirement-spec.json':req,'design-spec.json':design}, {idea:'completed',discussion:'completed',requirement:'completed',design:'draft',review:'running'});
 await page.locator('[data-flow-node="design"].draft').waitFor();
 assert.equal(await page.locator('[data-tab="design"]').isEnabled(),true);
 assert.equal(await page.locator('[data-tab="review"]').isDisabled(),true);
 await page.locator('[data-flow-node="design"]').click();assert.match(await page.locator('#event-focus').innerText(),/初稿/);
 current={...saved,running:false,status:'finished',summary:saved.summary};
 await page.waitForFunction(()=>document.querySelectorAll('#pipeline .stage.done').length===6);
 await page.locator('#flow-round').selectOption('1');
 assert.equal(await page.locator('[data-flow-node="requirements"].done').count(),1,'final artifacts stay visible in any round');
 await page.locator('[data-flow-node="requirements"]').click();await page.locator('#event-focus [data-file]').click();
 await page.waitForFunction(()=>document.getElementById('artifact-dialog').open);await page.locator('#close-artifact').click();
 await page.locator('[data-run="'+source.id+'"]').click();await page.waitForURL('**?run='+source.id);
 assert.match(page.url(),new RegExp(source.id));
 const another=list.items.find(i=>i.id!==source.id&&i.files.includes('requirement-spec.json'));assert.ok(another);
 await page.locator('[data-run="'+another.id+'"]').click();await page.waitForURL('**?run='+another.id);
 await page.reload();await page.waitForFunction(id=>document.querySelector('[data-run="'+id+'"].selected'),another.id);
 for(const width of [1600,1280,390]){
   await page.setViewportSize({width,height:1100});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'page overflow at '+width);
   assert.deepEqual(await page.locator('.task-node').evaluateAll(ns=>ns.filter(n=>n.scrollWidth>n.clientWidth+1||n.scrollHeight>n.clientHeight+1).map(n=>n.innerText)),[]);
   assert.equal(await page.locator('#input-panel').isVisible(),true);
   if(width===390){await page.locator('#history-select').selectOption(source.id);await page.waitForURL('**?run='+source.id);}
   await page.evaluate(()=>scrollTo(0,0));
   await page.screenshot({path:path.resolve(__dirname,'../preview-a1-progress-'+width+'.png'),fullPage:false});
 }
 await page.locator('#btn-new').click();assert.equal(await page.locator('#ideas').inputValue(),'');
 assert.equal(await page.locator('#flow-round').inputValue(),'');assert.equal(await page.locator('#pipeline .stage.pending').count(),6);
 assert.deepEqual(posts,[]);assert.deepEqual(errors,[]);
 console.log('PASS: visible input, circular stepper, no replay, actual first/second-round transitions, incremental candidates/requirements/draft, final artifact access in any round, exact historical documents/reload, 1600/1280/390 no overflow; GET only.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1)});

