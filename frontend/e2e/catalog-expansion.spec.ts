import { expect, test } from "@playwright/test";

// Phase 2 catalog expansion (28 Dec 2026): 125 services, 47 playable,
// 78 diagram-only. New rows render with official icon (or generic glyph
// where the V25 pack has no exact-service icon), product name beside it,
// Diagram only badge and a verified Microsoft Learn Docs link. The full
// filtered list renders (no silent 80-row cap).
test("catalog expansion: search, diagram-only rows, docs links, icons", async ({ page }) => {
  await page.goto("/workspace/");
  await page.getByRole("button", { name: "Open example network" }).click().catch(() => undefined);
  await expect(page.getByText("Azure Playground", { exact: true }).first()).toBeVisible();

  const toggle = page.getByLabel(/Show diagram-only services \(78\)/);
  await toggle.check();
  await expect(page.getByText("125 service(s) shown.")).toBeVisible();
  await expect(page.locator(".catalog li")).toHaveCount(125);

  const search = page.getByLabel("Search catalog");
  await search.fill("Synapse");
  const synapse = page.locator(".catalog li", { hasText: "Azure Synapse Analytics" });
  await expect(synapse).toHaveCount(1);
  await expect(synapse.getByText("Diagram only")).toBeVisible();
  await expect(synapse.locator("img[src=\"/static/icons/synapse-analytics.svg\"]")).toBeVisible();
  await expect(synapse.getByRole("link", { name: "Docs" }))
    .toHaveAttribute("href", "https://learn.microsoft.com/en-us/azure/synapse-analytics/");

  // No exact-service icon in the pack -> generic glyph, never a borrowed icon.
  await search.fill("Purview");
  const purview = page.locator(".catalog li", { hasText: "Microsoft Purview" });
  await expect(purview).toHaveCount(1);
  await expect(purview.locator("img")).toHaveCount(0);
  await expect(purview.getByRole("link", { name: "Docs" }))
    .toHaveAttribute("href", "https://learn.microsoft.com/en-us/purview/");

  // Category chip from the official directory filters the rows:
  // 3 expansion + 7 recategorised (28 Dec 2026) = 10 Analytics.
  await search.fill("");
  await page.getByRole("button", { name: "Analytics", exact: true }).click();
  await expect(page.locator(".catalog li")).toHaveCount(10);
});
