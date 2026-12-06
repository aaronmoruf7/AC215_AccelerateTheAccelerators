const { test, expect } = require('@playwright/test');

const application = 'We build industrial quotation software for small CNC machine shops. Two pilots use our spreadsheet import and matching prototype. We have not measured time savings or willingness to pay.';
const exactAnswer = '  We do not know the reusable share yet.\nThe two pilot configurations remain bespoke. <img src=x onerror="window.e2eUnsafe=true">  ';

async function saved(request, sid) {
  const response = await request.get(`/api/sessions/${sid}`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}
async function prepare(page) {
  await page.goto('/?new=1');
  await expect(page.locator('#prepare-button')).toBeEnabled();
  await page.locator('#application').fill(application);
  await page.locator('#clock-mode').selectOption('untimed');
  await page.locator('#prepare-button').click();
  await expect(page.locator('#session-status')).toHaveText('READY');
  const sid = new URL(page.url()).searchParams.get('session');
  expect(sid).toBeTruthy();
  return sid;
}
async function start(page) {
  const sid = await prepare(page);
  await page.locator('#start-button').click();
  await expect(page.locator('#answer')).toBeVisible();
  await expect(page.locator('#session-status')).toHaveText('ACTIVE');
  return sid;
}
async function uiRevision(page, revision) {
  await expect(page.locator('#save-status')).toHaveText(`Saved · revision ${revision}`);
}
function founderTurns(state) { return state.transcript.filter(turn => turn.role === 'founder'); }

test.beforeEach(async ({ context, request, baseURL }) => {
  const health = await (await request.get('/api/health')).json();
  expect(health.mode).toBe('demo');
  expect(health.reasoning_provider).toBe('scripted_demo');
  expect(health.storage).toBe('sqlite');
  expect(health.source_snapshots_present).toBe(false);
  // Every browser request stays local. A synthetic fixture never reaches a model,
  // source publisher, CDN or unrelated service.
  await context.route('**/*', route => {
    if (new URL(route.request().url()).origin !== new URL(baseURL).origin) {
      throw new Error(`Unexpected external request: ${route.request().url()}`);
    }
    return route.continue();
  });
});

test('prepare, start, exact answer, finish and GET-only reviewer graph/report', async ({ page, request }, testInfo) => {
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const sid = await start(page);
  const before = await saved(request, sid);
  await page.screenshot({ path: testInfo.outputPath('scripted-interview.png'), animations: 'disabled' });
  await page.locator('#answer').fill(exactAnswer);
  await page.locator('#send-button').click();
  await expect.poll(async () => founderTurns(await saved(request, sid)).length).toBe(1);
  await expect(page.locator('#send-button')).toBeEnabled();
  const answered = await saved(request, sid);
  expect(founderTurns(answered)[0].text).toBe(exactAnswer);
  expect(answered.assessments).toHaveLength(1);
  expect(answered.revision).toBeGreaterThan(before.revision);
  expect(await page.evaluate(() => window.e2eUnsafe)).toBeUndefined();
  await page.locator('#finish-button').click();
  await expect(page.locator('#session-status')).toHaveText('FINISHED');
  const finished = await saved(request, sid);
  const report = await request.get(`/api/sessions/${sid}/report`);
  expect(report.status()).toBe(200);
  const graph = await (await request.get(`/api/sessions/${sid}/graph`)).json();
  expect(graph.nodes.length).toBeGreaterThan(0);
  const evaluations = await (await request.get(`/api/sessions/${sid}/evaluations`)).json();
  expect(JSON.stringify(evaluations)).toContain('post_interview');

  const mutations = [];
  page.on('request', req => { if (req.method() !== 'GET') mutations.push(req.url()); });
  await page.goto(`/?session=${sid}&view=reviewer`);
  await expect(page.locator('#reviewer-view')).toBeVisible();
  await expect(page.locator('#reviewer-content')).toBeVisible();
  await expect(page.locator('#reviewer-summary')).toBeVisible();
  const summary = await (await request.get(`/api/sessions/${sid}/reviewer`)).json();
  await expect(page.locator('#reviewer-summary')).toHaveAttribute('data-revision', String(finished.revision));
  await expect(page.locator('#reviewer-activity-counts')).toContainText('Answers recorded: 1');
  await expect(page.locator('#reviewer-activity-counts')).toContainText('Answers assessed: 1');
  for (const target of summary.targets) {
    const card = page.locator(`#reviewer-summary-targets [data-target-id="${target.target_id}"]`);
    await expect(card).toContainText(`Evidence sufficiency: ${target.resolution ? target.resolution.replaceAll('_', ' ') : 'Needs evidence review'}`);
    await expect(card).toContainText(`Business finding: ${target.finding ? target.finding.replaceAll('_', ' ') : 'Needs evidence review'}`);
    await expect(card).toContainText(`Interview attention: ${target.interview_attention.disposition.replaceAll('_', ' ')}`);
  }
  const quote = summary.evidence.find(claim => claim.source_type === 'interview' && claim.active !== false);
  expect(quote).toBeTruthy();
  // Compare exact textContent, including whitespace; do not normalize the quote.
  const rendered = page.locator(`#reviewer-summary .reviewer-evidence[data-claim-id="${quote.claim_id}"] .claim-quote`).first();
  expect(await rendered.textContent()).toBe(quote.quote);
  await page.screenshot({ path: testInfo.outputPath('scripted-reviewer.png'), animations: 'disabled' });
  await page.locator('#reviewer-graph-button').click();
  await expect(page.locator('#graph-dialog')).toBeVisible();
  await expect(page.locator('#graph-canvas [data-node-id]').first()).toBeVisible();
  await page.locator('#close-graph-button').click();
  await page.reload();
  await expect(page.locator('#reviewer-view')).toBeVisible();
  await expect(page.locator('#reviewer-summary')).toBeVisible();
  const afterReads = await saved(request, sid);
  expect(afterReads.revision).toBe(finished.revision);
  expect(afterReads.model_calls).toEqual(finished.model_calls);
  expect(mutations).toEqual([]);
  expect(errors).toEqual([]);
});

test('lost answer response recovers actual saved receipt and duplicate is idempotent', async ({ page, request }) => {
  const sid = await start(page);
  let body;
  let posts = 0;
  await page.route(`**/api/sessions/${sid}/answers`, async route => {
    posts += 1;
    body = route.request().postDataJSON();
    const response = await route.fetch(); // Real API commits and assesses the exact answer.
    expect(response.status()).toBe(200);
    await route.abort('timedout'); // Only transport delivery is fault-injected.
  });
  await page.locator('#answer').fill(exactAnswer);
  await page.locator('#send-button').click();
  await expect(page.locator('#send-button')).toBeEnabled();
  await expect.poll(async () => posts).toBe(1);
  const state = await saved(request, sid);
  await uiRevision(page, state.revision);
  expect(founderTurns(state).map(turn => turn.text)).toEqual([exactAnswer]);
  await expect(page.locator('#answer')).toHaveValue('');
  expect(await page.evaluate(sid => localStorage.getItem(`aperture:pending:${sid}`), sid)).toBeNull();
  const replay = await request.post(`/api/sessions/${sid}/answers`, { data: body });
  expect(replay.status()).toBe(200);
  const repeated = await saved(request, sid);
  expect(repeated.revision).toBe(state.revision);
  expect(repeated.model_calls).toEqual(state.model_calls);
  expect(founderTurns(repeated)).toHaveLength(1);
  await page.reload();
  await uiRevision(page, state.revision);
  expect(posts).toBe(1);
});

test('refresh after durable receipt keeps exactly one answer without a second POST', async ({ page, context, request }) => {
  const sid = await start(page);
  let resolveCommitted;
  const committed = new Promise(resolve => { resolveCommitted = resolve; });
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(`**/api/sessions/${sid}/answers`, async route => {
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    resolveCommitted();
    await held;
    await route.fulfill({ response }).catch(() => {}); // Old page may already be closed.
  });
  await page.locator('#answer').fill(exactAnswer);
  await page.locator('#send-button').click();
  await committed;
  const fresh = await context.newPage();
  const mutations = [];
  fresh.on('request', req => { if (req.method() !== 'GET') mutations.push(req.url()); });
  await fresh.goto(`/?session=${sid}&view=interview`);
  const state = await saved(request, sid);
  await uiRevision(fresh, state.revision);
  await expect(fresh.locator('#answer')).toHaveValue('');
  expect(await fresh.evaluate(sid => localStorage.getItem(`aperture:pending:${sid}`), sid)).toBeNull();
  expect(founderTurns(state).map(turn => turn.text)).toEqual([exactAnswer]);
  expect(mutations).toEqual([]);
  release();
});

test('stale revision cannot submit a draft to the next question', async ({ page, request }) => {
  const sid = await start(page);
  const before = await saved(request, sid);
  const localDraft = '  A draft for the old question, with no new evidence.\n';
  await page.locator('#answer').fill(localDraft);
  const external = await request.post(`/api/sessions/${sid}/answers`, { data: {
    expected_revision: before.revision,
    client_message_id: 'e2e-other-tab-message', answer: 'We do not know yet.', skip: false,
  } });
  expect(external.status()).toBe(200);
  await page.locator('#send-button').click();
  const current = await saved(request, sid);
  await uiRevision(page, current.revision);
  expect(founderTurns(current).map(turn => turn.text)).toEqual(['We do not know yet.']);
  expect(await page.evaluate(() => Object.entries(localStorage).some(([key, value]) => key.startsWith('aperture:') && value.includes('A draft for the old question')))).toBe(true);
  expect((await saved(request, sid)).revision).toBe(current.revision);
});

for (const kind of ['older revision', 'foreign session']) {
  test(`late GET from ${kind} cannot replace the accepted answer or next draft`, async ({ page, request }) => {
    const sid = await start(page);
    let delayedState = await saved(request, sid);
    if (kind === 'foreign session') {
      const response = await request.post('/api/sessions', { data: {
        application, profile_id: 'generic_accelerator_demo', clock_mode: 'untimed',
      } });
      expect(response.status()).toBe(201);
      delayedState = await response.json();
    }
    let releasePost, releaseRead, committed, readRequested;
    const postGate = new Promise(resolve => { releasePost = resolve; });
    const readGate = new Promise(resolve => { releaseRead = resolve; });
    const committedPromise = new Promise(resolve => { committed = resolve; });
    const readPromise = new Promise(resolve => { readRequested = resolve; });
    await page.route(`**/api/sessions/${sid}`, async route => {
      readRequested();
      await readGate;
      // A previously fetched real snapshot is deliberately delivered late.
      await route.fulfill({ json: delayedState });
    });
    await page.route(`**/api/sessions/${sid}/answers`, async route => {
      const response = await route.fetch();
      expect(response.status()).toBe(200);
      committed();
      await postGate;
      await route.fulfill({ response });
    });
    await page.locator('#answer').fill('We do not know yet.');
    await page.locator('#send-button').click();
    await committedPromise;
    await readPromise; // Busy polling starts while the POST response is held.
    releasePost();
    const latest = await saved(request, sid);
    await uiRevision(page, latest.revision);
    await expect(page.locator('#send-button')).toBeEnabled();
    const nextDraft = '  This is a draft for the next question.\n';
    await page.locator('#answer').fill(nextDraft);
    const delivered = page.waitForResponse(response => new URL(response.url()).pathname === `/api/sessions/${sid}`);
    releaseRead();
    await delivered;
    await expect(page.locator('#answer')).toHaveValue(nextDraft);
    await uiRevision(page, latest.revision);
    expect(new URL(page.url()).searchParams.get('session')).toBe(sid);
    expect((await saved(request, sid)).revision).toBe(latest.revision);
  });
}

test('mobile setup and restored reviewer fit the viewport', async ({ page }) => {
  const sid = await start(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/?session=${sid}&view=reviewer`);
  await expect(page.locator('#reviewer-content')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1)).toBe(true);
});
