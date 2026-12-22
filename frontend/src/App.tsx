import React, { useState, useEffect, useRef } from 'react';
import ComparePanel from './ComparePanel';
import BriefPanel from './BriefPanel';
import DeadlinesPanel from './DeadlinesPanel';
import './App.css';

interface Session {
  session_id: string;
  filename: string;
  uploaded_at: string;
  chunk_count: number;
}

interface Citation {
  quote: string;
  page: number | null;
  page_end: number | null;
}

interface Message {
  role: 'user' | 'assistant' | 'system' | 'error';
  content: string;
  timestamp?: string;
  citations?: Citation[]; // Absent on answers saved before citations existed
}

const citationPages = (c: Citation) =>
  c.page === null ? null : c.page_end && c.page_end !== c.page ? `pages ${c.page}–${c.page_end}` : `page ${c.page}`;

// Under each answer: the exact lines it rests on, as written in the document
const Citations = ({ citations }: { citations: Citation[] }) => (
  <div className="citations">
    {citations.length === 0 ? (
      <p className="citation-none">No exact line from the document was found for this answer.</p>
    ) : (
      <ul>
        {citations.map((c, i) => (
          <li key={i}>
            <q dir="auto">{c.quote}</q>{' '}
            <span className="citation-page">
              {citationPages(c) ?? '(page unknown: upload this document again to see page numbers)'}
            </span>
          </li>
        ))}
      </ul>
    )}
  </div>
);

interface Language {
  code: string;
  native_name: string;
}

const LANGUAGE_KEY = 'dossierLanguage';

// Chrome extension always talks to the local FastAPI backend on port 8000
const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000';

const ACCESS_KEY_STORAGE = 'dossierAccessKey';

// Every backend call goes through here so the access key is always sent
function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const key = localStorage.getItem(ACCESS_KEY_STORAGE);
  if (key) headers.set('X-Access-Key', key);
  return fetch(`${API_BASE}${path}`, { ...init, headers });
}

// Keep in step with IMAGE_EXTENSIONS in app/services/ocr.py
const ACCEPTED_EXTENSIONS = [
  '.pdf', '.jpg', '.jpeg', '.png', '.webp', '.heic', '.heif', '.tif', '.tiff',
];

