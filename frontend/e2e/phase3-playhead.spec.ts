import { expect, test } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

// Phase 3 (28 Dec 2026): simulation playhead syncs the highlighted
// hop in canvas + timeline (pause/step/speed/replay), hierarchy
// breadcrumb (MG -> subscription -> RG -> region + canvas containment)
// follows selection and stays clear on a phone, keyboard + axe clean.

test('playhead sync: canvas highlight, timeline, keyboard, breadcrumb', async ({ page }) => {
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await expect(page.getByText('vm-web').first()).toBeVisible();

  // Breadcrumb: governance chain + containment of the default selection.
  const crumb = page.getByRole('navigation', { name: 'Hierarchy breadcrumb' });
  await expect(crumb).toContainText('Management group');
  await expect(crumb).toContainText('Landing Zones');
  await expect(crumb).toContainText('Subscription');
  await expect(crumb).toContainText('Production');
  await expect(crumb).toContainText('Resource group');
  await expect(crumb).toContainText('rg-app-prod');
  await expect(crumb).toContainText('Region');
  await expect(crumb).toContainText('Virtual network');
  await expect(crumb).toContainText('Subnet');

  // Selecting another resource moves the breadcrumb's current segment.
  await page.getByText('vm-app').first().click();
  await expect(crumb.locator('li.current')).toContainText('vm-app');
  await expect(crumb).toContainText('sn-app');

  // Run ping: playhead starts at hop 1, canvas + timeline agree.
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText(/delivered|ICMP echo reply/);
  await page.getByRole('button', { name: 'Pause' }).click().catch(() => undefined);
  const timeline = page.getByLabel('Event timeline');
  const hops = timeline.locator('.timeline-hop');
  expect(await hops.count()).toBeGreaterThan(2);
  await expect(page.locator('.hop-status')).toContainText(/Hop \d+ of \d+:/);
  await expect(timeline.locator('[aria-current="step"]')).toHaveCount(1);

  // Clicking a timeline hop moves playhead; its direct node lights up
  // strong and the containing subnet/VNet boxes get the context ring.
  await hops.first().click();
  await expect(hops.first()).toHaveAttribute('aria-current', 'step');
  await expect(page.locator('.hop-status')).toContainText('Hop 1 of');
  await expect(page.locator('.react-flow__node.hop-active').first()).toBeVisible();
  await expect(page.locator('.react-flow__node.hop-context').first()).toBeVisible();

  // Step advances exactly one hop and the status line follows.
  const before = await page.locator('.hop-status').textContent();
  await page.getByRole('button', { name: 'Step' }).click();
  await expect(page.locator('.hop-status')).toContainText('Hop 2 of');
  expect(await page.locator('.hop-status').textContent()).not.toBe(before);
  await expect(hops.nth(1)).toHaveAttribute('aria-current', 'step');

  // Keyboard: arrows move the playhead from the focused hop button.
  await hops.nth(1).focus();
  await page.keyboard.press('ArrowDown');
  await expect(hops.nth(2)).toHaveAttribute('aria-current', 'step');
  await page.keyboard.press('ArrowUp');
  await expect(hops.nth(1)).toHaveAttribute('aria-current', 'step');
  await page.keyboard.press('End');
  await expect(hops.last()).toHaveAttribute('aria-current', 'step');
  // Last hop: Step disabled, playback offers Replay instead of Resume.
  await expect(page.getByRole('button', { name: 'Step' })).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Replay' })).toBeVisible();

  // Speed control still applies; Replay restarts from hop 1.
  await page.getByLabel('Speed').selectOption('4');
  await page.getByRole('button', { name: 'Replay' }).click();
  await expect(page.locator('.hop-status')).toContainText(/Hop [12] of/);
  await page.getByRole('button', { name: 'Pause' }).click().catch(() => undefined);

  // Axe: zero critical/serious with breadcrumb + timeline on screen.
  const results = await new AxeBuilder({ page }).analyze();
  const blocking = results.violations.filter(
    (v) => v.impact === 'critical' || v.impact === 'serious',
  );
  expect(blocking).toEqual([]);
});

test('phone 390px: breadcrumb wraps, no horizontal overflow, hop status visible', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  const crumb = page.getByRole('navigation', { name: 'Hierarchy breadcrumb' });
  await expect(crumb).toBeVisible();
  await expect(crumb).toContainText('rg-app-prod');
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.hop-status')).toContainText(/Hop \d+ of \d+:/);
  await page.getByRole('button', { name: 'Pause' }).click().catch(() => undefined);
  const overflowAfter = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflowAfter).toBeLessThanOrEqual(0);
});
