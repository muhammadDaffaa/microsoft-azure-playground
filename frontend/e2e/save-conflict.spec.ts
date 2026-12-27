import { expect, test, type Page } from '@playwright/test';

async function openFile(page: Page) {
  await page.locator('details.menu > summary').first()
    .evaluate((e) => (e as HTMLElement).click());
}

// M2-1: project changes after opening (simulated other tab via API with
// the same session); the stale UI save must show the conflict dialog,
// never silently overwrite.
test('stale save shows conflict dialog with reload / save-as-copy', async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click().catch(() => undefined);
  await openFile(page);
  await page.getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText(/Saved project #\d+/)).toBeVisible();
  const id = (await page.getByText(/Saved project #(\d+)/).textContent())?.match(/#(\d+)/)?.[1];
  expect(id).toBeTruthy();

  // Other tab: fetch + save with the current token, moving the revision.
  const doc = await (await page.request.get(`/api/projects/${id}`)).json();
  const other = await page.request.put(`/api/projects/${id}`, {
    data: { ...doc, name: 'Edited in other tab', expected_updated_at: doc.updated_at },
  });
  expect(other.ok()).toBeTruthy();

  // This tab still holds the old token: save -> 409 -> dialog.
  await openFile(page);
  await page.getByRole('button', { name: new RegExp(`^Save #${id}$`) }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Save conflict' });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText('changed since you opened it');
  await expect(dialog).toContainText('Edited in other tab');
  await expect(dialog.getByRole('button', { name: 'Reload latest' })).toBeVisible();
  await expect(dialog.getByRole('button', { name: 'Save as copy' })).toBeVisible();

  // Save as copy keeps this tab's work as a new project; original untouched.
  await dialog.getByRole('button', { name: 'Save as copy' }).click();
  await expect(page.getByText(/Saved project #\d+/)).toBeVisible();
  await expect(dialog).toBeHidden();
  const after = await (await page.request.get(`/api/projects/${id}`)).json();
  expect(after.name).toBe('Edited in other tab');
});
