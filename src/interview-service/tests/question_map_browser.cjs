// Credential-free question-map browser checks. Only checkout assets are served;
// every fetch is intercepted and no running interview/server/provider is used.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const assets = path.join(__dirname, '../src/interviewer/static');
const origin = 'http://question-map-fixture.test';
const output = process.env.QUESTION_MAP_OUTPUT_DIR;
const checks = [];
const application = 'SYNTHETIC CASE: We help machine shops prepare quotations. Two unpaid pilots are testing a prototype; engineering effort and willingness to pay have not been measured.';
const team = 'Two synthetic founders with manufacturing and software experience.';
const unsafe = '<img src=x onerror="window.fixtureUnsafeExecuted=true">';
let browser;

async function capture(page, name) {
  if (output) fs.writeFileSync(path.join(output, `${name}.png`), await page.screenshot({ fullPage: true }), { flag: 'wx' });
}

async function fixture(query = '') {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const external = [], errors = [];
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    const file = url.pathname === '/question-map' ? 'question-map.html' : url.pathname.replace(/^\/static\//, '');
    if (url.origin !== origin || (url.pathname !== '/question-map' && !url.pathname.startsWith('/static/'))
        || file.includes('/') || !fs.existsSync(path.join(assets, file))) {
      external.push(url.href); await route.abort(); return;
    }
    await route.fulfill({ body: fs.readFileSync(path.join(assets, file)), contentType: file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html' });
  });
  await context.addInitScript(() => {
    // A preexisting interview and draft must not be adopted or changed by this page.
    localStorage.setItem('aperture:current-session', 'existing-interview');
    localStorage.setItem('aperture:draft:existing-interview', 'An unsent existing interview answer.');
    window.fixtureRequests = [];
    window.fixtureResponse = (id, body, status = 200) => {
      const request = window.fixtureRequests.find(item => item.id === id);
      if (!request || request.settled) throw new Error(`Unexpected fixture response ${id}`);
      request.settled = true;
      request.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }));
    };
    window.fetch = (url, options = {}) => new Promise(resolve => {
      window.fixtureRequests.push({ id: window.fixtureRequests.length + 1,
        path: new URL(url, location.href).pathname, method: options.method || 'GET',
        body: options.body ? JSON.parse(options.body) : null, settled: false, resolve });
    });
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  await page.clock.install({ time: new Date('2026-10-23T16:00:00Z') });
  await page.goto(`${origin}/question-map${query}`);
  await page.locator('#map-form').waitFor();
  return {
    page,
    async close() {
      assert.deepEqual(external, [], 'No app-server/provider/external network requests are allowed');
      assert.deepEqual(errors, [], 'No browser runtime errors');
      assert.equal(await page.evaluate(() => localStorage.getItem('aperture:current-session')), 'existing-interview');
      assert.equal(await page.evaluate(() => localStorage.getItem('aperture:draft:existing-interview')), 'An unsent existing interview answer.');
      assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET' && r.path.startsWith('/api/sessions'))), false, 'Question maps must never write an existing interview');
      await context.close();
    },
  };
}

async function nextRequest(page, method, requestPath, after = 0) {
  const match = { method, requestPath, after };
  await page.waitForFunction(({ method, requestPath, after }) => window.fixtureRequests.some(r => r.id > after && r.method === method && r.path === requestPath && !r.settled), match);
  return page.evaluate(({ method, requestPath, after }) => {
    const request = window.fixtureRequests.find(r => r.id > after && r.method === method && r.path === requestPath && !r.settled);
    return { id: request.id, body: request.body };
  }, match);
}
async function respond(page, request, body, status = 200) {
  await page.evaluate(({ id, body, status }) => window.fixtureResponse(id, body, status), { id: request.id, body, status });
}
async function generate(page) {
  await page.locator('#map-application').fill(application);
  if (!await page.locator('#map-team-context').isVisible()) await page.locator('.map-optional > summary').click();
  await page.locator('#map-team-context').fill(team);
  await page.locator('#map-profile-name').fill('Synthetic investor preparation');
  await page.locator('#map-generate').click();
  const request = await nextRequest(page, 'POST', '/api/question-maps');
  assert.deepEqual(request.body, { application, team_context: team, profile_name: 'Synthetic investor preparation' });
  assert.equal(await page.locator('#map-progress').isVisible(), true);
  assert.equal(await page.locator('#map-generate').isDisabled(), true);
  return request;
}

