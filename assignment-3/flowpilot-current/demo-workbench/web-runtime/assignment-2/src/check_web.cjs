// Only serve the three generated assets from memory. Do not expose the host filesystem.
const fs = require('node:fs'), path = require('node:path');
const {chromium} = require('playwright-core');
const dir = process.argv[2], origin = 'http://127.0.0.1:18999';
const flowOnly = process.env.FLOW_ONLY === '1';
const files = new Map(['index.html','styles.css','app.js'].map(name =>
  [origin+'/'+name, fs.readFileSync(path.join(dir,name))]));
async function run(){
  const browser = await chromium.launch({headless:true,channel:process.env.FLOW_BROWSER || 'msedge',args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND']});
  const checks=[], errors=[], ids=new Set();
  const hashes=Object.fromEntries([...files].map(([url,data])=>[url.split('/').pop(),
    require('node:crypto').createHash('sha256').update(data).digest('hex')]));
  let pageIndex=0;
  const fail = message => errors.push({page:pageIndex,message:String(message).slice(0,360)});
  try {
    const ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
    await ctx.route('**/*', route=>{
      const url=route.request().url();
      if(!files.has(url)) return route.abort();
      return route.fulfill({body:files.get(url),contentType:url.endsWith('html')?'text/html; charset=utf-8':url.endsWith('css')?'text/css':'application/javascript',
        headers:{'Content-Security-Policy':"default-src 'self'; img-src data:; style-src 'self' 'unsafe-inline'; connect-src 'none'; form-action 'none'; object-src 'none'; frame-src 'none'"}});
    });
    const p=await ctx.newPage();
    p.setDefaultTimeout(2000);
    let dialogs=0, downloads=0, fileChoosers=0;
    p.on('filechooser',()=>fileChoosers++);
    p.on('pageerror',e=>fail(e.stack||e.message));
    p.on('dialog',async d=>{dialogs++;await d.dismiss()});
    p.on('download',()=>downloads++);
    async function load(i){
      await p.goto(origin+'/index.html');
      const tabs=p.locator('nav [data-page]');
      if(await tabs.count()) await tabs.nth(i).click();
      await p.waitForTimeout(100);
    }
    async function recordIds(){
      for(const id of await p.locator('[id]').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('id'))))
        if(id) ids.add(id);
    }
    async function reset(){
      await p.evaluate(async()=>{
        localStorage.clear();
        if(indexedDB.databases){
          for(const {name} of await indexedDB.databases()){
            const req=indexedDB.open(name);
            await new Promise(resolve=>{
              req.onerror=resolve;
              req.onsuccess=()=>{
                const db=req.result;
                if(!db.objectStoreNames.contains('data')){db.close();resolve();return}
                const tx=db.transaction('data','readwrite');
                tx.objectStore('data').clear();tx.oncomplete=()=>{db.close();resolve()};
              }
            });
          }
        }
      });
    }
    const state=()=>p.evaluate(()=>JSON.stringify([document.body.innerText,location.href,
      Array.from(document.querySelectorAll('input,select,textarea,dialog')).filter(n=>n.getClientRects().length).map(n=>[n.name,n.value,n.checked]),
      Object.entries(localStorage)]));
    const dom=()=>p.evaluate(()=>Array.from(document.querySelectorAll('main input,main select,main textarea,main button'))
      .filter(n=>n.getClientRects().length).map(n=>({
        tag:n.tagName.toLowerCase(), type:n.getAttribute('type')||'', name:n.getAttribute('name')||'',
        id:n.getAttribute('id')||'', action:n.getAttribute('data-action')||'', field:n.getAttribute('data-field')||'',
        placeholder:n.getAttribute('placeholder')||'', text:(n.innerText||'').trim().slice(0,40),
        options:Array.from(n.options||[]).map(o=>o.value).filter(Boolean).slice(0,8)
      })));
    const domByPage={};
    await load(0);
    const total=Math.max(1,await p.locator('nav [data-page]').count());
    const actions=p.locator('button:visible:not([disabled]):not(nav [data-page]), [role="button"]:visible:not(nav [data-page]), input[type="button"]:visible:not([disabled]), input[type="submit"]:visible:not([disabled])');
    for(let i=0;i<total;i++){
      if(flowOnly) break;
      pageIndex=i;
      await load(i);
      await recordIds();
      domByPage[i]=await dom();
      const contrast = await p.evaluate(()=>{
        const rgb=s=>{const m=s.match(/[\d.]+/g);return m?m.map(Number):[0,0,0,0]};
        const blend=(a,b)=>{const alpha=a[3]??1;return a.slice(0,3).map((v,i)=>v*alpha+b[i]*(1-alpha))};
        const lum=c=>{const a=c.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4});return .2126*a[0]+.7152*a[1]+.0722*a[2]};
        return [...document.querySelectorAll('main h1,main h2,main h3,main label,main button,main th,main td')].filter(el=>el.getClientRects().length&&!el.disabled&&el.textContent.trim()).slice(0,120).flatMap(el=>{
          const chain=[];for(let n=el;n;n=n.parentElement)chain.push(n);
          let bg=[255,255,255];for(const n of chain.reverse())bg=blend(rgb(getComputedStyle(n).backgroundColor),bg);
          const style=getComputedStyle(el),fg=blend(rgb(style.color),bg);
          const a=lum(fg),b=lum(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
          return ratio<3?[{text:el.textContent.trim().slice(0,35),ratio:Number(ratio.toFixed(2))}]:[];
        }).slice(0,5);
      });
      for(const issue of contrast)fail('主要文字对比度不足 '+issue.text+' ('+issue.ratio+':1)');

      const view=p.locator('main').first();
      if(!(await view.count()) || !(await view.innerText()).trim()) fail('empty main');
      const uploads=p.locator('main input[type="file"]:not([disabled])');
      for(let f=0;f<await uploads.count();f++){
        const input=uploads.nth(f);
        const accept=await input.getAttribute('accept')||'';
        if(!/json/i.test(accept)) continue;
        const feedback=()=>p.evaluate(()=>JSON.stringify([document.body.innerText, Object.entries(localStorage)]));
        const before=await feedback(), prior=dialogs;
        await input.setInputFiles({name:'invalid.json',mimeType:'application/json',buffer:Buffer.from('{bad')});
        await p.waitForTimeout(450);
        const responded=before!==await feedback() || prior!==dialogs;
        checks.push({page:i,workflow:'invalid-json-upload',passed:responded});
        if(!responded) fail('选择损坏的 JSON 文件后未显示错误。直接绑定 input[type=file] 的 change 事件，读取并校验后显示具体错误。');
        await reset();
        await load(i);
      }
      const count=await actions.count();
      checks.push({page:i,buttons:count});
      const seen=new Set();
      for(let k=0;k<count;k++){
        const btn=actions.nth(k);
        try {
          const label=await btn.innerText() || await btn.getAttribute('aria-label') || '#'+k;
          if(seen.has(label)) continue;
          seen.add(label);
          const filesBefore=fileChoosers, before=await state(), events=dialogs+downloads+fileChoosers;
          await btn.click();
          await p.waitForTimeout(210);
          await recordIds();
          const changed=before!==await state() || events!==dialogs+downloads+fileChoosers;
          checks.push({page:i,label,changed,fileChooser:fileChoosers>filesBefore});
          if(!changed) fail('点击后无可观察结果 '+label);
        } catch(e){fail(e.message)}
        await reset();
        await load(i);
      }
    }
    // Exercise the model's primary write path with real form controls, never eval a test.
    const source=files.get(origin+'/app.js').toString();
    const mark=source.match(/^\/\/ FLOW_TEST (.+)$/m);
    if(!mark && files.get(origin+'/index.html').toString().includes('FLOWPILOT_WRITE_REQUIRED')) fail('缺少核心写入与刷新验收流程');
    if(mark){
      let flowStepFailed=false;
      try{
        const flow=JSON.parse(mark[1]);
        pageIndex=flow.page;
        await reset();
        await load(pageIndex);
        const storage=()=>p.evaluate(()=>Object.entries(localStorage).map(x=>x[1]).join(' '));
        const initial=await storage();
        const token='Sample'+Date.now().toString().slice(-7);
        const snapshots=[];
        for(let si=0;si<flow.steps.length;si++){
          snapshots.push(await dom());
          const [op,css,input]=flow.steps[si];
          const el=p.locator(css).first();
          const value=String(input||'').replaceAll('@sample',token);
          try{
            if(op==='click') await el.click();
            else if(op==='fill') await el.fill(value);
            else if(op==='select') await el.selectOption(value);
            else if(op==='check') await el.check();
            else if(op==='fill_required'){
              // 模拟用户补齐表单中尚未填写的必填项，避免流程脚本漏填被误判为业务故障。
              await p.evaluate(token=>{
                const labelOf=el=>(el.closest('label')?.innerText ||
                  el.parentElement?.querySelector('label')?.innerText ||
                  el.previousElementSibling?.innerText ||
                  el.getAttribute('aria-label') || '').trim();
                for(const el of document.querySelectorAll('main input,main select,main textarea')){
                  if(!el.getClientRects().length) continue;
                  const label=labelOf(el);
                  const required=el.required || el.getAttribute('aria-required')==='true' || label.includes('*');
                  if(!required || el.value) continue;
                  const t=(el.type||'text').toLowerCase();
                  let v=token;
                  if(el.tagName==='SELECT'){
                    const opt=[...el.options].find(o=>o.value);
                    v=opt?opt.value:'';
                  } else if(t==='number') v='100';
                  else if(t==='date') v='2026-01-01';
                  else if(t==='datetime-local') v='2026-01-01T10:00';
                  else if(t==='checkbox'||t==='radio'){el.checked=true;continue}
                  el.value=v;
                  el.dispatchEvent(new Event('input',{bubbles:true}));
                  el.dispatchEvent(new Event('change',{bubbles:true}));
                }
              }, value);
            }
            else throw Error('unsupported workflow action');
          }catch(stepErr){
            flowStepFailed=true;
            errors.push({page:pageIndex,message:'核心表单流程 第'+(si+1)+'步 '+op+' '+css+' 失败：'+stepErr.message.slice(0,120),
              flow_step:si,flow_op:op,flow_css:css,dom:await dom(),snapshots});
            throw stepErr;
          }
        }
        await p.waitForTimeout(180);
        const saved=await storage();
        if(saved===initial || !saved.includes(token)) throw Error('保存未写入新记录 '+(await p.locator('body').innerText()).slice(-120));
        await load(pageIndex);
        if(!(await storage()).includes(token) || !(await p.locator('main').innerText()).includes(token)) throw Error('刷新后列表看不到新增记录');
        checks.push({page:pageIndex,workflow:'create-save-reload',passed:true});
      } catch(e){if(!flowStepFailed) fail('核心表单流程 '+e.message)}
    }
    if(!flowOnly){
      await p.setViewportSize({width:390,height:844});
      for(let i=0;i<total;i++){
        pageIndex=i;await load(i);
        if(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth+2)) fail('手机横向溢出，请让表格在自身容器内滚动');
      }
    }
    console.log(JSON.stringify({passed:!errors.length,checks,errors,ids:[...ids],hashes,dom:domByPage,flow_only:!!flowOnly}));
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
