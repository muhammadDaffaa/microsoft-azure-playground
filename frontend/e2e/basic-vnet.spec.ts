import { expect, test } from '@playwright/test';

// First vertical slice at /workspace/: default lab (VNet, 2 subnets, 2 VMs,
// NSG on sn-app) -> ping delivered -> add inbound deny rule -> STALE ->
// re-run denied naming the rule -> save (schema v3) + session isolation.
test('basic VNet lab: ping delivered, NSG deny, save', async ({ page, browser }) => {
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await expect(page.getByText('Azure Playground', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('vm-web').first()).toBeVisible();
  await expect(page.getByText('vm-app').first()).toBeVisible();
  await expect(page.getByText('nsg-app', { exact: true }).first()).toBeVisible();

  // Ping vm-web -> vm-app: delivered, with route + NSG events and snapshot.
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText(/delivered|ICMP echo reply/);
  await expect(page.getByText(/Security group check/).first()).toBeVisible();
  await expect(page.getByText(/Route chosen/).first()).toBeVisible();
  await expect(page.getByText(/^#[0-9a-f]{8}$/)).toBeVisible(); // deslop: hash chip, full snapshot in title

  // Step + packet inspector shows the server explanation.
  await page.getByRole('button', { name: 'Pause' }).click().catch(() => undefined);
  await page.getByRole('button', { name: 'Step' }).click();
  await expect(page.locator('.packet')).not.toBeEmpty();

  // TCP 443 also delivered before any deny rule.
  await page.getByLabel('Protocol').selectOption('tcp');
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText(/TCP connection established/);
  await page.getByLabel('Protocol').selectOption('ping');

  // Add inbound deny (priority 100) to the NSG on subnet B.
  await page.getByText('nsg-app', { exact: true }).first().click();
  await page.getByRole('button', { name: 'Add inbound deny rule' }).click();
  await expect(page.getByLabel('Rule 1 Name')).toHaveValue('DenyAllInbound');
  await expect(page.getByLabel('Rule 1 Priority')).toHaveValue('100');

  // Editing topology marks the previous result STALE.
  await expect(page.getByText('STALE').first()).toBeVisible();

  // Re-run: denied, and the backend explanation names the rule.
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText('DenyAllInbound');
  await expect(page.getByText('denied', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('STALE')).toHaveCount(0);

  // Save via schema_version 3 project document.
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText(/Saved project/)).toBeVisible();

  // Project open parity: New clears, Open… lists the saved project,
  // opening restores it (deny rule intact), duplicate + delete work.
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'New', exact: true }).click();
  await expect(page.getByText(/New lab/)).toBeVisible();
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'Open…' }).click();
  await expect(page.getByText(/Your saved projects/)).toBeVisible();
  const openBtn = page.getByRole('button', { name: /^Open #\d+$/ }).first();
  await expect(openBtn).toBeVisible();
  await openBtn.click();
  await expect(page.getByText(/Opened project #/)).toBeVisible();
  await page.getByText('nsg-app', { exact: true }).first().click();
  await expect(page.getByLabel('Rule 1 Name')).toHaveValue('DenyAllInbound');
  // Save now updates the open project in place (no new copy).
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: /^Save #\d+$/ }).click();
  await expect(page.getByText(/Updated project #/)).toBeVisible();
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'Open…' }).click();
  await page.getByRole('button', { name: /^Duplicate #\d+$/ }).first().click();
  await expect(page.getByText(/Duplicated as project #/)).toBeVisible();
  page.once('dialog', (d) => void d.accept());
  await page.getByRole('button', { name: /^Delete #\d+$/ }).first().click();
  await expect(page.getByText(/Deleted project #/)).toBeVisible();

  // M2.6 parity: hierarchy setup + regions + cost panels (Build mode).
  await page.getByRole('button', { name: 'Build', exact: true }).click();
  await expect(page.getByText('① Setup — Landing Zone')).toBeVisible();
  await expect(page.getByLabel('Setup resource group')).toHaveValue('rg-app-prod');
  await page.getByLabel('AWAF mode').selectOption('Detection');
  await expect(page.getByLabel('Region A')).toHaveValue('indonesiacentral');
  await expect(page.getByText(/Availability model in Indonesia Central/)).toBeVisible();
  await expect(page.getByText(/Global VNet Peering/)).toBeVisible();
  await page.getByLabel('Region A').selectOption('southeastasia');
  await expect(page.getByText(/Availability model in Southeast Asia/)).toBeVisible();
  await page.getByRole('button', { name: /Estimate cost in Southeast Asia/ }).click();
  await expect(page.locator('.cost')).toContainText(/ESTIMATE \$[\d.]+\/month/, { timeout: 60_000 });
  await expect(page.locator('.cost')).toContainText('unpriced (no baseline)');
  // Parity state persists through save + reopen.
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: /^Save #\d+$/ }).click();
  await expect(page.getByText(/Updated project #/)).toBeVisible();
  await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'New', exact: true }).click();
  await expect(page.getByLabel('Region A')).toHaveValue('indonesiacentral');
  if (!(await page.getByText(/Your saved projects/).isVisible())) {
    await page.getByText('File ▾').click();
  await page.getByRole('button', { name: 'Open…' }).click();
  }
  await page.getByRole('button', { name: /^Open #\d+$/ }).first().click();
  await expect(page.getByText(/Opened project #/)).toBeVisible();
  await expect(page.getByLabel('Region A')).toHaveValue('southeastasia');
  await expect(page.getByLabel('AWAF mode')).toHaveValue('Detection');

  // Session isolation: a fresh browser context has its own project list.
  const other = await browser.newContext();
  const res = await other.request.get('http://127.0.0.1:5173/api/projects');
  const body = await res.json();
  expect(body.projects).toHaveLength(0);
  await other.close();
});

test('mobile 390px: panels stack, no horizontal overflow', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await expect(page.getByText('Azure Playground', { exact: true }).first()).toBeVisible();
  const overflow = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }));
  expect(overflow.scrollWidth).toBeLessThanOrEqual(overflow.innerWidth + 1);
});
