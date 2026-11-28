import assert from 'node:assert/strict';
import { join } from 'node:path';

export async function runLandingScenario({ browser, origin, output }) {
  for (const width of [1440, 980, 393, 320]) {
    for (const language of ['en', 'ar']) {
      const page = await browser.newPage({ viewport: { width, height: 820 } });
      const errors = [];
      page.on('pageerror', (error) => errors.push(error.message));
      page.on('console', (message) => {
        if (message.type() === 'error') errors.push(message.text());
      });
      try {
        await page.goto(origin + '/#/landing');
        const header = page.locator('.landing-nav');
        await page.locator('.landing-hero h1').waitFor();
        if (language === 'ar') {
          await page.getByRole('button', { name: 'Language / اللغة' }).click();
          await page.getByRole('option', { name: /العربية/ }).click();
        }
        await page.evaluate(() => document.fonts.ready);
        assert.equal(await page.locator('html').getAttribute('lang'), language);
        const card = page.locator('.step-card').first();
        await card.evaluate((node) =>
          window.scrollBy({ top: node.getBoundingClientRect().top - 8, behavior: 'instant' }),
        );
        await page.waitForFunction(() => document.querySelector('.step-card.is-visible'));
        const clear = await header.evaluate((node) => {
          const { width, height, top } = node.getBoundingClientRect();
          return (
            top === 0 &&
            [0.2, 0.5, 0.8].every((x) =>
              [0.3, 0.7].every((y) =>
                node.contains(document.elementFromPoint(width * x, height * y)),
              ),
            )
          );
        });
        await page.screenshot({
          animations: 'disabled',
          path: join(output, `landing-${language}-${width}.png`),
        });
        assert.ok(
          clear,
          `Landing header must stay above process cards at ${width}px (${language})`,
        );
        assert.ok(
          await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        );
        if (width <= 700) {
          const toggle = header.locator('[popovertarget]');
          await toggle.click();
          await page.keyboard.press('Escape');
          assert.equal(await header.locator('#landing-sections').isVisible(), false);
          await toggle.click();
        }
        await header.getByRole('navigation').getByRole('button').last().click();
        await page.waitForFunction(() => {
          const top = document.querySelector('#language-intelligence').getBoundingClientRect().top;
          const header = document.querySelector('.landing-nav').getBoundingClientRect();
          return top >= header.bottom && top <= header.bottom + 20;
        });
        await header.getByRole('link').click();
        await page.getByLabel(language === 'en' ? 'Work email' : 'بريد العمل').waitFor();
        await page.goBack();
        await page.locator('.demo-options a.primary').click();
        await page.getByText('Design preview · معاينة التصميم').waitFor();
        await page.getByText('Bloom & Co.', { exact: true }).first().waitFor({ state: 'attached' });
        assert.equal(await page.locator('html').getAttribute('lang'), language);
        assert.equal(new URL(page.url()).pathname, '/preview/');
        assert.deepEqual(errors, []);
      } finally {
        await page.close();
      }
    }
  }
}
