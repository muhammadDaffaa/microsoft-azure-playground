import { expect, test } from '@playwright/test';

// M3 service-tag registry: editor datalist + hint, unknown-tag inline
// validation, regional tag accepted, and an unmodelled-tag deny rule
// producing an explicit INDETERMINATE simulation result (never a
// silent allow/deny on invented prefixes).
test('service tags: datalist, validation, indeterminate result', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);
  await expect(page.getByText('nsg-app', { exact: true }).first()).toBeVisible();

  await page.getByText('nsg-app', { exact: true }).first().click();
  await expect(page.getByText(/INDETERMINATE rather than a guessed/))
    .toBeVisible();
  await expect(page.locator(
    '#nsg-service-tags option[value="Storage.WestUS"]')).toHaveCount(1);
  await expect(page.locator(
    '#nsg-service-tags option[value="AzureActiveDirectory"]'))
    .toHaveCount(1);
  await expect(page.getByLabel('Rule 1 Source', { exact: true }))
    .toHaveCount(0);

  await page.getByRole('button', { name: 'Add inbound deny rule' }).click();
  await expect(page.getByLabel('Rule 1 Source', { exact: true }))
    .toHaveAttribute('list', 'nsg-service-tags');

  // Unknown tag is rejected plainly, naming the known registry.
  await page.getByLabel('Rule 1 Source', { exact: true }).fill('EntraID');
  await expect(page.getByText(/not a known service tag/)).toBeVisible();
  await expect(page.getByText(/AzureActiveDirectory/).first()).toBeVisible();

  // Regional suffix on a non-regional tag is rejected too.
  await page.getByLabel('Rule 1 Source', { exact: true })
    .fill('AzureMonitor.WestUS');
  await expect(page.getByText(/does not support regional scope/))
    .toBeVisible();

  // Valid unmodelled tag: no validation error, simulation indeterminate
  // (deny rule may match before the default AllowVnetInBound).
  await page.getByLabel('Rule 1 Name').fill('DenyTrafficManager');
  await page.getByLabel('Rule 1 Source', { exact: true })
    .fill('AzureTrafficManager');
  await expect(page.getByText(/not a known service tag/)).toHaveCount(0);
  await expect(page.getByText(/does not support regional scope/))
    .toHaveCount(0);

  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: '▶ Run' }).click();
  await expect(page.locator('.outcome-line'))
    .toContainText('INDETERMINATE');
  await expect(page.getByText(/Indeterminate \(unmodelled service tag\)/))
    .toBeVisible();
});
