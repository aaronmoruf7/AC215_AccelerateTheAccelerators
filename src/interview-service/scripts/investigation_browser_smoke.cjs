// GET-only UI/security checks using explicit synthetic investigation projections.
// Supply a saved local demo session; no interview or research call is generated.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
let browser;

(async () => {
  assert(process.env.INVESTIGATION_SESSION_URL, 'Set INVESTIGATION_SESSION_URL to a saved local demo session.');
  const url = new URL(process.env.INVESTIGATION_SESSION_URL);
  assert(['localhost', '127.0.0.1', '[::1]'].includes(url.hostname));
  const sid = url.searchParams.get('session'); assert(sid);
  const get = async route => { const response = await fetch(new URL(route, url)); assert(response.ok); return response.json(); };
  assert.equal((await get('/api/health')).mode, 'demo', 'This synthetic UI fixture requires demo mode.');
  const api = `/api/sessions/${sid}`;
  const before = await get(`${api}/trace`);
  const current = await get(`${api}/evolution`);
  const readyRevision = current.timeline.find(row => row.status === 'ready').revision;
  const activeRevision = [...current.timeline].reverse().find(row => row.status === 'active' && row.revision < current.as_of_revision)?.revision;
  assert(activeRevision, 'Supply a saved demo with at least one later revision.');
  const ready = await get(`${api}/evolution?revision=${readyRevision}`);
  const active = await get(`${api}/evolution?revision=${activeRevision}`);
  const targetId = current.graph.targets[0].target_id;
  const event = (id, kind, data, revision = current.as_of_revision) => ({ event_id: id, kind, data, revision, cycle: 1, timestamp: '2026-10-19T12:00:00Z' });
  const research = { research_id: 'research_fixture', query: 'Synthetic public research query', summary: 'FUTURE_RESEARCH_MARKER: external context only.',
    retrieved_at: '2026-10-19T12:00:00Z', grounding_status: 'grounded',
    sources: [{ source_id: 'public_fixture', url: 'https://example.org/source', title: 'Synthetic public source' }],
    findings: [{ text: 'A public consideration, not an applicant fact. <img src=x onerror="window.__injected=1">', source_ids: ['public_fixture'] }],
    search_queries: ['Synthetic public research query'], limitations: ['Synthetic test fixture; no web research occurred.'],
    search_entry_point_html: '<div style="padding:8px"><style>body{color:#31404a}@import url(https://example.org/never-fetch.css);</style><a href="https://www.google.com/search?q=synthetic">Saved Google search</a><a href="javascript:parent.__injected=1">Unsafe URL</a><script>parent.__injected=1</script><img src="https://example.org/never-fetch.png" onerror="parent.__injected=1"><iframe src="https://example.org/never-frame"></iframe></div>' };
  const investigation = { version: 'investigation_v1', cycle: 1, phase: 'revision_pending', basis: 'recorded_state', as_of_revision: current.as_of_revision,
    events: [event('action_fixture', 'strategy', { action: 'research', rationale: 'Resolve an information gap before another question.', target_ids: [targetId], expected_information: 'Public context only.' }),
      event('research_event_fixture', 'research', { research_id: research.research_id }),
      event('review_fixture', 'review', { verdict: 'revise', summary: 'Keep context separate from company evidence.', issues: [{ record_id: targetId, issue: 'Source attribution is unclear.', required_change: 'Label this as public context.' }], supports: [] })],
    research: [research, { research_id: 'ungrounded_fixture', query: 'No sources fixture', summary: 'Ungrounded saved output', grounding_status: 'ungrounded', sources: [], findings: [], limitations: ['No grounding metadata.'] }],
    pending: { action: 'revise' }, review_feedback: { verdict: 'revise' }, budget: { max_research_calls: 2, research_calls: 1 } };
  const latest = structuredClone(current);
  latest.investigation = investigation;
  latest.graph.status = 'error'; latest.strategy = { ...latest.strategy, status: 'error', selected: null, candidates: [], error: 'Synthetic pending-stage failure' };
  Object.assign(latest.timeline.find(row => row.revision === latest.as_of_revision), { status: 'error', stage: 'error', label: 'Saved error; stage incomplete' });
  ready.investigation = { ...structuredClone(investigation), as_of_revision: readyRevision, phase: 'strategy', events: [event('early_action', 'strategy', { action: 'ask', rationale: 'Early saved inquiry.' }, readyRevision)], research: [], pending: null, review_feedback: null, budget: { max_research_calls: 2, research_calls: 0 } };
  active.investigation = { ...structuredClone(investigation), as_of_revision: activeRevision, events: investigation.events.map(event => ({ ...event, revision: activeRevision })) };
  active.strategy.selection_policy = { available: true, selector: 'gemini_strategy_v1', basis: 'recorded_model_selection', ordering: [], rules: ['Saved model-selected action.'], limits: 'No deterministic ranking is reconstructed.' };
  active.strategy.candidates = active.strategy.candidates.map(candidate => ({ ...candidate, selection: { selected: candidate.candidate_id === active.strategy.selected.candidate_id, status: candidate.candidate_id === active.strategy.selected.candidate_id ? 'model_selected' : 'recorded_alternative', feasible_rank: null, sort_key: null, why_not_selected: null } }));

  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1050 }, reducedMotion: 'reduce' });
  const blocked = [], errors = [];
  await context.route('**/*', async route => {
    const request = route.request(), requestUrl = new URL(request.url());
    if (request.method() !== 'GET' || requestUrl.origin !== url.origin) { blocked.push(request.url()); return route.abort(); }
    return route.continue();
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
  await page.route(`**${api}/evolution*`, async route => {
    const revision = new URL(route.request().url()).searchParams.get('revision');
    const fixture = Number(revision) === readyRevision ? ready : Number(revision) === activeRevision ? active : latest;
    return route.fulfill({ json: fixture });
  });
  await page.goto(url.href);
  await page.waitForFunction(() => !document.querySelector('#open-graph-button').disabled);
  await page.locator('#open-graph-button').click();
  const atRevision = revision => page.waitForFunction(revision => document.querySelector('#graph-dialog').dataset.asOfRevision === String(revision) && document.querySelector('#graph-loading').hidden, revision);
  await atRevision(current.as_of_revision);
  assert.equal(await page.locator('#graph-strategy-content').getAttribute('data-strategy-status'), 'error');
  assert.match(await page.locator('#graph-investigation-loop').innerText(), /Source attribution is unclear/);
  await page.locator('[data-event-id="research_event_fixture"] > summary').click();
  assert.match(await page.locator('[data-research-id="research_fixture"]').innerText(), /PUBLIC RESEARCH/);
  await page.locator('.investigation-search-entrypoint > summary').click();
  const iframe = page.locator('.investigation-search-frame'); await iframe.scrollIntoViewIfNeeded();
  assert.equal(await iframe.getAttribute('sandbox'), '');
  const srcdoc = await iframe.getAttribute('srcdoc');
  assert(srcdoc.includes("script-src 'none'"));
  assert(!srcdoc.includes('<script>') && !srcdoc.includes('<img') && !srcdoc.includes('javascript:') && !srcdoc.includes('<iframe'));
  assert.equal(await page.locator('.investigation-search-entrypoint > a').getAttribute('href'), 'https://www.google.com/search?q=synthetic');
  assert.equal(await page.evaluate(() => window.__injected || null), null);
  assert.equal(await page.locator('#graph-investigation-loop script, #graph-investigation-loop img').count(), 0);
  await page.locator('details[data-research-id="ungrounded_fixture"] > summary').click();
  assert.match(await page.locator('details[data-research-id="ungrounded_fixture"]').innerText(), /Treat this research as ungrounded context/);
  const out = path.resolve(process.env.INVESTIGATION_EVIDENCE_DIR || 'evidence/investigation-browser'); fs.mkdirSync(out, { recursive: true });
  await page.locator('#graph-dialog').screenshot({ path: path.join(out, 'investigation-desktop.png'), animations: 'disabled' });
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.locator('#graph-dialog').evaluate(element => element.scrollWidth <= element.clientWidth + 1), true);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
  await page.locator('#graph-dialog').screenshot({ path: path.join(out, 'investigation-mobile.png'), animations: 'disabled' });
  await page.setViewportSize({ width: 1440, height: 1050 });
  latest.graph.status = 'processing'; latest.strategy.status = 'pending'; latest.strategy.error = null;
  Object.assign(latest.timeline.find(row => row.revision === latest.as_of_revision), { status: 'processing', stage: 'investigation_review', label: 'Proposal review saved' });
  await page.locator('#refresh-graph-button').click(); await atRevision(current.as_of_revision);
  assert.equal(await page.locator('#graph-strategy-content').getAttribute('data-strategy-status'), 'pending');
  assert.equal(await page.locator('#graph-investigation-loop').count(), 1);
  await page.locator('#graph-revision-select').selectOption(String(readyRevision)); await atRevision(readyRevision);
  assert(!((await page.locator('#graph-investigation-loop').innerText()).includes('FUTURE_RESEARCH_MARKER')));
  assert.equal(await page.locator('.investigation-research').count(), 0);
  await page.locator('#graph-revision-select').selectOption(String(activeRevision)); await atRevision(activeRevision);
  await page.locator('.evolution-alternatives > summary').click();
  const alternatives = await page.locator('.evolution-alternatives').innerText();
  assert(!alternatives.includes('feasible rank') && !alternatives.includes('Exact candidate and ranking'));
  assert(alternatives.includes('Exact recorded candidate'));
  await page.locator('#close-graph-button').click();
  const after = await get(`${api}/trace`);
  assert.equal(after.session.revision, before.session.revision);
  assert.deepEqual(after.session.model_calls, before.session.model_calls);
  assert.deepEqual(after.revisions, before.revisions);
  assert.deepEqual(blocked, []); assert.deepEqual(errors, []);
  const result = { passed: true, fixture: 'synthetic_investigation_projection', read_only: true, model_calls: 0,
    checks: ['error_research_review_visible', 'pending_research_review_visible', 'public_context_provenance', 'ungrounded_label', 'script_url_resource_isolation', 'separate_safe_search_links', 'mobile_fit', 'historical_no_future_research', 'model_selection_not_ranked', 'stored_history_unchanged'], browser_errors: errors, blocked_requests: blocked };
  fs.writeFileSync(path.join(out, 'verification.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
