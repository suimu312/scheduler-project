const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const base = process.env.FLOWPILOT_URL || 'http://127.0.0.1:8895/';
(async () => {
  const browser = await chromium.launch({channel:'msedge',headless:true});
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base + '#page=quality&project=a2:web-c06c2d5547d4');
    const board = page.frameLocator('#qualityFrame');
    await board.locator('.online-evaluation').waitFor();
    assert.match(await board.locator('.online-evaluation').innerText(), /不适用 68/);
    assert.equal(await board.locator('#nsVal').innerText(), '1.00');
    // Inject only into this isolated browser context; no saved report is changed.
    await page.locator('#qualityFrame').evaluate(element => {
      element.projectReport = {...element.projectReport, online: {
        ...element.projectReport.online,
        evaluator_results:[{kind:'llm_judge',type:'planning',mode:'live:test',case_id:'case',score:0.63,passed:true,reason:'计划缺少异常分支'}],
        evaluator_summary:{total:1,applicable:1,na:0,bad:0,avg_score:0.63,by_kind:{llm_judge:1}}
      }};
      element.contentWindow.location.reload();
    });
    await board.locator('.evaluator-result').waitFor({state:'attached'});
    await board.locator('.online-evaluation details summary').click();
    assert.match(await board.locator('.evaluator-result').innerText(), /0\.63/);
    assert.match(await board.locator('.evaluation-scroll').innerText(), /0\.63/);
    assert.deepEqual(errors, []);
    console.log('PASS original report, applicability, evaluator evidence; passing score 0.63 remains 0.63');
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode=1;});
