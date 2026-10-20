// Optional real-browser verification for evolution and the contrasting fixtures.
// Uses an ephemeral Chrome profile and only synthetic local sessions.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
let browser;

(async () => {
  const out = path.resolve(process.env.EVOLUTION_EVIDENCE_DIR || 'evidence/evolution-browser');
  fs.mkdirSync(out, { recursive: true });
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1100 }, reducedMotion: 'reduce' });
  const page = await context.newPage();
  const errors = [];
  context.on('page', p => p.on('pageerror', error => errors.push(error.message)));
  page.on('pageerror', error => errors.push(error.message));
  const base = process.env.DEMO_URL || 'http://127.0.0.1:8000/?new=1';
  const health = await context.request.get(new URL('/api/health', base).href).then(response => response.json());
  assert.equal(health.mode, 'demo', 'This scripted harness requires demo mode; no interview was created.');
  await page.goto(base);
  await page.locator('#contrast-demo-panel').waitFor({ state: 'visible' });
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url().endsWith('/api/demos/contrasting-answers') && r.request().method() === 'POST'),
    page.locator('#run-contrast-demo-button').click(),
  ]);
  assert.equal(response.status(), 201);
  const comparison = await response.json();
  assert.equal(comparison.passed, true);
  assert.equal(comparison.paid_llm_calls, 0);
  assert.equal(comparison.branches.length, 4);
  await page.locator('.contrast-branch').last().waitFor();
  assert.equal(await page.locator('.contrast-branch').count(), 4);
  await page.locator('#contrast-demo-panel').screenshot({ path: path.join(out, 'contrasting-answers-desktop.png'), animations: 'disabled' });
  const byId = Object.fromEntries(comparison.branches.map(branch => [branch.id, branch]));
  assert.equal(byId.adverse.target_disposition, 'closed_for_now');
  assert.equal(byId.ambiguous.target_disposition, 'active');
  assert.notEqual(byId.adverse.next_question.inquiry_target_id, comparison.compared_target_id);
  assert.equal(byId.ambiguous.next_question.inquiry_target_id, comparison.compared_target_id);
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
  await page.locator('#contrast-demo-panel').screenshot({ path: path.join(out, 'contrasting-answers-mobile.png'), animations: 'disabled' });
  await page.setViewportSize({ width: 1440, height: 1100 });

  const branch = byId.ambiguous;
  const popupPromise = context.waitForEvent('page');
  await page.locator('[data-branch-id="ambiguous"] .contrast-session-link').click();
  const replay = await popupPromise;
  await replay.waitForLoadState();
  await replay.locator('#graph-dialog').waitFor({ state: 'visible' });
  async function atRevision(expected) {
    await replay.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision)
      && document.querySelector('#graph-loading').hidden, expected);
  }
  await atRevision(branch.after_revision);
  const sessionUrl = new URL(`/api/sessions/${branch.session_id}`, base).href;
  const before = await replay.request.get(sessionUrl).then(r => r.json());
  await replay.locator('#close-graph-button').click();
  await replay.locator('#answer').fill('Draft kept while reviewing the investigation.');
  await replay.locator('#open-graph-button').click();
  await atRevision(branch.after_revision);
  const writes = [];
  const watchWrites = request => { if (request.url().includes('/api/') && request.method() !== 'GET') writes.push(request.url()); };
  replay.on('request', watchWrites);
  const strategy = await replay.locator('#graph-strategy-content').innerText();
  assert(strategy.includes(branch.next_question.text));
  assert(!strategy.includes('[object Object]'));
  assert((await replay.locator('#graph-change-list').innerText()).length > 80);
  await replay.locator('#graph-replay-prev').click();
  await replay.waitForFunction(latest => Number(document.querySelector('#graph-dialog').dataset.asOfRevision) < latest, branch.after_revision);
  assert.equal(await replay.locator('#graph-follow-toggle').isChecked(), false);
  await replay.locator('#graph-follow-toggle').check();
  await atRevision(branch.after_revision);

  // Playback moves through real saved milestones and leaves the live view paused.
  const firstMilestone = await replay.locator('#graph-milestone-select option').first().getAttribute('value');
  await replay.locator('#graph-milestone-select').selectOption(firstMilestone);
  await atRevision(Number(firstMilestone));
  await replay.locator('#graph-replay-play').click();
  await replay.waitForFunction(first => Number(document.querySelector('#graph-dialog').dataset.asOfRevision) > first, Number(firstMilestone));
  if (await replay.locator('#graph-replay-play').getAttribute('aria-pressed') === 'true') await replay.locator('#graph-replay-play').click();
  assert.equal(await replay.locator('#graph-follow-toggle').isChecked(), false);
  await replay.locator('#graph-follow-toggle').check();
  await atRevision(branch.after_revision);

  // Actual stored intermediate states are available on demand. An answer receipt
  // must not present the old question decision as a new next-question strategy.
  const evolution = await replay.request.get(`${sessionUrl}/evolution`).then(r => r.json());
  const processing = evolution.timeline.find(item => item.stage === 'answer_received');
  assert(processing, 'Expected an actual answer-receipt snapshot');
  await replay.locator('#graph-revision-select').selectOption(String(processing.revision));
  await atRevision(processing.revision);
  const pending = await replay.request.get(`${sessionUrl}/evolution?revision=${processing.revision}`).then(r => r.json());
  assert.equal(pending.strategy.selected, null);
  await replay.locator('#graph-follow-toggle').check();
  await atRevision(branch.after_revision);
  await replay.locator('#graph-dialog').screenshot({ path: path.join(out, 'evolution-desktop.png'), animations: 'disabled' });
  await replay.setViewportSize({ width: 390, height: 844 });
  const mobileFits = await replay.locator('#graph-dialog').evaluate(dialog => dialog.scrollWidth <= dialog.clientWidth + 1 && dialog.getBoundingClientRect().right <= innerWidth + 1);
  assert.equal(mobileFits, true);
  await replay.locator('#graph-dialog').screenshot({ path: path.join(out, 'evolution-mobile.png'), animations: 'disabled' });
  await replay.setViewportSize({ width: 1440, height: 1100 });
  const afterViewing = await replay.request.get(sessionUrl).then(r => r.json());
  assert.equal(afterViewing.revision, before.revision);
  assert.equal(afterViewing.model_calls.length, before.model_calls.length);
  assert.equal(await replay.locator('#answer').inputValue(), 'Draft kept while reviewing the investigation.');
  assert.deepEqual(writes, []);

  // Hold an actual latest-state poll, then pause following while it is in flight.
  // A newer response must not replace the pinned historical snapshot.
  const existingPositions = await replay.locator('[data-node-id]').evaluateAll(nodes => Object.fromEntries(nodes.map(node => [node.dataset.nodeId, node.getAttribute('transform')])));
  let releasePoll, announcePoll, finishPoll;
  const held = new Promise(resolve => { releasePoll = resolve; });
  const intercepted = new Promise(resolve => { announcePoll = resolve; });
  const pollFinished = new Promise(resolve => { finishPoll = resolve; });
  let holdNext = true;
  const holdLatest = async route => {
    if (!holdNext || new URL(route.request().url()).searchParams.has('revision')) return route.continue();
    holdNext = false; announcePoll();
    await held;
    try { const result = await route.fetch(); await route.fulfill({ response: result }); }
    catch { /* Pausing follow intentionally aborts the browser request. */ }
    finally { finishPoll(); }
  };
  await replay.route('**/evolution*', holdLatest);
  await Promise.race([intercepted, new Promise((_, reject) => setTimeout(() => reject(new Error('No live poll observed')), 10000))]);
  await replay.locator('#graph-follow-toggle').uncheck();
  assert.equal(await replay.locator('#graph-dialog').getAttribute('data-as-of-revision'), String(branch.after_revision));

  // Another client submits one synthetic answer. Resuming follow must discover
  // that new revision without a write from this viewer or a manual refresh.
  const next = await page.request.post(`${sessionUrl}/answers`, { data: {
    expected_revision: afterViewing.revision, client_message_id: `evolution-smoke-${Date.now()}`,
    answer: 'Every installation remains bespoke and no components have transferred to another customer.',
  } }).then(r => r.json());
  assert.equal(next.status, 'active');
  releasePoll(); await pollFinished;
  await replay.unroute('**/evolution*', holdLatest);
  assert.equal(await replay.locator('#graph-dialog').getAttribute('data-as-of-revision'), String(branch.after_revision));
  assert.equal(await replay.locator('#graph-follow-toggle').isChecked(), false);
  await replay.locator('#graph-follow-toggle').check();
  await atRevision(next.revision);
  assert((await replay.locator('#graph-strategy-content').innerText()).includes(next.pending_question.text));
  const nextPositions = await replay.locator('[data-node-id]').evaluateAll(nodes => Object.fromEntries(nodes.map(node => [node.dataset.nodeId, node.getAttribute('transform')])));
  for (const [id, position] of Object.entries(existingPositions)) if (id in nextPositions) assert.equal(nextPositions[id], position);
  assert.deepEqual(writes, []);
  replay.off('request', watchWrites);
  await replay.locator('#close-graph-button').click();
  assert.equal(await replay.locator('#answer').inputValue(), 'Draft kept while reviewing the investigation.');

  // Historical correction sequence: old support stays visible but inactive;
  // replaying an earlier revision never gains the later correcting claim.
  const correction = comparison.branches.find(item => item.kind === 'correction_sequence');
  const correctionUrl = new URL(`/api/sessions/${correction.session_id}`, base).href;
  const corrected = await page.request.get(`${correctionUrl}/evolution`).then(r => r.json());
  assert(corrected.graph.nodes.some(node => node.kind === 'claim' && node.active === false));
  const original = await page.request.get(`${correctionUrl}/evolution?revision=${correction.before_revision}`).then(r => r.json());
  const originalIds = new Set(original.graph.nodes.map(node => node.id));
  assert(corrected.graph.nodes.some(node => node.kind === 'claim' && !originalIds.has(node.id)));

  // Focusing on a resolved target must not erase the next selected target's
  // strategy details, even when that target is outside the visible subgraph.
  const positive = byId.positive;
  const positiveUrl = new URL(base); positiveUrl.search = new URLSearchParams({ session: positive.session_id, evolution: '1' }).toString();
  await replay.goto(positiveUrl.href);
  await replay.locator('#graph-dialog').waitFor({ state: 'visible' });
  await atRevision(positive.after_revision);
  await Promise.all([
    replay.waitForResponse(r => r.url().includes('/evolution?') && new URL(r.url()).searchParams.get('target_id') === comparison.compared_target_id),
    replay.locator('#graph-target-select').selectOption(comparison.compared_target_id),
  ]);
  await replay.waitForFunction(() => document.querySelector('#graph-loading').hidden);
  const focusedStrategy = await replay.request.get(new URL(`/api/sessions/${positive.session_id}/evolution?target_id=${comparison.compared_target_id}`, base).href).then(r => r.json());
  assert(!focusedStrategy.graph.nodes.some(node => node.id === positive.next_question.inquiry_target_id));
  const strategyText = await replay.locator('#graph-strategy-content').innerText();
  assert(strategyText.includes(positive.next_question.text));
  for (const need of focusedStrategy.strategy.requirements.filter(r => focusedStrategy.strategy.selected.requirement_ids.includes(r.requirement_id))) assert(strategyText.includes(need.information_need));
  await replay.locator(`#graph-strategy-content [data-record-id="${positive.next_question.inquiry_target_id}"]`).click();
  assert((await replay.locator('#graph-inspector').innerText()).includes(focusedStrategy.strategy.target.case_specific_question));
  const downloadPromise = replay.waitForEvent('download');
  await replay.locator('#download-evolution-button').click();
  const exported = await downloadPromise;
  const exportPath = path.join(out, 'downloaded-investigation.json');
  await exported.saveAs(exportPath);
  const exportData = JSON.parse(fs.readFileSync(exportPath, 'utf8'));
  assert.equal(exportData.session_id, positive.session_id);
  assert.equal(exportData.as_of_revision, positive.after_revision);
  assert(exportData.changes && exportData.strategy && exportData.timeline);

  const correctionView = new URL(base); correctionView.search = new URLSearchParams({ session: correction.session_id, evolution: '1' }).toString();
  await replay.goto(correctionView.href);
  await replay.locator('#graph-dialog').waitFor({ state: 'visible' });
  await atRevision(correction.after_revision);
  const supersededChange = replay.locator('#graph-change-list .change-superseded').first();
  await supersededChange.locator(':scope > summary').click();
  await replay.locator('#graph-dialog').screenshot({ path: path.join(out, 'correction-evolution.png'), animations: 'disabled' });
  assert.deepEqual(errors, []);
  const summary = { checked_at: new Date().toISOString(), passed: true, fixture: 'scripted_demo',
    checks: { four_contrasting_sequences: true, next_action_depends_on_answer: true, deep_link_opens_evolution: true,
      historical_replay: true, intermediate_pending_state: true, strategy_visible: true, changes_visible: true,
      live_follow: true, pause_cancels_inflight_poll: true, timed_playback: true, stable_graph_positions: true,
      focused_strategy: true, investigation_export: true, read_only_views: true, draft_preserved: true, correction_history: true, mobile_fit: mobileFits },
    comparison, retrieval: before.retrieval_snapshot, page_errors: errors };
  fs.writeFileSync(path.join(out, 'verification.json'), JSON.stringify(summary, null, 2) + '\n');
  console.log(JSON.stringify({ passed: true, checks: summary.checks, output: out }, null, 2));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
