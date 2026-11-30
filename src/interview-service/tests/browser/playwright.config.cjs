const { defineConfig } = require('@playwright/test');
const path = require('node:path');

const port = process.env.BROWSER_PORT || '8765';
// External URLs are reserved for an explicitly launched, isolated scripted container.
const baseURL = process.env.INTERVIEWER_E2E_URL || `http://127.0.0.1:${port}`;
if (!['127.0.0.1', 'localhost'].includes(new URL(baseURL).hostname)) {
  throw new Error('Browser verification only permits a local isolated demo URL.');
}
module.exports = defineConfig({
  testDir: __dirname,
  testMatch: '*.spec.cjs',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  outputDir: path.join(__dirname, 'test-results', process.env.BROWSER_RUN_LABEL || 'local'),
  timeout: 45000,
  expect: { timeout: 10000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: path.join(__dirname, 'playwright-report', process.env.BROWSER_RUN_LABEL || 'local') }]],
  use: {
    baseURL, browserName: 'chromium', headless: true,
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure', screenshot: 'only-on-failure',
    launchOptions: process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {},
  },
  webServer: process.env.INTERVIEWER_E2E_URL ? undefined : {
    command: `"${process.env.INTERVIEWER_TEST_PYTHON || path.resolve(__dirname, '../../.venv/bin/python')}" server.py`,
    url: `${baseURL}/api/health`, reuseExistingServer: false,
    timeout: 30000, stdout: 'pipe', stderr: 'pipe',
  },
});
