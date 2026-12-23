import { useEffect, useState } from 'react';
import { useStore } from './store';
import { defaultLab } from './topology';
import {
  fetchScenario, fetchScenarioRuns, fetchScenarios, runScenario,
} from './api';
import {
  CONTROL_LABELS, initialControls, labComplete, loadCompleted, saveCompleted,
  scenarioCanvasResources, unmappedNodeCount,
  type ScenarioDetail, type ScenarioRunResult, type ScenarioSummary,
} from './labs';
import { MvpLabsPanel, RunHistoryPanel } from './MvpLabsPanel';

/** Labs mode (M2.6 parity): the classic 5 predict-reveal scenarios, run by
 *  the same backend scenario engine as the classic UI. Scenario nodes are
 *  catalog services, not simcore topology — only VNets load to the canvas;
 *  that limitation is labelled, never faked. */
export function LabsPanel() {
  const s = useStore();
  const [list, setList] = useState<ScenarioSummary[] | null>(null);
  const [detail, setDetail] = useState<ScenarioDetail | null>(null);
  const [controls, setControls] = useState<Record<string, boolean>>({});
  const [prediction, setPrediction] = useState<string | null>(null);
  const [result, setResult] = useState<ScenarioRunResult | null>(null);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [completed, setCompleted] = useState<string[]>(() => loadCompleted(localStorage));
  const [runCounts, setRunCounts] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [runsRefresh, setRunsRefresh] = useState(0);

  useEffect(() => {
    fetchScenarios().then(setList).catch((e) =>
      setError(`Labs failed to load — ${e instanceof Error ? e.message : String(e)}`));
    refreshRuns();
  }, []);

  function refreshRuns() {
    fetchScenarioRuns().then((rows) => {
      const counts: Record<string, number> = {};
      for (const r of rows) counts[r.scenario_id] = (counts[r.scenario_id] ?? 0) + 1;
      setRunCounts(counts);
    }).catch(() => { /* run history is best-effort evidence */ });
  }

  async function open(id: string) {
    setError(null); setBusy(true);
    try {
      const d = await fetchScenario(id);
      setDetail(d);
      setControls(initialControls(d));
      setPrediction(null); setResult(null); setAnswers({});
    } catch (e) {
      setError(`Lab failed to load — ${e instanceof Error ? e.message : String(e)}`);
    } finally { setBusy(false); }
  }

  async function reveal() {
    if (!detail || prediction == null) return;
    setError(null); setBusy(true);
    try {
      const r = await runScenario(detail.id, prediction, controls);
      setResult(r); setAnswers({});
      s.setLatestLab({ kind: 'scenario', title: detail.title, result: r });
      refreshRuns();
      if (labComplete(true, r.debrief?.quiz, {})) markDone(detail.id);
    } catch (e) {
      setError(`Run failed — ${e instanceof Error ? e.message : String(e)}`);
    } finally { setBusy(false); }
  }

  function markDone(id: string) {
    setCompleted((prev) => {
      const next = [...new Set([...prev, id])];
      saveCompleted(localStorage, next);
      return next;
    });
  }

  function answerQuiz(i: number, value: string) {
    const next = { ...answers, [i]: value };
    setAnswers(next);
    if (detail && result && labComplete(true, result.debrief?.quiz, next)) {
      markDone(detail.id);
    }
  }

  const decision = detail?.decisions?.[0];
  const canvasRes = detail ? scenarioCanvasResources(detail) : [];
  const done = detail ? completed.includes(detail.id) : false;

  return (
    <div className="labs">
      <MvpLabsPanel onValidated={() => setRunsRefresh((n) => n + 1)} />
      <RunHistoryPanel refreshKey={runsRefresh} />

      <div className="lab-card">
        <strong>Lab: Basic VNet connectivity</strong>
        <p className="muted">
          1 VNet (10.0.0.0/16), 2 subnets, 2 VMs, 1 NSG on sn-app.
          Run ping, then add an inbound deny rule to the NSG and re-run.
        </p>
        <button onClick={() => {
          s.replaceAll(defaultLab.map((r) => ({ ...r, rules: r.rules?.map((x) => ({ ...x })) })), 'Basic VNet lab');
          s.setNotice('Basic VNet lab loaded (unsaved)');
        }}>Reset lab</button>
      </div>

      <h4>Architecture labs ({list?.length ?? '…'} scenarios)</h4>
      <p className="muted">
        Predict first, then reveal — same scenario engine as the classic UI.
        Completed {completed.length}/{list?.length ?? '…'}.
      </p>
      {error && <p className="err" role="alert">{error}</p>}
      {list === null && !error && <p className="muted">Loading labs…</p>}
      <ul className="lab-list">
        {(list ?? []).map((sc) => (
          <li key={sc.id}>
            <button className={detail?.id === sc.id ? 'on' : ''} disabled={busy}
              onClick={() => void open(sc.id)}>
              {completed.includes(sc.id) ? '✓ ' : ''}{sc.title}
              {runCounts[sc.id] ? ` · ${runCounts[sc.id]} run(s)` : ''}
            </button>
          </li>
        ))}
      </ul>

      {detail && (
        <div className="lab-detail">
          <strong>{detail.title}{done ? ' ✓ completed' : ''}</strong>
          <p className="muted">Objective: {detail.objective}</p>
          <p>{detail.question}</p>
          {detail.weakArea && <p className="muted">Weak area: {detail.weakArea}</p>}

          <h5>Initial state</h5>
          <ul className="lab-nodes">
            {detail.initialState.nodes.map((n) => (
              <li key={n.id}>{n.id} <em>{n.service}{n.tier ? ` · ${n.tier}` : ''}{n.zone ? ` · ${n.zone}` : ''}</em></li>
            ))}
          </ul>
          {(detail.initialState.edges ?? []).length > 0 && (
            <p className="muted">
              {(detail.initialState.edges ?? []).map((e) => `${e.from} → ${e.to}`).join(' · ')}
            </p>
          )}
          {(detail.injects ?? []).map((inj, i) => (
            <p key={i} className="muted">
              Inject: {inj.kind}{inj.attack ? ` (${inj.attack})` : ''}{inj.zone ? ` (${inj.zone})` : ''}
            </p>
          ))}
          <p className="muted">
            Limitation: scenario services are catalog models, not simcore
            topology — the run uses the classic scenario engine.
            {canvasRes.length > 0
              ? ` ${canvasRes.length} VNet(s) can load to the canvas (CIDR MISSING in scenario data — set it in the Inspector); ${unmappedNodeCount(detail)} node(s) stay in this panel only.`
              : ` No VNet node in this scenario, so nothing maps to the canvas; all ${unmappedNodeCount(detail)} node(s) stay in this panel only.`}
          </p>
          {canvasRes.length > 0 && (
            <button onClick={() => {
              s.replaceAll(canvasRes, `Lab: ${detail.title}`);
              s.setNotice(`Loaded ${canvasRes.length} VNet(s) from “${detail.title}” — set CIDR(s) in the Inspector`);
            }}>Load VNet(s) to canvas</button>
          )}

          <h5>Controls</h5>
          {Object.keys(controls).map((k) => (
            <label key={k} className="lab-control">
              <input type="checkbox" checked={!!controls[k]} aria-label={CONTROL_LABELS[k] ?? k}
                onChange={(e) => setControls({ ...controls, [k]: e.target.checked })} />
              {CONTROL_LABELS[k] ?? k}
            </label>
          ))}

          <h5>Predict</h5>
          {decision?.prompt && <p>{decision.prompt}</p>}
          {(decision?.options ?? []).map((opt) => (
            <label key={opt} className="lab-control">
              <input type="radio" name={`prediction-${detail.id}`} value={opt}
                checked={prediction === opt} onChange={() => setPrediction(opt)} />
              {opt}
            </label>
          ))}
          <button disabled={busy || prediction == null} onClick={() => void reveal()}>
            {result ? 'Re-run with these controls' : 'Reveal outcome'}
          </button>
          {prediction == null && <p className="muted">Pick a prediction to reveal.</p>}

          {result && (
            <div className="lab-result">
              <h5>Outcome: {result.outcome_key}</h5>
              {result.grading && (
                <p className={result.grading.correct ? 'ok' : 'err'}>
                  {result.grading.correct
                    ? '✓ Prediction correct.'
                    : `✗ Prediction wrong — expected: ${result.grading.expected}`}
                  {result.grading.weak_area ? ` Weak area: ${result.grading.weak_area}` : ''}
                </p>
              )}
              {result.grading?.explanation && <p>{result.grading.explanation}</p>}
              {result.grading?.source_url && (
                <p className="muted">
                  Source: <a href={result.grading.source_url} target="_blank" rel="noreferrer">
                    {result.grading.source_url}</a>
                </p>
              )}
              <ol className="lab-log">
                {result.log.map((e) => <li key={e.step}>{e.message}</li>)}
              </ol>
              <p className="muted">
                Toggle a control above and re-run to see the other path.
                {result.run_id != null ? ` Run #${result.run_id} recorded in your session.` : ''}
              </p>

              {(result.debrief?.quiz ?? []).length > 0 && (
                <>
                  <h5>Debrief quiz</h5>
                  {(result.debrief?.quiz ?? []).map((q, i) => (
                    <fieldset key={i} className="rule">
                      <legend>{q.q}</legend>
                      {q.options.map((opt) => (
                        <label key={opt} className="lab-control">
                          <input type="radio" name={`quiz-${detail.id}-${i}`} value={opt}
                            checked={answers[i] === opt}
                            onChange={() => answerQuiz(i, opt)} />
                          {opt}
                        </label>
                      ))}
                      {answers[i] != null && (
                        <p className={answers[i] === q.correct ? 'ok' : 'err'}>
                          {answers[i] === q.correct ? '✓ Correct.' : `✗ Correct answer: ${q.correct}`}
                        </p>
                      )}
                    </fieldset>
                  ))}
                </>
              )}
              {result.debrief?.teachBack && (
                <p className="muted">Teach-back: {result.debrief.teachBack}</p>
              )}
              {(result.facts ?? []).length > 0 && (
                <>
                  <h5>Facts &amp; provenance</h5>
                  <ul className="lab-facts">
                    {(result.facts ?? []).map((f, i) => (
                      <li key={i}>
                        [{f.status ?? 'UNVERIFIED'}] {f.claim}
                        {f.sourceUrl && (
                          <> <a href={f.sourceUrl} target="_blank" rel="noreferrer">source</a>
                          {f.checkedDate ? ` (checked ${f.checkedDate})` : ''}</>
                        )}
                      </li>
                    ))}
                  </ul>
                </>
              )}
              {done && <p className="ok">✓ Lab completed.</p>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
