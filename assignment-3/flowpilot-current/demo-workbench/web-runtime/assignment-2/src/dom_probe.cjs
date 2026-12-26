// Isolated browser context: inspect initialized DOM without changing saved runs.
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const playwright = require('playwright-core');
(async () => {
  const browser = await playwright.chromium.launch({
    channel: process.env.FLOW_BROWSER || process.env.FLOWPILOT_BROWSER || 'msedge',
    headless:true, args:['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND']
  });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    // Generated pages have no need for external network access during this check.
    await page.route(/^https?:/, route => route.abort());
    await page.goto(pathToFileURL(path.resolve(process.argv[2])).href, {waitUntil:'load', timeout:15000});
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const ids = await page.locator('[id]').evaluateAll(nodes => nodes.map(node => node.getAttribute('id')));
    process.stdout.write(JSON.stringify({ids, errors}));
  } finally { await browser.close(); }
})().catch(error => {process.stderr.write(error.message); process.exitCode=1;});
