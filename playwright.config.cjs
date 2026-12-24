const { defineConfig } = require('@playwright/test');
const path = require('node:path');
const python = process.env.FIELDLEDGER_TEST_PYTHON || path.resolve(
  process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
);
// Another port lets parts of the suite run side by side.
const site = 'http://127.0.0.1:' + (process.env.FIELDLEDGER_TEST_PORT || '18784');
module.exports = defineConfig({
  globalSetup: process.env.FIELDLEDGER_BROWSER_COVERAGE ? './browser-tests/coverage.cjs' : undefined,
  testDir: './browser-tests', workers: 1, timeout: 60000,
  use: { baseURL: site, ...(process.env.FIELDLEDGER_CHROMIUM ? {launchOptions:{executablePath:process.env.FIELDLEDGER_CHROMIUM}} : {channel:'chrome'}), trace: 'retain-on-failure' },
  webServer: { command: '"' + python + '" browser-tests/server.py', url: site + '/api/session',
    reuseExistingServer: false, timeout: 60000 }
});
