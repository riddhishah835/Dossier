import { useCallback, useEffect, useState } from 'react';

interface Point {
  text: string;
  clause: string;
  page: number;
  quote: string;
}

interface RedFlag extends Point {
  kind: 'auto_renewal' | 'hidden_fee' | 'exclusion' | 'one_sided' | 'other';
  severity: 'high' | 'medium';
}

interface Brief {
  is_contract: boolean;
  document_type: string;
  summary: string;
  costs: Point[];
  obligations: Point[];
  cancellation: Point[];
  penalties: Point[];
  red_flags: RedFlag[];
  dropped_points: number;
  page_count: number;
  pages_read: number;
  blank_pages: number[];
}

interface BriefState {
  status: 'none' | 'pending' | 'ready' | 'failed';
  brief: Brief | null;
  error: string | null;
}

interface Props {
  sessionId: string;
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>;
}

const POLL_MS = 3000;

const KIND_LABELS: Record<RedFlag['kind'], string> = {
  auto_renewal: 'Renews by itself',
  hidden_fee: 'Easy-to-miss cost',
  exclusion: 'Not covered',
  one_sided: 'One-sided',
  other: 'Watch out'
};

const SECTIONS = [
  ['costs', 'What you pay'],
  ['obligations', 'What you must do'],
  ['cancellation', 'How to cancel'],
  ['penalties', 'Penalties']
] as const;

function Source({ point }: { point: Point }) {
  return (
    <details className="brief-source">
      <summary>
        Page {point.page}{point.clause && ` · ${point.clause}`}
      </summary>
      <blockquote>{point.quote}</blockquote>
    </details>
  );
}

// Tells the reader what the brief might be missing
function Gaps({ brief }: { brief: Brief }) {
  const gaps: string[] = [];
  if (brief.pages_read < brief.page_count) {
    gaps.push(`This document is very long, so only pages 1 to ${brief.pages_read} of ${brief.page_count} were read.`);
  }
  if (brief.blank_pages.length > 0) {
    gaps.push(`No text was found on page ${brief.blank_pages.join(', ')}. Check there yourself.`);
  }
  if (brief.dropped_points > 0) {
    gaps.push(`Points left out because their wording could not be found in the document: ${brief.dropped_points}.`);
  }
  if (gaps.length === 0) return null;
  return <div className="brief-gaps">{gaps.map((gap) => <p key={gap}>{gap}</p>)}</div>;
}

export default function BriefPanel({ sessionId, apiFetch }: Props) {
  const [state, setState] = useState<BriefState | null>(null);
  const [error, setError] = useState<string>('');

  const load = useCallback(async (method: 'GET' | 'POST') => {
    try {
      const response = await apiFetch(`/sessions/${sessionId}/brief`, { method });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      setState(data);
      setError('');
    } catch (err) {
      setError((err instanceof Error && err.message) || 'Could not load the brief.');
    }
  }, [apiFetch, sessionId]);

  useEffect(() => {
    load('GET');
  }, [load]);

  // Check again until the brief is written. A failed check changes `error`,
  // not `state`, so an interval keeps going where a single timer would stop.
  const isPending = state?.status === 'pending';
  useEffect(() => {
    if (!isPending) return;
    const timer = setInterval(() => load('GET'), POLL_MS);
    return () => clearInterval(timer);
  }, [isPending, load]);

  const write = () => {
    setState({ status: 'pending', brief: null, error: null });
    load('POST');
  };

  const brief = state?.brief;

  return (
    <div className="brief-panel">
      <p className="brief-notice">
        This is an AI summary, not legal advice. It can miss things, so read the
        document itself before you sign.
      </p>

      {error && <p className="brief-error" role="alert">{error}</p>}
      {!state && !error && <p>Loading...</p>}
      {isPending && <p role="status">Reading your document. This can take a minute.</p>}
      {state?.status === 'failed' && <p className="brief-error" role="alert">{state.error}</p>}
      {state?.status === 'none' && <p>This document has no brief yet.</p>}
      {(state?.status === 'none' || state?.status === 'failed') && (
        <button type="button" className="brief-button" onClick={write}>
          {state.status === 'none' ? 'Write the brief' : 'Try again'}
        </button>
      )}

      {brief && !brief.is_contract && (
        <p>
          This doesn't look like a contract{brief.document_type && ` (${brief.document_type})`}, so
          there is no brief. You can still ask questions about it in the chat.
        </p>
      )}

      {brief?.is_contract && (
        <>
          <h2>{brief.document_type}</h2>
          <p>{brief.summary}</p>
          <Gaps brief={brief} />

          <h3>Red flags ({brief.red_flags.length})</h3>
          {brief.red_flags.length === 0 && (
            <p className="brief-empty">None found. That doesn't mean there are none.</p>
          )}
          <ul className="brief-flags">
            {brief.red_flags.map((flag, index) => (
              <li key={index} className={flag.severity}>
                <strong>{KIND_LABELS[flag.kind]}{flag.severity === 'high' && ' · Serious'}</strong>
                <p>{flag.text}</p>
                <Source point={flag} />
              </li>
            ))}
          </ul>

          <div className="brief-sections">
            {SECTIONS.map(([name, title]) => (
              <section key={name}>
                <h3>{title}</h3>
                {brief[name].length === 0 && (
                  <p className="brief-empty">Nothing found about this in the document.</p>
                )}
                <ul>
                  {brief[name].map((point, index) => (
                    <li key={index}>
                      <p>{point.text}</p>
                      <Source point={point} />
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
