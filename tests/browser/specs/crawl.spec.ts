import type { APIRequestContext } from '@playwright/test';
import { ERROR_TEXT, describeSites, expect, test } from '../lib/test';

/** Paths of the same site that the links of a page name, without the fragment. */
function linkedPaths(html: string, base: string): string[] {
  return [...html.matchAll(/<a\s[^>]*?href="([^"]+)"/g)]
    .map(([, href]) => new URL(href.replaceAll('&amp;', '&'), base))
    .filter((url) => url.origin === new URL(base).origin)
    .map((url) => url.pathname + url.search);
}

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
    test(`every page of ${sitemap} renders and links to existing pages`, async ({ request }) => {
      test.setTimeout(300_000);
      const paths: string[] = [];
      for (const part of await locations(request, sitemap)) {
        paths.push(...(await locations(request, part)));
      }
      // A near-empty sitemap would pass without saying anything.
      expect(paths.length, 'pages in the sitemap').toBeGreaterThan(15);

      const broken: string[] = [];
      const linked = new Map<string, string>();
      for (const path of paths) {
        const response = await request.get(path, { maxRedirects: 0 });
        const html = await response.text();
        for (const target of linkedPaths(html, site.url + path)) {
          linked.set(target, linked.get(target) ?? path);
        }
        const error = html.match(ERROR_TEXT);
        if (response.status() !== 200) {
          broken.push(`${path}: status ${response.status()}`);
        } else if (error) {
          broken.push(`${path}: contains "${error[0].trim()}"`);
        }
      }
      // The text element "Rich text" shows each kind of link, also one to a
      // folder. The web server lists no folder and answers 403.
      const folder = '/fileadmin/introduction/images/';
      const targets = [...linked].filter(([target]) => target !== folder && !paths.includes(target));
      expect(targets.length, 'links to other addresses').toBeGreaterThan(0);
      for (const [target, source] of targets) {
        const response = await request.get(target);
        if (!response.ok()) {
          broken.push(`${source} links to ${target}: status ${response.status()}`);
        }
      }
      console.log(`${site.name} ${sitemap}: ${paths.length} pages and ${targets.length} other links requested`);
      expect(broken).toEqual([]);
    });
  }
});
