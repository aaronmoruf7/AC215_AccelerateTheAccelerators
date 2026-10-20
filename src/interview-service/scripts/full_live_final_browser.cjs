// Whole-interview capture of a finished real session. Explicit final revision
// required; all browser and API traffic is local GET-only. No fixture responses.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
let browser, out, ownsOutput = false;
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

(async () => {
  assert(process.env.FINAL_WALKTHROUGH_SESSION_URL && process.env.FINAL_WALKTHROUGH_EVIDENCE_DIR,
    'Supply the finished session URL and a fresh exclusive evidence directory.');
  const url = new URL(process.env.FINAL_WALKTHROUGH_SESSION_URL);
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname));
  const sid = url.searchParams.get('session'); assert(/^session_[a-zA-Z0-9_-]+$/.test(sid || ''));
  const finalRevision = Number(process.env.FINAL_WALKTHROUGH_REVISION);
  assert(Number.isInteger(finalRevision) && finalRevision > 0, 'An explicit FINAL_WALKTHROUGH_REVISION is required.');
  const historical = JSON.parse(process.env.FINAL_WALKTHROUGH_MILESTONES || '[73,85,94,98,106]');
  assert(Array.isArray(historical) && historical.every(revision => Number.isInteger(revision) && revision < finalRevision));
  assert([undefined, '0', '1'].includes(process.env.FINAL_WALKTHROUGH_REQUIRE_CAPABILITY_CORRECTION),
    'FINAL_WALKTHROUGH_REQUIRE_CAPABILITY_CORRECTION must be 0 or 1 when set.');
  const requireCapabilityCorrection = process.env.FINAL_WALKTHROUGH_REQUIRE_CAPABILITY_CORRECTION !== '0';
  const opportunityId = process.env.FINAL_WALKTHROUGH_OPPORTUNITY_ID || 'opportunity_104484f596244b79';
  const revisions = [...new Set([...historical, finalRevision])].sort((a, b) => a - b);
  out = path.resolve(process.env.FINAL_WALKTHROUGH_EVIDENCE_DIR);
  assert(!fs.existsSync(out) || fs.readdirSync(out).length === 0, 'Preserve prior evidence; this directory must be empty.');
  fs.mkdirSync(out, { recursive: true });
  ownsOutput = true;
  const write = (name, data) => fs.writeFileSync(path.join(out, name), JSON.stringify(data, null, 2));
  const api = `/api/sessions/${sid}`, apiReads = [];
  const get = async endpoint => {
    apiReads.push(endpoint); const response = await fetch(new URL(endpoint, url), { method: 'GET', redirect: 'error' });
    assert(response.ok, `GET ${endpoint}: ${response.status}`); return response.json();
  };
  const health = await get('/api/health'); assert.equal(health.mode, 'live');
  const before = await get(`${api}/trace`), session = before.session;
  assert.equal(session.mode, 'live'); assert.equal(session.status, 'finished'); assert.equal(session.revision, finalRevision);
  const historyHash = digest(before.revisions), callsHash = digest(session.model_calls);
  const states = new Map(before.revisions.map(state => [state.revision, state]));
  // A repair can precede the first accepted graph. Pair actual review events
  // within the same saved cycle/proposal kind and require a real commit event;
  // never infer success from a nonempty graph or a fabricated graph delta.
  const events = session.investigation.events;
  const repairPairs = events.filter(event => event.kind === 'review' && event.data.verdict === 'revise'
    && event.data.proposal_kind).flatMap(rejection => {
    const acceptance = events.find(event => event.kind === 'review' && event.data.verdict === 'accept'
      && event.revision > rejection.revision && event.cycle === rejection.cycle
      && event.data.proposal_kind === rejection.data.proposal_kind);
    if (!acceptance) return [];
    const commit = events.find(event => event.kind === 'accepted' && event.revision > acceptance.revision
      && event.cycle === acceptance.cycle && event.data.kind === acceptance.data.proposal_kind);
    return commit ? [{ rejection, acceptance, commit }] : [];
  });
  const repairPair = repairPairs.find(pair => historical.includes(pair.rejection.revision)) || repairPairs[0] || null;
  if (repairPair) {
    for (const revision of [repairPair.rejection.revision, repairPair.commit.revision]) if (!revisions.includes(revision)) revisions.push(revision);
    revisions.sort((a, b) => a - b);
  }
  const views = new Map(), milestoneRows = [];
  for (const revision of revisions) {
    assert(states.has(revision), `r${revision} is not a saved revision`);
    const state = states.get(revision), view = await get(`${api}/evolution?revision=${revision}`);
    assert.equal(view.as_of_revision, revision); assert.equal(view.graph.as_of_revision, revision);
    assert.deepEqual(view.investigation.events, state.investigation.events);
    assert(view.investigation.events.every(event => event.revision <= revision));
    for (const [rows, key] of [[state.venture.claims, 'claim_id'], [state.venture.conditions, 'condition_id'],
      [state.venture.hypotheses, 'hypothesis_id'], [state.plan.targets, 'target_id']]) {
      for (const record of rows) {
        const projected = view.graph.nodes.find(node => node.id === record[key]); assert(projected);
        for (const [field, value] of Object.entries(record)) assert.deepEqual(projected.record[field], value);
      }
    }
    views.set(revision, view); write(`evolution-r${revision}.json`, view);
    milestoneRows.push({ revision, status: state.status, answer_count: state.transcript.filter(turn => turn.role === 'founder').length,
      strategy: view.strategy.status, latest_event: state.investigation.events.at(-1), comparison_baseline: view.changes.baseline_revision });
  }
  write('trace-before.json', before);
  const evaluations = await get(`${api}/evaluations`);
  assert(evaluations.pre_interview && evaluations.post_interview && evaluations.comparison);
  assert.deepEqual(evaluations, session.evaluations);
  write('evaluations-api.json', evaluations);
  const opportunityHistory = revisions.map(revision => ({ revision,
    record: states.get(revision).venture.opportunity_paths.find(record => record.opportunity_id === opportunityId) || null }));
  write('opportunity-history.json', opportunityHistory);
  const finalOpportunity = session.venture.opportunity_paths.find(record => record.opportunity_id === opportunityId);
  assert(finalOpportunity, 'The explicitly selected opportunity is missing from the final state');
  const capabilityValue = (obligation, key) => obligation.field_path === 'accumulated_capabilities'
    ? obligation[key] : obligation[key]?.accumulated_capabilities;
  const changesCapability = obligation => obligation.record_id === opportunityId
    && typeof capabilityValue(obligation, 'before') === 'string'
    && typeof capabilityValue(obligation, 'after') === 'string'
    && capabilityValue(obligation, 'before') !== capabilityValue(obligation, 'after');
  // Initial creation (null -> value) is not a correction. A reviewed proposal
  // must also have a later commit and its value must match the accepted state.
  const correction = revisions.map(revision => {
    const state = states.get(revision), record = state.venture.opportunity_paths.find(record => record.opportunity_id === opportunityId);
    if (!record) return null;
    for (const review of [...state.investigation.events].reverse()) {
      if (review.kind !== 'review' || review.data.verdict !== 'accept') continue;
      const obligation = review.data.obligations?.find(item => changesCapability(item)
        && capabilityValue(item, 'after') === record.accumulated_capabilities);
      const committed = state.investigation.events.some(event => event.kind === 'accepted'
        && event.revision > review.revision && event.cycle === review.cycle && event.data.kind === review.data.proposal_kind);
      if (obligation && committed) return { revision, state, record, review, obligation };
    }
    return null;
  }).find(Boolean);
  const acceptedCorrection = correction?.revision;
  if (requireCapabilityCorrection) assert(acceptedCorrection, 'No saved accepted capability correction exists in the selected milestones');
  const correctedState = correction?.state, correctedOpportunity = correction?.record;
  const capabilityReview = correction?.review, capabilityObligation = correction?.obligation;
  const capabilityClaim = correctedState ? correctedState.venture.claims.find(claim => correctedOpportunity.claim_ids.includes(claim.claim_id)
    && /lookup|robust/i.test(claim.quote) && claim.source_type !== 'application')
    || correctedState.venture.claims.find(claim => correctedOpportunity.claim_ids.includes(claim.claim_id) && /lookup|robust/i.test(claim.quote)) : null;
  if (requireCapabilityCorrection) assert(capabilityClaim?.quote, 'The correction requires an exact saved supporting founder statement');
  const capabilityCorrection = { required: requireCapabilityCorrection,
    status: acceptedCorrection === undefined ? 'not_recorded' : 'recorded',
    opportunity_id: opportunityId, accepted_revision: acceptedCorrection ?? null,
    review_event_id: capabilityReview?.event_id ?? null, obligation_id: capabilityObligation?.obligation_id ?? null,
    exact_linked_quote_available: Boolean(capabilityClaim?.quote),
    qualification: acceptedCorrection === undefined
      ? 'No accepted capability change is recorded across these saved milestones. No transition or correction screenshot is inferred.'
      : 'A saved accepted capability change is present; this is not a semantic accuracy score.' };
  write('capability-correction-status.json', capabilityCorrection);
  const founders = session.transcript.filter(turn => turn.role === 'founder'); assert(founders.length >= 2);
  const assessedIds = new Set((session.assessments || []).map(assessment => assessment.turn_id));
  const unassessed = founders.filter(answer => !assessedIds.has(answer.turn_id)).map(answer => answer.turn_id);
  assert.deepEqual(evaluations.post_interview.unassessed_answer_ids, unassessed);
  const integrationComplete = unassessed.length === 0;
  const errors = [], blocked = [], browserReads = new Set(), captures = [], checks = [];
  const passed = (name, detail = {}) => checks.push({ check: name, passed: true, ...detail });
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 }, reducedMotion: 'reduce' });
  await context.route('**/*', route => {
    const request = route.request(), target = new URL(request.url());
    if (request.method() !== 'GET' || target.origin !== url.origin) {
      blocked.push({ method: request.method(), url: target.href }); return route.abort('blockedbyclient');
    }
    if (target.pathname.startsWith('/api/')) browserReads.add(target.pathname + target.search);
    return route.continue();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
  const find = async (scope, selector, key, value) => {
    const nodes = scope.locator(selector), index = await nodes.evaluateAll((nodes, args) => nodes.findIndex(node => node.dataset[args.key] === args.value), { key, value });
    assert(index >= 0, `Missing rendered ${key}: ${value}`); return nodes.nth(index);
  };
  const open = async locator => { if (!await locator.evaluate(node => node.open)) await locator.locator(':scope > summary').click(); };
  const atRevision = revision => page.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision)
    && document.querySelector('#graph-loading').hidden && document.querySelector('#graph-error').hidden, revision);
  const screenshot = async (locator, name, revision, detail) => {
    await locator.screenshot({ path: path.join(out, name), animations: 'disabled' });
    captures.push({ file: name, revision, detail, viewport: page.viewportSize() });
  };
  const align = async locator => locator.evaluate(node => {
    const scroller = document.querySelector('#graph-strategy-content');
    scroller.scrollTop += node.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  });
  const panel = async (name, revision, anchor) => {
    if (anchor) await align(anchor);
    await page.locator('#graph-dialog').evaluate(node => { node.scrollTop = 0; });
    await screenshot(page.locator('#graph-dialog'), `${name}-revision-desktop.png`, revision, 'Visible exact revision and the selected panel position');
    await screenshot(page.locator('#graph-strategy'), `${name}-detail-desktop.png`, revision, 'Readable selected saved record');
    await page.setViewportSize({ width: 390, height: 844 }); if (anchor) await align(anchor);
    assert.equal(await page.locator('#graph-dialog').evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await screenshot(page.locator('#graph-strategy'), `${name}-mobile.png`, revision, 'Mobile detail at the same saved revision');
    await page.setViewportSize({ width: 1440, height: 1050 }); if (anchor) await align(anchor);
  };
  const navigate = async revision => {
    await page.locator('#graph-revision-select').selectOption(String(revision)); await atRevision(revision);
    assert.equal(await page.locator('#graph-follow-toggle').isChecked(), false);
    const ids = await page.locator('.investigation-event').evaluateAll(nodes => nodes.map(node => node.dataset.eventId));
    assert.deepEqual(ids, views.get(revision).investigation.events.map(event => event.event_id));
    await page.locator('#graph-strategy-content details').evaluateAll(nodes => nodes.forEach(node => { node.open = false; }));
    await page.locator('#graph-strategy-content').evaluate(node => { node.scrollTop = 0; });
  };
  const downloaded = async (button, name) => {
    const pending = page.waitForEvent('download'); await page.locator(button).click();
    const download = await pending; await download.saveAs(path.join(out, name));
    return JSON.parse(fs.readFileSync(path.join(out, name), 'utf8'));
  };
  await page.goto(url.href); await page.waitForFunction(() => document.querySelector('#session-status').textContent === 'FINISHED');
  assert.match(await page.locator('#session-mode').innerText(), /live/i);
  assert.equal(await page.locator('#contrast-demo-panel').isVisible(), false);
  assert.equal(await page.locator('#answer-form').isVisible(), false);
  assert.equal(await page.locator('#conversation .founder').count(), founders.length);
  for (const answer of founders) assert((await page.locator('#conversation').innerText()).includes(answer.text.trim()));
  await page.locator('#completed-actions').scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(out, 'completed-interview-desktop.png'), animations: 'disabled' });
  passed('completed_live_interview_all_actual_answers', { answers: founders.length, stop_reason: session.stop_reason });

  await page.locator('#open-graph-button').click(); await atRevision(finalRevision);
  await page.locator('#graph-follow-toggle').uncheck();
  for (const revision of revisions) {
    await navigate(revision); const state = states.get(revision), view = views.get(revision);
    if (view.strategy.selected && ['prepared', 'selected'].includes(view.strategy.status)) {
      assert.equal(view.strategy.selection_policy.basis, 'recorded_model_selection');
      assert(view.strategy.candidates.every(candidate => candidate.selection.feasible_rank === null));
      assert((await page.locator('#graph-strategy-content').innerText()).includes(view.strategy.selected.text));
      await panel(`r${revision}-strategy`, revision);
      await panel(`r${revision}-strategy-reason`, revision, page.locator('#graph-strategy-content').getByText('Why this question', { exact: true }));
    } else {
      await panel(`r${revision}-saved-stage`, revision);
    }
    const latestReview = [...state.investigation.events].reverse().find(event => event.kind === 'review');
    if (latestReview) {
      const card = await find(page, '.investigation-event', 'eventId', latestReview.event_id); await open(card);
      assert((await card.innerText()).includes(latestReview.data.summary));
      await panel(`r${revision}-review-${latestReview.data.verdict}`, revision, card);
      const checksGroup = card.locator('.investigation-obligations');
      if (await checksGroup.count()) {
        await open(checksGroup);
        const selectedCheck = latestReview.data.checks?.find(check => check.verdict === 'revise') || latestReview.data.checks?.[0];
        if (selectedCheck) {
          const check = await find(checksGroup, '.investigation-check', 'obligationId', selectedCheck.obligation_id);
          await panel(`r${revision}-review-check`, revision, check.getByText('Review verdict', { exact: true }));
        }
      }
    }
    if (revision === acceptedCorrection) {
      const card = await find(page, '.investigation-event', 'eventId', capabilityReview.event_id); await open(card);
      await open(card.locator('.investigation-obligations'));
      const obligation = await find(card, '.investigation-check', 'obligationId', capabilityObligation.obligation_id);
      assert((await obligation.innerText()).includes(correctedOpportunity.accumulated_capabilities));
      await panel('capability-correction-review', revision, obligation.getByText('Review verdict', { exact: true }));
      if (capabilityClaim?.quote) {
        const claimNode = await find(page, '#graph-canvas [data-node-id]', 'nodeId', capabilityClaim.claim_id); await claimNode.click();
        assert((await page.locator('#graph-inspector').innerText()).includes(capabilityClaim.quote));
        await screenshot(page.locator('#graph-workspace'), 'corrected-capability-evidence-graph.png', revision,
          'Actual attributed claim and graph links; opportunity records are inspected in the review/report, not invented as graph nodes');
        await screenshot(page.locator('#graph-inspector'), 'corrected-capability-exact-quote.png', revision, 'Exact saved founder statement and provenance');
      }
    }
  }
  passed('exact_historical_replay_and_no_future_events', { revisions });
  if (acceptedCorrection !== undefined) passed('accepted_capability_correction_record', { accepted_revision: acceptedCorrection, opportunity_id: opportunityId });
  if (repairPair) passed('actual_rejected_review_and_repaired_commit', {
    rejected_revision: repairPair.rejection.revision, accepted_review_revision: repairPair.acceptance.revision,
    accepted_state_revision: repairPair.commit.revision,
    qualification: 'Review verdicts and a committed state are recorded; a nonzero graph delta is not required or inferred.' });
  passed('model_strategy_uses_recorded_selection_without_invented_ranks');
  assert.deepEqual((await downloaded('#download-graph-button', 'graph-export.json')).nodes, views.get(finalRevision).graph.nodes);
  assert.deepEqual((await downloaded('#download-evolution-button', 'evolution-export.json')).graph, views.get(finalRevision).graph);
  await screenshot(page.locator('#graph-changes'), 'final-answer-cycle-changes.png', finalRevision, `Displayed baseline r${views.get(finalRevision).changes.baseline_revision}`);
  await page.locator('#close-graph-button').click();

  for (const [kind, recordId] of [['answer', founders[0].turn_id], ['finish', null]]) {
    const trigger = recordId ? await find(page, `.explain-button[data-explanation-kind="${kind}"]`, 'recordId', recordId) : page.locator('#explain-finish-button');
    const responsePromise = page.waitForResponse(response => response.url().includes(`/explanations?kind=${kind}`) && response.status() === 200);
    await trigger.click(); const explanation = await (await responsePromise).json();
    assert.equal(explanation.basis, 'recorded_state'); assert.equal(explanation.session_id, sid);
    if (kind === 'answer') assert.equal(explanation.answer.text, founders[0].text);
    await page.locator('#explanation-content .explanation-summary').waitFor();
    await screenshot(page.locator('#explanation-dialog'), `${kind}-explanation-desktop.png`, explanation.as_of_revision, 'Exact historical explanation revision shown in dialog');
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.locator('#explanation-dialog').evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    await screenshot(page.locator('#explanation-dialog'), `${kind}-explanation-mobile.png`, explanation.as_of_revision, 'Historical explanation on mobile');
    await page.setViewportSize({ width: 1440, height: 1050 });
    write(`${kind}-explanation.json`, explanation); await page.locator('#close-explanation-button').click();
  }
  passed('exact_answer_and_finish_explanations');
  await page.locator('#reviewer-tab').click();
  for (const phase of ['pre_interview', 'post_interview', 'comparison']) {
    await page.locator(`[data-evaluation-phase="${phase}"]`).click();
    await page.waitForFunction(phase => document.querySelector(`[data-evaluation-phase="${phase}"]`).getAttribute('aria-selected') === 'true', phase);
    assert.equal(await page.locator('#evaluation-panel .evaluation-unavailable').count(), 0);
    const text = await page.locator('#evaluation-panel').innerText(); assert(!text.includes('[object Object]'));
    if (phase !== 'comparison') {
      assert.equal(await page.locator('#evaluation-panel .evaluation-question').count(), evaluations[phase].questions.length);
      for (const question of evaluations[phase].questions) assert(text.includes(question.question));
    }
    await page.locator('#evaluation-heading').scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(out, `${phase}-evaluation-overview-desktop.png`), animations: 'disabled' });
    captures.push({ file: `${phase}-evaluation-overview-desktop.png`, revision: evaluations[phase]?.source_revision ?? finalRevision, detail: phase, viewport: page.viewportSize() });
    await page.setViewportSize({ width: 390, height: 844 }); await page.locator('#evaluation-heading').scrollIntoViewIfNeeded();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await page.screenshot({ path: path.join(out, `${phase}-evaluation-overview-mobile.png`), animations: 'disabled' });
    await page.setViewportSize({ width: 1440, height: 1050 });
    if (phase === 'post_interview') {
      if (unassessed.length) {
        const gap = page.locator('#evaluation-panel .evaluation-unassessed');
        assert.equal(await gap.count(), 1);
        for (const id of unassessed) assert((await gap.innerText()).includes(id));
        await screenshot(gap, 'unassessed-answer-gap-desktop.png', finalRevision,
          'Incomplete interview processing is explicitly retained as a gap, not counted as evaluated evidence');
        await page.setViewportSize({ width: 390, height: 844 });
        await screenshot(gap, 'unassessed-answer-gap-mobile.png', finalRevision, 'The same explicit gap on mobile');
        await page.setViewportSize({ width: 1440, height: 1050 });
      }
      const question = evaluations.post_interview.questions.find(question => question.evidence.some(claim => claim.claim_id === capabilityClaim?.claim_id)) || evaluations.post_interview.questions[0];
      const card = page.locator('#evaluation-panel .evaluation-question').filter({ has: page.getByRole('heading', { name: question.question, exact: true }) });
      await open(card.locator('.evaluation-evidence-details'));
      const quotes = await card.locator('blockquote').allTextContents(); question.evidence.forEach(claim => assert(quotes.includes(claim.quote)));
      await card.scrollIntoViewIfNeeded();
      await page.screenshot({ path: path.join(out, 'post-evaluation-target-dimensions.png'), animations: 'disabled' });
    }
    passed(`${phase}_evaluation_matches_actual_records`);
  }
  assert.deepEqual((await downloaded('#download-evaluations-button', 'evaluations-export.json')).pre_interview, evaluations.pre_interview);
  assert.deepEqual((await downloaded('#download-report-button', 'report-export.json')).evaluations, evaluations);
  assert.equal(digest((await downloaded('#download-trace-button', 'trace-export.json')).revisions), historyHash);
  const opportunityCard = page.locator('#report .report-section .review-item').filter({ hasText: finalOpportunity.accumulated_capabilities });
  assert.equal(await opportunityCard.count(), 1);
  assert((await opportunityCard.innerText()).includes(finalOpportunity.qualification));
  await opportunityCard.getByText('accumulated capabilities', { exact: false }).first().scrollIntoViewIfNeeded();
  await page.screenshot({ path: path.join(out, 'final-opportunity-capability-and-qualification.png'), animations: 'disabled' });
  passed('graph_investigation_evaluation_report_trace_downloads_match_saved_state');
  passed('opportunity_report_with_exact_qualifications');

  const after = await get(`${api}/trace`);
  assert.equal(after.session.revision, finalRevision); assert.equal(after.session.status, 'finished');
  assert.equal(digest(after.revisions), historyHash); assert.equal(digest(after.session.model_calls), callsHash);
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  passed('final_history_and_model_call_records_unchanged');
  passed('desktop_mobile_read_only_no_browser_errors');
  const result = { passed: integrationComplete, ui_verification_passed: true, integration_complete: integrationComplete,
    outcome: integrationComplete ? 'all_submitted_answers_assessed' : 'partial_integration_unassessed_answer_retained',
    evidence_type: 'actual_finished_Gemini_interview_GET_only', session_id: sid,
    final_revision: finalRevision, stop_reason: session.stop_reason, founder_answers: founders.length,
    assessed_answers: founders.length - unassessed.length, unassessed_answer_ids: unassessed,
    last_error_revision: [...before.revisions].reverse().find(state => state.status === 'error')?.revision ?? null,
    model_call_records: session.model_calls.length, saved_history_revisions: before.revisions.length,
    capability_correction: capabilityCorrection,
    review_repair: repairPair ? { status: 'recorded', rejected_revision: repairPair.rejection.revision,
      accepted_review_revision: repairPair.acceptance.revision, accepted_state_revision: repairPair.commit.revision }
      : { status: 'not_recorded', qualification: 'No same-cycle rejected review, accepted review, and matching commit sequence is recorded.' },
    provider_calls_issued_by_harness: 0, browser_write_requests: 0, checks, milestones: milestoneRows,
    history_sha256: historyHash, model_calls_sha256: callsHash, errors, blocked_requests: blocked,
    captures, api_reads: apiReads, browser_api_reads: [...browserReads].sort(),
    interpretation_limits: ['Actual model outputs about a synthetic venture; not evidence of real customer traction.',
      'Review acceptance is a saved decision, not a semantic accuracy score.',
      'Opportunity paths are reported separately; current graph node types do not include opportunities.',
      'Each graph change panel uses its displayed baseline; no fabricated intermediary state is substituted.'],
    runtime: { node: process.execPath, playwright_module: process.env.PLAYWRIGHT_MODULE || 'playwright', chrome_path: process.env.CHROME_PATH || 'Playwright default' } };
  write('verification.json', result);
  console.log(JSON.stringify({ passed: integrationComplete, ui_verification_passed: true, checks: checks.length,
    final_revision: finalRevision, answers: founders.length, unassessed_answers: unassessed.length, output: out }));
  await browser.close();
})().catch(async error => {
  if (out && ownsOutput) fs.writeFileSync(path.join(out, 'failure.json'), JSON.stringify({ passed: false, ui_verification_passed: false, error: error.stack }, null, 2));
  console.error(error); if (browser) await browser.close(); process.exitCode = 1;
});
