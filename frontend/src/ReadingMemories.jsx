/* oxlint-disable react/set-state-in-effect -- effects load private remote resources */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Alert, Button, EmptyState, ModalBackdrop, PageHeader, Spinner, formatDate } from "./components";
import { ReadingPlayback, ReadingAudioPreference } from "./ReadingVoice";
import { MemoryRevisit, MemorySuggestions } from './ReadingRetention';
import {useViewState} from './viewState';

const CATEGORIES = { PERSONAL_REFLECTION: "Personal reflection", KEY_TAKEAWAY: "Key takeaway", STORY_MEMORY: "Character or story memory", INTERESTING_IDEA: "Interesting idea" };

export default function ReadingMemories({ token, initialBookId = "" }) {
  const [bookId, setBookId] = useViewState(`memory-filter:${initialBookId||'all'}`,String(initialBookId));
  const [books, setBooks] = useState([]);
  const [items, setItems] = useState([]);
  const [remember, setRemember] = useState([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const [editing, setEditing] = useState(null);
  const [revisited, setRevisited] = useState(null);
  const [suggestionRevision,setSuggestionRevision]=useState(0);
  const requestId = useRef(0);
  const mounted = useRef(true);
  const pendingExtraction = useRef(false);
  const suffix = bookId ? `?book_id=${bookId}` : "";

  const load = useCallback(async (quiet = false) => {
    const id = ++requestId.current;
    if (quiet !== true) setLoading(true);
    try {
      const bookData=await api('/reading-memories/books',{token});
      const [page, older] = await Promise.all([api(`/reading-memories${suffix}`,{token}), api(`/reading-memories/remember${suffix}`,{token})]);
      if (!mounted.current || id !== requestId.current) return;
      setBooks(bookData); setItems(page.items); setHasMore(page.has_more); setRemember(older);
      pendingExtraction.current=bookData.some(book=>(!bookId || String(book.book_id)===bookId) && book.pending_exchanges>0);
    } catch (error) { if (mounted.current && id === requestId.current) setMessage({ type: "error", text: error.message }); }
    finally { if (mounted.current && id === requestId.current) setLoading(false); }
  }, [token, suffix, bookId]);
  useEffect(() => { mounted.current = true; load(); return () => { mounted.current = false; }; }, [load]);
  useEffect(()=>{window.addEventListener('focus',load);window.addEventListener('bookaround-memories-changed',load);return()=>{window.removeEventListener('focus',load);window.removeEventListener('bookaround-memories-changed',load);};},[load]);
  useEffect(()=>{let attempts=0;const timer=setInterval(()=>{if(++attempts>=40)clearInterval(timer);if(pendingExtraction.current)load(true);},1800);return()=>clearInterval(timer);},[load]);

  const extract = async () => {
    setBusy(true); setMessage({type:"",text:""});
    try {
      const result = await api('/reading-memories/extract',{method:'POST',token,body:{book_id:Number(bookId)}});
      if (!mounted.current) return;
      const text = result.status === 'failed' || result.status === 'retry_later'
        ? "Memory extraction is temporarily unavailable. Your conversation is saved. Try again in five minutes."
        : result.status === 'busy' ? "This conversation is already being processed. Reload in a moment."
          : result.saved_count ? `Captured ${result.saved_count} reading memories. They are available below.${result.has_more ? ' More conversation remains; you can find moments again.' : ''}`
            : `No new memories to save.${result.has_more ? ' More conversation remains; you can find memories again.' : ' Meaningful reflections will appear as you discuss your reading.'}`;
      setMessage({type:result.status === 'failed' ? 'error' : 'info',text});setSuggestionRevision(current=>current+1); await load();
    } catch (error) { if(mounted.current) setMessage({type:'error',text:error.message}); }
    finally { if(mounted.current) setBusy(false); }
  };
  const save = async (event) => {
    event.preventDefault(); setBusy(true);
    try { await api(`/reading-memories/${editing.memory_id}`,{method:'PATCH',token,body:{text:editing.text,category:editing.category,expected_updated_at:editing.updated_at}}); if(mounted.current){setEditing(null);setMessage({type:'success',text:'Memory updated.'});await load();} }
    catch(error){if(mounted.current)setMessage({type:'error',text:error.message});}
    finally{if(mounted.current)setBusy(false);}
  };
  const remove = async (item) => {
    if(!window.confirm('Delete this saved reading memory?'))return;
    setBusy(true);
    try {await api(`/reading-memories/${item.memory_id}`,{method:'DELETE',token});if(mounted.current){setRevisited(null);setMessage({type:'success',text:'Memory deleted.'});await load();}}
    catch(error){if(mounted.current)setMessage({type:'error',text:error.message});}
    finally{if(mounted.current)setBusy(false);}
  };
  const more = async () => {
    setBusy(true);
    try {const page=await api(`/reading-memories?${bookId ? `book_id=${bookId}&` : ''}before_id=${items.at(-1).memory_id}`,{token});if(mounted.current){setItems(current=>[...current,...page.items]);setHasMore(page.has_more);}}
    catch(error){if(mounted.current)setMessage({type:'error',text:error.message});}
    finally{if(mounted.current)setBusy(false);}
  };
  const card = (item) => <article className="memory-card" key={item.memory_id}><div className="memory-card__meta"><span>{CATEGORIES[item.category]}</span><small>{formatDate(item.created_at)}{item.is_edited ? ' · Edited by you' : ''}</small></div><h3>{item.book_title}</h3><p dir="auto">{item.text}</p><small>Next scheduled revisit: {item.next_review_at ? formatDate(item.next_review_at) : 'Not scheduled'} · {item.review_count || 0} scheduled revisits completed</small><ReadingPlayback token={token} sourceKind="memory" sourceId={item.memory_id} text={item.text} /><div className="memory-card__actions"><Button variant="ghost" disabled={busy} onClick={()=>setRevisited({item,scheduled:false})}>Revisit now</Button><a className="back-link" href={`#/bookshelf/books/${item.book_id}`}>Continue discussion</a><Button variant="ghost" disabled={busy} onClick={()=>{setMessage({type:'',text:''});setEditing({...item});}}>Edit</Button><Button variant="danger" disabled={busy} onClick={()=>remove(item)}>Delete</Button></div></article>;
  return <section className="content-section memories-page"><a className="back-link" href="#/bookshelf">← Back to bookshelf</a><PageHeader eyebrow="Your reading life" title="Reading Memories" description="Keep what stayed with you, and return to it over time." />
    <p className="memory-privacy">Private to you. Meaningful reflections from your companion conversations are captured automatically from your own words and appear here as soon as extraction finishes. You can edit or delete them. These are your recollections, not verified book facts.</p>
    <ReadingAudioPreference />
    <div className="memory-toolbar"><label>Filter by book<select aria-label="Filter memories by book" value={bookId} disabled={busy} onChange={event=>{setRevisited(null);setEditing(null);setMessage({type:'',text:''});setBookId(event.target.value);}}><option value="">All books</option>{books.map(book=><option key={book.book_id} value={book.book_id}>{book.title} ({book.memory_count})</option>)}</select></label><Button variant="ghost" disabled={busy || loading || !bookId || !books.some(book=>String(book.book_id)===bookId && book.pending_exchanges>0)} onClick={extract}>{busy ? 'Please wait…' : 'Find meaningful moments'}</Button></div>
    {!bookId && <small className="memory-hint">Choose a book to find memories from an existing conversation.</small>}
    <Alert type={message.type}>{message.text}</Alert>
    {message.type==='error' && <Button variant="ghost" disabled={busy} onClick={load}>Retry memories</Button>}
    <MemorySuggestions key={bookId} token={token} bookId={bookId} refreshKey={suggestionRevision}/>
    {loading ? <Spinner label="Opening your reading memories…" /> : <><section className="remember-section" aria-label="Remember This?"><span className="eyebrow">Scheduled revisits</span><h2>Remember This?</h2>{remember.length ? <div className="memory-grid">{remember.map(item=><article className="memory-card" key={item.memory_id}><h3>{item.book_title}</h3><p>A reflection is ready to return to. Start with what you remember, then reveal your original words.</p><Button onClick={()=>setRevisited({item,scheduled:true})}>Start scheduled revisit</Button></article>)}</div> : <p>Nothing due right now. Saved memories return after 1, 3, 7, 14 and then 30 days following scheduled revisits. You can revisit any saved memory now without moving its schedule.</p>}</section><div className="section-heading"><h2>Your Reading Memories</h2></div>{items.length ? <div className="memory-grid">{items.map(card)}</div> : <EmptyState title="No reading memories yet" text="Share what moved you, a personal connection, or an idea you want to carry forward with your Reading Companion. Meaningful reflections are captured automatically after its reply; greetings and simple questions are skipped. New memories appear here immediately, before any scheduled revisit." action={<Button onClick={()=>{window.location.hash=bookId ? `/bookshelf/books/${bookId}` : '/bookshelf';}}>Open {bookId ? 'Reading Companion' : 'bookshelf'}</Button>} />}{hasMore && <Button variant="ghost" disabled={busy} onClick={more}>Load more memories</Button>}</>}
    {editing && <ModalBackdrop busy={busy} onClose={() => setEditing(null)}><form className="modal memory-editor" role="dialog" aria-modal="true" aria-labelledby="memory-edit-title" onSubmit={save}><h2 id="memory-edit-title">Edit reading memory</h2><label>Category<select value={editing.category} onChange={event=>setEditing(current=>({...current,category:event.target.value}))}>{Object.entries(CATEGORIES).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label><label>Your memory<textarea dir="auto" required minLength="20" maxLength="800" rows="6" value={editing.text} onChange={event=>setEditing(current=>({...current,text:event.target.value}))} /></label><small>{editing.text.length}/800 · Plain text, saved privately</small><Alert type={message.type}>{message.text}</Alert><div className="modal__actions"><Button type="button" variant="ghost" disabled={busy} onClick={()=>setEditing(null)}>Cancel</Button><Button disabled={busy}>{busy ? 'Saving…' : 'Save memory'}</Button></div></form></ModalBackdrop>}
    {revisited && <MemoryRevisit token={token} item={revisited.item} scheduled={revisited.scheduled} onClose={()=>setRevisited(null)} onComplete={load} />}
  </section>;
}
