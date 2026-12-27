import { describe, expect, it } from 'vitest';
import { ANALOGIES, MVP_ANALOGIES } from './catalogCopy';

describe('catalog plain-language copy (UX-07)', () => {
  it('covers the 47 playable services with non-empty analogies', () => {
    expect(Object.keys(ANALOGIES)).toHaveLength(47);
    for (const v of Object.values(ANALOGIES)) expect(v.length).toBeGreaterThan(10);
  });
  it('covers the 6 canvas kinds', () => {
    expect(Object.keys(MVP_ANALOGIES).sort())
      .toEqual(['nsg', 'peering', 'routeTable', 'subnet', 'vm', 'vnet']);
  });
});
