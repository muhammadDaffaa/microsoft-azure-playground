import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// EV-01 (G1): a brand-new user lands, starts the guided lab from the
// welcome card, and finishes basic-vnet unaided. EV-04 (G4): axe must
// report zero critical/serious violations on the landing workspace.
test('R1 journey: welcome -> guided lab -> basic-vnet passed', async ({ page }) => {
  const started = Date.now();
  await page.goto('/workspace/');
  await expect(page.getByRole('dialog', { name: 'Welcome' })).toBeVisible();
  await page.getByRole('button', { name: 'Start guided lab (5 min)' }).click();
  await expect(page.getByText(/Guided labs \(11\)/)).toBeVisible();
  await page.getByRole('button', { name: /Basic VNet connectivity/ }).first().click();
  await expect(page.getByText(/Goal:/)).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Steps' })).toBeVisible();
  await page.getByRole('button', { name: 'Check my work', exact: true }).click();
  await expect(page.getByText(/✓ Passed — 100\/100 pts/)).toBeVisible();
  expect(Date.now() - started).toBeLessThan(10 * 60 * 1000);
});

test('R1 a11y: zero critical/serious axe violations', async ({ page }) => {
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click();
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  );
  expect(blocking).toEqual([]);
});
