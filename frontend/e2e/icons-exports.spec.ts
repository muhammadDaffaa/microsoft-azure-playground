import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

// Official Azure icons on canvas/palette/catalog (product name beside,
// generic glyph where the V25 pack has none), footer attribution, no
// Classic UI link, and Bicep + PNG downloads of the current design.
test('icons with product names, footer attribution, Bicep and PNG export', async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(m.text());
  });
  page.on('pageerror', (e) => consoleErrors.push(String(e)));

  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await expect(page.getByText('Azure Playground', { exact: true }).first()).toBeVisible();

  // Canvas: VNet + VM nodes carry the official icon + product name;
  // subnet/NSG have no pack icon and show the generic glyph + name.
  await expect(page.locator('img[src="/static/icons/virtual-network.svg"]').first()).toBeVisible();
  await expect(page.locator('img[src="/static/icons/virtual-machines.svg"]').first()).toBeVisible();
  await expect(page.getByText('Virtual Network', { exact: false }).first()).toBeVisible();
  await expect(page.getByText('Network Security Group').first()).toBeVisible();
  // Icons actually load (not broken images).
  const natural = await page.locator('img[src="/static/icons/virtual-network.svg"]').first()
    .evaluate((img: HTMLImageElement) => img.naturalWidth);
  expect(natural).toBeGreaterThan(0);

  // Palette + catalog icons; catalog-only fallback stays a glyph.
  await expect(page.getByRole('button', { name: /Virtual Machine \(NIC\)/ })
    .locator('img[src="/static/icons/virtual-machines.svg"]')).toBeVisible();
  await expect(page.locator('.catalog img[src^="/static/icons/"]').first()).toBeVisible();

  // Footer attribution/disclaimer; Classic UI is gone.
  await expect(page.locator('footer')).toContainText('not endorsed by Microsoft');
  await expect(page.getByRole('link', { name: 'Classic UI' })).toHaveCount(0);

  const [bicepDownload] = await Promise.all([
    page.waitForEvent('download'),
    (await page.getByText('Export ▾').click(), page.getByRole('button', { name: 'Export Bicep' }).click()),
  ]);
  expect(bicepDownload.suggestedFilename()).toBe('basic-vnet-lab.bicep');
  const bicep = await readFile((await bicepDownload.path()) as string, 'utf8');
  expect(bicep).toContain("Microsoft.Network/virtualNetworks@2024-05-01");
  expect(bicep).toContain("addressPrefixes: ['10.0.0.0/16']");
  expect(bicep).toContain('Microsoft.Network/networkSecurityGroups@2022-07-01');
  expect(bicep).toContain('MISSING in the design'); // VM size/image TODO, not invented
  await expect(page.getByText(/Exported Bicep/)).toBeVisible();

  const [pngDownload] = await Promise.all([
    page.waitForEvent('download'),
    (await page.getByText('Export ▾').click(), page.getByRole('button', { name: 'Export PNG' }).click()),
  ]);
  expect(pngDownload.suggestedFilename()).toBe('basic-vnet-lab.png');
  const png = await readFile((await pngDownload.path()) as string);
  expect([...png.subarray(0, 8)]).toEqual([137, 80, 78, 71, 13, 10, 26, 10]); // PNG magic
  expect(png.length).toBeGreaterThan(5_000);
  await expect(page.getByText('Exported canvas diagram (PNG)')).toBeVisible();

  // Phone width: no horizontal overflow with the new header buttons/footer.
  await page.setViewportSize({ width: 390, height: 844 });
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);

  expect(consoleErrors).toEqual([]);
});