export default function App() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  // Default sidebar to collapsed — extension popups don't have a reliable viewport width at init
  const [isSidebarOpen, setIsSidebarOpen] = useState<boolean>(false);
  const [activeFilename, setActiveFilename] = useState<string>('NONE');
  const [activeChunkCount, setActiveChunkCount] = useState<number>(0);
  
  const [history, setHistory] = useState<Message[]>([
    {
      role: 'system',
      content: 'DOSSIER TERMINAL PROTOCOL DEPLOYED. READY FOR TARGET FEED...',
      timestamp: getFormattedTime()
    }
  ]);
  
  const [isComparing, setIsComparing] = useState<boolean>(false);
  const [view, setView] = useState<'chat' | 'brief'>('chat');
  const [isViewingDeadlines, setIsViewingDeadlines] = useState<boolean>(false);
  const [accessKeyInput, setAccessKeyInput] = useState<string>('');
  const [needsAccessKey, setNeedsAccessKey] = useState<boolean>(false);
  const [queryInput, setQueryInput] = useState<string>('');
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [isTransmitting, setIsTransmitting] = useState<boolean>(false);
  
  // Answer language: 'auto' replies in the language of the question
  const [languages, setLanguages] = useState<Language[]>([]);
  const [language, setLanguage] = useState<string>(() => localStorage.getItem(LANGUAGE_KEY) || 'auto');

  // Typewriter state variables
  const [typedText, setTypedText] = useState<string>('');
  const [isTypingText, setIsTypingText] = useState<boolean>(false);
  
  const fileInputRef = useRef<HTMLInputElement>(null);
  const chatLogRef = useRef<HTMLDivElement>(null);
  const typewriterIntervalRef = useRef<number | null>(null);

  // Helper: Format current time
  function getFormattedTime(): string {
    const now = new Date();
    return now.toTimeString().split(' ')[0];
  }

  // Effect: Fetch sessions on load
  useEffect(() => {
    fetchSessions();
    fetchLanguages();
    
    // Remove boot glitch after 800ms
    const container = document.getElementById('terminal-container');
    if (container) {
      const timer = setTimeout(() => {
        container.classList.remove('boot-active');
      }, 800);
      return () => clearTimeout(timer);
    }
  }, []);

  // Cleanup typewriter animation on unmount
  useEffect(() => {
    return () => {
      if (typewriterIntervalRef.current) {
        cancelAnimationFrame(typewriterIntervalRef.current);
      }
    };
  }, []);

  // Effect: Scroll chat log to bottom whenever content updates
  useEffect(() => {
    if (chatLogRef.current) {
      chatLogRef.current.scrollTop = chatLogRef.current.scrollHeight;
    }
  }, [history, isTransmitting, typedText]);

  // Fetch all prior sessions
  const fetchSessions = async () => {
    try {
      const res = await apiFetch('/sessions');
      if (res.status === 401) {
        setNeedsAccessKey(true);
        appendSystemError('ACCESS KEY REQUIRED.');
        return;
      }
      if (!res.ok) throw new Error('API FAILURE');
      setNeedsAccessKey(false);
      const data = await res.json();
      setSessions(data.sessions || []);
    } catch (err) {
      appendSystemError('FAILED TO RETRIEVE PRIOR CASE FILES.');
    }
  };

  const handleSaveAccessKey = async (e: React.FormEvent) => {
    e.preventDefault();
    localStorage.setItem(ACCESS_KEY_STORAGE, accessKeyInput.trim());
    setAccessKeyInput('');
    await fetchSessions();
    await fetchLanguages();
  };

  // Without the list the selector still offers AUTO, so a failure needs no message
  const fetchLanguages = async () => {
    try {
      const res = await apiFetch('/languages');
      if (!res.ok) return;
      const available: Language[] = (await res.json()).languages;
      setLanguages(available);
      // Drop a saved choice that the backend no longer offers
      setLanguage(current => available.some(l => l.code === current) ? current : 'auto');
    } catch {
      // Backend unreachable: fetchSessions already reports it
    }
  };

  const handleLanguageChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    setLanguage(e.target.value);
    localStorage.setItem(LANGUAGE_KEY, e.target.value);
  };

  // Append system message helper
  const appendSystemLog = (text: string) => {
    setHistory(prev => [...prev, { role: 'system', content: text, timestamp: getFormattedTime() }]);
  };

  const appendSystemError = (text: string) => {
    setHistory(prev => [...prev, { role: 'error', content: text, timestamp: getFormattedTime() }]);
  };

  // Drag & drop state
  const [dragOver, setDragOver] = useState<boolean>(false);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(true);
  };

  const handleDragLeave = () => {
    setDragOver(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileUpload(e.dataTransfer.files[0]);
    }
  };

  // Upload handler
  const handleFileUpload = async (file: File) => {
    const name = file.name.toLowerCase();
    if (!ACCEPTED_EXTENSIONS.some((extension) => name.endsWith(extension))) {
      appendSystemError('INVALID TARGET TYPE. ONLY PDF AND PHOTO SPECIMENS ACCEPTED.');
      return;
    }

    setIsUploading(true);
    setActiveFilename(file.name);
    
    appendSystemLog(`INDEXING TARGET: ${file.name.toUpperCase()} ...`);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await apiFetch('/upload', {
        method: 'POST',
        body: formData
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'INDEXING REJECTED BY HOST');
      }

      const data = await response.json();
      
      setActiveSessionId(data.session_id);
      setActiveFilename(data.filename);
      setActiveChunkCount(data.chunk_count);
      setIsUploading(false);
      setView('brief');
      
      // Start a clean conversation for this document
      setHistory([
        {
          role: 'system',
          content: `TARGET MOUNTED: ${data.filename.toUpperCase()} (INDEXED INTO ${data.chunk_count} DATA BLOCKS).`,
          timestamp: getFormattedTime()
        }
      ]);

      // Reload sidebar
      await fetchSessions();
    } catch (err: any) {
      setIsUploading(false);
      setActiveFilename('NONE');
      setActiveChunkCount(0);
      appendSystemError(`INDEXING TERMINATED: ${err.message.toUpperCase()}`);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileUpload(e.target.files[0]);
    }
  };

  // Select a historical session
  const selectSession = async (sessionId: string) => {
    // If currently typing or transmitting, block selection to avoid racing
    if (isTypingText || isTransmitting) return;

    try {
      const response = await apiFetch(`/sessions/${sessionId}`);
      if (!response.ok) {
        throw new Error('FAILED TO RETRIEVE HISTORICAL DOSSIER');
      }
      const data = await response.json();
      
      setActiveSessionId(sessionId);
      setActiveFilename(data.filename);
      setActiveChunkCount(data.chunk_count || 0);

      // Redraw history instantly with [ARCHIVE] timestamp
      const mappedHistory: Message[] = data.history.map((turn: any) => ({
        role: turn.role === 'user' ? 'user' : 'assistant',
        content: turn.content,
        timestamp: 'ARCHIVE',
        citations: turn.citations
      }));

      setHistory(mappedHistory.length > 0 ? mappedHistory : [
        {
          role: 'system',
          content: `DOSSIER LOADED: ${data.filename.toUpperCase()} WITH NO PAST DIALOGUE RECORDED.`,
          timestamp: 'ARCHIVE'
        }
      ]);
    } catch (err: any) {
      appendSystemError(`SESSION RECOVERY FAILURE: ${err.message.toUpperCase()}`);
    }
  };

  // Submit question handler
  const handleSubmitQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    
    const query = queryInput.trim();
    if (!query || isTransmitting || isTypingText) return;

    if (!activeSessionId) {
      appendSystemError('TRANSMISSION BLOCKED: NO ACTIVE TARGET DOCUMENT DETECTED.');
      return;
    }

    setQueryInput('');
    
    // Add operator prompt
    const userMessage: Message = {
      role: 'user',
      content: query,
      timestamp: getFormattedTime()
    };
    setHistory(prev => [...prev, userMessage]);
    
    setIsTransmitting(true);

    try {
      const response = await apiFetch('/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          question: query,
          session_id: activeSessionId,
          language
        })
      });

      if (!response.ok) {
        const errorDetail = await response.json();
        throw new Error(errorDetail.detail || 'TRANSMISSION ERROR');
      }

      const data = await response.json();
      setIsTransmitting(false);

      // Trigger typewriter animation
      startTypewriter(data.answer, data.citations);
    } catch (err: any) {
      setIsTransmitting(false);
      appendSystemError(`TRANSMISSION ERROR: ${err.message.toUpperCase()}`);
    }
  };

  // Typewriter reveal using requestAnimationFrame
  const startTypewriter = (text: string, citations?: Citation[]) => {
    setIsTypingText(true);
    setTypedText('');

    let index = 0;
    let lastFrameTime = 0;
    const charsPerFrame = 2; // Characters per animation frame
    const frameInterval = 50; // ms between frames (~20fps)

    const animate = (currentTime: number) => {
      if (currentTime - lastFrameTime >= frameInterval) {
        lastFrameTime = currentTime;

        const nextIndex = Math.min(index + charsPerFrame, text.length);
        setTypedText(text.slice(0, nextIndex));
        index = nextIndex;
      }

      if (index < text.length) {
        typewriterIntervalRef.current = requestAnimationFrame(animate);
      } else {
        setIsTypingText(false);
        setHistory(prev => [...prev, {
          role: 'assistant',
          content: text,
          timestamp: getFormattedTime(),
          citations
        }]);
        setTypedText('');
      }
    };

    typewriterIntervalRef.current = requestAnimationFrame(animate);
  };

  return (
    <>
      {/* CRT screen line grid overlay */}
      <div className="crt-scanline"></div>
      <div className="crt-grill"></div>
      <div className="crt-vignette"></div>

      <div className="terminal-container boot-active" id="terminal-container">
        {/* Classification Header Bar */}
        <header className="classification-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
            <button 
              type="button" 
              className="sidebar-toggle-btn"
              onClick={() => setIsSidebarOpen(!isSidebarOpen)}
            >
              {isSidebarOpen ? '◀ HIDE FILES' : '▶ CASE FILES'}
            </button>
            <button
              type="button"
              className="sidebar-toggle-btn"
              onClick={() => setIsComparing(!isComparing)}
            >
              {isComparing ? '◀ BACK TO CHAT' : '⇄ COMPARE'}
            </button>
            <div className="badge-redacted">TOP SECRET // EYES ONLY</div>
          </div>
          <div className="session-info">
            SESSION: <span id="session-id-lbl">{activeSessionId ? activeSessionId.substring(0, 10).toUpperCase() : '--------'}</span>
          </div>
          <div className="connection-status">
            <span className="status-dot"></span>
            <span className="status-text">SECURE LINK ESTABLISHED</span>
          </div>
        </header>

        {/* Main Workspace */}
        {isComparing && (
          <ComparePanel
            sessions={sessions}
            accept={ACCEPTED_EXTENSIONS.join(',')}
            apiFetch={apiFetch}
            onUploaded={fetchSessions}
          />
        )}
        {isViewingDeadlines && !isComparing && activeSessionId && (
          <DeadlinesPanel
            key={activeSessionId}
            sessionId={activeSessionId}
            apiFetch={apiFetch}
            onClose={() => setIsViewingDeadlines(false)}
          />
        )}
        <main className="terminal-body" style={isComparing || isViewingDeadlines ? { display: 'none' } : undefined}>
          
          {/* Leftmost Panel: Prior Dossiers History */}
          <section className={`sidebar-panel ${isSidebarOpen ? '' : 'collapsed'}`}>
            <h3 className="panel-heading">CASE FILES</h3>
            <div className="session-list">
              {sessions.map((s) => (
                <div
                  key={s.session_id}
                  className={`session-item ${activeSessionId === s.session_id ? 'active' : ''}`}
                  onClick={() => selectSession(s.session_id)}
                >
                  <span className="session-title">{s.filename.toUpperCase()}</span>
                  <span className="session-date">{new Date(s.uploaded_at).toLocaleString()}</span>
                </div>
              ))}
              {sessions.length === 0 && (
                <div className="dimmed" style={{ fontSize: '10px', textAlign: 'center', marginTop: '20px' }}>
                  NO PRIOR DOSSIERS
                </div>
              )}
            </div>
          </section>

          {/* Middle Panel: Dossier Slot */}
          <section className="dossier-panel">
            <h3 className="panel-heading">INSERT DOSSIER</h3>
            
            <div
              className={`dossier-slot ${dragOver ? 'dragover' : ''}`}
              id="drop-zone"
              onClick={() => fileInputRef.current?.click()}
              onDragOver={handleDragOver}
              onDragLeave={handleDragLeave}
              onDrop={handleDrop}
            >
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                accept={ACCEPTED_EXTENSIONS.join(',')}
                style={{ display: 'none' }}
              />
              <div className="slot-opening"></div>
              <div className="slot-label">UPLOAD TARGET FILE</div>
              <div className="slot-subtext">DRAG PDF OR PHOTO HERE OR CLICK TO MOUNT</div>
            </div>

            {needsAccessKey && (
              <form className="access-key-form" onSubmit={handleSaveAccessKey}>
                <label htmlFor="access-key-input">ACCESS KEY:</label>
                <input
                  type="password"
                  id="access-key-input"
                  value={accessKeyInput}
                  onChange={(e) => setAccessKeyInput(e.target.value)}
                />
                <button type="submit">UNLOCK</button>
              </form>
            )}

            <div className="dossier-metadata">
              <div className="meta-row">
                <span className="dimmed">FILE STATE:</span>
                <span 
                  id="meta-state" 
                  style={{ color: isUploading ? '#ffb300' : activeSessionId ? 'var(--primary)' : 'inherit' }}
                >
                  {isUploading ? 'INDEXING DOCUMENT...' : activeSessionId ? 'ACTIVE TARGET' : 'AWAITING TARGET'}
                </span>
              </div>
              <div className="meta-row">
                <span className="dimmed">TARGET FILE:</span>
                <span id="meta-filename">{activeFilename.toUpperCase()}</span>
              </div>
              <div className="meta-row">
                <span className="dimmed">INDEX STATE:</span>
                <span id="meta-indexing">
                  {isUploading ? 'IN PROGRESS' : activeSessionId ? 'COMPLETE' : 'UNLOADED'}
                </span>
              </div>
              <div className="meta-row">
                <span className="dimmed">INDEX BLOCKS:</span>
                <span id="meta-segments">
                  {isUploading ? 'CALCULATING...' : `${activeChunkCount} CHUNKS`}
                </span>
              </div>
            </div>

            {activeSessionId && !isUploading && (
              <button
                type="button"
                className="sidebar-toggle-btn"
                onClick={() => setIsViewingDeadlines(true)}
              >
                FIND DEADLINES
              </button>
            )}

            <div className="protocol-instructions">
              <h4>// OPERATION PROTOCOL</h4>
              <ol>
                <li>FEED TARGET PDF OR PHOTO INTO UPLOAD SLOT.</li>
                <li>AWAIT SEGMENT CHROMATIC INDEXING.</li>
                <li>TRANSMIT INTERROGATION QUERIES BELOW.</li>
                <li>AVOID DISCLOSING SESSION SIGNALS.</li>
              </ol>
            </div>
          </section>

          {/* Right Panel: Terminal Log & Interrogation Screen */}
          <section className="chat-panel">
            <div className="view-tabs">
              <button type="button" aria-pressed={view === 'chat'} onClick={() => setView('chat')}>
                {view === 'chat' ? 'CHAT' : '◀ UPLOAD AND CHAT'}
              </button>
              <button
                type="button"
                aria-pressed={view === 'brief'}
                disabled={!activeSessionId}
                onClick={() => setView('brief')}
              >
                BRIEF AND RED FLAGS
              </button>
            </div>
            {view === 'brief' && activeSessionId && (
              <BriefPanel key={activeSessionId} sessionId={activeSessionId} apiFetch={apiFetch} />
            )}
            <div className="chat-log" id="chat-log" ref={chatLogRef}>
              {history.map((msg, index) => {
                let roleLabel = '[SYSTEM]';
                let rowClass = 'system';
                if (msg.role === 'user') {
                  roleLabel = '[OPERATOR]';
                  rowClass = 'operator';
                } else if (msg.role === 'assistant') {
                  roleLabel = '[ANALYST]';
                  rowClass = 'analyst';
                } else if (msg.role === 'error') {
                  roleLabel = '[SYSTEM ERROR]';
                  rowClass = 'error';
                }

                return (
                  <div key={index} className={`log-row ${rowClass}`}>
                    <span className="timestamp">[{msg.timestamp || '00:00:00'}]</span>
                    <span className="role-label">{roleLabel}:</span>
                    <span className="message-text" dir="auto">{msg.content}</span>
                    {msg.role === 'assistant' && msg.citations && <Citations citations={msg.citations} />}
                  </div>
                );
              })}

              {/* Server Query in flight placeholder */}
              {isTransmitting && (
                <div className="log-row analyst">
                  <span className="timestamp">[{getFormattedTime()}]</span>
                  <span className="role-label">[ANALYST]:</span>
                  <span className="blinking-cursor">▋</span>
                </div>
              )}

              {/* Typewriter text block */}
              {isTypingText && (
                <div className="log-row analyst">
                  <span className="timestamp">[{getFormattedTime()}]</span>
                  <span className="role-label">[ANALYST]:</span>
                  <span className="message-text" dir="auto">{typedText}</span>
                  <span className="blinking-cursor">▋</span>
                </div>
              )}
            </div>

            {/* Input Footer Bar */}
            <form className="terminal-input-bar" id="chat-form" onSubmit={handleSubmitQuery}>
              <span className="prompt-char">&gt;</span>
              <input
                type="text"
                id="query-input"
                placeholder="ENTER QUERY..."
                autoComplete="off"
                value={queryInput}
                onChange={(e) => setQueryInput(e.target.value)}
                disabled={isTransmitting || isTypingText}
              />
              <span className="blinking-cursor">▋</span>
              <select
                className="language-select"
                aria-label="Answer language"
                title="Answer language"
                value={language}
                onChange={handleLanguageChange}
              >
                <option value="auto">AUTO LANGUAGE</option>
                {languages.map((l) => (
                  <option key={l.code} value={l.code}>{l.native_name}</option>
                ))}
              </select>
              <button 
                type="submit" 
                id="transmit-btn"
                disabled={isTransmitting || isTypingText}
              >
                TRANSMIT
              </button>
            </form>
          </section>
        </main>
      </div>
    </>
  );
}
