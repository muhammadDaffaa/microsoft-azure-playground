import { expect, test } from '@playwright/test';

// Subnet service-endpoint canvas editor: enable Microsoft.Storage on
// sn-app, enter a modelled prefix, canvas label + inspector state
// agree, disable removes it. Backend semantics (route only on the
// enabled subnet, UDR cannot override, unmodelled = INDETERMINATE)
// are pinned in tests/test_phase1_simulation_accuracy.py.
test('service endpoints: subnet editor toggle + modelled prefixes',
  async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto('/workspace/');
    await page.getByRole('button', { name: 'Open example network' })
      .click().catch(() => undefined);
    const subnetNode = page.locator('.group-label',
      { hasText: 'sn-app' }).first();
    await expect(subnetNode).toBeVisible();
    await subnetNode.click();
    await expect(page.getByText(/VirtualNetworkServiceEndpoint/))
      .toBeVisible();
    await expect(page.getByText(/cannot be overridden by a route/))
      .toBeVisible();
    const storage = page.getByLabel(
      'Service endpoint Microsoft.Storage', { exact: true });
    await expect(storage).not.toBeChecked();
    await expect(page.getByLabel(
      'Service endpoint Microsoft.Sql', { exact: true }))
      .not.toBeChecked();

    await storage.check();
    await expect(storage).toBeChecked();
    const prefixes = page.getByLabel(
      'Modelled prefixes for Microsoft.Storage', { exact: true });
    await prefixes.fill('203.0.113.0/24');
    await expect(prefixes).toHaveValue('203.0.113.0/24');
    // Canvas subnet label shows the enabled endpoint.
    await expect(page.getByText(/Microsoft\.Storage/).first())
      .toBeVisible();

    // Survives a reload via the local draft (autosave debounced).
    await page.waitForFunction(
      () => localStorage.getItem('pg-draft-v1')
        ?.includes('Microsoft.Storage'));
    await page.reload();
    await expect(page.getByText('Unsaved draft found')).toBeVisible();
    await page.getByRole('button', { name: 'Restore draft' }).click();
    await page.locator('.group-label', { hasText: 'sn-app' })
      .first().click();
    await expect(page.getByLabel(
      'Service endpoint Microsoft.Storage', { exact: true }))
      .toBeChecked();
    await expect(page.getByLabel(
      'Modelled prefixes for Microsoft.Storage', { exact: true }))
      .toHaveValue('203.0.113.0/24');

    // Disable removes the endpoint and its prefix editor.
    await page.getByLabel('Service endpoint Microsoft.Storage',
      { exact: true }).uncheck();
    await expect(page.getByLabel(
      'Modelled prefixes for Microsoft.Storage', { exact: true }))
      .toHaveCount(0);
  });
