// Read-only visibility checks for an explicitly blocked live preparation.
// This never claims a finished interview or substitutes missing evaluations.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { createHash } = require('node:crypto');
let browser, out, ownsOutput = false;
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

(async () => {
  assert(process.env.BLOCKED_SESSION_URL && process.env.BLOCKED_BROWSER_EVIDENCE_DIR);
  const url = new URL(process.env.BLOCKED_SESSION_URL), sid = url.searchParams.get('session');
  assert(['127.0.0.1', 'localhost', '[::1]'].includes(url.hostname));
  assert(/^session_[a-zA-Z0-9_-]+$/.test(sid || ''));
  const revision = Number(process.env.BLOCKED_REVISION), expectedCalls = Number(process.env.BLOCKED_EXPECTED_MODEL_CALLS);
  assert(Number.isInteger(revision) && revision > 0 && Number.isInteger(expectedCalls) && expectedCalls > 0);
  const milestones = JSON.parse(process.env.BLOCKED_MILESTONES || 'null');
  assert(Array.isArray(milestones) && milestones.length && milestones.every(value => Number.isInteger(value) && value <= revision));
  const revisions = [...new Set([...milestones, revision])].sort((a, b) => a - b);
  out = path.resolve(process.env.BLOCKED_BROWSER_EVIDENCE_DIR);
  assert(!fs.existsSync(out) || fs.readdirSync(out).length === 0, 'Use a fresh empty evidence directory.');
  fs.mkdirSync(out, { recursive: true }); ownsOutput = true;
  const write = (name, value) => fs.writeFileSync(path.join(out, name), JSON.stringify(value, null, 2));
  const api = `/api/sessions/${sid}`, reads = [];
  const get = async endpoint => {
    reads.push(endpoint); const response = await fetch(new URL(endpoint, url), { method: 'GET', redirect: 'error' });
    assert(response.ok, `GET ${endpoint}: ${response.status}`); return response.json();
  };
  const health = await get('/api/health'); assert.equal(health.mode, 'live');
  const before = await get(`${api}/trace`), session = before.session;
  assert.equal(session.revision, revision); assert.equal(session.status, 'error'); assert.equal(session.mode, 'live');
  assert.equal(session.model_calls.length, expectedCalls); assert.equal(session.investigation.phase, 'blocked');
  assert.equal(session.transcript.length, 0); assert.equal(session.prepared_question, null); assert.equal(session.pending_question, null);
  const evaluations = await get(`${api}/evaluations`);
  assert.deepEqual(evaluations, { pre_interview: null, post_interview: null, comparison: null });
  const historyHash = digest(before.revisions), callsHash = digest(session.model_calls);
  const states = new Map(before.revisions.map(state => [state.revision, state])), views = new Map();
  for (const selected of revisions) {
    const state = states.get(selected); assert(state, `Missing saved revision ${selected}`);
    const view = await get(`${api}/evolution?revision=${selected}`);
    assert.equal(view.as_of_revision, selected); assert.equal(view.graph.as_of_revision, selected);
    assert.deepEqual(view.investigation.events, state.investigation.events);
    assert(view.investigation.events.every(event => event.revision <= selected));
    for (const [rows, key] of [[state.venture.claims, 'claim_id'], [state.venture.conditions, 'condition_id'],
      [state.venture.hypotheses, 'hypothesis_id'], [state.plan.targets, 'target_id'], [state.context_graph.nodes, 'node_id']]) {
      for (const record of rows) {
        const node = view.graph.nodes.find(node => node.id === record[key]); assert(node);
        for (const [name, value] of Object.entries(record)) assert.deepEqual(node.record[name], value);
      }
    }
    assert.equal(view.strategy.selected, null, 'No accepted opening exists during these preparation stages');
    views.set(selected, view); write(`evolution-r${selected}.json`, view);
  }
  const commits = session.investigation.events.filter(event => event.kind === 'accepted');
  const initialCommit = commits.find(event => event.data.kind === 'initialize'); assert(initialCommit);
  const initialAcceptance = [...session.investigation.events].reverse().find(event => event.kind === 'review'
    && event.revision < initialCommit.revision && event.cycle === initialCommit.cycle
    && event.data.proposal_kind === 'initialize' && event.data.verdict === 'accept');
  const initialRejection = session.investigation.events.find(event => event.kind === 'review'
    && event.revision < initialAcceptance.revision && event.cycle === initialAcceptance.cycle
    && event.data.proposal_kind === 'initialize' && event.data.verdict === 'revise');
  assert(initialRejection && initialAcceptance);
  assert.equal(states.get(initialRejection.revision).venture.claims.length, 0);
  assert.equal(states.get(initialAcceptance.revision).venture.claims.length, 0);
  assert(states.get(initialCommit.revision).venture.claims.length > 0);
  assert.deepEqual(session.venture, states.get(initialCommit.revision).venture, 'Unaccepted refinement must not replace accepted venture state');
  assert.deepEqual(session.plan.targets, states.get(initialCommit.revision).plan.targets);
  assert.deepEqual(session.context_graph, states.get(initialCommit.revision).context_graph);
  write('trace-before.json', before); write('evaluations-unavailable.json', evaluations);
  const checks = [], captures = [], errors = [], blocked = [], browserReads = new Set();
  const pass = (name, detail = {}) => checks.push({ check: name, passed: true, ...detail });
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
  const atRevision = selected => page.waitForFunction(selected => document.querySelector('#graph-dialog').dataset.asOfRevision === String(selected)
    && document.querySelector('#graph-loading').hidden && document.querySelector('#graph-error').hidden, selected);
  const find = async (scope, selector, key, value) => {
    const nodes = scope.locator(selector), index = await nodes.evaluateAll((nodes, args) => nodes.findIndex(node => node.dataset[args.key] === args.value), { key, value });
    assert(index >= 0, `Missing ${key} ${value}`); return nodes.nth(index);
  };
  const open = async locator => { if (!await locator.evaluate(node => node.open)) await locator.locator(':scope > summary').click(); };
  const align = async locator => locator.evaluate(node => {
    const scroller = document.querySelector('#graph-strategy-content');
    scroller.scrollTop += node.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  });
  const capture = async (locator, filename, selected, detail) => {
    await locator.screenshot({ path: path.join(out, filename), animations: 'disabled' });
    captures.push({ file: filename, revision: selected, detail, viewport: page.viewportSize() });
  };
  const panel = async (name, selected, anchor) => {
    if (anchor) await align(anchor);
    await page.locator('#graph-dialog').evaluate(node => { node.scrollTop = 0; });
    await capture(page.locator('#graph-dialog'), `${name}-revision-desktop.png`, selected, 'Exact selected revision and recorded panel');
    await capture(page.locator('#graph-strategy'), `${name}-detail-desktop.png`, selected, 'Readable saved record');
    await page.setViewportSize({ width: 390, height: 844 }); if (anchor) await align(anchor);
    assert.equal(await page.locator('#graph-dialog').evaluate(node => node.scrollWidth <= node.clientWidth + 1), true);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
    await capture(page.locator('#graph-strategy'), `${name}-mobile.png`, selected, 'Same saved record on mobile');
    await page.setViewportSize({ width: 1440, height: 1050 }); if (anchor) await align(anchor);
  };
  await page.goto(url.href); await page.waitForFunction(() => document.querySelector('#session-status').textContent === 'ERROR');
  assert.match(await page.locator('#session-mode').innerText(), /live/i);
  assert.equal(await page.locator('#contrast-demo-panel').isVisible(), false);
  assert.equal(await page.locator('#answer-form').isVisible(), false);
  await capture(page.locator('#session-view'), 'blocked-preparation-interview-view.png', revision, 'Actual error before any opening or interview');
  pass('blocked_preparation_no_opening_answers_or_evaluations');
  await page.locator('#open-graph-button').click(); await atRevision(revision);
  await page.locator('#graph-follow-toggle').uncheck();
  let retrievalChecked = false, researchChecked = false, suggestionsChecked = false, reviewsChecked = 0;
  for (const selected of revisions) {
    const view = views.get(selected), state = states.get(selected);
    await page.locator('#graph-revision-select').selectOption(String(selected)); await atRevision(selected);
    assert.equal(await page.locator('#graph-follow-toggle').isChecked(), false);
    const ids = await page.locator('.investigation-event').evaluateAll(nodes => nodes.map(node => node.dataset.eventId));
    assert.deepEqual(ids, view.investigation.events.map(event => event.event_id));
    await page.locator('#graph-strategy-content details').evaluateAll(nodes => nodes.forEach(node => { node.open = false; }));
    await page.locator('#graph-strategy-content').evaluate(node => { node.scrollTop = 0; });
    await panel(`r${selected}-saved-stage`, selected);
    const current = state.investigation.events.find(event => event.revision === selected)
      || (selected === initialCommit.revision ? initialAcceptance : null);
    if (current) {
      const card = await find(page, '.investigation-event', 'eventId', current.event_id); await open(card);
      if (current.kind === 'review') {
        assert((await card.innerText()).includes(current.data.summary));
        for (const issue of current.data.issues || []) assert((await card.innerText()).includes(issue.issue));
        await panel(`r${selected}-review-${current.data.verdict}`, selected, card); reviewsChecked += 1;
        const firstIssue = card.locator('.investigation-review-issue').first();
        if (await firstIssue.count()) await panel(`r${selected}-required-change`, selected, firstIssue);
        const assessment = card.locator('.requirement-assessment');
        if (await assessment.count()) {
          await open(assessment); const row = assessment.locator('.requirement-assessment-row').first();
          if (await row.count()) await panel(`r${selected}-source-only-assessment`, selected, row);
        }
      }
      if (current.kind === 'retrieval') {
        await open(page.locator('#graph-rag-trail'));
        assert((await page.locator('#graph-rag-content').innerText()).includes(current.data.query));
        const passage = page.locator('#graph-rag-content .graph-passage').first(); assert(await passage.count()); await open(passage);
        const saved = view.graph.lookups.flatMap(lookup => lookup.chunks || []).map(chunk => chunk.text);
        assert(saved.includes(await passage.locator('blockquote').textContent()));
        await capture(passage, `r${selected}-actual-RAG-passage.png`, selected, 'Actual retrieved passage and source metadata');
        retrievalChecked = true;
      }
      if (current.kind === 'research') {
        const record = view.investigation.research.find(record => record.research_id === current.data.research_id); assert(record);
        const research = await find(card, '.investigation-research', 'researchId', record.research_id);
        assert((await research.innerText()).includes(record.query)); assert((await research.innerText()).includes(record.summary));
        assert.match(await research.innerText(), /CONTEXT, NOT FOUNDER EVIDENCE/);
        const sourceUrls = await research.locator('.investigation-source a').evaluateAll(nodes => nodes.map(node => node.href));
        record.sources.forEach(source => assert(sourceUrls.includes(new URL(source.url).href)));
        assert.equal(await research.locator('.investigation-finding').count(), record.findings.length);
        for (let index = 0; index < record.findings.length; index += 1) assert.equal(await research.locator('.investigation-finding').nth(index).locator(':scope > p').textContent(), record.findings[index].text);
        await panel(`r${selected}-public-research`, selected, research);
        if (record.findings.length) await panel(`r${selected}-grounded-finding`, selected, research.locator('.investigation-finding').first());
        if (record.search_entry_point_html?.trim()) {
          const suggestions = research.locator('.investigation-search-entrypoint'); await open(suggestions);
          const frame = suggestions.locator('iframe'), srcdoc = await frame.getAttribute('srcdoc');
          assert.equal(await frame.getAttribute('sandbox'), '');
          assert(srcdoc.includes("default-src 'none'") && srcdoc.includes("script-src 'none'"));
          assert(!/<script\b|<iframe\b|<img\b|\son[a-z]+\s*=/i.test(srcdoc));
          const urls = await suggestions.locator(':scope > a').evaluateAll(nodes => nodes.map(node => node.href));
          assert(urls.every(value => ['https:', 'http:'].includes(new URL(value).protocol)));
          await panel(`r${selected}-saved-search-suggestions`, selected, suggestions); suggestionsChecked = true;
        }
        if (record.passages?.length) {
          const passage = record.passages[0], projected = view.graph.nodes.find(node => node.id === passage.chunk_id);
          assert.equal(projected.group, 'context'); assert.equal(projected.record.text, passage.text);
          const node = await find(page, '#graph-canvas [data-node-id]', 'nodeId', passage.chunk_id); await node.click();
          assert.equal(await page.locator('#graph-inspector blockquote').textContent(), passage.text);
          await capture(page.locator('#graph-inspector'), `r${selected}-research-source-inspector.png`, selected, 'Saved public context passage, not applicant evidence');
        }
        researchChecked = true;
      }
    }
    if (selected === initialCommit.revision) {
      const target = view.graph.nodes.find(node => node.kind === 'target'); assert(target);
      await (await find(page, '#graph-canvas [data-node-id]', 'nodeId', target.id)).click();
      await capture(page.locator('#graph-workspace'), 'initial-accepted-graph.png', selected, 'Real initial accepted graph; acceptance does not establish semantic correctness');
    }
  }
  assert(retrievalChecked && researchChecked && reviewsChecked >= 3);
  pass('exact_history_replay_without_future_events', { revisions });
  pass('initial_rejection_review_acceptance_and_commit', { rejected: initialRejection.revision, accepted_review: initialAcceptance.revision, commit: initialCommit.revision });
  pass('saved_rag_query_and_exact_passage'); pass('saved_research_sources_findings_and_context');
  if (suggestionsChecked) pass('saved_search_suggestions_isolated');
  pass('rejected_refinement_issues_visible', { reviews_inspected: reviewsChecked });
  assert.equal(await page.locator('#graph-strategy-content').getAttribute('data-strategy-status'), 'error');
  assert((await page.locator('#graph-strategy-content').innerText()).includes(session.error));
  await capture(page.locator('#graph-workspace'), 'blocked-accepted-graph-preserved.png', revision, 'Accepted graph remains available after failed refinement');
  await page.locator('#close-graph-button').click(); await page.locator('#reviewer-tab').click();
  await page.locator('#evaluation-pre-tab').click();
  assert.equal(await page.locator('#evaluation-panel .evaluation-unavailable').count(), 1);
  assert.equal(await page.locator('#evaluation-post-tab').isDisabled(), true);
  assert.equal(await page.locator('#evaluation-comparison-tab').isDisabled(), true);
  await capture(page.locator('#evaluation-workspace'), 'evaluations-unavailable.png', revision, 'No pre/post evaluation is fabricated for blocked preparation');
  pass('missing_evaluations_explicit_and_unavailable');
  const after = await get(`${api}/trace`);
  assert.equal(after.session.revision, revision); assert.equal(after.session.status, 'error');
  assert.equal(digest(after.revisions), historyHash); assert.equal(digest(after.session.model_calls), callsHash);
  assert.deepEqual(errors, []); assert.deepEqual(blocked, []);
  pass('accepted_state_unchanged_by_rejected_refinements'); pass('history_and_model_call_records_unchanged');
  pass('desktop_mobile_GET_only_no_browser_errors');
  const result = { passed: false, ui_verification_passed: true, integration_complete: false,
    outcome: 'blocked_preparation_no_interview_or_evaluations', scope: 'read_only_blocked_preparation_visibility',
    session_id: sid, revision, status: session.status, saved_history_revisions: before.revisions.length,
    model_call_records: session.model_calls.length, provider_calls_issued_by_harness: 0, browser_write_requests: 0,
    questions: 0, answers: 0, evaluations, checks, captures, errors, blocked_requests: blocked,
    history_sha256: historyHash, model_calls_sha256: callsHash, api_reads: reads, browser_api_reads: [...browserReads].sort(),
    interpretation_limits: ['A blocked preparation is not a completed pipeline pass.',
      'Accepted initial records can still contain semantic overclaims; these UI checks do not validate model judgments.',
      'Rejected refinements and their issues remain recorded without replacing accepted evidence.',
      'No interview question, founder answer or evaluation is fabricated.'],
    runtime: { node: process.execPath, playwright_module: process.env.PLAYWRIGHT_MODULE || 'playwright', chrome_path: process.env.CHROME_PATH || 'Playwright default' } };
  write('verification.json', result);
  console.log(JSON.stringify({ passed: false, ui_verification_passed: true, outcome: result.outcome, checks: checks.length, output: out }));
  await browser.close();
})().catch(async error => {
  if (out && ownsOutput) fs.writeFileSync(path.join(out, 'failure.json'), JSON.stringify({ passed: false, ui_verification_passed: false, error: error.stack }, null, 2));
  console.error(error); if (browser) await browser.close(); process.exitCode = 1;
});
