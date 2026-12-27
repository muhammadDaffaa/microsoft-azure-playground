import { expect, test } from '@playwright/test';

// M2 validation summary: clean design shows "No issues found"; breaking a
// VM IP surfaces a plain-English issue; clicking it focuses the resource;
// fixing it clears the list. Nothing is silently repaired.
test('validation summary lists issues, click focuses, fix clears', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);

  const panel = page.getByLabel('Validation summary');
  await expect(panel).toBeVisible();
  await expect(panel.getByText('No issues found')).toBeVisible();

  // vm-web is selected by default; give it vm-app's IP (duplicate) — the
  // typed value must stay exactly as typed (no silent fix).
  const ip = page.getByLabel('Private IP', { exact: true });
  await ip.fill('10.0.2.4');
  await expect(ip).toHaveValue('10.0.2.4');
  const issue = panel.getByRole('button', { name: /already used by/ });
  await expect(issue).toBeVisible();
  await expect(panel.getByText('error', { exact: true }).first()).toBeVisible();

  // Click-to-focus selects the offending VM (vm-app holds the duplicate)
  // in the inspector.
  await issue.click();
  await expect(page.getByLabel('Private IP', { exact: true })).toHaveValue('10.0.2.4');
  await expect(page.locator('.inspector-head')).toContainText('vm-app');

  // Fix vm-web's IP back: the summary returns to the empty state.
  await page.locator('.rf-node', { hasText: 'vm-web' }).first().click();
  await expect(page.locator('.inspector-head')).toContainText('vm-web');
  await page.getByLabel('Private IP', { exact: true }).fill('10.0.1.4');
  await expect(panel.getByText('No issues found')).toBeVisible();
});
