import type { Page } from '@playwright/test';
import { viewports } from '../lib/sites';
import { describeSites, expect, test } from '../lib/test';

const SKIP_LINKS = ['#mainnavigation', '#page-content', '#page-footer'];

const focused = (page: Page) => page.locator(':focus');

/** Links and buttons of the main menu that are visible now, in document order. */
const visibleMenuItems = (page: Page) =>
  page.locator('#mainnavigation').locator('a[href], button').filter({ visible: true });

describeSites('keyboard', (site) => {
  for (const [viewport, size] of Object.entries(viewports)) {
    test.describe(viewport, () => {
      test.use({ viewport: size });

      test('the skip links come first, show on focus and move the focus', async ({ page }) => {
        await page.goto('/');
        for (const target of SKIP_LINKS) {
          await page.keyboard.press('Tab');
          await expect(focused(page)).toHaveAttribute('href', target);
          await expect(focused(page)).toBeInViewport({ ratio: 1 });
          const box = await focused(page).boundingBox();
          expect(box!.height, `height of the skip link to ${target}`).toBeGreaterThan(10);
        }

        await page.goto('/');
        await page.keyboard.press('Tab');
        await page.keyboard.press('Tab');
        await page.keyboard.press('Enter');
        await page.keyboard.press('Tab');
        const inContent = await focused(page).evaluate((element) => !!element.closest('#page-content'));
        expect(inContent, 'the Tab after the skip link reaches the content').toBe(true);
      });

      test('the menu is reachable and follows the visible order', async ({ page }) => {
        await page.goto('/');
        if (viewport === 'mobile') {
          const toggler = page.locator('button[aria-controls=mainnavigation]');
          await toggler.focus();
          await expect(toggler).toHaveAttribute('aria-expanded', 'false');
          await page.keyboard.press('Enter');
          await expect(toggler).toHaveAttribute('aria-expanded', 'true');
          await expect(page.locator('#mainnavigation.show')).toBeVisible();
        }

        const items = visibleMenuItems(page);
        const count = await items.count();
        expect(count).toBeGreaterThan(3);
        if (viewport === 'mobile') {
          await page.keyboard.press('Tab');
        } else {
          // From the first link of the header, past the controls before the menu.
          await page.locator('header a[href]').first().focus();
          for (let i = 0; i < 10 && !(await items.first().evaluate((e) => e === document.activeElement)); i++) {
            await page.keyboard.press('Tab');
          }
        }
        for (let i = 0; i < count; i++) {
          await expect(items.nth(i), `menu item ${i + 1} of ${count}`).toBeFocused();
          await page.keyboard.press('Tab');
        }
      });

      test('a submenu opens with Enter and closes with Escape', async ({ page }) => {
        await page.goto('/');
        if (viewport === 'mobile') {
          await page.locator('button[aria-controls=mainnavigation]').press('Enter');
          await expect(page.locator('#mainnavigation.show')).toBeVisible();
        }
        const toggle = page.locator('#mainnavigation button[aria-expanded]').first();
        const entry = toggle.locator('xpath=..').locator('.dropdown-menu a').first();
        await toggle.focus();
        await expect(entry).toBeHidden();
        await page.keyboard.press('Enter');
        await expect(toggle).toHaveAttribute('aria-expanded', 'true');
        await expect(entry).toBeVisible();
        await page.keyboard.press('Tab');
        await expect(entry).toBeFocused();
        await page.keyboard.press('Escape');
        await expect(entry).toBeHidden();
        await expect(toggle).toBeFocused();
      });
    });
  }
});
