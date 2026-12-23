import { useEffect, useState } from 'react';
import { costFingerprint, useStore } from './store';
import {
  fetchAvailability, fetchCommunication, fetchCost, fetchRegions,
} from './api';
import type {
  AwafMode, Hierarchy, Region, RegionAvailability, RegionCommunication,
} from './parity';

// M2.6 parity panel: ① hierarchy setup (MG -> Subscription -> RG + AWAF),
// world regions (A/B, availability model, communication paths) and the
// Retail Prices baseline cost ESTIMATE. All facts come from the backend;
// this panel only renders them and edits the setup chain the backend
// re-validates on save.
export function ParityPanel() {
  const s = useStore();
  const { hierarchy, setup, regionA, regionB } = s.meta;
  const [regions, setRegions] = useState<Region[]>([]);
  const [avail, setAvail] = useState<RegionAvailability | null>(null);
  const [comm, setComm] = useState<RegionCommunication | null>(null);
  // Held in the store so Markdown export can include it (with staleness).
  const cost = s.cost;
  const [costBusy, setCostBusy] = useState(false);
  const [newName, setNewName] = useState('');

  useEffect(() => {
    fetchRegions().then(setRegions).catch(() => setRegions([]));
  }, []);
  useEffect(() => {
    let live = true;
    fetchAvailability(regionA).then((r) => { if (live) setAvail(r); }).catch(() => setAvail(null));
    fetchCommunication(regionA, regionB).then((r) => { if (live) setComm(r); }).catch(() => setComm(null));
    return () => { live = false; };
  }, [regionA, regionB]);

  const subs = hierarchy.subscriptions.filter(
    (x) => x.management_group_id === setup.management_group_id);
  const rgs = hierarchy.resource_groups.filter(
    (x) => x.subscription_id === setup.subscription_id);
  const regionName = (id: string) => regions.find((r) => r.id === id)?.name ?? id;
  const a = regions.find((r) => r.id === regionA);
  const counts = avail?.counts ?? {};

  async function onCost() {
    setCostBusy(true); s.setError(null);
    try {
      const held = await fetchCost(s.resources, regionA);
      s.setCost({ ...held, fingerprint: costFingerprint(s.resources, regionA) });
    } catch (e) {
      s.setError(`Cost estimate failed — ${e instanceof Error ? e.message : String(e)}`);
    } finally { setCostBusy(false); }
  }

  const tree = (list: keyof Hierarchy, label: string) => (
    <ul className="hier-tree" aria-label={label}>
      {hierarchy[list].map((row) => (
        <li key={row.id}>
          <input aria-label={`Rename ${label} ${row.id}`} value={row.name}
            onChange={(e) => s.renameHierarchy(list, row.id, e.target.value)} />
          {list === 'resource_groups' && (
            <select aria-label={`Region of ${row.id}`}
              value={(row as { region_id: string }).region_id}
              onChange={(e) => s.setRgRegion(row.id, e.target.value)}>
              {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </select>
          )}
        </li>
      ))}
    </ul>
  );

  return (
    <section className="parity" aria-label="Setup, regions and cost">
      <h3>① Setup — Landing Zone</h3>
      <p className="setup-crumb">
        {hierarchy.management_groups.find((m) => m.id === setup.management_group_id)?.name}
        {' → '}{hierarchy.subscriptions.find((x) => x.id === setup.subscription_id)?.name}
        {' → '}{hierarchy.resource_groups.find((x) => x.id === setup.resource_group_id)?.name}
        {' · '}{regionName(regionA)}
      </p>
      <label>Management group
        <select aria-label="Setup management group" value={setup.management_group_id}
          onChange={(e) => {
            const mg = e.target.value;
            const sub = hierarchy.subscriptions.find((x) => x.management_group_id === mg);
            const rg = hierarchy.resource_groups.find((x) => x.subscription_id === sub?.id);
            s.setSetup({ management_group_id: mg, subscription_id: sub?.id, resource_group_id: rg?.id });
          }}>
          {hierarchy.management_groups.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
        </select></label>
      <label>Subscription
        <select aria-label="Setup subscription" value={setup.subscription_id}
          onChange={(e) => {
            const sub = e.target.value;
            const rg = hierarchy.resource_groups.find((x) => x.subscription_id === sub);
            s.setSetup({ subscription_id: sub, resource_group_id: rg?.id });
          }}>
          {subs.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
        </select></label>
      <label>Resource group
        <select aria-label="Setup resource group" value={setup.resource_group_id}
          onChange={(e) => s.setSetup({ resource_group_id: e.target.value })}>
          {rgs.map((x) => <option key={x.id} value={x.id}>{x.name} ({regionName(x.region_id)})</option>)}
        </select></label>
      <label>Azure WAF (AWAF) mode
        <select aria-label="AWAF mode" value={setup.awaf_mode}
          onChange={(e) => s.setSetup({ awaf_mode: e.target.value as AwafMode })}>
          <option value="Prevention">Prevention</option>
          <option value="Detection">Detection</option>
          <option value="Off">Off</option>
        </select></label>
      <button onClick={() => s.applyAlzTemplate()}>＋ ALZ template</button>
      <details>
        <summary>Hierarchy tree (rename / RG region)</summary>
        <h4>Management groups</h4>{tree('management_groups', 'management group')}
        <h4>Subscriptions</h4>{tree('subscriptions', 'subscription')}
        <h4>Resource groups</h4>{tree('resource_groups', 'resource group')}
        <label>New name
          <input aria-label="New hierarchy name" value={newName}
            onChange={(e) => setNewName(e.target.value)} placeholder="e.g. rg-network-prod" />
        </label>
        <div className="row">
          <button onClick={() => { s.addHierarchy('management_groups', newName); setNewName(''); }}>Add MG</button>
          <button onClick={() => { s.addHierarchy('subscriptions', newName); setNewName(''); }}>Add subscription</button>
          <button onClick={() => { s.addHierarchy('resource_groups', newName); setNewName(''); }}>Add RG</button>
        </div>
      </details>

      <h3>🌍 Regions</h3>
      <label>Region A (primary + cost)
        <select aria-label="Region A" value={regionA}
          onChange={(e) => s.setRegion('regionA', e.target.value)}>
          {regions.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.id})</option>)}
        </select></label>
      <label>Region B (secondary)
        <select aria-label="Region B" value={regionB}
          onChange={(e) => s.setRegion('regionB', e.target.value)}>
          {regions.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.id})</option>)}
        </select></label>
      {a && (
        <p className="muted">
          {a.name}: {a.az_count ? `${a.az_count} AZ` : 'no AZ'} · {a.location} ·{' '}
          paired {a.paired ?? 'N/A'}{a.flags.length ? ` · ${a.flags.join(', ')}` : ''}
          {' · snapshot '}{a.checked_at}
        </p>
      )}
      {avail && (
        <p className="muted">
          Availability model in {regionName(regionA)}: {counts.available ?? 0} available ·{' '}
          {counts.global ?? 0} global · {counts.demand ?? 0} demand-driven ·{' '}
          {counts.check ?? 0} check · {counts.missing ?? 0} MISSING
          {' '}({avail.model}; <a href={avail.exact_url} target="_blank" rel="noreferrer">exact status ↗</a>)
        </p>
      )}
      {comm && !comm.same_region && (
        <div>
          <p className="muted">
            {regionName(regionA)} ⇄ {regionName(regionB)}
            {comm.paired ? ' · paired regions' : ''}
          </p>
          <ul className="comm-paths">
            {comm.paths.map((p) => <li key={p.id}>{p.label}</li>)}
          </ul>
        </div>
      )}
      {comm?.same_region && <p className="muted">Region A = Region B (single region).</p>}

      <h3>💲 Cost estimate</h3>
      <button onClick={() => void onCost()} disabled={costBusy}>
        {costBusy ? 'Estimating…' : `Estimate cost in ${regionName(regionA)}`}
      </button>
      {cost && (
        <div className="cost" aria-label="Cost estimate result">
          <p>
            <strong>{cost.estimate.label} ${cost.estimate.monthly_total.toFixed(2)}/month</strong>
            {' '}({cost.estimate.currency}, {regionName(cost.estimate.region)},{' '}
            {cost.estimate.priced_nodes}/{cost.estimate.total_nodes} priced
            {cost.unpriced ? `, ${cost.unpriced} subnet/NSG unpriced` : ''})
          </p>
          <ul>
            {cost.estimate.lines.map((l) => (
              <li key={l.service}>
                {l.name} ×{l.qty}:{' '}
                {l.monthly != null ? `$${l.monthly.toFixed(2)}/month` : l.note}
                {l.assumption ? <span className="muted"> — {l.assumption}</span> : null}
              </li>
            ))}
          </ul>
          <p className="muted">
            {cost.estimate.basis}. Excluded: {cost.estimate.excluded}.{' '}
            Source: <a href={cost.estimate.source_url} target="_blank" rel="noreferrer">
              {cost.estimate.source}</a>
            {cost.estimate.fetched_at ? ` · fetched ${cost.estimate.fetched_at.slice(0, 10)}` : ''}
            {cost.estimate.stale_cache ? ' · stale cache' : ''}
          </p>
        </div>
      )}
    </section>
  );
}
