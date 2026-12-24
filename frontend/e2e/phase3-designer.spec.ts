import { expect, test } from '@playwright/test';

// Phase 3: general undo/redo + multi-select in the visual designer.
test('undo/redo buttons and shift-click multi-select', async ({ page }) => {
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click();
  const undo = page.getByRole('button', { name: /Undo/ });
  await expect(undo).toBeDisabled();
  await page.getByRole('button', { name: /\+ Virtual Machine/ }).click();
  await expect(undo).toBeEnabled();
  await undo.click();
  await expect(page.getByRole('button', { name: /Redo/ })).toBeEnabled();
  await page.getByRole('button', { name: /Redo/ }).click();
  // Shift-click a second VM -> multi-select inspector.
  const vms = page.locator('.rf-node.kind-vm');
  await vms.first().click();
  await vms.nth(1).click({ modifiers: ['Shift'] });
  await expect(page.getByText(/2 resources selected/)).toBeVisible();
  await expect(page.getByRole('button', { name: /Delete selected \(2\)/ })).toBeVisible();
});
