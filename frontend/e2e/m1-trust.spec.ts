import { expect, test } from '@playwright/test';

// M1 trust tranche: P0-1 draft autosave/restore, P0-2 failure states.
test('M1 draft: edit -> refresh -> restore prompt -> work back', async ({ page }) => {
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click();
  await page.getByLabel('Project name').fill('Draft survival lab');
  // Autosave is debounced 500ms; wait until the draft is in localStorage.
  await expect.poll(() => page.evaluate(
    () => localStorage.getItem('pg-draft-v1')?.includes('Draft survival lab'),
  )).toBe(true);
  await page.reload();
  await expect(page.getByText('Unsaved draft found')).toBeVisible();
  await page.getByRole('button', { name: 'Restore draft' }).click();
  await expect(page.getByLabel('Project name')).toHaveValue('Draft survival lab');
});

test('M1 catalog failure shows retry, not a silently empty palette', async ({ page }) => {
  await page.route('**/api/catalog*', (route) => route.abort());
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click();
  await expect(page.getByText(/Service catalog failed to load/)).toBeVisible();
  await expect(page.getByRole('button', { name: 'Retry catalog' })).toBeVisible();
});