function mapRecord(overrides = {}) {
  const evidence = [
    { id: 'E1', quote: 'We help machine shops prepare quotations.', source: 'application' },
    { id: 'E2', quote: 'Two unpaid pilots are testing a prototype', source: 'application' },
    { id: 'E3', quote: 'engineering effort and willingness to pay have not been measured.', source: 'application' },
    { id: 'E4', quote: team, source: 'team_context' },
  ];
  const hypotheses = Array.from({ length: 5 }, (_, index) => ({
    id: `H${index + 1}`, statement: `Provisional possibility ${index + 1}: a workflow change may matter.`,
    evidence_ids: [`E${index % evidence.length + 1}`],
    uncertainty: `Uncertainty ${index + 1}: its effect has not been measured.`,
  }));
  const questions = Array.from({ length: 7 }, (_, index) => ({
    id: `Q${index + 1}`, text: `Question ${index + 1}: what did the customer actually observe?`,
    hypothesis_ids: [`H${index % hypotheses.length + 1}`], evidence_ids: [`E${index % evidence.length + 1}`],
    rationale: `Clarify the evidence for provisional possibility ${index % hypotheses.length + 1}.`,
  }));
  return {
    id: 'qm_00000000000000000000000000000001', schema_version: 1, status: 'ready',
    created_at: '2026-10-23T16:00:00Z', updated_at: '2026-10-23T16:00:10Z',
    input: { application, team_context: team, profile_name: 'Synthetic investor preparation' },
    model: 'synthetic-fixture-no-provider', basis: 'proposal_only',
    evidence_provenance: 'founder_reported_unverified', hypothesis_status: 'provisional',
    limitations: ['No research or retrieval was performed.', 'Company statements are founder-reported and unverified.'],
    result: { title: 'Synthetic quotation workflow question map', summary: 'A provisional proposal map with unresolved customer and delivery questions.', evidence, hypotheses, questions },
    error: null, ...overrides,
  };
}

async function rendered(page) {
  await page.locator('#map-results').waitFor({ state: 'visible' });
  await page.waitForFunction(() => document.querySelectorAll('#map-questions .question-card').length >= 5);
}

