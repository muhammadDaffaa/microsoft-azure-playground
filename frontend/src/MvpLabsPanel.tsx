import { useEffect, useState } from 'react';
import { useStore } from './store';
import {
  fetchMvpLab, fetchMvpLabs, fetchSimulationRuns, replaySimulationRun,
  validateMvpLab,
} from './api';
import {
  addNicToAsg, addUdrRoute, associateRouteTable, buildNsgAnswers, cloneTopology,
  labCanvasResources, loadMvpCompleted, mergeCanvasIntoLabTopology,
  resourceCidr, resourcesOfType, runLabel, saveMvpCompleted,
  setLocalNetworkPrefixes, setResourceCidr, setTunnelState, topologySummary,
  tunnelState, unsupportedResources,
  type MvpLabDetail, type MvpLabSummary, type MvpValidateResult,
  type ReplayResult, type SimTopology, type SimulationRunRow,
} from './labs';

const NEXT_HOP_TYPES = [
  'VirtualAppliance', 'VirtualNetworkGateway', 'VnetLocal', 'Internet', 'None',
];
const errText = (e: unknown) => (e instanceof Error ? e.message : String(e));

/** M3 MVP networking labs. The lab topology (incl. resources the canvas
 *  cannot edit — route tables, peerings, gateways, on-prem) lives here;
 *  supported resources can round-trip through the canvas. Guided controls
 *  are explicit configuration actions with editable values; validation and
 *  simulation are the backend's, never computed client-side. */
