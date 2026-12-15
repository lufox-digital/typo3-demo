import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './specs',
  // Two workers are the limit for a run against the public demo. CI has the
  // stack for itself and sets more.
  workers: Number(process.env.E2E_WORKERS || 2),
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  // No retries: a test that passes on the second attempt hides its cause.
  retries: 0,
  timeout: 60_000,
  reporter: process.env.CI ? [['list'], ['github'], ['html', { open: 'never' }]] : 'list',
  use: {
    browserName: 'chromium',
    colorScheme: 'light',
    // Stops the carousel and transitions, so a page is measured at rest.
    contextOptions: { reducedMotion: 'reduce' },
    // Only for a stack whose certificate comes from Caddy's local CA. The
    // workflow pins that CA in its curl checks, so a broken TLS setup is
    // reported there.
    ignoreHTTPSErrors: process.env.E2E_IGNORE_HTTPS_ERRORS === '1',
    screenshot: 'only-on-failure',
  },
});
