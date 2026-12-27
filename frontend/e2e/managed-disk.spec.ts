import { expect, test } from '@playwright/test';

// M3 Managed Disk: add from palette, configure type/size, attach to a VM
// (LUN + host caching), VM inspector shows the data disk, detach warns
// unattached in the validation summary, invalid size is an error.
test('managed disk: add, attach, VM shows it, detach, validation', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);
  await expect(page.getByText('vm-web', { exact: true }).first()).toBeVisible();

  // Palette carries the registry label + analogy.
  await page.getByRole('button', { name: /\+ Managed Disk/ }).click();
  await expect(page.locator('.inspector-head')).toContainText('Managed Disk');
  await page.getByLabel('Disk type', { exact: true })
    .selectOption('Standard SSD');
  await page.getByLabel('Disk size GB', { exact: true }).fill('256');

  // Unattached disk warns in the validation summary.
  const panel = page.getByLabel('Validation summary');
  await expect(panel.getByText(/not attached to any/)).toBeVisible();

  // Attach to vm-web; LUN + host caching are plain inspector fields.
  await page.getByLabel('Attached to VM', { exact: true })
    .selectOption({ label: 'vm-web' });
  await expect(page.getByLabel('LUN', { exact: true })).toHaveValue('0');
  await page.getByLabel('Host caching', { exact: true })
    .selectOption('ReadOnly');
  await expect(panel.getByText('No issues found')).toBeVisible();

  // VM inspector lists the attached data disk with LUN/caching.
  await page.locator('.rf-node', { hasText: 'vm-web' }).first().click();
  await expect(page.locator('.inspector-head')).toContainText('vm-web');
  await expect(page.getByText('Data disks', { exact: true })).toBeVisible();
  await expect(page.getByLabel(/LUN for managedDisk-1/)).toHaveValue('0');
  await expect(page.getByLabel(/Host caching for managedDisk-1/))
    .toHaveValue('ReadOnly');
  // OS disk fields remain on the VM.
  await expect(page.getByLabel('OS disk type', { exact: true })).toBeVisible();
  await expect(page.getByLabel('OS disk size GB', { exact: true }))
    .toBeVisible();

  // Detach from the VM; the unattached warning returns.
  await page.getByRole('button', { name: /Detach managedDisk-1/ }).click();
  await expect(panel.getByText(/not attached to any/)).toBeVisible();

  // Invalid size is a server validation error, never silently fixed.
  await page.locator('.rf-node', { hasText: 'managedDisk-1' }).first().click();
  await page.getByLabel('Disk size GB', { exact: true }).fill('0');
  await expect(panel.getByText(/size_gb 0 must be 1-32767 GB/))
    .toBeVisible();
  await page.getByLabel('Disk size GB', { exact: true }).fill('256');
  await expect(panel.getByText(/size_gb/)).toHaveCount(0);
});
