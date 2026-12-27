import { expect, test } from '@playwright/test';

// M3 augmented NSG rules: editor hint + plain inline validation, and a
// comma-list deny rule (second source element, protocol Any) actually
// denying the ping in simulation — priority/first-match unchanged.
test('augmented NSG rule: hint, validation, list deny in simulation', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);
  await expect(page.getByText('nsg-app', { exact: true }).first()).toBeVisible();

  await page.getByText('nsg-app', { exact: true }).first().click();
  await expect(page.getByText(/Augmented rule: combine values with commas/))
    .toBeVisible();
  await page.getByRole('button', { name: 'Add inbound deny rule' }).click();
  await expect(page.getByLabel('Rule 1 Name')).toHaveValue('DenyAllInbound');

  // Invalid list entry is flagged plainly, value kept as typed.
  await page.getByLabel('Rule 1 Source', { exact: true }).fill('VirtualNetwork,Internet');
  await expect(page.getByText(/multiple service tags/)).toBeVisible();
  await page.getByLabel('Rule 1 Destination port', { exact: true }).fill('80,https');
  await expect(page.getByText(/"https" is not a port/)).toBeVisible();

  // Valid augmented rule: vm-web (10.0.1.4) matches the second source
  // element; protocol Any; ports list includes the ping wildcard.
  await page.getByLabel('Rule 1 Name').fill('DenyAugmented');
  await page.getByLabel('Rule 1 Protocol').fill('Any');
  await page.getByLabel('Rule 1 Source', { exact: true }).fill('10.0.9.0/24,10.0.1.0/24');
  await page.getByLabel('Rule 1 Destination port', { exact: true }).fill('*');
  await expect(page.getByText(/multiple service tags/)).toHaveCount(0);
  await expect(page.getByText(/is not a port/)).toHaveCount(0);

  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line')).toContainText('DenyAugmented');
  await expect(page.getByText('denied', { exact: true }).first()).toBeVisible();
});
