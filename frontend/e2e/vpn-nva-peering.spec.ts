import { expect, test } from '@playwright/test';

// M3 VPN/NVA + directional peering: add GatewaySubnet + VPN gateway
// (warning until the subnet is named exactly GatewaySubnet), LNG with
// on-premises prefixes, VPN connection tunnel state drives the hybrid
// ping; NVA forwarding toggle; peering flags are per direction.
test('hybrid VPN: gateway subnet warning, tunnel state drives ping', async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);
  await expect(page.getByText('vm-web', { exact: true }).first()).toBeVisible();
  const panel = page.getByLabel('Validation summary');

  // VPN gateway first: plain GatewaySubnet warning in inspector+summary.
  await page.getByRole('button', { name: /\+ VPN Gateway/ }).click();
  await expect(page.locator('.inspector-head')).toContainText('VPN Gateway');
  await page.getByLabel('VPN gateway SKU', { exact: true })
    .selectOption('VpnGw2AZ');
  await expect(page.getByText(/No subnet named exactly GatewaySubnet/))
    .toBeVisible();
  await expect(panel.getByText(/no subnet named exactly GatewaySubnet/))
    .toBeVisible();

  // Add a subnet and name it GatewaySubnet: warning clears.
  await page.getByRole('button', { name: /\+ Subnet/ }).click();
  await page.getByLabel('Name', { exact: true }).fill('GatewaySubnet');
  await page.getByLabel('Prefix', { exact: true }).fill('10.0.255.0/27');
  await expect(panel.getByText(/GatewaySubnet/)).toHaveCount(0);

  // LNG defaults carry on-premises prefix + test host.
  await page.getByRole('button', { name: /\+ Local Network Gateway/ }).click();
  await expect(page.locator('.inspector-head'))
    .toContainText('Local Network Gateway');
  await expect(page.getByLabel('On-premises address prefixes'))
    .toHaveValue('192.168.10.0/24');
  await expect(page.getByLabel('On-premises test host IP'))
    .toHaveValue('192.168.10.5');

  // VPN connection wires the two gateways; tunnel connected.
  await page.getByRole('button', { name: /\+ VPN Connection/ }).click();
  await expect(page.locator('.inspector-head')).toContainText('VPN Connection');
  await expect(page.getByLabel('Tunnel state', { exact: true }))
    .toHaveValue('connected');

  // Hybrid ping vm-web -> on-premises host is delivered via the tunnel.
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByLabel('Source', { exact: true })
    .selectOption({ label: 'vm-web' });
  await page.getByLabel('Destination', { exact: true })
    .selectOption('192.168.10.5'); // LNG on-premises test host
  await page.getByRole('button', { name: /Run/ }).click();
  await expect(page.getByText('✅ Allowed')).toBeVisible();
  await expect(page.getByText(/VPN tunnel/).first()).toBeVisible();

  // Disconnect the tunnel: the same ping must now fail honestly.
  await page.getByRole('button', { name: 'Build', exact: true }).click();
  await page.locator('.rf-node', { hasText: 'vpnConnection-1' }).first().click();
  await page.getByLabel('Tunnel state', { exact: true })
    .selectOption('disconnected');
  await expect(panel.getByText(/tunnel is disconnected/)).toBeVisible();
  await page.getByRole('button', { name: 'Test', exact: true }).click();
  await page.getByRole('button', { name: /Run/ }).click();
  await expect(page.getByText('⛔ Blocked')).toBeVisible();
});

test('NVA forwarding toggle + directional peering flags', async ({ page }) => {
  test.setTimeout(120_000);
  await page.goto('/workspace/');
  await page.getByRole('button', { name: 'Open example network' })
    .click().catch(() => undefined);
  await expect(page.getByText('vm-web', { exact: true }).first()).toBeVisible();
  const panel = page.getByLabel('Validation summary');

  await page.getByRole('button', { name: /\+ Virtual Appliance/ }).click();
  await expect(page.locator('.inspector-head')).toContainText('NVA');
  await expect(page.getByLabel('IP forwarding enabled')).toBeChecked();
  await expect(panel.getByText(/no route points at this appliance/))
    .toBeVisible();
  await page.getByLabel('IP forwarding enabled').uncheck();
  await expect(panel.getByText(/IP forwarding is off/)).toBeVisible();
  await page.getByLabel('IP forwarding enabled').check();

  // Second VNet + peering: flags are edited per direction.
  await page.getByRole('button', { name: /\+ Virtual Network/ }).first().click();
  await page.getByRole('button', { name: /\+ VNet Peering/ }).click();
  await expect(page.getByText('Peering settings (directional)')).toBeVisible();
  const transit = page.getByLabel(/Allow gateway transit/);
  await expect(transit).toHaveCount(2);
  await transit.first().check();
  const useRemote = page.getByLabel(/Use remote gateways/);
  await useRemote.nth(1).check();
  // Hub allows transit but has no gateway yet: plain warning.
  await expect(panel.getByText(/allows gateway transit but has no VPN gateway/))
    .toBeVisible();
});