(async () => {
  if (output) fs.mkdirSync(output); // Fresh output only; never replace evidence.
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  {
    const f = await fixture(); const { page } = f; const saved = mapRecord();
    const request = await generate(page);
    await page.clock.fastForward(5000);
    assert.equal(await page.locator('#map-generate').isDisabled(), true);
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'POST').length), 1);
    await respond(page, request, saved); await rendered(page);
    assert.equal(await page.locator('#map-questions .question-card').count(), 7);
    assert.equal(await page.locator('#map-graph [data-node-id]').count(), 16);
    assert.ok(await page.locator('#map-graph [data-edge-id]').count() >= 12, 'Graph must draw the actual evidence/hypothesis/question relationships');
    assert.match(await page.locator('#map-results').innerText(), /provisional/i);
    assert.match(await page.locator('#map-results').innerText(), /unverified|founder.reported/i);
    await page.locator('#map-graph [data-node-id="H2"]').click();
    assert.match(await page.locator('#map-inspector').innerText(), /Provisional possibility 2/);
    assert.match(await page.locator('#map-inspector').innerText(), /Uncertainty 2/);
    const question = page.locator('#map-graph [data-node-id="Q3"]');
    await question.focus(); await question.press('Enter');
    assert.match(await page.locator('#map-inspector').innerText(), /Question 3:/);
    const connection = page.locator('#map-graph [data-edge-id]').first();
    await connection.focus(); await connection.press('Enter');
    assert.equal(await connection.getAttribute('aria-pressed'), 'true');
    assert.match(await page.locator('#map-inspector').innerText(), /MODEL.PROPOSED CONNECTION/);
    assert.ok((await page.locator('#map-inspector').innerText()).includes(saved.result.evidence[0].quote));
    assert.equal(new URL(page.url()).searchParams.get('map'), saved.id);
    assert.equal(await page.locator('#map-generate').isEnabled(), true);
    await capture(page, 'synthetic-map-desktop');
    await page.setViewportSize({ width: 390, height: 844 });
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true, 'Mobile page must not overflow horizontally');
    assert.equal(await page.locator('#map-questions .question-card').count(), 7);
    await capture(page, 'synthetic-map-mobile');
    await f.close(); checks.push('generation_graph_selection_provisional_labels_and_mobile_layout');
  }
  {
    const saved = mapRecord(); const f = await fixture(`?map=${saved.id}`); const { page } = f;
    const request = await nextRequest(page, 'GET', `/api/question-maps/${saved.id}`);
    await respond(page, request, saved); await rendered(page);
    assert.equal(await page.locator('#map-application').inputValue(), application);
    assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
    await f.close(); checks.push('saved_map_restore_is_read_only');
  }
  {
    const saved = mapRecord(); const f = await fixture(`?map=${saved.id}`); const { page } = f;
    const request = await nextRequest(page, 'GET', `/api/question-maps/${saved.id}`);
    await respond(page, request, { ...saved, status: 'pending', result: null });
    await page.clock.fastForward(5000);
    const refresh = await nextRequest(page, 'GET', `/api/question-maps/${saved.id}`, request.id);
    await respond(page, refresh, saved); await rendered(page);
    assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
    await f.close(); checks.push('pending_restore_polls_without_regeneration');
  }
  {
    const f = await fixture('?from_session=existing-interview'); const { page } = f;
    const request = await nextRequest(page, 'GET', '/api/sessions/existing-interview');
    await respond(page, request, { session_id: 'existing-interview', revision: 13, status: 'error', application, team_context: team,
      transcript: [{ role: 'founder', text: 'A later interview answer must not become original application text.' }],
      profile_snapshot: { name: 'Synthetic existing profile' } });
    await page.waitForFunction(value => document.getElementById('map-application').value === value, application);
    assert.equal(await page.locator('#map-team-context').inputValue(), team);
    assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
    await f.close(); checks.push('existing_interview_prefill_is_get_only_original_materials');
  }
  {
    const f = await fixture(); const { page } = f; const saved = mapRecord();
    saved.result.title += unsafe; saved.result.questions[0].text += unsafe;
    saved.result.hypotheses[0].statement += unsafe;
    const request = await generate(page); await respond(page, request, saved); await rendered(page);
    assert.ok((await page.locator('#map-results').innerText()).includes(unsafe));
    await page.locator('#map-graph [data-node-id="H1"]').click();
    assert.ok((await page.locator('#map-inspector').innerText()).includes(unsafe));
    assert.equal(await page.locator('#map-results img').count(), 0);
    assert.equal(await page.evaluate(() => window.fixtureUnsafeExecuted === true), false);
    await f.close(); checks.push('model_text_is_escaped_in_list_graph_and_inspector');
  }
  for (const transportFailure of [false, true]) {
    const f = await fixture(); const { page } = f; const request = await generate(page);
    if (transportFailure) await respond(page, request, { detail: 'Synthetic HTTP 429 request failure.' }, 429);
    else await respond(page, request, mapRecord({ status: 'error', result: null, error: 'Synthetic provider failure; no fallback was attempted.' }));
    await page.locator('#map-error').waitFor({ state: 'visible' });
    assert.match(await page.locator('#map-error').innerText(), /Synthetic/);
    assert.equal(await page.locator('#map-application').inputValue(), application);
    assert.equal(await page.locator('#map-results').isVisible(), false);
    assert.equal(await page.locator('#map-generate').isEnabled(), true);
    await page.clock.fastForward(10000);
    assert.equal(await page.evaluate(() => window.fixtureRequests.filter(r => r.method === 'POST').length), 1, 'Errors must not trigger automatic paid retries');
    await f.close();
  }
  checks.push('provider_and_transport_failures_preserve_inputs_without_auto_retry');
  {
    const saved = mapRecord(); const f = await fixture(`?map=${saved.id}`); const { page } = f;
    const request = await nextRequest(page, 'GET', `/api/question-maps/${saved.id}`);
    await respond(page, request, { detail: 'Synthetic saved map not found.' }, 404);
    await page.locator('#map-error').waitFor({ state: 'visible' });
    assert.equal(await page.evaluate(() => window.fixtureRequests.some(r => r.method !== 'GET')), false);
    await f.close(); checks.push('missing_saved_map_does_not_generate_replacement');
  }
  const summary = { passed: true, checks, real_api_calls: 0, provider_calls: 0, external_requests: 0, existing_interview_writes: 0 };
  if (output) fs.writeFileSync(path.join(output, 'summary.json'), JSON.stringify(summary, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(summary)); await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
