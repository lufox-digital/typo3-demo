import { compareWithBaseline, findViolations, recordFindings } from '../lib/accessibility';
import { viewports, type Site } from '../lib/sites';
import { ERROR_TEXT, describeSites, expect, firstNewsDetail, openPage, test, watchForeignHosts } from '../lib/test';
import type { Page } from '@playwright/test';

/** One page load answers all questions about the page; every answer is reported. */
async function checkPage(page: Page, site: Site, name: string, path: string, viewport: string) {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const foreign = watchForeignHosts(page, site);

  const response = await openPage(page, path);
  expect(response?.status(), `status of ${path}`).toBe(200);

  await expect.soft(page.locator('body')).not.toContainText(ERROR_TEXT);
  await expect.soft(page.locator('header').first(), 'page header').toBeVisible();
  await expect.soft(page.locator('footer').last(), 'page footer').toBeVisible();
  expect.soft(errors, 'uncaught script errors').toEqual([]);
  expect.soft([...foreign].sort(), 'requests to foreign hosts').toEqual([]);

  await checkAccessibility(page, `${site.name}/${name}@${viewport}`);
}

async function checkAccessibility(page: Page, place: string, within?: string) {
  const findings = await findViolations(page, within);
  recordFindings(place, findings);
  const { added, fixed } = compareWithBaseline(place, findings);
  if (fixed.length > 0) {
    console.log(`${place}: ${fixed.length} baseline entries no longer occur:\n  ${fixed.join('\n  ')}`);
  }
  expect.soft(added, 'accessibility violations missing in accessibility-baseline.json').toEqual([]);
}

describeSites('pages', (site) => {
  for (const [viewport, size] of Object.entries(viewports)) {
    test.describe(viewport, () => {
      test.use({ viewport: size });

      for (const { name, path } of site.pages) {
        test(name, async ({ page }) => {
          await checkPage(page, site, name, path, viewport);
        });
      }

      test(site.cookieNotice ? 'cookie-notice' : 'no cookie-notice', async ({ page, context }) => {
        await context.clearCookies();
        const foreign = watchForeignHosts(page, site);
        await openPage(page, '/');
        expect.soft([...foreign].sort(), 'requests to foreign hosts on a first visit').toEqual([]);
        const notice = page.locator('.cc-window');
        if (!site.cookieNotice) {
          await expect(notice).toHaveCount(0);
          return;
        }
        await expect(notice).toBeVisible();
        await expect(notice).toHaveCSS('opacity', '1');
        await checkAccessibility(page, `${site.name}/cookie-notice@${viewport}`, '.cc-window');
      });

      test('news-detail', async ({ page }) => {
        await checkPage(page, site, 'news-detail', await firstNewsDetail(page, site), viewport);
      });
    });
  }
});