export function MvpLabsPanel({ onValidated }: { onValidated?: () => void }) {
  const s = useStore();
  const [list, setList] = useState<MvpLabSummary[] | null>(null);
  const [detail, setDetail] = useState<MvpLabDetail | null>(null);
  const [topology, setTopology] = useState<SimTopology | null>(null);
  const [revealedHints, setRevealedHints] = useState<number>(0);
  const [result, setResult] = useState<MvpValidateResult | null>(null);
  const [completed, setCompleted] = useState<string[]>(() => loadMvpCompleted(localStorage));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // NSG identification answer inputs.
  const [nsgAnswer, setNsgAnswer] = useState({ ruleName: '', priority: '', scope: '' });
  // Guided configuration inputs (editable values, applied on explicit click).
  const [assoc, setAssoc] = useState({ subnet: '', routeTable: '' });
  const [udr, setUdr] = useState({
    routeTable: '', name: '', prefix: '', nextHopType: 'VirtualAppliance', nextHopIp: '',
  });
  const [cidrFix, setCidrFix] = useState({ resource: '', cidr: '' });
  const [hybrid, setHybrid] = useState({ lng: '', prefixes: '', connection: '', tunnel: 'connected' });
  const [asgMembership, setAsgMembership] = useState({ nic: '', asg: '' });

  useEffect(() => {
    fetchMvpLabs().then(setList).catch((e) =>
      setError(`MVP labs failed to load — ${errText(e)}`));
  }, []);

  async function open(id: string) {
    setError(null); setNotice(null); setBusy(true);
    try {
      const d = await fetchMvpLab(id);
      setDetail(d);
      setTopology(cloneTopology(d.initial_topology));
      setRevealedHints(0); setResult(null);
      setNsgAnswer({ ruleName: '', priority: '', scope: '' });
      setAssoc({ subnet: '', routeTable: '' });
      setUdr({ routeTable: '', name: '', prefix: '', nextHopType: 'VirtualAppliance', nextHopIp: '' });
      setCidrFix({ resource: '', cidr: '' });
      setHybrid({ lng: '', prefixes: '', connection: '', tunnel: 'connected' });
      setAsgMembership({ nic: '', asg: '' });
    } catch (e) {
      setError(`Lab failed to load — ${errText(e)}`);
    } finally { setBusy(false); }
  }

  async function validate() {
    if (!detail || !topology) return;
    setError(null); setBusy(true);
    try {
      const r = await validateMvpLab(detail.id, topology, buildNsgAnswers(nsgAnswer));
      setResult(r);
      s.setLatestLab({ kind: 'mvp', title: detail.title, result: r });
      if (r.passed) {
        setCompleted((prev) => {
          const next = [...new Set([...prev, detail.id])];
          saveMvpCompleted(localStorage, next);
          return next;
        });
      }
      onValidated?.();
    } catch (e) {
      setError(`Validation failed — ${errText(e)}`);
    } finally { setBusy(false); }
  }

  function applyConfig(next: SimTopology, what: string) {
    setTopology(next);
    setResult(null);
    setNotice(`Configuration applied: ${what}. Press “Check my work”.`);
  }

  const topo = topology;
  const subnets = topo ? resourcesOfType(topo, 'azure.subnet') : [];
  const routeTables = topo ? resourcesOfType(topo, 'azure.routeTable') : [];
  const peerings = topo ? resourcesOfType(topo, 'azure.virtualNetworkPeering') : [];
  const lngs = topo ? resourcesOfType(topo, 'azure.localNetworkGateway') : [];
  const connections = topo ? resourcesOfType(topo, 'azure.vpnConnection') : [];
  const hasNsg = topo ? resourcesOfType(topo, 'azure.networkSecurityGroup').length > 0 : false;
  const nics = topo ? resourcesOfType(topo, 'azure.networkInterface') : [];
  const asgs = topo ? resourcesOfType(topo, 'azure.applicationSecurityGroup') : [];
  const cidrResources = topo
    ? topo.resources.filter((r) => resourceCidr(r) !== '') : [];
  const unsupported = topo ? unsupportedResources(topo) : [];
  const done = detail ? completed.includes(detail.id) : false;

  // Selects default to the first option until the user picks another.
  const pick = (value: string, options: { id: string }[]) =>
    (options.some((o) => o.id === value) ? value : options[0]?.id ?? '');

  return (
    <div className="mvp-labs">
      <h4>Guided labs ({list?.length ?? 7})</h4>
      <p className="muted">
        Follow the steps, fix the network, then check your work. Completed {completed.length}/{list?.length ?? '…'}.
      </p>
      {error && <p className="err" role="alert">{error}</p>}
      {list === null && !error && <p className="muted">Loading MVP labs…</p>}
      <ul className="lab-list">
        {(list ?? []).map((lab) => (
          <li key={lab.id}>
            <button className={detail?.id === lab.id ? 'on' : ''} disabled={busy}
              onClick={() => void open(lab.id)}>
              {completed.includes(lab.id) ? '✓ ' : ''}{lab.title}{lab.track ? ` · ${lab.track} L${lab.level}` : ''}
            </button>
          </li>
        ))}
      </ul>

      {detail && topo && (
        <div className="lab-detail">
          <strong>{detail.title}{done ? ' ✓ completed' : ''}</strong>
          <p><strong>Goal:</strong> {detail.objective}</p>
          {(detail.tasks ?? []).length > 0 && (
            <>
              <h5>Steps</h5>
              <ol className="lab-log">
                {detail.tasks.map((t, i) => <li key={i}>{String(t)}</li>)}
              </ol>
            </>
          )}
          {(detail.hints ?? []).length > 0 && (
            <>
              <h5>Hints</h5>
              {detail.hints.slice(0, revealedHints).map((h, i) => (
                <p key={i} className="muted">Hint {i + 1}: {String(h)}</p>
              ))}
              {revealedHints < detail.hints.length && (
                <button onClick={() => setRevealedHints(revealedHints + 1)}>
                  Reveal hint {revealedHints + 1}/{detail.hints.length}
                </button>
              )}
            </>
          )}
          {(detail.checks ?? []).length > 0 && (
            <>
              <h5>Checks</h5>
              <ul className="lab-nodes">
{detail.checks.map((c) => {
                  const live = result?.checks.find((r) => r.id === c.id);
                  return (
                    <li key={c.id}>
                      {live ? (live.passed ? '✓ ' : '✗ ') : '○ '}{c.label} <em>({c.points} pts)</em>
                    </li>
                  );
                })}
              </ul>
            </>
          )}

          <h5>Lab topology ({topo.resources.length} resources)</h5>
          <ul className="lab-nodes">
            {topologySummary(topo).map((r) => (
              <li key={r.id}>
                {r.id} <em>{r.type}{r.detail ? ` · ${r.detail}` : ''}
                {r.canvas ? '' : ' · panel-only'}</em>
              </li>
            ))}
          </ul>
          {topo.connections.length > 0 && (
            <p className="muted">{topo.connections.length} connection(s) preserved in the lab topology.</p>
          )}
          <div className="row">
            <button onClick={() => {
              const res = labCanvasResources(topo);
              s.replaceAll(res, `MVP lab: ${detail.title}`);
              s.setNotice(
                `Loaded ${res.length} supported resource(s) to canvas; ` +
                `${unsupported.length} panel-only resource(s) stay in the lab topology`);
            }}>Load supported resources to canvas</button>
            <button onClick={() => {
              setTopology(mergeCanvasIntoLabTopology(topo, s.resources));
              setResult(null);
              setNotice(
                `Canvas merged into lab topology; ${unsupported.length} panel-only ` +
                'resource(s) and all connections preserved. Validate to check.');
            }}>Use current canvas topology</button>
            <button onClick={() => {
              setTopology(cloneTopology(detail.initial_topology));
              setResult(null); setNotice('Lab topology reset to its initial state.');
            }}>Reset lab topology</button>
          </div>
          <p className="muted">
            Canvas edits VNet/subnet/VM/NSG only. Route tables, peerings,
            ASGs, gateways and on-prem resources stay in this panel — use the
            configuration actions below, then validate.
          </p>
          {notice && <p className="muted" role="status">{notice}</p>}

          {routeTables.length > 0 && (
            <fieldset className="rule">
              <legend>
                {peerings.length > 0
                  ? 'Hub-spoke UDR configuration'
                  : 'Route table / UDR configuration'}
              </legend>
              <label>Subnet
                <select value={pick(assoc.subnet, subnets)}
                  onChange={(e) => setAssoc({ ...assoc, subnet: e.target.value })}>
                  {subnets.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
                </select>
              </label>
              <label>Route table to associate
                <select value={pick(assoc.routeTable, routeTables)}
                  onChange={(e) => setAssoc({ ...assoc, routeTable: e.target.value })}>
                  {routeTables.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
                </select>
              </label>
              <button onClick={() => {
                const subnet = pick(assoc.subnet, subnets);
                const rt = pick(assoc.routeTable, routeTables);
                if (subnet && rt) {
                  applyConfig(associateRouteTable(topo, subnet, rt),
                    `route table ${rt} associated to subnet ${subnet}`);
                }
              }}>Apply route-table association</button>

              <label>Route table for new UDR
                <select value={pick(udr.routeTable, routeTables)}
                  onChange={(e) => setUdr({ ...udr, routeTable: e.target.value })}>
                  {routeTables.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
                </select>
              </label>
              <label>Route name
                <input value={udr.name} placeholder="e.g. to-spoke-via-hub"
                  onChange={(e) => setUdr({ ...udr, name: e.target.value })} />
              </label>
              <label>Address prefix (CIDR)
                <input value={udr.prefix} placeholder="e.g. 10.2.0.0/16"
                  onChange={(e) => setUdr({ ...udr, prefix: e.target.value })} />
              </label>
              <label>Next hop type
                <select value={udr.nextHopType}
                  onChange={(e) => setUdr({ ...udr, nextHopType: e.target.value })}>
                  {NEXT_HOP_TYPES.map((t) => <option key={t} value={t}>{t}</option>)}
                </select>
              </label>
              <label>Next hop IP (appliance, if applicable)
                <input value={udr.nextHopIp} placeholder="e.g. 10.0.0.4"
                  onChange={(e) => setUdr({ ...udr, nextHopIp: e.target.value })} />
              </label>
              <button disabled={!udr.name.trim() || !udr.prefix.trim()} onClick={() => {
                const rt = pick(udr.routeTable, routeTables);
                if (!rt) return;
                applyConfig(addUdrRoute(topo, rt, {
                  name: udr.name.trim(),
                  address_prefix: udr.prefix.trim(),
                  next_hop_type: udr.nextHopType,
                  ...(udr.nextHopIp.trim()
                    ? { next_hop_ip_address: udr.nextHopIp.trim() } : {}),
                }), `UDR ${udr.name.trim()} (${udr.prefix.trim()} → ${udr.nextHopType}) added to ${rt}`);
              }}>Add UDR route</button>
            </fieldset>
          )}

          {cidrResources.length > 0 && (
            <fieldset className="rule">
              <legend>CIDR fix configuration</legend>
              <label>Resource
                <select value={pick(cidrFix.resource, cidrResources)}
                  onChange={(e) => {
                    const r = cidrResources.find((x) => x.id === e.target.value);
                    setCidrFix({ resource: e.target.value, cidr: r ? resourceCidr(r) : '' });
                  }}>
                  {cidrResources.map((r) => (
                    <option key={r.id} value={r.id}>{r.id} ({resourceCidr(r)})</option>
                  ))}
                </select>
              </label>
              <label>New CIDR
                <input value={cidrFix.cidr}
                  placeholder={resourceCidr(cidrResources.find(
                    (r) => r.id === pick(cidrFix.resource, cidrResources)) ?? cidrResources[0])}
                  onChange={(e) => setCidrFix({ ...cidrFix, cidr: e.target.value })} />
              </label>
              <button disabled={!cidrFix.cidr.trim()} onClick={() => {
                const id = pick(cidrFix.resource, cidrResources);
                if (id) {
                  applyConfig(setResourceCidr(topo, id, cidrFix.cidr.trim()),
                    `${id} CIDR set to ${cidrFix.cidr.trim()}`);
                }
              }}>Apply CIDR fix</button>
            </fieldset>
          )}

          {(lngs.length > 0 || connections.length > 0) && (
            <fieldset className="rule">
              <legend>Hybrid VPN configuration</legend>
              {lngs.length > 0 && (
                <>
                  <label>Local network gateway
                    <select value={pick(hybrid.lng, lngs)}
                      onChange={(e) => setHybrid({ ...hybrid, lng: e.target.value })}>
                      {lngs.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
                    </select>
                  </label>
                  <label>Address prefixes (comma-separated CIDRs)
                    <input value={hybrid.prefixes} placeholder="e.g. 192.168.0.0/16"
                      onChange={(e) => setHybrid({ ...hybrid, prefixes: e.target.value })} />
                  </label>
                  <button disabled={!hybrid.prefixes.trim()} onClick={() => {
                    const id = pick(hybrid.lng, lngs);
                    const prefixes = hybrid.prefixes.split(',').map((p) => p.trim()).filter(Boolean);
                    if (id && prefixes.length) {
                      applyConfig(setLocalNetworkPrefixes(topo, id, prefixes),
                        `${id} prefixes set to ${prefixes.join(', ')}`);
                    }
                  }}>Restore hybrid prefixes</button>
                </>
              )}
              {connections.length > 0 && (
                <>
                  <label>VPN connection
                    <select value={pick(hybrid.connection, connections)}
                      onChange={(e) => setHybrid({ ...hybrid, connection: e.target.value })}>
                      {connections.map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.id}{tunnelState(r) ? ` (${tunnelState(r)})` : ''}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>Tunnel state
                    <select value={hybrid.tunnel}
                      onChange={(e) => setHybrid({ ...hybrid, tunnel: e.target.value })}>
                      <option value="connected">Connected</option>
                      <option value="disconnected">Disconnected</option>
                    </select>
                  </label>
                  <button onClick={() => {
                    const id = pick(hybrid.connection, connections);
                    if (id) {
                      applyConfig(setTunnelState(topo, id, hybrid.tunnel),
                        `${id} tunnel set to ${hybrid.tunnel}`);
                    }
                  }}>Apply tunnel state</button>
                </>
              )}
            </fieldset>
          )}

          {nics.length > 0 && asgs.length > 0 && (
            <fieldset className="rule">
              <legend>Application security group membership</legend>
              <label>Network interface (NIC)
                <select value={pick(asgMembership.nic, nics)}
                  onChange={(e) => setAsgMembership({ ...asgMembership, nic: e.target.value })}>
                  {nics.map((r) => {
                    const memberOf = Array.isArray(r.config.asg_ids)
                      ? r.config.asg_ids.filter((x): x is string => typeof x === 'string')
                      : [];
                    return (
                      <option key={r.id} value={r.id}>
                        {r.id}{memberOf.length ? ` (ASG: ${memberOf.join(', ')})` : ''}
                      </option>
                    );
                  })}
                </select>
              </label>
              <label>Application security group (ASG)
                <select value={pick(asgMembership.asg, asgs)}
                  onChange={(e) => setAsgMembership({ ...asgMembership, asg: e.target.value })}>
                  {asgs.map((r) => <option key={r.id} value={r.id}>{r.id}</option>)}
                </select>
              </label>
              <button onClick={() => {
                const nic = pick(asgMembership.nic, nics);
                const asg = pick(asgMembership.asg, asgs);
                if (!nic || !asg) return;
                const already = nics.find((r) => r.id === nic)?.config.asg_ids;
                applyConfig(addNicToAsg(topo, nic, asg),
                  Array.isArray(already) && already.includes(asg)
                    ? `NIC ${nic} is already in ASG ${asg} (no change)`
                    : `NIC ${nic} added to ASG ${asg}`);
              }}>Add NIC to ASG</button>
            </fieldset>
          )}

          {hasNsg && (
            <fieldset className="rule">
              <legend>NSG blocking answer (if the lab asks)</legend>
              <label>Blocking rule name
                <input value={nsgAnswer.ruleName} placeholder="e.g. DenyAllInbound"
                  onChange={(e) => setNsgAnswer({ ...nsgAnswer, ruleName: e.target.value })} />
              </label>
              <label>Rule priority
                <input value={nsgAnswer.priority} inputMode="numeric" placeholder="e.g. 100"
                  onChange={(e) => setNsgAnswer({ ...nsgAnswer, priority: e.target.value })} />
              </label>
              <label>Scope (subnet / NIC id)
                <input value={nsgAnswer.scope} placeholder="e.g. sn-app"
                  onChange={(e) => setNsgAnswer({ ...nsgAnswer, scope: e.target.value })} />
              </label>
            </fieldset>
          )}

          <button disabled={busy} onClick={() => void validate()}>
            {result ? 'Check my work again' : 'Check my work'}
          </button>

          {result && (
            <div className="lab-result">
              <h5 className={result.passed ? 'ok' : 'err'}>
                {result.passed ? '✓ Passed' : '✗ Not yet'} — {result.score}/{result.max_score} pts
              </h5>
              <ul className="lab-nodes">
                {result.checks.map((c) => (
                  <li key={c.id}>
                    {c.passed ? '✓' : '✗'} {c.label} <em>({c.points} pts)</em>
                    {c.detail ? <div className="muted">{c.detail}</div> : null}
                  </li>
                ))}
              </ul>
              <p>Simulation: <strong>{result.simulation.outcome}</strong></p>
              {result.simulation.explanation && <p>{result.simulation.explanation}</p>}
              <ol className="lab-log">
                {(result.simulation.events ?? []).map((e, i) => (
                  <li key={e.seq ?? i}>{e.kind}: {e.explanation}</li>
                ))}
              </ol>
              {result.completion_report != null && (
                <p className="muted">
                  {typeof result.completion_report === 'string'
                    ? result.completion_report
                    : JSON.stringify(result.completion_report)}
                </p>
              )}
              <p className="muted">
                {result.run_id != null ? `Run #${result.run_id} recorded. ` : ''}
                {result.snapshot_hash ? `Snapshot ${result.snapshot_hash.slice(0, 12)}. ` : ''}
                {result.engine_version ? `Engine ${result.engine_version}.` : ''}
              </p>
              {result.passed && <p className="ok">✓ Lab completed.</p>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/** M1.4 run history: recent diagnostics + lab validations, with replay. */
export function RunHistoryPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [runs, setRuns] = useState<SimulationRunRow[] | null>(null);
  const [replay, setReplay] = useState<Record<number, ReplayResult>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  function refresh() {
    fetchSimulationRuns(20).then(setRuns).catch((e) =>
      setError(`Run history failed to load — ${errText(e)}`));
  }
  useEffect(refresh, [refreshKey]);

  async function doReplay(id: number) {
    setError(null); setBusyId(id);
    try {
      const r = await replaySimulationRun(id);
      setReplay((prev) => ({ ...prev, [id]: r }));
      refresh();
    } catch (e) {
      setError(`Replay failed — ${errText(e)}`);
    } finally { setBusyId(null); }
  }

  return (
    <div className="run-history">
      <h4>Simulation run history</h4>
      <p className="muted">Recent diagnostics and lab validations in this session.</p>
      {error && <p className="err" role="alert">{error}</p>}
      {runs === null && !error && <p className="muted">Loading runs…</p>}
      {runs !== null && runs.length === 0 && <p className="muted">No runs recorded yet.</p>}
      <ul className="lab-list">
        {(runs ?? []).map((run) => (
          <li key={run.id} className="run-row">
            <span>{runLabel(run)}</span>
            <button disabled={busyId === run.id} onClick={() => void doReplay(run.id)}>
              {busyId === run.id ? 'Replaying…' : 'Replay'}
            </button>
            {replay[run.id] && (
              <span className={replay[run.id].matches_original ? 'ok' : 'err'}>
                {replay[run.id].matches_original
                  ? '✓ matches original'
                  : '✗ differs from original'}
                {replay[run.id].outcome ? ` · ${replay[run.id].outcome}` : ''}
                {replay[run.id].run_id != null ? ` · replay run #${replay[run.id].run_id}` : ''}
              </span>
            )}
          </li>
        ))}
      </ul>
      <button onClick={refresh}>Refresh run history</button>
    </div>
  );
}
