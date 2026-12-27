import { Component, type ReactNode } from 'react';
import { readDraft } from './draft';
import { toProjectDocument } from './topology';

/** M1 P0-2: a render crash must never be a blank page. Fallback offers
 *  reload + export of the autosaved draft (P0-1 escape hatch) and shows
 *  the build hash so bug reports are actionable. */
export class ErrorBoundary extends Component<
  { children: ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error('Azure Playground render crash', error);
  }

  private exportDraft = () => {
    const draft = readDraft();
    if (!draft) return;
    const doc = toProjectDocument(draft.name, draft.resources, draft.meta);
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'azure-playground-draft.json';
    a.click();
    URL.revokeObjectURL(url);
  };

  render() {
    if (!this.state.error) return this.props.children;
    const hasDraft = readDraft() !== null;
    return (
      <main className="crash" role="alert">
        <h1>Azure Playground hit a problem</h1>
        <p>
          The page crashed instead of loading. Your unsaved work is kept as a
          local draft in this browser — reload to restore it, or export it
          first to be safe.
        </p>
        <p className="muted">
          build {__BUILD_HASH__} · {__BUILD_DATE__} · {String(this.state.error.message || this.state.error)}
        </p>
        <button className="primary" onClick={() => window.location.reload()}>
          Reload
        </button>
        {hasDraft && (
          <button onClick={this.exportDraft}>Export draft JSON</button>
        )}
      </main>
    );
  }
}
