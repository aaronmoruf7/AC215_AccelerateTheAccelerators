// Capture real, immutable preparation milestones while another client advances
// the interview. No synthetic responses, model calls, or non-GET requests.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
let browser, out;
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

(async () => {
  assert(process.env.WALKTHROUGH_SESSION_URL && process.env.WALKTHROUGH_EVIDENCE_DIR,
    'Set an explicit WALKTHROUGH_SESSION_URL and a fresh WALKTHROUGH_EVIDENCE_DIR.');
  const url = new URL(process.env.WALKTHROUGH_SESSION_URL);
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname));
  const sid = url.searchParams.get('session');
  assert(/^session_[a-zA-Z0-9_-]+$/.test(sid || ''));
  const revisions = JSON.parse(process.env.WALKTHROUGH_REVISIONS || 'null');
  assert(Array.isArray(revisions) && revisions.length === 3 && revisions.every(Number.isInteger),
    'WALKTHROUGH_REVISIONS must be [rejected_review,accepted_repair,ready] exact revisions.');
  const [rejectedRevision, acceptedRevision, readyRevision] = revisions;
  assert(rejectedRevision < acceptedRevision && acceptedRevision < readyRevision);
  out = path.resolve(process.env.WALKTHROUGH_EVIDENCE_DIR);
  assert(!fs.existsSync(out) || fs.readdirSync(out).length === 0, 'Preserve previous evidence; choose an empty output directory.');
  fs.mkdirSync(out, { recursive: true });
  const write = (name, value) => fs.writeFileSync(path.join(out, name), JSON.stringify(value, null, 2));
  const api = `/api/sessions/${sid}`;
  const apiReads = [];
  const get = async pathname => {
    apiReads.push(pathname);
    const response = await fetch(new URL(pathname, url), { method: 'GET', redirect: 'error' });
    assert(response.ok, `GET ${pathname}: ${response.status}`); return response.json();
  };
  const health = await get('/api/health'); assert.equal(health.mode, 'live');
  const before = await get(`${api}/trace`);
  const prefix = before.revisions.filter(row => row.revision <= readyRevision);
  const states = new Map(prefix.map(row => [row.revision, row]));
  const ready = states.get(readyRevision); assert.equal(ready?.status, 'ready'); assert.equal(ready.mode, 'live');
  assert(ready.evaluations?.pre_interview); assert.equal(ready.evaluations.pre_interview.source_revision, readyRevision);
  const callsThroughReady = ready.model_calls;
  const prefixHash = digest(prefix), callsHash = digest(callsThroughReady);
  const views = new Map();
  for (const revision of revisions) {
    assert(states.has(revision));
    const view = await get(`${api}/evolution?revision=${revision}`);
    assert.equal(view.as_of_revision, revision); assert.equal(view.investigation.as_of_revision, revision);
    assert.equal(view.graph.as_of_revision, revision); assert.equal(view.graph.session_id, sid);
    const savedEvents = states.get(revision).investigation.events;
    assert.deepEqual(view.investigation.events, savedEvents);
    assert(view.investigation.events.every(event => event.revision <= revision));
    const actual = new Map();
    for (const [kind, rows, key] of [
      ['claim', states.get(revision).venture.claims, 'claim_id'],
      ['condition', states.get(revision).venture.conditions, 'condition_id'],
      ['hypothesis', states.get(revision).venture.hypotheses, 'hypothesis_id'],
      ['target', states.get(revision).plan.targets, 'target_id'],
      ['context', states.get(revision).context_graph.nodes, 'node_id'],
    ]) rows.forEach(row => actual.set(row[key], { kind, row }));
    for (const [id, { kind, row }] of actual) {
      const node = view.graph.nodes.find(item => item.id === id);
      assert(node && node.kind === kind, `Accepted record missing at r${revision}: ${id}`);
      for (const [key, value] of Object.entries(row)) assert.deepEqual(node.record[key], value);
    }
    views.set(revision, view); write(`evolution-r${revision}.json`, view);
  }
  const rejected = views.get(rejectedRevision), accepted = views.get(acceptedRevision), opening = views.get(readyRevision);
  const rejection = rejected.investigation.events.find(event => event.revision === rejectedRevision && event.kind === 'review');
  assert.equal(rejection?.data.verdict, 'revise');
  const acceptance = accepted.investigation.events.filter(event => event.kind === 'review').at(-1);
  assert.equal(acceptance?.data.verdict, 'accept');
  assert(accepted.investigation.events.some(event => event.revision === acceptedRevision && event.kind === 'accepted'));
  assert.equal(opening.strategy.status, 'prepared');
  assert.equal(opening.strategy.selection_policy.basis, 'recorded_model_selection');
  assert(opening.strategy.candidates.every(candidate => candidate.selection.feasible_rank === null));
  const sourceEvent = rejected.investigation.events.filter(event => event.kind === 'requirement_assessment').at(-1);
  assert(sourceEvent?.data.assessment?.requirements.length);
  const sourceRow = sourceEvent.data.assessment.requirements[0];
  const rejectedObligation = rejection.data.obligations.find(obligation => obligation.record_id === sourceRow.requirement_id);
  assert(rejectedObligation);
  const rejectedCheck = rejection.data.checks.find(check => check.obligation_id === rejectedObligation.obligation_id);
  assert.equal(rejectedCheck.verdict, 'revise');
  const target = ready.plan.targets.find(target => target.resolution_contract.information_requirements.some(row => row.requirement_id === sourceRow.requirement_id));
  assert(target);
  const comparison = await get(`${api}/evolution?revision=${acceptedRevision}&baseline_revision=${rejectedRevision}`);
  assert.equal(comparison.changes.baseline_revision, rejectedRevision);
  write(`repair-delta-r${rejectedRevision}-r${acceptedRevision}.json`, comparison);
  write('trace-prefix.json', { session_id: sid, through_revision: readyRevision, revisions: prefix });
  write('pre-interview-evaluation.json', ready.evaluations.pre_interview);

  const errors = [], blockedRequests = [], browserReads = new Set(), captures = [];
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 }, reducedMotion: 'reduce' });
  await context.route('**/*', route => {
    const request = route.request(), requested = new URL(request.url());
    if (request.method() !== 'GET' || requested.origin !== url.origin) {
      blockedRequests.push({ method: request.method(), url: requested.href }); return route.abort('blockedbyclient');
    }
    if (requested.pathname.startsWith('/api/')) browserReads.add(requested.pathname + requested.search);
    return route.continue();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
  const atRevision = revision => page.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision)
    && document.querySelector('#graph-loading').hidden && document.querySelector('#graph-error').hidden, revision);
  const find = async (scope, selector, key, value) => {
    const matches = scope.locator(selector), index = await matches.evaluateAll((nodes, args) => nodes.findIndex(node => node.dataset[args.key] === args.value), { key, value });
    assert(index >= 0, `Missing ${key} ${value}`); return matches.nth(index);
  };
  const open = async locator => { if (!await locator.evaluate(node => node.open)) await locator.locator(':scope > summary').click(); };
  const align = async locator => locator.evaluate(node => {
    const scroller = document.querySelector('#graph-strategy-content');
    scroller.scrollTop += node.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  });
  const capture = async (locator, name, revision, detail) => {
    await locator.screenshot({ path: path.join(out, name), animations: 'disabled' });
    captures.push({ file: name, revision, detail, viewport: page.viewportSize() });
  };
  const panel = async (name, revision, anchor) => {
    if (anchor) await align(anchor);
    await capture(page.locator('#graph-strategy'), `${name}-desktop.png`, revision, name);
    await page.setViewportSize({ width: 390, height: 844 });
    if (anchor) await align(anchor);
    assert.equal(await page.locator('#graph-dialog').evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await capture(page.locator('#graph-strategy'), `${name}-mobile.png`, revision, name);
    await page.setViewportSize({ width: 1440, height: 1050 });
    if (anchor) await align(anchor);
  };
  const navigate = async revision => {
    await page.locator('#graph-revision-select').selectOption(String(revision)); await atRevision(revision);
    assert.equal(await page.locator('#graph-follow-toggle').isChecked(), false);
    const actualIds = await page.locator('.investigation-event').evaluateAll(nodes => nodes.map(node => node.dataset.eventId));
    assert.deepEqual(actualIds, views.get(revision).investigation.events.map(event => event.event_id));
    await page.locator('#graph-strategy-content details').evaluateAll(nodes => nodes.forEach(node => { node.open = false; }));
    await page.locator('#graph-dialog').evaluate(node => { node.scrollTop = 0; });
    await capture(page.locator('#graph-dialog'), `r${revision}-snapshot-overview.png`, revision, 'Exact saved revision header, strategy, and answer-cycle changes');
  };
  await page.goto(url.href); await page.locator('#open-graph-button:not([disabled])').waitFor();
  assert.match(await page.locator('#session-mode').innerText(), /live/i);
  assert.equal(await page.locator('#contrast-demo-panel').isVisible(), false);
  await page.locator('#open-graph-button').click();
  await page.locator('#graph-dialog[data-as-of-revision]').waitFor();
  await page.locator('#graph-follow-toggle').uncheck();

  await navigate(rejectedRevision);
  const rejectedCard = await find(page, '.investigation-event', 'eventId', rejection.event_id);
  await open(rejectedCard);
  assert((await rejectedCard.innerText()).includes(rejection.data.summary));
  await panel('rejected-consequential-review', rejectedRevision, rejectedCard);
  const assessmentGroup = rejectedCard.locator('.requirement-assessment'); await open(assessmentGroup);
  const row = await find(assessmentGroup, '.requirement-assessment-row', 'requirementId', sourceRow.requirement_id);
  assert((await row.innerText()).includes(sourceRow.remaining_gap));
  await open(row.locator('.requirement-assessment-sources'));
  const sourceQuotes = sourceEvent.data.request.evidence.filter(claim => sourceRow.evidence_ids.includes(claim.claim_id));
  assert(sourceQuotes.length);
  const displayedQuotes = await row.locator('blockquote').allTextContents();
  sourceQuotes.forEach(claim => assert(displayedQuotes.includes(claim.quote)));
  await panel('source-only-judgment-and-exact-quote', rejectedRevision, assessmentGroup);
  await panel('source-only-evidence-sufficiency', rejectedRevision, row);
  await panel('source-only-exact-cited-quote', rejectedRevision, row.locator('.investigation-check-evidence').first());
  const obligationGroup = rejectedCard.locator('.investigation-obligations'); await open(obligationGroup);
  const checkCard = await find(obligationGroup, '.investigation-check', 'obligationId', rejectedObligation.obligation_id);
  assert.equal(await checkCard.getAttribute('data-verdict'), 'revise');
  assert((await checkCard.innerText()).includes(rejectedCheck.remaining_gap));
  await panel('requirement-change-rejected', rejectedRevision, checkCard);
  await panel('requirement-review-verdict-and-reason', rejectedRevision, checkCard.getByText('Review verdict', { exact: true }));
  await panel('requirement-review-gap-and-quote', rejectedRevision, checkCard.getByText('Remaining evidence gap', { exact: true }));

  await navigate(acceptedRevision);
  const acceptedCard = await find(page, '.investigation-event', 'eventId', acceptance.event_id);
  await open(acceptedCard); assert((await acceptedCard.innerText()).includes(acceptance.data.summary));
  await panel('accepted-repair-review', acceptedRevision, acceptedCard);
  await open(page.locator('.evolution-target-dimensions'));
  const acceptedAxes = await find(page, '.evolution-target-dimensions .target-axes', 'targetId', target.target_id);
  await panel('accepted-target-evidence-dimensions', acceptedRevision, acceptedAxes);
  await panel('accepted-target-finding-and-attention', acceptedRevision, acceptedAxes.locator('[data-axis="finding"]'));
  await page.locator('#graph-target-select').selectOption(target.target_id); await atRevision(acceptedRevision);
  const targetNode = await find(page, '#graph-canvas [data-node-id]', 'nodeId', target.target_id);
  await targetNode.click();
  await capture(page.locator('#graph-workspace'), 'accepted-repair-focused-graph.png', acceptedRevision, 'Accepted target and public context; unavailable information remains open');
  await capture(page.locator('#graph-changes'), 'accepted-repair-answer-cycle-changes.png', acceptedRevision,
    `UI comparison baseline r${accepted.changes.baseline_revision}; exact reject-to-accept delta is a separate JSON export`);

  await navigate(readyRevision);
  assert((await page.locator('#graph-strategy-content').innerText()).includes(opening.strategy.selected.text));
  await page.locator('#graph-strategy-content').evaluate(node => { node.scrollTop = 0; });
  await panel('prepared-opening-strategy', readyRevision);
  await panel('prepared-opening-rationale', readyRevision, page.locator('#graph-strategy-content').getByText('Why this question', { exact: true }));
  const alternatives = page.locator('.evolution-alternatives'); await open(alternatives);
  await panel('recorded-model-selection-alternatives', readyRevision, alternatives);
  await page.locator('#graph-target-select').selectOption(opening.strategy.selected.inquiry_target_id); await atRevision(readyRevision);
  const openingTarget = await find(page, '#graph-canvas [data-node-id]', 'nodeId', opening.strategy.selected.inquiry_target_id);
  await openingTarget.click();
  await capture(page.locator('#graph-workspace'), 'opening-focused-graph.png', readyRevision, 'Exact accepted opening target, links, and record inspector');
  await page.locator('#close-graph-button').click();
  await page.locator('#reviewer-tab').click(); await page.locator('#evaluation-pre-tab').click();
  await page.locator('#evaluation-panel .evaluation-snapshot-intro').waitFor();
  const evaluations = await get(`${api}/evaluations`);
  assert.deepEqual(evaluations.pre_interview, ready.evaluations.pre_interview);
  await page.locator('#evaluation-heading').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(out, 'pre-interview-evaluation-overview.png'), animations: 'disabled' });
  captures.push({ file: 'pre-interview-evaluation-overview.png', revision: readyRevision, detail: 'Pinned materials-only pre-interview evaluation; current session can advance independently', viewport: page.viewportSize() });

  const after = await get(`${api}/trace`);
  const afterPrefix = after.revisions.filter(row => row.revision <= readyRevision);
  assert.equal(digest(afterPrefix), prefixHash, 'Historical revisions were rewritten during read-only viewing');
  assert.equal(digest(afterPrefix.find(row => row.revision === readyRevision).model_calls), callsHash);
  assert.deepEqual(errors, []); assert.deepEqual(blockedRequests, []);
  const verification = {
    passed: true, evidence_type: 'actual_live_Gemini_saved_preparation_GET_only', session_id: sid,
    captured_revisions: revisions, current_revision_before: before.session.revision, current_revision_after: after.session.revision,
    concurrency_note: 'Another authorized client may advance the session. Only the immutable history and saved model-call prefix through the captured ready revision are compared.',
    read_only_browser: true, browser_write_requests: 0, provider_calls_issued_by_harness: 0,
    prefix_through_revision: readyRevision, history_prefix_sha256: prefixHash, model_calls_prefix_sha256: callsHash,
    historical_model_call_records: callsThroughReady.length,
    checks: ['actual_exact_saved_revisions', 'accepted_graph_matches_saved_state', 'future_events_excluded',
      'consequential_rejection_and_required_change', 'source_only_judgment_and_exact_quotes', 'later_repair_acceptance_recorded',
      'opening_model_selection_not_deterministically_ranked', 'pre_evaluation_is_pinned', 'desktop_mobile_layout',
      'immutable_history_and_model_call_prefix', 'no_write_or_offorigin_requests'],
    caveats: ['Review acceptance is a recorded model decision, not proof of semantic correctness.',
      'Public research remains contextual; it does not establish company facts.',
      'UI deltas use their displayed answer-cycle baseline. The reject-to-accept JSON explicitly uses a different baseline.',
      'Final interview evaluation is intentionally deferred until the interview is completed.'],
    review_event_ids: { rejected: rejection.event_id, accepted: acceptance.event_id }, requirement_id: sourceRow.requirement_id,
    target_id: target.target_id, errors, blocked_requests: blockedRequests, captures,
    api_reads: apiReads, browser_api_reads: [...browserReads].sort(),
    runtime: { node: process.execPath, playwright_module: process.env.PLAYWRIGHT_MODULE || 'playwright', chrome_path: process.env.CHROME_PATH || 'Playwright default' },
  };
  write('verification.json', verification);
  console.log(JSON.stringify({ passed: true, checks: verification.checks.length, captures: captures.length, output: out,
    captured_revisions: revisions, current_revision_before: before.session.revision, current_revision_after: after.session.revision }));
  await browser.close();
})().catch(async error => {
  if (out) fs.writeFileSync(path.join(out, 'failure.json'), JSON.stringify({ passed: false, error: error.stack }, null, 2));
  console.error(error); if (browser) await browser.close(); process.exitCode = 1;
});
