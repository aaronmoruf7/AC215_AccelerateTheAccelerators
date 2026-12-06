// Optional browser evidence harness. Requires Playwright and an installed Chrome.
// PLAYWRIGHT_MODULE and CHROME_PATH can point at an existing local installation.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const fs = require('node:fs');
const path = require('node:path');
let smokeBrowser;

(async () => {
  const out = path.resolve('evidence/screenshots');
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch({ headless: true,
    ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  smokeBrowser = browser;
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  const explanationChecks = [];
  const evaluationChecks = [];
  const graphChecks = [];
  let initialEvaluation;
  let preparedRevision;
  page.on('pageerror', error => errors.push(error.message));
  async function inspectExplanation(kind, trigger, screenshotName) {
    const sessionId = new URL(page.url()).searchParams.get('session');
    const stateUrl = new URL(`/api/sessions/${sessionId}`, page.url()).href;
    const before = await page.request.get(stateUrl).then(response => response.json());
    const draft = await page.locator('#answer').inputValue();
    const posts = [];
    const track = request => { if (request.method() !== 'GET' && request.url().includes('/api/')) posts.push(request.url()); };
    page.on('request', track);
    const [response] = await Promise.all([
      page.waitForResponse(response => response.url().includes(`/explanations?kind=${kind}`) && response.status() === 200),
      trigger.click(),
    ]);
    const explanation = await response.json();
    await page.locator('#explanation-content .explanation-summary').waitFor({ state: 'visible' });
    const text = await page.locator('#explanation-content').innerText();
    if (screenshotName) await page.locator('#explanation-dialog').screenshot({ path: path.join(out, screenshotName), animations: 'disabled' });
    let mobileFit = true;
    if (kind === 'question') {
      await page.setViewportSize({ width: 390, height: 844 });
      mobileFit = await page.locator('#explanation-dialog').evaluate(dialog => {
        const box = dialog.getBoundingClientRect();
        return dialog.scrollWidth <= dialog.clientWidth + 1 && box.left >= 0 && box.right <= innerWidth && box.height <= innerHeight;
      });
      await page.locator('#explanation-dialog').screenshot({ path: path.join(out, 'question-explanation-mobile.png'), animations: 'disabled' });
      await page.setViewportSize({ width: 1440, height: 1000 });
    }
    await page.locator('#close-explanation-button').click();
    await page.locator('#explanation-dialog').waitFor({ state: 'hidden' });
    page.off('request', track);
    const after = await page.request.get(stateUrl).then(response => response.json());
    const checks = { kind, record_id: explanation.record_id, as_of_revision: explanation.as_of_revision,
      no_mutation: before.revision === after.revision && before.model_calls.length === after.model_calls.length && posts.length === 0,
      draft_preserved: draft === await page.locator('#answer').inputValue(),
      same_session: explanation.session_id === sessionId, readable: !text.includes('[object Object]') && text.length > 100, mobile_fit: mobileFit };
    explanationChecks.push(checks);
    if (Object.values(checks).some(value => value === false)) throw new Error(`Explanation UI check failed: ${JSON.stringify(checks)}`);
  }
  async function inspectEvaluation(phase, trigger, screenshotName) {
    const sessionId = new URL(page.url()).searchParams.get('session');
    const stateUrl = new URL(`/api/sessions/${sessionId}`, page.url()).href;
    const before = await page.request.get(stateUrl).then(response => response.json());
    const draft = await page.locator('#answer').inputValue();
    await trigger.click();
    await page.locator('#evaluation-panel').waitFor({ state: 'visible' });
    await page.waitForFunction(phase => document.querySelector(`[data-evaluation-phase="${phase}"]`).getAttribute('aria-selected') === 'true', phase);
    const text = await page.locator('#evaluation-panel').innerText();
    const details = page.locator('.evaluation-question .evaluation-evidence-details').first();
    if (await details.count()) await details.locator('summary').first().click();
    if (screenshotName) await page.locator('#evaluation-workspace').screenshot({ path: path.join(out, screenshotName), animations: 'disabled' });
    await page.setViewportSize({ width: 390, height: 844 });
    const mobileFit = await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1);
    if (phase === 'pre_interview') await page.screenshot({ path: path.join(out, 'pre-evaluation-mobile.png'), fullPage: true, animations: 'disabled' });
    await page.setViewportSize({ width: 1440, height: 1000 });
    const after = await page.request.get(stateUrl).then(response => response.json());
    const checks = { phase, no_mutation: JSON.stringify(before.evaluations) === JSON.stringify(after.evaluations) && before.revision === after.revision && before.model_calls.length === after.model_calls.length,
      draft_preserved: draft === await page.locator('#answer').inputValue(), readable: text.length > 100 && !text.includes('[object Object]'), mobile_fit: mobileFit,
      baseline_frozen: !initialEvaluation || JSON.stringify(initialEvaluation) === JSON.stringify(after.evaluations.pre_interview) };
    evaluationChecks.push(checks);
    if (Object.values(checks).some(value => value === false)) throw new Error(`Evaluation UI check failed: ${JSON.stringify(checks)}`);
  }
  async function inspectGraph(phase, trigger) {
    const sessionId = new URL(page.url()).searchParams.get('session');
    const stateUrl = new URL(`/api/sessions/${sessionId}`, page.url()).href;
    const before = await page.request.get(stateUrl).then(response => response.json());
    const draft = await page.locator('#answer').inputValue();
    const writes = [];
    const track = request => { if (request.method() !== 'GET' && request.url().includes('/api/')) writes.push(request.url()); };
    page.on('request', track);
    await trigger.click();
    await page.locator('#graph-canvas [data-node-id]').first().waitFor({ state: 'visible' });
    const graphReady = () => page.waitForFunction(() => document.querySelector('#graph-canvas').getAttribute('aria-busy') === 'false' && !document.querySelector('#download-graph-button').disabled && document.querySelector('#graph-error').hidden);
    await graphReady();
    const revisionSelect = page.locator('#graph-revision-select');
    if (phase !== 'prepared') {
      await revisionSelect.selectOption(String(preparedRevision));
      await graphReady();
      const historical = await page.request.get(`${stateUrl}/graph?revision=${preparedRevision}`).then(response => response.json());
      if (historical.status !== 'ready' || historical.as_of_revision !== preparedRevision) throw new Error('Graph history selected the wrong snapshot');
      if (!(await page.locator('#graph-snapshot-status').innerText()).includes(`Saved revision ${preparedRevision}`)) throw new Error('Graph UI did not render the historical revision');
      await revisionSelect.selectOption(String(before.revision));
      await graphReady();
    }
    await page.waitForFunction(() => !document.querySelector('#graph-target-select').disabled);
    const target = await page.locator('#graph-target-select option').evaluateAll(options => options.find(option => option.value)?.value);
    if (target) {
      await page.locator('#graph-target-select').selectOption(target);
      await graphReady();
    }
    await page.locator('#graph-canvas [data-node-kind="claim"]').first().click();
    const inspector = await page.locator('#graph-inspector').innerText();
    if (inspector.length < 100 || inspector.includes('[object Object]')) throw new Error('Graph inspector is not readable');
    const node = page.locator('#graph-canvas [data-node-kind="claim"]').first();
    await node.focus();
    await node.press('Enter');
    if (!await page.locator('#graph-rag-trail').evaluate(details => details.open)) await page.locator('#graph-rag-trail summary').first().click();
    const trail = await page.locator('#graph-rag-trail').innerText();
    const download = page.waitForEvent('download');
    await page.locator('#download-graph-button').click();
    const downloaded = await download;
    const downloadPath = path.resolve(`evidence/browser-graph-${phase}.json`);
    await downloaded.saveAs(downloadPath);
    const payload = JSON.parse(fs.readFileSync(downloadPath, 'utf8'));
    if (target && payload.focus_target_id !== target) throw new Error('Graph focus mismatch');
    await page.locator('#graph-dialog').screenshot({ path: path.join(out, `graph-${phase}-desktop.png`), animations: 'disabled' });
    await page.setViewportSize({ width: 390, height: 844 });
    const mobileFit = await page.locator('#graph-dialog').evaluate(dialog => {
      const box = dialog.getBoundingClientRect();
      return dialog.scrollWidth <= dialog.clientWidth + 1 && box.left >= 0 && box.right <= innerWidth + 1 && box.height <= innerHeight;
    });
    if (phase === 'active') await page.locator('#graph-dialog').screenshot({ path: path.join(out, 'graph-mobile.png'), animations: 'disabled' });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.locator('#close-graph-button').click();
    page.off('request', track);
    const after = await page.request.get(stateUrl).then(response => response.json());
    const checks = { phase, no_mutation: before.revision === after.revision && before.model_calls.length === after.model_calls.length && writes.length === 0,
      draft_preserved: draft === await page.locator('#answer').inputValue(), mobile_fit: mobileFit,
      exact_revision: payload.as_of_revision === before.revision, same_session: payload.session_id === sessionId,
      rag_visible: trail.length > 100 && !trail.includes('[object Object]'), graph_has_edges: payload.edges.length > 0 };
    graphChecks.push(checks);
    if (Object.values(checks).some(value => value === false)) throw new Error(`Graph check failed: ${JSON.stringify(checks)}`);
  }
  const demoUrl = process.env.DEMO_URL || 'http://127.0.0.1:8000';
  const initialHealth = await page.request.get(new URL('/api/health', demoUrl).href).then(response => response.json());
  if (initialHealth.mode !== 'demo') throw new Error('This scripted browser harness requires demo mode; no interview was created.');
  await page.goto(demoUrl);
  await page.locator('#prepare-button').waitFor({ state: 'visible' });
  await page.waitForFunction(() => !document.querySelector('#profile-select').disabled);
  await page.locator('#profile-select').selectOption('yc_public_guidance');
  await page.screenshot({ path: path.join(out, 'setup-desktop.png'), fullPage: true, animations: 'disabled' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: path.join(out, 'setup-mobile.png'), fullPage: true, animations: 'disabled' });
  const mobileOverflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth);
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.locator('[data-sample="industrial"]').click();
  await page.locator('#prepare-button').click();
  await page.locator('#start-button').waitFor({ state: 'visible', timeout: 60000 });
  await inspectEvaluation('pre_interview', page.locator('#view-pre-evaluation-button'), 'pre-evaluation-desktop.png');
  const readyId = new URL(page.url()).searchParams.get('session');
  const prepared = await page.request.get(new URL(`/api/sessions/${readyId}`, page.url()).href).then(response => response.json());
  initialEvaluation = prepared.evaluations.pre_interview;
  preparedRevision = prepared.revision;
  if (prepared.started_at || prepared.evaluations.post_interview) throw new Error('Preparation must not start the interview or create a post evaluation');
  const preDownloadEvent = page.waitForEvent('download');
  await page.locator('#download-evaluations-button').click();
  const preDownload = await preDownloadEvent;
  await preDownload.saveAs(path.resolve('evidence/browser-pre-evaluation.json'));
  await page.locator('#evaluation-return-button').click();
  await inspectGraph('prepared', page.locator('#open-graph-button'));
  await page.locator('#start-button').click();
  await page.locator('#answer-form').waitFor({ state: 'visible' });
  await page.locator('#answer').fill('Unsaved draft retained while checking why this question was asked.');
  await inspectGraph('active', page.locator('#open-graph-button'));
  await inspectExplanation('question', page.locator('.message.interviewer [data-explanation-kind="question"]').last(), 'question-explanation.png');
  await page.screenshot({ path: path.join(out, 'interview.png'), fullPage: true, animations: 'disabled' });
  await page.locator('#answer').fill('We reused the same connector on three comparable projects. Logged engineering work fell from 80 hours to 20 hours. Scope was comparable; the observations are still founder-reported.');
  const [answerResponse] = await Promise.all([
    page.waitForResponse(response => response.url().endsWith('/answers') && response.status() === 200),
    page.locator('#send-button').click(),
  ]);
  const answeredSession = await answerResponse.json();
  const assessedTarget = answeredSession.assessment?.target_ids[0];
  const evidenceClosed = answeredSession.plan.targets.find(t => t.target_id === assessedTarget)?.disposition === 'closed_for_now';
  await page.locator('#send-button').waitFor({ state: 'visible' });
  await inspectExplanation('answer', page.locator('.message.founder [data-explanation-kind="answer"]').last(), 'answer-explanation.png');
  await page.reload();
  await page.locator('#answer-form').waitFor({ state: 'visible' });
  await page.locator('#reviewer-tab').click();
  await page.locator('#reviewer-content').waitFor({ state: 'visible' });
  await inspectEvaluation('pre_interview', page.locator('#evaluation-pre-tab'));
  await inspectExplanation('target', page.locator('#inquiry-plan [data-explanation-kind="target"]').first(), 'target-explanation.png');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: path.join(out, 'reviewer.png'), animations: 'disabled' });
  const reviewerText = await page.locator('#reviewer-content').innerText();
  await page.locator('#interview-tab').click();
  await page.locator('#finish-button').click();
  await page.locator('#completed-actions').waitFor({ state: 'visible' });
  await inspectGraph('finished', page.locator('#open-graph-button'));
  await inspectExplanation('finish', page.locator('#explain-finish-button'), 'finish-explanation.png');
  await inspectEvaluation('post_interview', page.locator('#open-review-button'), 'post-evaluation-desktop.png');
  await inspectEvaluation('comparison', page.locator('#evaluation-comparison-tab'), 'evaluation-changes.png');
  const evalDownloadEvent = page.waitForEvent('download');
  await page.locator('#download-evaluations-button').click();
  await (await evalDownloadEvent).saveAs(path.resolve('evidence/browser-evaluations.json'));
  await page.locator('#report-card').waitFor({ state: 'visible' });
  await page.locator('#report-card').screenshot({ path: path.join(out, 'completed-review.png'), animations: 'disabled' });
  const download = page.waitForEvent('download');
  await page.locator('#download-report-button').click();
  const artifact = await download;
  await artifact.saveAs(path.resolve('evidence/browser-report.json'));
  const health = await page.evaluate(() => fetch('/api/health').then(r => r.json()));
  const summary = { checked_at: new Date().toISOString(), mode: health.mode, retrieval: health.retrieval,
    scenarios: ['prepare', 'pre-interview evaluation', 'download pre evaluation', 'start', 'question explanation', 'answer', 'answer explanation', 'refresh restores state', 'frozen pre evaluation', 'reviewer', 'target explanation', 'finish', 'finish explanation', 'post-interview evaluation', 'comparison', 'download evaluations', 'download report'],
    explanation_checks: explanationChecks,
    evaluation_checks: evaluationChecks,
    graph_checks: graphChecks,
    page_errors: errors, mobile_horizontal_overflow: mobileOverflow, positive_evidence_target_closed: evidenceClosed,
    object_coercion_artifact: reviewerText.includes('[object Object]'), screenshots: fs.readdirSync(out),
    session_url: page.url(), passed: errors.length === 0 && !mobileOverflow && evidenceClosed && !reviewerText.includes('[object Object]') };
  fs.writeFileSync('evidence/browser_smoke.json', JSON.stringify(summary, null, 2) + '\n');
  console.log(JSON.stringify(summary, null, 2));
  await browser.close();
  if (!summary.passed) process.exitCode = 1;
})().catch(async error => {
  console.error(error);
  if (smokeBrowser) await smokeBrowser.close().catch(() => {});
  process.exitCode = 1;
});
