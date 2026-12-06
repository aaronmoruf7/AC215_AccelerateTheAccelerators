// Inspect an explicitly supplied completed live session. Never creates or
// advances an interview; browser routing rejects every non-GET request.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
let browser;

(async () => {
  assert(process.env.LIVE_SESSION_URL, 'Set LIVE_SESSION_URL to a completed saved interview; there is no default or session creation fallback.');
  const url = new URL(process.env.LIVE_SESSION_URL);
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname), 'This harness inspects a local app only');
  const sid = url.searchParams.get('session');
  assert(sid && /^session_[a-zA-Z0-9_-]+$/.test(sid), 'LIVE_SESSION_URL must include a saved session ID');
  const get = async pathname => {
    const response = await fetch(new URL(pathname, url), { method: 'GET', headers: { Accept: 'application/json' } });
    assert(response.ok, `Read failed: ${pathname} (${response.status})`);
    return response.json();
  };
  const api = `/api/sessions/${encodeURIComponent(sid)}`;
  const health = await get('/api/health');
  assert.equal(health.mode, 'live', 'The requested session must be on a live server');
  const before = await get(`${api}/trace`);
  assert.equal(before.session.session_id, sid);
  assert.equal(before.session.mode, 'live');
  assert.equal(before.session.status, 'finished', 'Only completed sessions may be inspected');
  const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
  const historyDigest = digest(before.revisions);
  const modelCallsDigest = digest(before.session.model_calls);
  const out = path.resolve(process.env.LIVE_BROWSER_EVIDENCE_DIR || 'evidence/live-browser');
  fs.mkdirSync(out, { recursive: true });
  const checks = [];
  const errors = [];
  const blockedWrites = [];
  const unexpectedOrigins = [];
  const reads = new Set();
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 }, reducedMotion: 'reduce' });
  await context.route('**/*', async route => {
    const request = route.request();
    const requestUrl = new URL(request.url());
    if (request.method() !== 'GET') { blockedWrites.push({ method: request.method(), path: requestUrl.pathname }); return route.abort('blockedbyclient'); }
    if (requestUrl.origin !== url.origin) { unexpectedOrigins.push(requestUrl.origin); return route.abort('blockedbyclient'); }
    if (requestUrl.pathname.startsWith('/api/')) reads.add(`${requestUrl.pathname}${requestUrl.search}`);
    return route.continue();
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  const screenshot = async (locator, name) => locator.screenshot({ path: path.join(out, name), animations: 'disabled' });
  const mobile = async (locator, name) => {
    await page.setViewportSize({ width: 390, height: 844 });
    const fits = await locator.evaluate(element => {
      const bounds = element.getBoundingClientRect();
      return element.scrollWidth <= element.clientWidth + 1 && bounds.left >= -1 && bounds.right <= innerWidth + 1;
    });
    assert(fits, `${name} should fit the mobile viewport`);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, 'Page should not overflow horizontally');
    await screenshot(locator, name);
    await page.setViewportSize({ width: 1440, height: 1050 });
    return fits;
  };
  const readable = async (locator, description) => {
    const text = await locator.innerText();
    assert(text.length > 80, `${description} should show recorded content`);
    assert(!text.includes('[object Object]'), `${description} must not coerce records into unreadable text`);
    return text;
  };
  const exported = async (selector, name) => {
    const promise = page.waitForEvent('download');
    await page.locator(selector).click();
    const download = await promise;
    const file = path.join(out, name);
    await download.saveAs(file);
    return JSON.parse(fs.readFileSync(file, 'utf8'));
  };
  await page.goto(url.href);
  await page.waitForFunction(() => document.querySelector('#session-status').textContent === 'FINISHED');
  assert.match(await page.locator('#session-mode').innerText(), /Live/i);
  assert.equal(await page.locator('#mode-banner').isVisible(), false);
  assert.equal(await page.locator('#contrast-demo-panel').isVisible(), false);
  assert.equal(await page.locator('#answer-form').isVisible(), false);
  await screenshot(page.locator('#session-view'), 'completed-interview-desktop.png');
  await mobile(page.locator('#session-view'), 'completed-interview-mobile.png');
  checks.push({ check: 'completed_live_labels_and_no_demo_launcher', passed: true });

  const explanation = async (kind, trigger) => {
    const responsePromise = page.waitForResponse(response => response.url().includes(`/explanations?kind=${kind}`) && response.status() === 200);
    await trigger.click();
    const response = await responsePromise;
    const data = await response.json();
    await page.locator('#explanation-content .explanation-summary').waitFor();
    assert.equal(data.session_id, sid);
    assert.equal(data.basis, 'recorded_state');
    await readable(page.locator('#explanation-content'), `${kind} explanation`);
    await screenshot(page.locator('#explanation-dialog'), `${kind}-explanation-desktop.png`);
    await mobile(page.locator('#explanation-dialog'), `${kind}-explanation-mobile.png`);
    await page.locator('#close-explanation-button').click();
    checks.push({ check: `${kind}_explanation`, passed: true, as_of_revision: data.as_of_revision, record_id: data.record_id });
  };
  await explanation('question', page.locator('#conversation .interviewer .explain-button').first());
  await explanation('answer', page.locator('#conversation .founder .explain-button').first());
  await explanation('finish', page.locator('#explain-finish-button'));
  await page.locator('#reviewer-tab').click();
  await explanation('target', page.locator('#inquiry-plan .explain-button').first());

  for (const phase of ['pre_interview', 'post_interview', 'comparison']) {
    await page.locator(`[data-evaluation-phase="${phase}"]`).click();
    await page.waitForFunction(phase => document.querySelector(`[data-evaluation-phase="${phase}"]`).getAttribute('aria-selected') === 'true', phase);
    await readable(page.locator('#evaluation-panel'), phase);
    assert.equal(await page.locator('#evaluation-panel .evaluation-unavailable').count(), 0, 'Saved live evaluation should be available');
    assert.equal(await page.locator(phase === 'comparison' ? '#evaluation-panel .evaluation-comparison-summary' : '#evaluation-panel .evaluation-snapshot-intro').count(), 1);
    const evidenceDetails = page.locator('#evaluation-panel .evaluation-question .evaluation-evidence-details').first();
    if (await evidenceDetails.count()) await evidenceDetails.locator('summary').first().click();
    await screenshot(page.locator('#evaluation-workspace'), `${phase}-desktop.png`);
    await mobile(page.locator('#evaluation-workspace'), `${phase}-mobile.png`);
    checks.push({ check: `${phase}_evaluation`, passed: true });
  }
  const evaluations = await exported('#download-evaluations-button', 'evaluations.json');
  assert.equal(evaluations.session_id, sid);
  assert.deepEqual(evaluations.pre_interview, before.session.evaluations.pre_interview);
  assert.deepEqual(evaluations.post_interview, before.session.evaluations.post_interview);
  const report = await exported('#download-report-button', 'report.json');
  assert.deepEqual(report.evaluations, before.session.evaluations);
  const trace = await exported('#download-trace-button', 'trace.json');
  assert.equal(digest(trace.revisions), historyDigest);
  checks.push({ check: 'evaluation_report_trace_exports_match_saved_records', passed: true });

  const evolution = await get(`${api}/evolution`);
  const atRevision = revision => page.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision)
    && document.querySelector('#graph-loading').hidden && document.querySelector('#graph-error').hidden, revision);
  await page.locator('#reviewer-graph-button').click();
  await atRevision(before.session.revision);
  assert.equal(await page.locator('#graph-strategy-content').getAttribute('data-strategy-status'), 'finished');
  await readable(page.locator('#graph-strategy-content'), 'finished strategy');
  await readable(page.locator('#graph-change-list'), 'saved changes');
  assert(await page.locator('#graph-canvas [data-node-id]').count() > 0);
  const graphClaim = page.locator('#graph-canvas [data-node-kind="claim"]').first();
  assert(await graphClaim.count(), 'Real saved graph should contain claims');
  await graphClaim.focus(); await graphClaim.press('Enter');
  await readable(page.locator('#graph-inspector'), 'claim inspector');
  await screenshot(page.locator('#graph-dialog'), 'evolution-finished-desktop.png');
  await mobile(page.locator('#graph-dialog'), 'evolution-finished-mobile.png');
  const graphExport = await exported('#download-graph-button', 'graph.json');
  assert.equal(graphExport.as_of_revision, before.session.revision);
  assert.equal(graphExport.session_id, sid);
  const investigation = await exported('#download-evolution-button', 'investigation.json');
  assert.deepEqual(investigation.graph, graphExport);
  checks.push({ check: 'finished_graph_inspection_strategy_changes_and_exports', passed: true });

  const selectedRevision = [...evolution.timeline].reverse().find(item => item.status === 'active' && item.milestone);
  const readyRevision = evolution.timeline.find(item => item.status === 'ready');
  const pendingRevision = evolution.timeline.find(item => item.status === 'processing');
  assert(selectedRevision && readyRevision && pendingRevision, 'Expected saved ready, active and processing stages');
  for (const item of [readyRevision, selectedRevision, pendingRevision]) {
    await page.locator('#graph-revision-select').selectOption(String(item.revision));
    await atRevision(item.revision);
    assert.equal(await page.locator('#graph-follow-toggle').isChecked(), false);
    const saved = await get(`${api}/evolution?revision=${item.revision}`);
    const status = await page.locator('#graph-strategy-content').getAttribute('data-strategy-status');
    assert.equal(status, saved.strategy.status);
    if (saved.strategy.selected?.text) assert((await page.locator('#graph-strategy-content').innerText()).includes(saved.strategy.selected.text));
    if (status === 'pending') assert.equal(saved.strategy.selected, null);
    if (item === selectedRevision) {
      const change = page.locator('#graph-change-list .evolution-change').first();
      if (await change.count()) await change.locator(':scope > summary').click();
      const alternatives = page.locator('#graph-strategy-content .evolution-alternatives');
      if (await alternatives.count()) await alternatives.locator(':scope > summary').click();
      await screenshot(page.locator('#graph-dialog'), 'evolution-active-history-desktop.png');
      await mobile(page.locator('#graph-dialog'), 'evolution-active-history-mobile.png');
    }
    checks.push({ check: `historical_${item.status}_snapshot`, passed: true, revision: item.revision, strategy_status: status });
  }
  await page.locator('#graph-follow-toggle').check(); await atRevision(before.session.revision);
  await page.locator('#graph-replay-prev').click();
  await page.waitForFunction(current => Number(document.querySelector('#graph-dialog').dataset.asOfRevision) < current && document.querySelector('#graph-loading').hidden, before.session.revision);
  await page.locator('#graph-replay-next').click(); await atRevision(before.session.revision);
  await page.locator('#graph-rag-trail > summary').click();
  await readable(page.locator('#graph-rag-content'), 'actual retrieval trail');
  await page.locator('#close-graph-button').click();
  checks.push({ check: 'replay_controls_and_actual_retrieval_trail', passed: true });

  const after = await get(`${api}/trace`);
  assert.equal(after.session.revision, before.session.revision);
  assert.equal(after.session.status, 'finished');
  assert.equal(digest(after.session.model_calls), modelCallsDigest);
  assert.equal(digest(after.revisions), historyDigest);
  assert.deepEqual(blockedWrites, [], 'No write action should even be attempted');
  assert.deepEqual(unexpectedOrigins, []);
  assert.deepEqual(errors, []);
  checks.push({ check: 'revision_model_calls_and_full_history_unchanged', passed: true });
  const result = { checked_at: new Date().toISOString(), passed: true, session_id: sid, mode: health.mode,
    reasoning_provider: health.reasoning_provider, revision: before.session.revision,
    saved_model_calls: before.session.model_calls.length, model_calls_during_check: 0,
    saved_history_revisions: before.revisions.length, history_digest: historyDigest,
    checks, blocked_write_attempts: blockedWrites, unexpected_origins: unexpectedOrigins,
    browser_errors: errors, reads: [...reads].sort(), screenshots: fs.readdirSync(out).filter(file => file.endsWith('.png')) };
  fs.writeFileSync(path.join(out, 'verification.json'), JSON.stringify(result, null, 2) + '\n');
  console.log(JSON.stringify({ passed: true, session_id: sid, revision: result.revision, checks, model_calls_during_check: 0, output: out }, null, 2));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
