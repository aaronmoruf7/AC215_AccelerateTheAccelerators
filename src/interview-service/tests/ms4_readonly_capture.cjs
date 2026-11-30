// Actual saved-session screenshots. Explicit local URL, demo-mode guard and
// GET-only browser routing; never creates/prepares/answers/retries a session.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const base = new URL(process.env.MS4_CAPTURE_BASE_URL || '');
assert.ok(['127.0.0.1','localhost'].includes(base.hostname), 'Only an explicitly selected localhost server is permitted');
assert.equal(base.protocol,'http:');
const fixture = JSON.parse(fs.readFileSync(process.env.MS4_CAPTURE_RECORD,'utf8'));
assert.match(fixture.session_id,/^session_[A-Za-z0-9_]+$/);
const out = path.resolve(process.env.MS4_CAPTURE_OUTPUT_DIR);
assert.ok(!fs.existsSync(out),'Use a fresh output directory; previous evidence is preserved');
fs.mkdirSync(path.dirname(out),{recursive:true}); fs.mkdirSync(out);
const hash = value => crypto.createHash('sha256').update(typeof value === 'string' ? value : JSON.stringify(value)).digest('hex');
const checks=[], requests=[], blocked=[], screenshots=[];
let browser;
async function read(route) {
  const response=await fetch(new URL(route,base),{method:'GET',redirect:'error'});
  assert.equal(response.status,200,route); return response.json();
}
(async()=>{
 try {
  const health=await read('/api/health'); assert.equal(health.mode,'demo','The capture is synthetic demo only');
  const served=await fetch(new URL('/static/reviewer-summary.js',base),{redirect:'error'});
  assert.equal(hash(await served.text()),hash(fs.readFileSync(path.join(__dirname,'../src/interviewer/static/reviewer-summary.js'),'utf8')),'Container must serve the current reviewer UI');
  const route=`/api/sessions/${fixture.session_id}`;
  const before=await read(`${route}/trace`); assert.equal(before.session.status,'finished'); assert.equal(before.session.mode,'demo');
  browser=await chromium.launch({headless:true,...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{})});
  async function context(viewport) {
    const context=await browser.newContext({viewport,deviceScaleFactor:1,reducedMotion:'reduce'});
    await context.route('**/*',async route=>{
      const req=route.request(), url=new URL(req.url());
      if(req.method()!=='GET'||url.origin!==base.origin){blocked.push({method:req.method(),url:req.url()});return route.abort();}
      requests.push({method:req.method(),path:url.pathname});return route.continue();
    }); return context;
  }
  const desktop=await context({width:1440,height:1080}), page=await desktop.newPage(), errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto(new URL(`/?session=${fixture.session_id}&view=reviewer`,base).href,{waitUntil:'networkidle'});
  await page.locator(`#reviewer-summary[data-session-id="${fixture.session_id}"]`).waitFor();
  assert.equal(await page.locator('#reviewer-view').isVisible(),true);
  assert.match(await page.locator('#reviewer-summary').innerText(),/Scripted demo/);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await page.screenshot({path:path.join(out,'scripted-demo-reviewer-desktop.png'),animations:'disabled'}); screenshots.push('scripted-demo-reviewer-desktop.png');
  const evidence=page.locator('#reviewer-summary-established summary').filter({hasText:'Exact linked evidence'}).first();
  await evidence.click();
  await page.locator('#reviewer-summary-established').screenshot({path:path.join(out,'scripted-demo-reviewer-evidence.png'),animations:'disabled'}); screenshots.push('scripted-demo-reviewer-evidence.png');
  assert.ok((await page.locator('#reviewer-summary-established .claim-quote').first().innerText()).length>0);
  await page.locator('#reviewer-graph-button').click();
  await page.locator('#graph-dialog[data-as-of-revision]').waitFor();
  assert.match(await page.locator('#graph-snapshot-status').innerText(),/scripted demo/);
  await page.locator('#graph-dialog').screenshot({path:path.join(out,'scripted-demo-evidence-graph.png'),animations:'disabled'}); screenshots.push('scripted-demo-evidence-graph.png');
  checks.push('desktop_reviewer_evidence_and_graph_actual_saved_demo');
  const mobile=await context({width:390,height:844}), phone=await mobile.newPage();
  phone.on('pageerror',error=>errors.push(error.message));
  await phone.goto(new URL(`/?session=${fixture.session_id}&view=reviewer`,base).href,{waitUntil:'networkidle'});
  await phone.locator(`#reviewer-summary[data-session-id="${fixture.session_id}"]`).waitFor();
  await phone.locator('#reviewer-summary').evaluate(element=>element.scrollIntoView({block:'start'}));
  assert.equal(await phone.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
  await phone.screenshot({path:path.join(out,'scripted-demo-reviewer-mobile.png'),animations:'disabled'}); screenshots.push('scripted-demo-reviewer-mobile.png');
  checks.push('mobile_reviewer_no_page_overflow');
  const after=await read(`${route}/trace`);
  assert.equal(after.session.revision,before.session.revision); assert.equal(after.session.status,before.session.status);
  assert.equal(hash(after.revisions),hash(before.revisions));
  assert.equal(hash(after.session.model_calls),hash(before.session.model_calls));
  assert.equal(hash(after.session.report),hash(before.session.report));
  assert.equal(blocked.length,0); assert.deepEqual(errors,[]);
  checks.push('immutable_history_report_and_call_records_unchanged','get_only_no_model_or_mutation_requests');
  const verification={captured_at:new Date().toISOString(),mode:'scripted_demo',session_id:fixture.session_id,revision:after.session.revision,history_count:after.revisions.length,model_call_records:after.session.model_calls.length,new_model_call_records:0,blocked,requests,checks,screenshots,passed:true};
  fs.writeFileSync(path.join(out,'verification.json'),JSON.stringify(verification,null,2),{flag:'wx'});
  if(process.env.MS4_CAPTURE_TRACKED_DIR){
    const target=path.resolve(process.env.MS4_CAPTURE_TRACKED_DIR);fs.mkdirSync(target,{recursive:true});
    screenshots.forEach(name=>fs.copyFileSync(path.join(out,name),path.join(target,name),fs.constants.COPYFILE_EXCL));
  }
  console.log(JSON.stringify(verification));
 } catch(error){fs.writeFileSync(path.join(out,'failure.json'),JSON.stringify({error:String(error),requests,blocked,screenshots},null,2),{flag:'wx'});throw error;}
 finally {if(browser)await browser.close();}
})();
