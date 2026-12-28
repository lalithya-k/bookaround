/* oxlint-disable react/set-state-in-effect -- effects load authenticated remote state */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Alert, BookCover, Button, ModalBackdrop, PageHeader, Spinner } from "./components";
import { ReadingPlayback, ReadingRecorder } from "./ReadingVoice";
import { submitOnEnter } from "./forms";
import Markdown from 'react-markdown';
import { ReadingAudioPreference } from './ReadingVoice';
import { MemoryCapture, MemorySuggestions, takeRevisitDraft } from './ReadingRetention';

export default function ReadingCompanion({ token, bookId }) {
  const [state, setState] = useState(null);
  const [input, setInput] = useState("");
  const [mode,setMode]=useState('discuss');
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState("");
  const [resetting, setResetting] = useState(false);
  const [olderBusy, setOlderBusy] = useState(false);
  const [autoPlayback, setAutoPlayback] = useState(false);
  const [autoSpeakId, setAutoSpeakId] = useState(null);
  const pendingRequest = useRef(null);
  const sending = useRef(false);
  const controller = useRef(null);
  const active = useRef(true);
  const end = useRef(null);
  const base = `/bookshelf/${bookId}/companion`;
  useEffect(()=>{const draft=takeRevisitDraft(token,bookId);if(draft){setInput(draft);setMode('revisit');}},[token,bookId]);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { const value = await api(base, { token }); if (active.current) setState(value); }
    catch (caught) { if (active.current) setError(caught.message); }
    finally { if (active.current) setLoading(false); }
  }, [base, token]);

  useEffect(() => { active.current = true; load(); return () => { active.current = false; controller.current?.abort(); }; }, [load]);
  useEffect(() => { if (pending || busy) end.current?.scrollIntoView({ block: "nearest" }); }, [pending, busy]);

  const send = async (starter) => {
    const message = (starter ?? input).trim();
    if (!message || sending.current || busy || olderBusy || loading || resetting || !state) return;
    sending.current = true;
    // Reuse the UUID after a failed response so a lost HTTP response cannot create duplicate turns.
    const request = pendingRequest.current?.message === message && pendingRequest.current?.mode===mode ? pendingRequest.current : {
      message, request_id: crypto.randomUUID(), expected_revision: state.revision,mode,
    };
    pendingRequest.current = request;
    setBusy(true); setPending(message); setError("");
    controller.current = new AbortController();
    try {
      const response = await api(`${base}/messages`, { method: "POST", token, body: request, signal: controller.current.signal });
      if (!active.current) return;
      setState((current) => ({ ...current, revision: response.revision,
        exchanges: current.exchanges.some((item) => item.exchange_id === response.exchange.exchange_id) ? current.exchanges : [...current.exchanges, response.exchange] }));
      setInput(""); pendingRequest.current = null;
      setAutoSpeakId(autoPlayback ? response.exchange.exchange_id : null);
    } catch (caught) {
      if (active.current) {
        setInput(message);
        if (caught.status === 409) { pendingRequest.current = null; await load(); }
        setError(caught.message);
      }
    } finally { sending.current = false; if (active.current) { setBusy(false); setPending(""); } }
  };

  const reset = async () => {
    if (busy || !state) return;
    setBusy(true); setError("");
    try {
      const response = await api(`${base}/reset`, { method: "POST", token, body: { expected_revision: state.revision } });
      if (!active.current) return;
      pendingRequest.current = null; setInput(""); setResetting(false);
      setState((current) => ({ ...current, revision: response.revision, exchanges: [], has_more: false }));
    } catch (caught) { if (active.current) { if (caught.status === 409) await load(); setError(caught.message); } }
    finally { if (active.current) setBusy(false); }
  };

  const older = async () => {
    setOlderBusy(true); setError("");
    try {
      const response = await api(`${base}?before_id=${state.exchanges[0].exchange_id}`, { token });
      if (!active.current) return;
      if (response.revision !== state.revision) { await load(); return; }
      setState((current) => ({ ...current, exchanges: [...response.exchanges, ...current.exchanges], has_more: response.has_more }));
    } catch (caught) { if (active.current) setError(caught.message); }
    finally { if (active.current) setOlderBusy(false); }
  };

  if (loading && !state) return <section className="content-section"><Spinner label="Opening your reading conversation…" /><Alert>{error}</Alert></section>;
  if (!state) return <section className="content-section"><Alert>{error}</Alert><Button onClick={load}>Try again</Button><a className="back-link" href="#/bookshelf">Back to bookshelf</a></section>;
  const status = { READ: "Read", CURRENTLY_READING: "Currently Reading", WANT_TO_READ: "Want to Read" }[state.book.reading_status];
  return <section className="content-section companion-page">
    <nav className="companion-navigation" aria-label="Book reading navigation"><a className="back-link" href="#/bookshelf">← Back to bookshelf</a>
    <a className="back-link" href={`#/bookshelf/memories?book_id=${bookId}`}>Reading Memories for this book →</a></nav>
    <PageHeader eyebrow="Reading Companion" title={state.book.title} description="A private space to explore ideas and reflect on your reading." action={<Button variant="ghost" disabled={busy || olderBusy || !state.exchanges.length} onClick={() => setResetting(true)}>Reset conversation</Button>} />
    <div className="companion-book"><BookCover title={state.book.title} coverUrl={state.book.cover_url} compact /><div><strong>{state.book.authors?.join(", ") || state.book.author || "Author not listed"}</strong><p>{status}{state.book.progress_pages != null ? ` · Page ${state.book.progress_pages}` : state.book.progress_percent != null ? ` · ${state.book.progress_percent}%` : ""}</p><small>{state.book.reading_status === "READ" ? "Whole-book discussion is available, with uncertainty acknowledged." : "Spoiler precautions are on. Tell the companion what you have already encountered."}</small></div></div>
    <p className="companion-notice">Private to you. The companion can be mistaken and does not have the book text.</p>
    <details className="companion-notice"><summary>Sources, spoilers and memories</summary><p>{state.source_notice}</p><p>Meaningful reflections from your own words are captured automatically and privately. You can view them immediately in Reading Memories, then edit or delete them. Greetings and simple questions are not saved as memories.</p></details>
    <ReadingAudioPreference />
    <label className="voice-auto"><input type="checkbox" checked={autoPlayback} onChange={event=>{setAutoPlayback(event.target.checked);if(!event.target.checked){setAutoSpeakId(null);window.dispatchEvent(new Event('bookaround-stop-audio'));}}} />Automatically listen to new replies (off by default)</label>
    <div className="companion-modes" aria-label="Conversation mode">{['discuss','recall','reflect','revisit'].map(value=><button type="button" aria-pressed={mode===value} disabled={busy} key={value} onClick={()=>setMode(value)}>{value[0].toUpperCase()+value.slice(1)}</button>)}</div>
    <div className="companion-starters" aria-label="Conversation starters">{(mode==='discuss' ? state.starters : mode==='recall' ? [state.book_kind==='fiction' ? 'Help me bring back a moment or character that stayed with me.' : 'Help me recall an idea that stayed with me.','I am drawing a blank. Can you offer a gentle starting point?'] : mode==='reflect' ? ['Help me explore why this reading moved me.','How does this idea connect with my own life?'] : ['Help me look at an earlier reflection with fresh eyes.']).map((starter) => <button key={starter} disabled={busy || olderBusy || loading || resetting} onClick={() => send(starter)}>{starter}</button>)}</div>
    <div className="companion-thread" aria-label="Reading conversation" aria-live="polite" aria-busy={busy}>
      {state.has_more && <Button variant="ghost" disabled={busy || olderBusy} onClick={older}>{olderBusy ? "Loading…" : "Load earlier messages"}</Button>}
      {!state.exchanges.length && !busy && <div className="companion-empty"><h2>What stayed with you?</h2><p>Ask a question, share a reaction, or choose an idea above. You can start without notes.</p></div>}
      {state.exchanges.map((item) => <div className="companion-exchange" key={item.exchange_id}><article className="companion-message companion-message--user"><span>You</span><p dir="auto">{item.user_message}</p></article><article className="companion-message companion-message--assistant"><span>Reading Companion{item.familiarity !== "familiar" ? " · limited familiarity" : ""}</span><div className="companion-markdown" dir="auto"><Markdown skipHtml allowedElements={['p','strong','em','ul','ol','li','blockquote','code','pre','br','h2','h3','hr','a']} urlTransform={url=>/^https?:\/\//i.test(url) ? url : ''}>{item.assistant_message}</Markdown></div><ReadingPlayback token={token} sourceKind="exchange" sourceId={item.exchange_id} text={item.assistant_message} autoPlay={autoPlayback && autoSpeakId===item.exchange_id} /></article></div>)}
      {pending && <article className="companion-message companion-message--user"><span>You · sending</span><p dir="auto">{pending}</p></article>}
      {busy && !resetting && <Spinner label="Thinking about your reading…" />}<div ref={end} />
    </div>
    <Alert>{error}</Alert>
    {error && <Button variant="ghost" disabled={busy} onClick={load}>Reload conversation</Button>}
    <form className="companion-composer" onSubmit={(event) => { event.preventDefault(); send(); }}><label htmlFor="companion-message">Talk about this book</label><textarea id="companion-message" onKeyDown={submitOnEnter} aria-describedby="companion-help" dir="auto" rows="3" maxLength="2000" value={input} onChange={(event) => setInput(event.target.value)} disabled={busy || olderBusy || loading || resetting} placeholder="An idea or character made me think…" /><ReadingRecorder token={token} bookId={bookId} disabled={busy || olderBusy || loading || resetting} onTranscript={text=>{const combined=[input.trim(),text].filter(Boolean).join('\n');if(combined.length>2000){setError('The combined message exceeds 2000 characters. Shorten your typed draft or transcription first.');return false;}setInput(combined);setError('');return true;}} /><div><small id="companion-help">{input.length}/2000 · Enter to send · Shift+Enter for a new line · Saved privately</small><Button disabled={busy || olderBusy || loading || resetting || !input.trim()}>{busy ? "Please wait…" : "Send message"}</Button></div></form>
    <MemoryCapture token={token} bookId={bookId} refreshKey={state.exchanges.at(-1)?.exchange_id || 0}/>
    <MemorySuggestions token={token} bookId={bookId} refreshKey={state.exchanges.at(-1)?.exchange_id || 0}/>
{resetting && <ModalBackdrop busy={busy} onClose={() => setResetting(false)}><section className="modal" role="dialog" aria-modal="true" aria-labelledby="reset-title"><h2 id="reset-title">Reset this conversation?</h2><p>This deletes the saved messages for this book. Your bookshelf, reading progress and saved Reading Memories stay as they are.</p><Alert>{error}</Alert><div className="modal__actions"><Button variant="ghost" disabled={busy} onClick={() => setResetting(false)}>Keep conversation</Button><Button disabled={busy} onClick={reset}>{busy ? "Resetting…" : "Delete messages"}</Button></div></section></ModalBackdrop>}
  </section>;
}
