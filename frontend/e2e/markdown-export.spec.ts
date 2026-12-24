import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

// Markdown export: downloads a .md summary of current state (hierarchy,
// resources, connections, latest simulation; cost/lab MISSING until run),
// with a clean console and no 390px horizontal overflow.
test('export Markdown downloads an honest design summary', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text());
  });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));

  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await expect(page.getByText('Azure Playground', { exact: true }).first()).toBeVisible();
  await page.getByText('Export ▾').click();
  await expect(page.getByRole('button', { name: 'Export Markdown' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Export JSON' })).toBeVisible();

  // Run a simulation so the export carries a real latest result.
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText(/delivered|ICMP echo reply/);

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Export Markdown' }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/^basic-vnet-lab-\d{8}\.md$/);
  const path = await download.path();
  expect(path).toBeTruthy();
  const md = await readFile(path as string, 'utf8');

  expect(md).toContain('# Basic VNet lab');
  expect(md).toMatch(/- Generated: \d{2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} UTC/);
  expect(md).toContain('## Hierarchy & setup');
  expect(md).toContain('Region A (primary): `indonesiacentral`');
  expect(md).toContain('## Resources');
  expect(md).toContain('address space 10.0.0.0/16');
  expect(md).toContain('## Connections');
  expect(md).toContain('is associated with NSG nsg-app');
  expect(md).toContain('## Latest simulation');
  expect(md).toContain('Outcome: **delivered**');
  // Neither cost nor a lab was run in this session: honest MISSING, no figures.
  expect(md).toContain('MISSING — no cost estimate has been run');
  expect(md).toContain('MISSING — no lab has been run');
  expect(md).not.toMatch(/ESTIMATE USD/);
  await expect(page.getByText('Exported design summary (Markdown)')).toBeVisible();

  // Phone width: header wraps, no horizontal overflow.
  await page.setViewportSize({ width: 390, height: 844 });
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);

  expect(consoleErrors).toEqual([]);
});
