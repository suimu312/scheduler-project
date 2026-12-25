const fs=require('fs'), path=require('path');
const {chromium}=require('playwright-core');
const [root,file]=process.argv.slice(2), plan=JSON.parse(fs.readFileSync(file,'utf8'));
(async()=>{
 const browser=await chromium.launch({headless:true,channel:process.env.FLOWPILOT_BROWSER||(process.platform==='win32'?'msedge':'chromium')});
 const errors=[], evidence=[];
 let structure=false;
 try{
 const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
 await context.route('**/*',async r=>{
   const url=new URL(r.request().url());
   const n=url.pathname.slice(1);
   if(url.origin!=='http://127.0.0.1:17913'||!['index.html','styles.css','app.js'].includes(n))return r.abort();
   return r.fulfill({path:path.join(root,n),headers:{'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data:; connect-src 'none'"}});
 });
 const p=await context.newPage();
 p.setDefaultTimeout(3500);
 p.on('pageerror',e=>errors.push(e.message));
 const open=()=>p.goto('http://127.0.0.1:17913/index.html');
 await open();
 if(plan.travel){
   const ids='destination custom-city random-city origin days people budget luxury local-food photo generate guide season transport itinerary stay food packing photo-tips live-travel'.split(' ');
   const missing=await p.evaluate(ids=>ids.filter(id=>!document.getElementById(id)),ids);
   if(missing.length)throw Error('缺少DOM id '+missing);
   structure=true;
   const assert=(yes,msg)=>{if(!yes)errors.push(msg);else evidence.push(msg)};
   await p.click('#random-city');
   assert(['杭州','北京','成都'].includes((await p.inputValue('#custom-city')).trim()||await p.inputValue('#destination')),'随机选择支持城市');
   for(const [city,n,photo] of [['成都',5,true],['北京',2,false]]){
     await p.fill('#custom-city','');
     await p.selectOption('#destination',city);
     await p.fill('#origin','广州');
     await p.fill('#days',String(n));await p.fill('#people','4');await p.fill('#budget','6000');
     await p.setChecked('#photo',photo);
     await p.click('#generate');
     await p.waitForTimeout(200);
     assert(await p.locator('#itinerary > :not(h1,h2,h3,h4,header)').count()===n,city+'行程天数应为'+n);
     assert(await p.isVisible('#photo-tips')===photo,'拍照提示显示状态应为'+photo);
     assert((await p.innerText('#transport')).includes(city),'交通目的地应为'+city);
     for(const id of ['season','stay','food','packing'])assert((await p.innerText('#'+id)).trim().length>6,id+'应有实质内容');
     for(const id of ['stay','food','packing'])assert(!/R\d功能|暂未实现|待补充/.test(await p.innerText('#'+id)),id+'内容不得为占位说明');
     assert(!/已核实信息来源|NaN|undefined/.test(await p.innerText('#guide')),'禁止虚构核实记录或显示无效数值');
     assert(await p.locator('#itinerary > :not(h1,h2,h3,h4,header):has(svg,img)').count()===n,'每天都应有景点配图');
     for(const id of ['stay','food'])assert(await p.locator('#'+id+' :is(svg,img)').count()>0,id+'必须有配图');
     const prior=await p.innerText('#stay');
     await p.fill('#budget','16000');await p.click('#generate');
     assert((await p.innerText('#stay'))!==prior,'住宿建议应根据预算变化');
     await p.fill('#budget','6000');await p.click('#generate');
     await p.reload();
     assert(await p.inputValue('#days')===String(n)&&await p.locator('#itinerary > :not(h1,h2,h3,h4,header)').count()===n,'刷新恢复'+n+'天行程');
   }
   await p.fill('#custom-city','杭州');await p.click('#generate');
   assert((await p.innerText('#transport')).includes('杭州'),'中文输入杭州应优先');
 }else{
   structure=await p.locator('body *').count()>0;
   for(const [i,c] of plan.cases.entries()){
    await context.clearCookies();await p.evaluate(()=>{localStorage.clear();sessionStorage.clear()});await open();
    if(!c.steps?.length||!c.checks?.length||c.steps.length>25)throw Error('无有效验收步骤');
    for(const [op,q,v] of c.steps){
     if(op==='reload')await p.reload();
     else if(op==='select')await p.selectOption(q,String(v));
     else if(op==='fill')await p.fill(q,String(v));
     else if(['click','check','uncheck'].includes(op))await p[op](q);
     else throw Error('未知操作 '+op);
    }
    for(const [op,q,v] of c.checks){
     if(!q||['html','body','title','*'].includes(q))throw Error('需要具体的验收目标');
     const l=p.locator(q);
     const ok=op==='text'?!!v&&await l.isVisible()&&(await l.innerText()).includes(String(v)):
      op==='count'?await l.count()===Number(v):op==='value'?await l.inputValue()===String(v):
      op==='visible'?await l.isVisible():op==='hidden'?await l.count()>0&&await l.isHidden():false;
     if(!ok)throw Error('AC-'+(i+1)+' 检查失败 '+[op,q,v]);
    }
    evidence.push('AC-'+(i+1)+' '+JSON.stringify(c.checks));
   }
 }
 }catch(e){errors.push(e.message.slice(0,600))}
 finally{await browser.close()}
 console.log(JSON.stringify({passed:!errors.length&&evidence.length>0,structure,errors,evidence,travel:!!plan.travel}));
})().catch(e=>{console.error(e);process.exitCode=1});
