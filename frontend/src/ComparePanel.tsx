import { useState } from 'react';

interface SessionOption {
  session_id: string;
  filename: string;
  uploaded_at: string;
}

interface ClauseRef {
  label: string;
  page: number;
  quote: string;
}

interface Difference {
  topic: string;
  summary: string;
  importance: 'high' | 'medium' | 'low';
  better_for_reader: 'a' | 'b' | 'neither';
  kind: 'changed' | 'only_in_a' | 'only_in_b';
  clauses_a: ClauseRef[];
  clauses_b: ClauseRef[];
}

interface Comparison {
  filename_a: string;
  filename_b: string;
  overview: string;
  differences: Difference[];
  unchanged_clauses: number;
  other_changes: { a: ClauseRef[]; b: ClauseRef[] };
}

interface Props {
  sessions: SessionOption[];
  accept: string;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
  onUploaded: () => Promise<void>;
}

type Side = 'a' | 'b';

const KIND_LABELS = { changed: 'Changed', only_in_a: 'Only in A', only_in_b: 'Only in B' };

async function readJson(response: Response) {
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.detail === 'string' ? data.detail : 'The server could not do this');
  }
  return data;
}

function ClauseList({ side, clauses }: { side: Side; clauses: ClauseRef[] }) {
  return clauses.map((clause, index) => (
    <blockquote key={index} className="compare-quote">
      <strong>
        {side.toUpperCase()} · {clause.label && `${clause.label} · `}page {clause.page}
      </strong>
      <p>{clause.quote}</p>
    </blockquote>
  ));
}

export default function ComparePanel({ sessions, accept, apiFetch, onUploaded }: Props) {
  const [selected, setSelected] = useState<Record<Side, string>>({ a: '', b: '' });
  const [busy, setBusy] = useState<string>('');
  const [error, setError] = useState<string>('');
  const [result, setResult] = useState<Comparison | null>(null);

  const select = (side: Side, sessionId: string) => {
    setSelected(prev => ({ ...prev, [side]: sessionId }));
    setResult(null);
    setError('');
  };

  const upload = async (side: Side, file: File) => {
    setBusy(`Reading ${file.name}...`);
    setError('');
    try {
      const body = new FormData();
      body.append('file', file);
      const data = await readJson(await apiFetch('/upload', { method: 'POST', body }));
      await onUploaded();
      select(side, data.session_id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy('');
    }
  };

  const compare = async () => {
    setBusy('Comparing. Long documents can take a minute, and scans longer...');
    setError('');
    setResult(null);
    try {
      setResult(await readJson(await apiFetch('/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id_a: selected.a, session_id_b: selected.b })
      })));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy('');
    }
  };

  const renderPicker = (side: Side, title: string) => (
    <div className="compare-picker">
      <label htmlFor={`compare-${side}`}>{title}</label>
      <select
        id={`compare-${side}`}
        value={selected[side]}
        disabled={busy !== ''}
        onChange={(e) => select(side, e.target.value)}
      >
        <option value="">Choose a saved document</option>
        {sessions.map(s => (
          <option key={s.session_id} value={s.session_id}>
            {s.filename} ({new Date(s.uploaded_at).toLocaleString()})
          </option>
        ))}
      </select>
      <input
        type="file"
        accept={accept}
        aria-label={`Upload document ${side.toUpperCase()}`}
        disabled={busy !== ''}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = '';
          if (file) upload(side, file);
        }}
      />
    </div>
  );

  const otherCount = result ? result.other_changes.a.length + result.other_changes.b.length : 0;

  return (
    <main className="compare-panel">
      <div className="compare-pickers">
        {renderPicker('a', 'Document A (e.g. last year)')}
        {renderPicker('b', 'Document B (e.g. this year)')}
      </div>
      <button
        type="button"
        className="sidebar-toggle-btn"
        onClick={compare}
        disabled={busy !== '' || !selected.a || !selected.b || selected.a === selected.b}
      >
        COMPARE DOCUMENTS
      </button>
      {selected.a !== '' && selected.a === selected.b && <p>Choose two different documents.</p>}
      <p role="status">{busy}</p>
      {error && <p role="alert" className="compare-error">{error}</p>}

      {result && (
        <>
          <p><strong>A:</strong> {result.filename_a}<br /><strong>B:</strong> {result.filename_b}</p>
          <p className="compare-overview">{result.overview}</p>
          {result.differences.map((d, index) => (
            <article key={index} className={`compare-item ${d.importance}`}>
              <h3>{d.topic}</h3>
              <p className="compare-tags">
                {KIND_LABELS[d.kind]} · {d.importance} importance
                {d.better_for_reader !== 'neither' && ` · Better for you in ${d.better_for_reader.toUpperCase()}`}
              </p>
              <p>{d.summary}</p>
              <details>
                <summary>
                  Show the clauses (page{' '}
                  {[...d.clauses_a.map(c => `${c.page} in A`), ...d.clauses_b.map(c => `${c.page} in B`)].join(', ')})
                </summary>
                <ClauseList side="a" clauses={d.clauses_a} />
                <ClauseList side="b" clauses={d.clauses_b} />
              </details>
            </article>
          ))}
          {otherCount > 0 && (
            <details>
              <summary>{otherCount} more clauses are worded differently but were not reported above</summary>
              <ClauseList side="a" clauses={result.other_changes.a} />
              <ClauseList side="b" clauses={result.other_changes.b} />
            </details>
          )}
          <p className="dimmed">
            {result.unchanged_clauses} clauses are identical. This summary is written by AI and is not
            legal advice, so check the quoted clauses before you sign.
          </p>
        </>
      )}
    </main>
  );
}
