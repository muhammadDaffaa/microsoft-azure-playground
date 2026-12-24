import { expect, test } from '@playwright/test';

// M2.6 labs parity: classic 5 predict-reveal scenarios in the workspace,
// run by the backend scenario engine; final QA console-clean + 390px.
test('labs: predict, reveal, quiz, completion; console clean', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));

  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await page.getByRole('button', { name: 'Learn', exact: true }).click();
  await expect(page.getByText(/Architecture labs \(5 scenarios\)/)).toBeVisible();
  await expect(page.getByRole('button', { name: /SQLi, no WAF/ })).toBeVisible();

  // Open SQLi lab: objective + initial state + honest limitation label.
  await page.getByRole('button', { name: /SQLi, no WAF/ }).click();
  await expect(page.getByText(/Objective: Secure networking/)).toBeVisible();
  await expect(page.getByText(/not simcore\s+topology/)).toBeVisible();
  await expect(page.getByText(/nothing maps to the canvas/)).toBeVisible();
  // Explanation must not leak before reveal.
  await expect(page.getByText(/parameterized queries still required/)).toHaveCount(0);
  // Reveal blocked until a prediction is picked.
  await expect(page.getByRole('button', { name: 'Reveal outcome' })).toBeDisabled();

  await page.getByLabel('B. Reaches app/data — nothing blocks it').check();
  await page.getByRole('button', { name: 'Reveal outcome' }).click();
  await expect(page.getByText(/Outcome: impact/)).toBeVisible();
  await expect(page.getByText(/Prediction correct/)).toBeVisible();
  await expect(page.getByText(/parameterized queries still required/)).toBeVisible();
  await expect(page.getByText(/Run #\d+ recorded/)).toBeVisible();

  // Toggle WAF on and re-run: outcome flips to blocked.
  await page.getByLabel(/Azure WAF \(AWAF\)/).check();
  await page.getByRole('button', { name: 'Re-run with these controls' }).click();
  await expect(page.getByText(/Outcome: blocked/)).toBeVisible();

  // Debrief quiz: both correct -> lab completed.
  await page.getByLabel('Logs only, forwards').check();
  await page.getByLabel('No — one layer; code must stay safe').check();
  await expect(page.getByText('✓ Lab completed.')).toBeVisible();
  await expect(page.getByText(/Completed 1\/5/)).toBeVisible();

  // Landing-zone lab: VNets load to canvas, CIDR labelled MISSING.
  await page.getByRole('button', { name: /Azure Landing Zone/ }).click();
  await expect(page.getByText(/2 VNet\(s\) can load to the canvas \(CIDR MISSING/)).toBeVisible();
  await page.getByRole('button', { name: 'Load VNet(s) to canvas' }).click();
  await expect(page.getByText(/Loaded 2 VNet\(s\)/)).toBeVisible();
  await expect(page.getByText('hub-vnet').first()).toBeVisible();
  await expect(page.getByText('spoke-vnet').first()).toBeVisible();

  expect(consoleErrors).toEqual([]);
});

test('mobile 390px labs: no horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await page.getByRole('button', { name: 'Learn', exact: true }).click();
  await page.getByRole('button', { name: /SQLi, no WAF/ }).click();
  await expect(page.getByText(/Objective: Secure networking/)).toBeVisible();
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);
});

test('MVP labs: validate basic VNet, run history replay matches', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (m) => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await page.getByRole('button', { name: 'Learn', exact: true }).click();
  await expect(page.getByText(/Guided labs \(11\)/)).toBeVisible();
  await page.getByRole('button', { name: /Basic VNet connectivity/ }).first().click();
  await expect(page.getByText(/Lab topology \(\d+ resources\)/)).toBeVisible();
  await page.getByRole('button', { name: 'Check my work', exact: true }).click();
  await expect(page.getByText(/✓ Passed — 100\/100 pts/)).toBeVisible();
  await expect(page.getByText(/Simulation: delivered/)).toBeVisible();
  await expect(page.getByText('Simulation run history')).toBeVisible();
  await page.getByRole('button', { name: 'Replay' }).first().click();
  await expect(page.getByText(/✓ matches original/)).toBeVisible();
  expect(consoleErrors).toEqual([]);
});
