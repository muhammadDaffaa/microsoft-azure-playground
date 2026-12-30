import { useEffect, useState } from 'react';
import { costFingerprint, useStore } from './store';
import {
  fetchAvailability, fetchCommunication, fetchCost, fetchRegions,
} from './api';
import type {
  AwafMode, Region, RegionAvailability, RegionCommunication,
} from './parity';
import { allScopes, scopeName, type AssignmentKind } from './governance';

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
  const [govKind, setGovKind] = useState<AssignmentKind>('policy_assignments');
  const [govScope, setGovScope] = useState(setup.management_group_id);
  const [govLabel, setGovLabel] = useState('');
  const [govPrincipal, setGovPrincipal] = useState('');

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
        <summary title="Tenant → management group → subscription → resource group. Governance grouping, not a cable.">Hierarchy</summary>
        <ul className="hier-nested" aria-label="Hierarchy explorer">
          {hierarchy.management_groups.filter((m) => !m.parent_id || m.id === 'mg-root').map((mg) => (
            <li key={mg.id}>
              <span className="hier-kind">Management group</span>
              <input aria-label={`Rename management group ${mg.id}`} value={mg.name}
                onChange={(e) => s.renameHierarchy('management_groups', mg.id, e.target.value)} />
              <ul>
                {hierarchy.management_groups.filter((m) => m.parent_id === mg.id).map((child) => (
                  <li key={child.id}>
                    <span className="hier-kind">Management group</span>
                    <input aria-label={`Rename management group ${child.id}`} value={child.name}
                      onChange={(e) => s.renameHierarchy('management_groups', child.id, e.target.value)} />
                    <ul>
                      {hierarchy.subscriptions.filter((x) => x.management_group_id === child.id).map((sub) => (
                        <li key={sub.id}>
                          <span className="hier-kind">Subscription</span>
                          <input aria-label={`Rename subscription ${sub.id}`} value={sub.name}
                            onChange={(e) => s.renameHierarchy('subscriptions', sub.id, e.target.value)} />
                          <ul>
                            {hierarchy.resource_groups.filter((x) => x.subscription_id === sub.id).map((rg) => (
                              <li key={rg.id}>
                                <span className="hier-kind">Resource group</span>
                                <input aria-label={`Rename resource group ${rg.id}`} value={rg.name}
                                  onChange={(e) => s.renameHierarchy('resource_groups', rg.id, e.target.value)} />
                                <select aria-label={`Region of ${rg.id}`} value={rg.region_id}
                                  onChange={(e) => s.setRgRegion(rg.id, e.target.value)}>
                                  {regions.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
                                </select>
                              </li>
                            ))}
                          </ul>
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
                {hierarchy.subscriptions.filter((x) => x.management_group_id === mg.id).map((sub) => (
                  <li key={sub.id}>
                    <span className="hier-kind">Subscription</span>
                    <input aria-label={`Rename subscription ${sub.id}`} value={sub.name}
                      onChange={(e) => s.renameHierarchy('subscriptions', sub.id, e.target.value)} />
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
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

      <h3 title="Modelled assignments only — not evaluated.">Governance</h3>
      {(() => {
        const gov = s.meta.governance;
        const rows = [
          ...gov.policy_assignments.map((a) => ({
            kind: 'policy_assignments' as const, id: a.id,
            scope_id: a.scope_id, text: `Policy: ${a.policy}` })),
          ...gov.rbac_assignments.map((a) => ({
            kind: 'rbac_assignments' as const, id: a.id,
            scope_id: a.scope_id,
            text: `RBAC: ${a.role}${a.principal ? ` · ${a.principal}` : ''}` })),
        ];
        const scopeIds = [...new Set(rows.map((r) => r.scope_id))];
        return (
          <>
            {rows.length === 0 && <p className="muted">None</p>}
            {scopeIds.map((scopeId) => (
              <div key={scopeId} className="gov-group">
                <span className="gov-scope">
                  {scopeName(hierarchy, scopeId)}
                </span>
                {rows.filter((r) => r.scope_id === scopeId).map((r) => (
                  <span key={`${r.kind}-${r.id}`} className="gov-row">
                    <span>{r.text}</span>
                    <button type="button" className="gov-del"
                      aria-label={`Delete ${r.text}`}
                      onClick={() => s.removeAssignment(r.kind, r.id)}>
                      ×
                    </button>
                  </span>
                ))}
              </div>
            ))}
            <div className="gov-add">
              <select aria-label="Assignment kind" value={govKind}
                onChange={(e) =>
                  setGovKind(e.target.value as AssignmentKind)}>
                <option value="policy_assignments">Policy</option>
                <option value="rbac_assignments">RBAC</option>
              </select>
              <select aria-label="Assignment scope" value={govScope}
                onChange={(e) => setGovScope(e.target.value)}>
                {allScopes(hierarchy).map((sc) => (
                  <option key={sc.id} value={sc.id}>{sc.name}</option>
                ))}
              </select>
              <input aria-label="Assignment label" value={govLabel}
                placeholder={govKind === 'policy_assignments'
                  ? 'Policy name' : 'Role'}
                onChange={(e) => setGovLabel(e.target.value)} />
              {govKind === 'rbac_assignments' && (
                <input aria-label="Principal" value={govPrincipal}
                  placeholder="Principal"
                  onChange={(e) => setGovPrincipal(e.target.value)} />
              )}
              <button type="button" disabled={!govLabel.trim()}
                onClick={() => {
                  s.addAssignment(govKind, govScope, govLabel,
                    govPrincipal);
                  setGovLabel(''); setGovPrincipal('');
                }}>Add</button>
            </div>
          </>
        );
      })()}

      <h3>Regions</h3>
      <label title="Primary + cost">Region A
        <select aria-label="Region A" value={regionA}
          onChange={(e) => s.setRegion('regionA', e.target.value)}>
          {regions.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.id})</option>)}
        </select></label>
      <label title="Secondary">Region B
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

      <h3>Cost</h3>
      <button onClick={() => void onCost()} disabled={costBusy}>
        {costBusy ? 'Estimating…' : `Estimate cost in ${regionName(regionA)}`}
      </button>
      {cost && (
        <div className="cost" aria-label="Cost estimate result">
          <p>
            <strong>{cost.estimate.label} ${cost.estimate.monthly_total.toFixed(2)}/month</strong>
            {' '}({cost.estimate.currency}, {regionName(cost.estimate.region)},{' '}
            {cost.estimate.priced_nodes}/{cost.estimate.total_nodes} priced
            {cost.unpriced ? `, ${cost.unpriced} unpriced (no baseline)` : ''})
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
