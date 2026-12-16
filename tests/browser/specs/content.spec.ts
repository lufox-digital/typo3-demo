import { demo } from '../lib/sites';
import { describeSites, expect, firstNewsDetail, test, watchForeignHosts } from '../lib/test';

describeSites('content', (site) => {
  test('the news list leads to an article', async ({ page }) => {
    const detail = await firstNewsDetail(page, site);
    const response = await page.goto(detail);
    expect(response?.status()).toBe(200);
    const article = page.locator('#page-content .news-single');
    await expect(article.getByRole('heading').first()).toBeVisible();
    await expect(article).toContainText(/\w{3,}/);
  });

  test('every visible form field has a name', async ({ page }) => {
    await page.goto(site.form);
    const form = page.locator('#page-content form').last();
    await expect(form.getByRole('button').last()).toBeVisible();
    const fields = form.locator(
      'input:not([type=hidden], [type=submit], [aria-hidden=true]), select, textarea',
    );
    expect(await fields.count()).toBeGreaterThan(2);
    for (const field of await fields.all()) {
      await expect.soft(field).toHaveAccessibleName(/\S/);
    }
  });

  test('the footer links answer 200', async ({ page, request }) => {
    // Right after the start of the stack no page is cached: up to 45 s in CI.
    test.setTimeout(300_000);
    await page.goto('/');
    const links = await page.locator('footer a[href]').evaluateAll((anchors) => {
      // Under an alias domain the links name the canonical host.
      const canonical = document.querySelector<HTMLLinkElement>('link[rel=canonical]')?.href;
      const own = [location.host, canonical && new URL(canonical).host];
      return (anchors as HTMLAnchorElement[])
        .filter(({ host }) => own.includes(host))
        .map(({ pathname, search }) => pathname + search);
    });
    expect(links.length, 'links in the footer').toBeGreaterThan(2);
    for (const link of new Set(links)) {
      const response = await request.get(link);
      expect.soft(response.status(), link).toBe(200);
    }
  });
});

// The login pages are opened and read. No test signs in.
test.describe('demo: login', () => {
  test.use({ baseURL: demo.url });

  test('the frontend login offers user name and password', async ({ page }) => {
    await page.goto('/login');
    await page.getByRole('tab', { name: /password/i }).click();
    await expect(page.locator('input[name=user]')).toBeVisible();
    await expect(page.locator('input[name=user]')).toHaveAccessibleName(/\S/);
    await expect(page.locator('input[name=pass]')).toHaveAttribute('type', 'password');
    await expect(page.locator('input[name=pass]')).toHaveAccessibleName(/\S/);
  });

  test('the backend login loads from its own host', async ({ page }) => {
    const foreign = watchForeignHosts(page, demo);
    const response = await page.goto('/typo3/', { waitUntil: 'networkidle' });
    expect(response?.status()).toBe(200);
    await expect(page.locator('#t3-username')).toBeVisible();
    expect([...foreign]).toEqual([]);
  });
});
