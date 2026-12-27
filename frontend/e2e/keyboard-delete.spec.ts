import { expect, test } from '@playwright/test';

// M2 keyboard Delete: Delete/Backspace removes the canvas selection
// (single leaf immediately, multi/descendants after confirm), always
// undoable, and never while typing or in/behind a dialog.
test('keyboard delete: guards, single, multi confirm, descendants, undo', async ({ page }) => {
  test.setTimeout(90_000);
  const dialogs: string[] = [];
  let dialogAction: 'accept' | 'dismiss' = 'accept';
  page.on('dialog', async (d) => {
    dialogs.push(d.message());
    if (dialogAction === 'accept') await d.accept();
    else await d.dismiss();
  });
  const node = (name: string) => page.locator('.rf-node', { hasText: name });

  await page.goto('/workspace/');
  // Behind the welcome dialog, Delete/Backspace must not delete the
  // default-selected vm-web.
  await expect(page.getByRole('dialog', { name: 'Welcome' })).toBeVisible();
  await page.keyboard.press('Delete');
  await page.keyboard.press('Backspace');
  await page.getByRole('button', { name: 'Open example network' }).click();
  await expect(node('vm-web')).toBeVisible();
  expect(dialogs).toEqual([]);

  // Single leaf: Delete removes immediately, no confirm; Ctrl+Z restores.
  await node('vm-web').first().click();
  await expect(page.locator('.inspector-head')).toContainText('vm-web');
  await page.keyboard.press('Delete');
  await expect(node('vm-web')).toHaveCount(0);
  await expect(page.getByText(/Deleted vm-web — Undo/)).toBeVisible();
  expect(dialogs).toEqual([]);
  await page.keyboard.press('Control+z');
  await expect(node('vm-web')).toBeVisible();

  // Typing guard: Delete/Backspace inside an input edits text only.
  await node('vm-web').first().click();
  const ip = page.getByLabel('Private IP', { exact: true });
  await ip.click();
  await page.keyboard.press('Delete');
  await page.keyboard.press('Backspace');
  await expect(node('vm-web')).toBeVisible();
  await expect(page.locator('.inspector-head')).toContainText('vm-web');

  // Multi-select: Backspace asks first (existing wording), one undo step.
  await node('vm-web').first().click();
  await node('vm-app').first().click({ modifiers: ['Shift'] });
  await expect(page.getByText('2 resources selected')).toBeVisible();
  await page.keyboard.press('Backspace');
  await expect(node('vm-web')).toHaveCount(0);
  await expect(node('vm-app')).toHaveCount(0);
  expect(dialogs).toEqual([
    'Delete 2 selected resources (and anything inside them)? You can undo right after.',
  ]);
  await page.keyboard.press('Control+z');
  await expect(node('vm-web')).toBeVisible();
  await expect(node('vm-app')).toBeVisible();

  // Descendants: deleting the VNet confirms with the inside count;
  // cancelling keeps everything, accepting removes all, undo restores.
  await page.locator('.group-label', { hasText: 'vnet-a' }).first().click();
  await expect(page.locator('.inspector-head')).toContainText('vnet-a');
  dialogAction = 'dismiss';
  await page.keyboard.press('Delete');
  await expect(node('vm-web')).toBeVisible();
  expect(dialogs[1]).toContain('vnet-a');
  expect(dialogs[1]).toContain('5 resources inside or connected');
  dialogAction = 'accept';
  await page.keyboard.press('Delete');
  await expect(node('vm-web')).toHaveCount(0);
  await expect(node('vm-app')).toHaveCount(0);
  await page.keyboard.press('Control+z');
  await expect(node('vm-web')).toBeVisible();
  await expect(node('vm-app')).toBeVisible();
});
