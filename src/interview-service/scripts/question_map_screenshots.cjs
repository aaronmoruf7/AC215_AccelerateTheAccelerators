// Render an existing question-map record using checkout UI assets, fully offline.
// Usage: node scripts/question_map_screenshots.cjs RECORD.json NEW_OUTPUT_DIR
// Optional: QUESTION_MAP_RECORD, QUESTION_MAP_OUTPUT_DIR, PLAYWRIGHT_MODULE, CHROME_PATH.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const recordPath = process.argv[2] || process.env.QUESTION_MAP_RECORD;
const outputArg = process.argv[3] || process.env.QUESTION_MAP_OUTPUT_DIR;
const assets = path.resolve(__dirname, '../src/interviewer/static');
const origin = 'http://saved-question-map.test';
const sha256 = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
let browser;

(async () => {
  if (!recordPath || !outputArg) throw new Error('Provide RECORD.json and a NEW_OUTPUT_DIR.');
  const bytes = fs.readFileSync(recordPath);
  const record = JSON.parse(bytes);
  assert.equal(record.status, 'ready', 'Only an existing ready result can be rendered');
  assert.ok(/^qm_[0-9a-f]{32}$/.test(record.id) && record.result);
  const output = path.resolve(outputArg);
  fs.mkdirSync(output); // Exclusive directory: never overwrite earlier screenshots.
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {}) });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 2 });
  const requests = [], blocked = [], errors = [], assetHashes = {};
  let exportedSvg = null;
  await context.route('**/*', async route => {
    const request = route.request(); const url = new URL(request.url());
    requests.push({ method: request.method(), path: url.pathname });
    if (request.method() !== 'GET' || url.origin !== origin) {
      blocked.push(request.url()); await route.abort(); return;
    }
    if (url.pathname === `/api/question-maps/${record.id}`) {
      await route.fulfill({ body: bytes, contentType: 'application/json' }); return;
    }
    if (url.pathname === '/saved-graph.svg' && exportedSvg) {
      await route.fulfill({ body: exportedSvg, contentType: 'image/svg+xml' }); return;
    }
    const file = url.pathname === '/question-map' ? 'question-map.html' : url.pathname.replace(/^\/static\//, '');
    if ((url.pathname !== '/question-map' && !url.pathname.startsWith('/static/')) || file.includes('/') || !fs.existsSync(path.join(assets, file))) {
      blocked.push(request.url()); await route.abort(); return;
    }
    const payload = fs.readFileSync(path.join(assets, file)); assetHashes[file] = sha256(payload);
    await route.fulfill({ body: payload, contentType: file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html' });
  });
  const page = await context.newPage(); page.on('pageerror', error => errors.push(error.message));
  await page.goto(`${origin}/question-map?map=${record.id}`);
  await page.locator('#map-results').waitFor({ state: 'visible' });
  await page.evaluate(() => document.fonts.ready);
  assert.equal(await page.locator('#map-questions .question-card').count(), record.result.questions.length);
  assert.equal(await page.locator('#map-graph [data-node-id]').count(), record.result.evidence.length + record.result.hypotheses.length + record.result.questions.length);
  if (await page.locator('#map-fit').getAttribute('aria-pressed') !== 'true') await page.locator('#map-fit').click();
  const unclipped = await page.locator('#map-graph-scroll').evaluate(node => node.scrollHeight <= node.clientHeight + 1 && node.scrollWidth <= node.clientWidth + 1);
  assert.equal(unclipped, true, 'Fit graph must show all rows and columns before capture');
  await page.locator('#map-graph-section').screenshot({ path: path.join(output, 'graph-ui.png'), animations: 'disabled' });
  const questionClip = await page.evaluate(() => {
    const heading = document.querySelector('.map-result-heading').getBoundingClientRect();
    const questions = document.getElementById('map-questions').getBoundingClientRect();
    return { x: Math.floor(Math.min(heading.left, questions.left) + scrollX),
      y: Math.floor(heading.top + scrollY), width: Math.ceil(Math.max(heading.right, questions.right) - Math.min(heading.left, questions.left)),
      height: Math.ceil(questions.bottom - heading.top) };
  });
  await page.screenshot({ path: path.join(output, 'questions.png'), fullPage: true, clip: questionClip, animations: 'disabled' });
  const downloadPromise = page.waitForEvent('download');
  await page.locator('#map-download-svg').click();
  const download = await downloadPromise;
  await download.saveAs(path.join(output, 'graph.svg'));
  exportedSvg = fs.readFileSync(path.join(output, 'graph.svg'));
  const svgCheck = await page.evaluate(source => {
    const doc = new DOMParser().parseFromString(source, 'image/svg+xml');
    return { valid: !doc.querySelector('parsererror'), styles: doc.querySelectorAll('style').length,
      nodes: doc.querySelectorAll('[data-node-id]').length, dimmed: doc.querySelectorAll('.dimmed').length,
      scripts: doc.querySelectorAll('script,foreignObject').length,
      references: [...doc.querySelectorAll('*')].flatMap(node => [...node.attributes].filter(attr => /href$/i.test(attr.name)).map(attr => attr.value)) };
  }, exportedSvg.toString('utf8'));
  assert.equal(svgCheck.valid, true); assert.ok(svgCheck.styles > 0);
  assert.equal(svgCheck.nodes, record.result.evidence.length + record.result.hypotheses.length + record.result.questions.length);
  assert.equal(svgCheck.dimmed, 0); assert.equal(svgCheck.scripts, 0); assert.deepEqual(svgCheck.references, []);
  const graphPage = await context.newPage(); graphPage.on('pageerror', error => errors.push(error.message));
  await graphPage.setViewportSize({ width: 1200, height: 1100 });
  await graphPage.goto(`${origin}/saved-graph.svg`);
  await graphPage.locator('svg').screenshot({ path: path.join(output, 'graph.png'), animations: 'disabled' });
  assert.deepEqual(blocked, []); assert.deepEqual(errors, []);
  assert.equal(requests.some(request => request.method !== 'GET'), false);
  const files = ['graph.png', 'questions.png', 'graph-ui.png', 'graph.svg'].map(name => ({ name, sha256: sha256(fs.readFileSync(path.join(output, name))) }));
  const manifest = { passed: true, qualification: 'Offline rendering of an existing saved real-model result through the current UI; not a new live UI or provider run.',
    source_record: path.resolve(recordPath), source_sha256: sha256(bytes), record_id: record.id, model: record.model,
    counts: { questions: record.result.questions.length, hypotheses: record.result.hypotheses.length, evidence: record.result.evidence.length },
    files, asset_sha256: assetHashes, requests, svg_check: svgCheck,
    real_api_calls: 0, provider_calls: 0, external_requests: 0, interview_writes: 0 };
  fs.writeFileSync(path.join(output, 'render-manifest.json'), JSON.stringify(manifest, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ passed: true, output, files: files.map(file => file.name), ...manifest.counts }));
  await browser.close();
})().catch(async error => { console.error(error); if (browser) await browser.close(); process.exitCode = 1; });
