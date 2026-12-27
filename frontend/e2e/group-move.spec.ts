import { expect, test, type Page } from '@playwright/test';

// M2 group-move: dragging a multi-selection moves every selected node
// together (offsets preserved) as ONE undo step; Shift-drag on empty
// canvas box-selects; a selected parent+child pair never double-moves
// the child. Regression guard: the selection sync must not loop the
// page blank (stable onSelectionChange + unchanged-set no-op).
test('group move: shift-click drag, box select, nested, undo', async ({ page }) => {
  test.setTimeout(90_000);
  const node = (id: string) => page.locator(`.react-flow__node[data-id="${id}"]`);
  const box = async (id: string) => {
    const b = await node(id).boundingBox();
    if (!b) throw new Error(`no bounding box for ${id}`);
    return b;
  };
  const dragBy = async (x: number, y: number, dx: number, dy: number) => {
    await page.mouse.move(x, y);
    await page.mouse.down();
    await page.mouse.move(x + dx / 2, y + dy / 2, { steps: 6 });
    await page.mouse.move(x + dx, y + dy, { steps: 6 });
    await page.mouse.up();
  };
  const centre = (b: { x: number; y: number; width: number; height: number }) =>
    ({ x: b.x + b.width / 2, y: b.y + b.height / 2 });

  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' }).click();
  await expect(page.locator('.rf-node', { hasText: 'vm-web' })).toBeVisible();
  // Default selection survives the selection-sync mount (no blank page,
  // no cleared inspector).
  await expect(page.locator('.inspector-head')).toContainText('vm-web');

  // Shift-click multi-select, then drag one member: both move together.
  await node('nic-b').click({ modifiers: ['Shift'] });
  await expect(page.getByText('2 resources selected')).toBeVisible();
  const a0 = await box('nic-a'); const b0 = await box('nic-b');
  const c = centre(a0);
  await dragBy(c.x, c.y, 28, 20);
  await expect(page.getByText('2 resources selected')).toBeVisible();
  const a1 = await box('nic-a'); const b1 = await box('nic-b');
  expect(Math.abs((a1.x - a0.x) - 28)).toBeLessThan(4);
  expect(Math.abs((a1.y - a0.y) - 20)).toBeLessThan(4);
  // Same delta for the other member: offset between them preserved.
  expect(Math.abs((b1.x - b0.x) - (a1.x - a0.x))).toBeLessThan(3);
  expect(Math.abs((b1.y - b0.y) - (a1.y - a0.y))).toBeLessThan(3);

  // One Ctrl+Z undoes the whole group move; redo reapplies it.
  await page.keyboard.press('Control+z');
  await expect.poll(async () => Math.abs((await box('nic-a')).x - a0.x)).toBeLessThan(3);
  await expect.poll(async () => Math.abs((await box('nic-b')).x - b0.x)).toBeLessThan(3);
  await page.keyboard.press('Control+Shift+z');
  await expect.poll(async () => Math.abs((await box('nic-a')).x - a1.x)).toBeLessThan(3);
  await expect.poll(async () => Math.abs((await box('nic-b')).x - b1.x)).toBeLessThan(3);
  await page.keyboard.press('Control+z');
  await expect.poll(async () => Math.abs((await box('nic-a')).x - a0.x)).toBeLessThan(3);

  // Box selection: zoom out for empty pane, Shift-drag a box that fully
  // contains both VMs (but no subnet/VNet/NSG) -> exactly the two VMs.
  await page.getByRole('button', { name: 'Zoom Out' }).click();
  await page.getByRole('button', { name: 'Zoom Out' }).click();
  await page.waitForTimeout(400);
  const vnet = await box('vnet-a');
  const va = await box('nic-a'); const vb = await box('nic-b');
  const start = { x: vnet.x - 14, y: vnet.y - 14 };
  // Fully contain both VMs; subnets/VNet/NSG extend past the box, so
  // full-containment selection picks exactly the two VMs.
  const end = {
    x: vb.x + vb.width + 10,
    y: Math.max(va.y + va.height, vb.y + vb.height) + 8,
  };
  expect(start.x).toBeLessThan(va.x);
  await page.keyboard.down('Shift');
  await dragBy(start.x, start.y, end.x - start.x, end.y - start.y);
  await page.keyboard.up('Shift');
  await expect(page.getByText('2 resources selected')).toBeVisible();
  await expect(page.locator('.inspector')).toContainText('vm-web');
  await expect(page.locator('.inspector')).toContainText('vm-app');
  // Page is alive after box selection (no render loop / blank page).
  await expect(page.locator('.rf-node', { hasText: 'vm-web' })).toBeVisible();

  // Nested parent+child: select sn-web + vm-web, drag the subnet; the
  // VM rides along exactly once (same delta, not double), one undo.
  await page.locator('.group-label', { hasText: 'sn-web' }).first().click();
  await node('nic-a').click({ modifiers: ['Shift'] });
  await expect(page.getByText('2 resources selected')).toBeVisible();
  const sn0 = await box('sn-web'); const vm0 = await box('nic-a');
  const label = await page.locator('.group-label', { hasText: 'sn-web' })
    .first().boundingBox();
  if (!label) throw new Error('no sn-web label box');
  const lc = centre(label);
  await dragBy(lc.x, lc.y, 24, 14);
  const sn1 = await box('sn-web'); const vm1 = await box('nic-a');
  expect(Math.abs((sn1.x - sn0.x) - 24)).toBeLessThan(4);
  expect(Math.abs((vm1.x - vm0.x) - (sn1.x - sn0.x))).toBeLessThan(3);
  expect(Math.abs((vm1.y - vm0.y) - (sn1.y - sn0.y))).toBeLessThan(3);
  await page.keyboard.press('Control+z');
  await expect.poll(async () => Math.abs((await box('sn-web')).x - sn0.x)).toBeLessThan(3);
  await expect.poll(async () => Math.abs((await box('nic-a')).x - vm0.x)).toBeLessThan(3);
});
