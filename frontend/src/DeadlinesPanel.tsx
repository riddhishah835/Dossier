import { useCallback, useEffect, useState } from 'react';

interface Deadline {
  id: string;
  title: string;
  category: 'renewal' | 'notice' | 'payment' | 'start' | 'end' | 'other';
  action: string;
  date: string | null;
  calculation: string;
  depends_on: string;
  repeats: 'weekly' | 'monthly' | 'quarterly' | 'yearly' | null;
  repeat_until: string | null;
  quote: string;
  page: number | null;
  checks: string[];
}

interface Props {
  sessionId: string;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
  onClose: () => void;
}

async function failure(response: Response): Promise<Error> {
  const data = await response.json().catch(() => ({}));
  return new Error(typeof data.detail === 'string' ? data.detail : 'The server could not do this');
}

// Dates arrive as YYYY-MM-DD. Without a time, JavaScript would read them as UTC
// and show the day before in the Americas.
function formatDate(isoDate: string): string {
  return new Date(`${isoDate}T00:00:00`).toLocaleDateString(undefined, { dateStyle: 'long' });
}

function todayIso(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function hasPassed(d: Deadline): boolean {
  const last = d.repeats ? d.repeat_until : d.date;
  return last !== null && last < todayIso();
}

export default function DeadlinesPanel({ sessionId, apiFetch, onClose }: Props) {
  const [deadlines, setDeadlines] = useState<Deadline[] | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState<boolean>(true);
  const [error, setError] = useState<string>('');

  const load = useCallback(async (refresh: boolean) => {
    setBusy(true);
    setError('');
    try {
      const response = await apiFetch(
        `/sessions/${sessionId}/deadlines${refresh ? '?refresh=true' : ''}`,
        { method: 'POST' }
      );
      if (!response.ok) throw await failure(response);
      const found: Deadline[] = (await response.json()).deadlines;
      setDeadlines(found);
      // Leave out anything past or doubtful until the reader ticks it
      setSelected(new Set(
        found.filter(d => d.date && !hasPassed(d) && d.checks.length === 0).map(d => d.id)
      ));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }, [sessionId, apiFetch]);

  useEffect(() => {
    load(false);
  }, [load]);

  const toggle = (id: string) => {
    setSelected(prev => {
      const next = new Set(prev);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  };

  const download = async () => {
    setError('');
    try {
      const query = new URLSearchParams([...selected].map(id => ['ids', id]));
      const response = await apiFetch(`/sessions/${sessionId}/deadlines.ics?${query}`);
      if (!response.ok) throw await failure(response);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'deadlines.ics';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const renderDeadline = (d: Deadline) => (
    <li key={d.id} className={`deadline-item ${d.checks.length > 0 ? 'unsure' : ''}`}>
      {d.date && (
        <input
          type="checkbox"
          checked={selected.has(d.id)}
          onChange={() => toggle(d.id)}
          aria-label={`Export ${d.title}`}
        />
      )}
      <div>
        <h3>{d.title}</h3>
        <p>
          <strong>{d.date ? formatDate(d.date) : `Depends on: ${d.depends_on || 'not stated'}`}</strong>
          {d.repeats && `, then ${d.repeats}`}
          {d.repeat_until && ` until ${formatDate(d.repeat_until)}`}
          {d.date && hasPassed(d) && ' (passed)'}
        </p>
        {d.action && <p>{d.action}</p>}
        {d.checks.length > 0 && <p className="deadline-check">Please check: {d.checks.join(' ')}</p>}
        <details>
          <summary>{d.page ? `See the wording on page ${d.page}` : 'See the wording'}</summary>
          <blockquote>{d.quote || 'No wording was given.'}</blockquote>
          {d.calculation && <p>Worked out as: {d.calculation}</p>}
        </details>
      </div>
    </li>
  );

  const dated = deadlines?.filter(d => d.date) ?? [];
  const undated = deadlines?.filter(d => !d.date) ?? [];

  return (
    <main className="deadlines-panel">
      <div className="deadlines-actions">
        <button type="button" className="sidebar-toggle-btn" onClick={onClose}>◀ BACK TO CHAT</button>
        <button
          type="button"
          className="sidebar-toggle-btn"
          onClick={download}
          disabled={busy || selected.size === 0}
        >
          ADD {selected.size} TO CALENDAR (.ICS)
        </button>
        <button type="button" className="sidebar-toggle-btn" onClick={() => load(true)} disabled={busy}>
          SEARCH AGAIN
        </button>
      </div>
      <p role="status">{busy && 'Looking for deadlines. Long documents can take a minute, and scans longer...'}</p>
      {error && <p role="alert" className="deadline-error">{error}</p>}

      {deadlines && !busy && (
        <>
          {deadlines.length === 0 && <p>No deadlines were found in this document.</p>}
          {dated.length > 0 && <ul>{dated.map(renderDeadline)}</ul>}
          {undated.length > 0 && (
            <>
              <h2>No fixed date yet</h2>
              <ul>{undated.map(renderDeadline)}</ul>
            </>
          )}
          <p className="dimmed">
            Found by AI, which can miss a deadline. This is not legal advice, so check the document itself.
          </p>
        </>
      )}
    </main>
  );
}
