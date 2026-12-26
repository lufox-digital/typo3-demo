import type { APIRequestContext } from '@playwright/test';
import { ERROR_TEXT, describeSites, expect, test } from '../lib/test';

async function locations(request: APIRequestContext, path: string): Promise<string[]> {
  const response = await request.get(path);
  expect(response.status(), path).toBe(200);
  const xml = await response.text();
  return [...xml.matchAll(/<loc>([^<]+)<\/loc>/g)].map(([, location]) => {
    // The sitemap names the canonical host, which can differ from the host
    // under test, or no host at all. Only path and query matter here.
    const { pathname, search } = new URL(location.trim().replaceAll('&amp;', '&'), 'https://any.invalid');
    return pathname + search;
  });
}

describeSites('sitemap', (site) => {
  for (const sitemap of site.sitemaps) {
    test(`every page of ${sitemap} renders`, async ({ request }) => {
      test.setTimeout(300_000);
      const paths: string[] = [];
      for (const part of await locations(request, sitemap)) {
        paths.push(...(await locations(request, part)));
      }
      // A near-empty sitemap would pass without saying anything.
      expect(paths.length, 'pages in the sitemap').toBeGreaterThan(15);

      const broken: string[] = [];
      for (const path of paths) {
        const response = await request.get(path, { maxRedirects: 0 });
        const error = (await response.text()).match(ERROR_TEXT);
        if (response.status() !== 200) {
          broken.push(`${path}: status ${response.status()}`);
        } else if (error) {
          broken.push(`${path}: contains "${error[0].trim()}"`);
        }
      }
      console.log(`${site.name} ${sitemap}: ${paths.length} pages requested`);
      expect(broken).toEqual([]);
    });
  }
});
