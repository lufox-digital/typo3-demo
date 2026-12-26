import { test as base, expect, type BrowserContext, type Page } from '@playwright/test';
import { sites, type Site } from './sites';

export { expect };
export const test = base;

/**
 * Text of a failure on a page that still answers 200: TYPO3 prints the first in
 * place of a content element that threw, PHP the second for a fatal error while
 * display_errors is on, as in a Development context. In the source PHP's text
 * has a tag before the colon.
 */
export const ERROR_TEXT = /Oops, an error occurred|\b(?:Fatal|Parse) error(?:<\/b>)?:\s/i;

const dismissCookieNotice = (context: BrowserContext, site: Site) =>
  context.addCookies([{ name: 'cookieconsent_status', value: 'dismiss', url: site.url }]);

/** Runs `body` once per site, with the site's base URL and credentials. */
export function describeSites(title: string, body: (site: Site) => void): void {
  for (const site of sites) {
    test.describe(`${site.name}: ${title}`, () => {
      test.skip(!site.url, `no URL configured for ${site.name}`);
      test.use({ baseURL: site.url || undefined, httpCredentials: site.credentials });
      // The tests see the page as a returning visitor does. On a first visit the
      // cookie notice covers part of the page and takes the first Tab stop.
      test.beforeEach(({ context }) => dismissCookieNotice(context, site));
      body(site);
    });
  }
}

/** Collects the hosts other than the site's own that the page asks for. */
export function watchForeignHosts(page: Page, site: Site): Set<string> {
  const own = new URL(site.url).host;
  const foreign = new Set<string>();
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (/^(https?|wss?):$/.test(url.protocol) && url.host !== own) {
      foreign.add(`${url.host} (${request.resourceType()})`);
    }
  });
  return foreign;
}

/** Opens a page and scrolls through it, so that lazy images are requested too. */
export async function openPage(page: Page, path: string) {
  const response = await page.goto(path, { waitUntil: 'load' });
  await page.evaluate(async () => {
    for (let y = 0; y < document.body.scrollHeight; y += window.innerHeight) {
      window.scrollTo(0, y);
      await new Promise((done) => setTimeout(done, 50));
    }
    window.scrollTo(0, 0);
    await document.fonts.ready;
  });
  await page.waitForLoadState('networkidle');
  return response;
}

/** Address of the first news detail page that the news list links to. */
export async function firstNewsDetail(page: Page, site: Site): Promise<string> {
  await page.goto(site.newsList);
  const link = page.locator('#page-content a[href*="tx_news_pi1"]').first();
  await expect(link, 'the news list links to an article').toBeVisible();
  return (await link.getAttribute('href'))!;
}
