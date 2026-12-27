import { describe, expect, it } from 'vitest';
import {
  NSG_REGIONAL_SERVICE_TAGS, NSG_SERVICE_TAGS, normalizeNsgProtocol,
  nsgRuleErrors, parseServiceTag, splitNsgList,
} from './nsgRule';
import type { NsgRule } from './types';

const base: NsgRule = {
  name: 'Aug', priority: 200, direction: 'inbound', access: 'Allow',
  protocol: 'tcp', source: '*', destination: '*',
  source_port: '*', destination_port: '*',
};
const rule = (over: Partial<NsgRule>): NsgRule => ({ ...base, ...over });

describe('augmented NSG rule validation (plain mirror of simcore)', () => {
  it('accepts comma lists of prefixes and ports/ranges', () => {
    expect(nsgRuleErrors(rule({
      source: '10.0.1.0/24, 10.0.3.4',
      destination: '10.0.2.0/24,10.0.4.0/24',
      source_port: '1024,2048',
      destination_port: '80,443,8080-8090',
    }))).toEqual([]);
  });

  it('accepts single values, one service tag, and protocol Any', () => {
    expect(nsgRuleErrors(rule({
      source: 'VirtualNetwork', destination_port: '443', protocol: 'Any',
    }))).toEqual([]);
    expect(normalizeNsgProtocol('Any')).toBe('*');
    expect(normalizeNsgProtocol('TCP')).toBe('tcp');
    expect(splitNsgList('80, 443')).toEqual(['80', '443']);
  });

  it('flags invalid entries in plain English', () => {
    expect(nsgRuleErrors(rule({ source: '10.0.1.0/24,not-an-ip' }))[0])
      .toContain('not-an-ip');
    expect(nsgRuleErrors(rule({ source: 'VirtualNetwork,Internet' }))[0])
      .toContain('multiple service tags');
    expect(nsgRuleErrors(rule({ source: 'VirtualNetwork,10.0.1.0/24' }))[0])
      .toContain('only entry');
    expect(nsgRuleErrors(rule({ destination_port: '80,https' }))[0])
      .toContain('https');
    expect(nsgRuleErrors(rule({ destination_port: '9000-8000' }))[0])
      .toContain('reversed');
    expect(nsgRuleErrors(rule({ source_port: '1024,,2048' }))[0])
      .toContain('empty entry');
    expect(nsgRuleErrors(rule({ protocol: 'sctp' }))[0])
      .toContain('Protocol');
  });

  it('accepts every registry service tag and regional forms', () => {
    for (const tag of NSG_SERVICE_TAGS) {
      expect(nsgRuleErrors(rule({ destination: tag })), tag).toEqual([]);
    }
    for (const tag of NSG_REGIONAL_SERVICE_TAGS) {
      expect(nsgRuleErrors(rule({ destination: `${tag}.WestUS` })), tag)
        .toEqual([]);
    }
    expect(parseServiceTag('Storage.WestUS'))
      .toEqual({ name: 'Storage', region: 'WestUS' });
    expect(parseServiceTag('AzureActiveDirectory'))
      .toEqual({ name: 'AzureActiveDirectory', region: null });
    expect(parseServiceTag('EntraID')).toBeNull();
  });

  it('rejects unknown tags and regional suffixes without scope', () => {
    expect(nsgRuleErrors(rule({ destination: 'EntraID' }))[0])
      .toContain('not a known service tag');
    expect(nsgRuleErrors(rule({ destination: 'EntraID' }))[0])
      .toContain('AzureActiveDirectory');
    expect(nsgRuleErrors(rule({ destination: 'storage' }))[0])
      .toContain('did you mean "Storage"');
    expect(nsgRuleErrors(rule({ destination: 'AzureMonitor.WestUS' }))[0])
      .toContain('does not support regional scope');
    expect(nsgRuleErrors(rule({ destination: 'Storage,Sql' }))[0])
      .toContain('multiple service tags');
  });
});
