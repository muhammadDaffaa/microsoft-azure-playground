import { expect, test, type Page } from '@playwright/test';

async function openFile(page: Page) {
  await page.locator('details.menu > summary').first()
    .evaluate((e) => (e as HTMLElement).click());
}

// M2 revisions UI: history only for the saved open project, empty state,
// restore with confirm, restore itself undoable, and saving after a
// restore uses the fresh token (no false save conflict).
test('history list, restore, undo restore, then save without conflict', async ({ page }) => {
  test.setTimeout(90_000);
  const confirms: string[] = [];
  page.on('dialog', (d) => { confirms.push(d.message()); void d.accept(); });

  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);

  // Unsaved project: History is disabled.
  await openFile(page);
  await expect(page.getByRole('button', { name: 'History…' })).toBeDisabled();
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText(/Saved project #\d+/)).toBeVisible();
  const id = (await page.getByText(/Saved project #(\d+)/).textContent())?.match(/#(\d+)/)?.[1];
  expect(id).toBeTruthy();

  // No earlier versions yet: plain-English empty state.
  await openFile(page);
  await page.getByRole('button', { name: 'History…' }).click();
  const history = page.getByRole('region', { name: 'Project history' });
  await expect(history).toContainText('No earlier versions yet');

  // Rename + save: the previous version lands in History with its count.
  await page.getByLabel('Project name').fill('Renamed lab');
  await openFile(page);
  await page.getByRole('button', { name: new RegExp(`^Save #${id}$`) }).click();
  await expect(page.getByText(/Updated project/)).toBeVisible();
  await expect(history).toContainText('“Basic VNet lab”');
  await expect(history).toContainText(/\d+ resources/);

  // Restore it (confirm says the restore can be undone).
  await history.getByRole('button', { name: 'Restore' }).first().click();
  await expect(page.getByText(/Restored “Basic VNet lab”/)).toBeVisible();
  await expect(page.getByLabel('Project name')).toHaveValue('Basic VNet lab');
  expect(confirms.join('\n')).toContain('undo this restore');

  // The version we had before ("Renamed lab") is now in History: undo.
  await expect(history).toContainText('“Renamed lab”');
  await history.getByRole('button', { name: 'Restore' }).first().click();
  await expect(page.getByText(/Restored “Renamed lab”/)).toBeVisible();
  await expect(page.getByLabel('Project name')).toHaveValue('Renamed lab');

  // Save after restore: fresh token, so no save-conflict dialog.
  await openFile(page);
  await page.getByRole('button', { name: new RegExp(`^Save #${id}$`) }).click();
  await expect(page.getByText(/Updated project/)).toBeVisible();
  await expect(page.getByRole('alertdialog', { name: 'Save conflict' })).toBeHidden();
});
