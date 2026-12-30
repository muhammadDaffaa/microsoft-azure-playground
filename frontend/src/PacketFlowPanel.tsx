/** Packet Flow v2 panel (P0): phased trace, decision cards, packet diff,
 * verdict with fix action. Presentation over existing SimResult events only;
 * playback controls stay in App.tsx. Plain language, English UI.
 */
import type { SimResult } from './types';
import {
  decisionCards, derivePhases, deriveVerdict, packetDiff, stepLabel,
} from './packetFlow';

interface Props {
  result: SimResult;
  playhead: number;
  stale: boolean;
  running: boolean;
  /** id -> display name, for resources on the canvas. */
  resourceName: (id: string | null | undefined) => string | null;
  onSeek: (index: number) => void;
  onRerun: () => void;
  /** Select + focus a canvas resource (opens its inspector). */
  onFix: (resourceId: string) => void;
}

export function PacketFlowPanel({
  result, playhead, stale, running, resourceName, onSeek, onRerun, onFix,
}: Props) {
  const phases = derivePhases(result.events);
  const verdict = deriveVerdict(result);
  const current = playhead >= 0 ? result.events[playhead] : null;
  const cards = decisionCards(current);
  const fields = packetDiff(result.events, playhead);
  const stopName = resourceName(verdict.stopResourceId);
  const activePhase = phases.find((p) => p.indices.includes(playhead));

  return (
    <div className={`packet-flow${stale ? ' is-stale' : ''}`}>
      <div
        className={`result-card ${verdict.ok ? 'ok-card' : 'err-card'}`}
        aria-live="polite"
      >
        <strong>
          {verdict.ok ? '✅' : '⛔'} {verdict.headline}
          {stopName && !verdict.ok ? <> — {stopName}</> : null}
          {stale ? ' · stale' : ''}
        </strong>
        <p className="outcome-line">{verdict.cause}</p>
        <div className="verdict-actions">
          {stale && (
            <button type="button" className="primary-inline"
              onClick={onRerun} disabled={running}>
              {running ? 'Running…' : 'Re-run test'}
            </button>
          )}
          {!verdict.ok && verdict.stopResourceId && stopName && (
            <button type="button"
              onClick={() => onFix(verdict.stopResourceId!)}>
              Fix in {stopName}
            </button>
          )}
        </div>
      </div>

      <div className="phase-chips" role="group" aria-label="Trace phases">
        {phases.map((phase) => (
          <button
            key={phase.id}
            type="button"
            className={`phase-chip status-${phase.status}`
              + (activePhase?.id === phase.id ? ' on' : '')}
            aria-current={activePhase?.id === phase.id ? 'step' : undefined}
            onClick={() => onSeek(phase.firstIndex)}
          >
            {phase.status === 'pass' ? '✓' : phase.status === 'fail' ? '✕' : '?'}
            {' '}{phase.label}
          </button>
        ))}
        <span className="muted hop-count">
          {Math.max(playhead + 1, 0)}/{result.events.length}
        </span>
      </div>

      <div className="console">
        <ol className="timeline" aria-label="Event timeline">
          {result.events.map((e, i) => (
            <li key={i} className={i === playhead ? 'on' : ''}>
              <button type="button" className="hop-button"
                aria-current={i === playhead ? 'step' : undefined}
                onClick={() => onSeek(i)}>
                {i + 1}. {stepLabel(e)}{e.decision && e.decision !== 'allow' && e.decision !== 'forward' ? ` · ${e.decision}` : ''}{' '}
                {resourceName(e.from_resource) ?? ''}→{resourceName(e.to_resource) ?? ''}
              </button>
            </li>
          ))}
        </ol>
        <div className="packet" aria-label="Packet inspector">
          {current ? (
            <>
              <details className="advanced"><summary>Why this step</summary>
                <p>{current.explanation}</p>
              </details>
              {fields.length > 0 && (
                <table className="packet-table"><tbody>
                  {fields.map((f) => (
                    <tr key={f.key} className={f.changed ? 'changed' : ''}>
                      <th>{f.label}</th>
                      <td>
                        {f.changed && f.previous !== null
                          ? <>{f.previous} → <strong>{f.value}</strong></>
                          : f.value}
                      </td>
                    </tr>
                  ))}
                </tbody></table>
              )}
              {cards.map((card, i) => (
                <div key={i} className="decision-card">
                  <strong>{card.title}</strong>
                  <ul>
                    {card.lines.map((line) => <li key={line}>{line}</li>)}
                  </ul>
                </div>
              ))}
            </>
          ) : (
            <p className="muted">Press ▶ Run.</p>
          )}
        </div>
      </div>
    </div>
  );
}
