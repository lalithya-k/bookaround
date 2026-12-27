/* oxlint-disable react/set-state-in-effect -- effects load private remote resources */
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Alert, Button, EmptyState, ModalBackdrop, PageHeader, Spinner, formatDate } from "./components";
import { ReadingPlayback } from "./ReadingVoice";

const CATEGORIES = { PERSONAL_REFLECTION: "Personal reflection", KEY_TAKEAWAY: "Key takeaway", STORY_MEMORY: "Character or story memory", INTERESTING_IDEA: "Interesting idea" };

export default function ReadingMemories({ token, initialBookId = "" }) {
  const [bookId, setBookId] = useState(String(initialBookId));
  const [books, setBooks] = useState([]);
  const [items, setItems] = useState([]);
  const [remember, setRemember] = useState([]);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const [editing, setEditing] = useState(null);
  const [revisited, setRevisited] = useState(null);
  const requestId = useRef(0);
  const mounted = useRef(true);
  const suffix = bookId ? `?book_id=${bookId}` : "";

  const load = useCallback(async () => {
    const id = ++requestId.current;
    setLoading(true);
    try {
      const [bookData, page, older] = await Promise.all([api('/reading-memories/books',{token}), api(`/reading-memories${suffix}`,{token}), api(`/reading-memories/remember${suffix}`,{token})]);
      if (!mounted.current || id !== requestId.current) return;
      setBooks(bookData); setItems(page.items); setHasMore(page.has_more); setRemember(older);
    } catch (error) { if (mounted.current && id === requestId.current) setMessage({ type: "error", text: error.message }); }
    finally { if (mounted.current && id === requestId.current) setLoading(false); }
  }, [token, suffix]);
  useEffect(() => { mounted.current = true; load(); return () => { mounted.current = false; }; }, [load]);

  const extract = async () => {
    setBusy(true); setMessage({type:"",text:""});
    try {
      const result = await api('/reading-memories/extract',{method:'POST',token,body:{book_id:Number(bookId)}});
      if (!mounted.current) return;
      const text = result.status === 'failed' || result.status === 'retry_later'
        ? "Memory extraction is temporarily unavailable. Your conversation is saved. Try again in five minutes."
        : result.status === 'busy' ? "This conversation is already being processed. Reload in a moment."
          : result.saved_count ? `Saved ${result.saved_count} reading ${result.saved_count === 1 ? 'memory' : 'memories'}.${result.has_more ? ' More conversation remains; you can find memories again.' : ''}`
            : `No new memories to save.${result.has_more ? ' More conversation remains; you can find memories again.' : ' Meaningful reflections will appear as you discuss your reading.'}`;
      setMessage({type:result.status === 'failed' ? 'error' : 'info',text}); await load();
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
  const revisit = async (item) => {
    setBusy(true);
    try {const value=await api(`/reading-memories/${item.memory_id}/revisit`,{method:'POST',token});if(mounted.current){setRevisited(value);await load();}}
    catch(error){if(mounted.current)setMessage({type:'error',text:error.message});}
    finally{if(mounted.current)setBusy(false);}
  };
  const more = async () => {
    setBusy(true);
    try {const page=await api(`/reading-memories?${bookId ? `book_id=${bookId}&` : ''}before_id=${items.at(-1).memory_id}`,{token});if(mounted.current){setItems(current=>[...current,...page.items]);setHasMore(page.has_more);}}
    catch(error){if(mounted.current)setMessage({type:'error',text:error.message});}
    finally{if(mounted.current)setBusy(false);}
  };
  const card = (item) => <article className="memory-card" key={item.memory_id}><div className="memory-card__meta"><span>{CATEGORIES[item.category]}</span><small>{formatDate(item.created_at)}{item.is_edited ? ' · Edited by you' : ''}</small></div><h3>{item.book_title}</h3><p dir="auto">{item.text}</p><ReadingPlayback token={token} sourceKind="memory" sourceId={item.memory_id} text={item.text} /><div className="memory-card__actions"><Button variant="ghost" disabled={busy} onClick={()=>revisit(item)}>Revisit</Button><Button variant="ghost" disabled={busy} onClick={()=>{setMessage({type:'',text:''});setEditing({...item});}}>Edit</Button><Button variant="danger" disabled={busy} onClick={()=>remove(item)}>Delete</Button></div></article>;
  return <section className="content-section memories-page"><a className="back-link" href="#/community">← Back to bookshelf</a><PageHeader eyebrow="Your reading life" title="Reading Memories" description="Keep what stayed with you, and return to it over time." />
    <p className="memory-privacy">Private to you. These are your reflections and recollections, not verified book facts. Memories are selected from your own words; you can edit or delete them.</p>
    <div className="memory-toolbar"><label>Filter by book<select aria-label="Filter memories by book" value={bookId} disabled={busy} onChange={event=>{setRevisited(null);setEditing(null);setMessage({type:'',text:''});setBookId(event.target.value);}}><option value="">All books</option>{books.map(book=><option key={book.book_id} value={book.book_id}>{book.title} ({book.memory_count})</option>)}</select></label><Button variant="ghost" disabled={busy || loading || !bookId || !books.some(book=>String(book.book_id)===bookId && book.pending_exchanges>0)} onClick={extract}>{busy ? 'Please wait…' : 'Find memories from conversation'}</Button><Button variant="ghost" disabled={busy || loading} onClick={load}>Refresh memories</Button></div>
    {!bookId && <small className="memory-hint">Choose a book to find memories from an existing conversation.</small>}
    <Alert type={message.type}>{message.text}</Alert>
    {loading ? <Spinner label="Opening your reading memories…" /> : <><section className="remember-section" aria-label="Remember This?"><span className="eyebrow">A thought worth returning to</span><h2>Remember This?</h2>{remember.length ? <div className="memory-grid">{remember.map(card)}</div> : <p>Memories saved at least seven days ago will appear here. Revisited memories rest for seven days before resurfacing.</p>}</section><div className="section-heading"><h2>Saved reading memories</h2></div>{items.length ? <div className="memory-grid">{items.map(card)}</div> : <EmptyState title="No reading memories yet" text="Talk about an idea, character, or personal connection with your reading companion. Meaningful reflections can become memories." action={<Button onClick={()=>{window.location.hash='/community';}}>Open bookshelf</Button>} />}{hasMore && <Button variant="ghost" disabled={busy} onClick={more}>Load more memories</Button>}</>}
    {editing && <ModalBackdrop busy={busy} onClose={() => setEditing(null)}><form className="modal memory-editor" role="dialog" aria-modal="true" aria-labelledby="memory-edit-title" onSubmit={save}><h2 id="memory-edit-title">Edit reading memory</h2><label>Category<select value={editing.category} onChange={event=>setEditing(current=>({...current,category:event.target.value}))}>{Object.entries(CATEGORIES).map(([value,label])=><option value={value} key={value}>{label}</option>)}</select></label><label>Your memory<textarea dir="auto" required minLength="20" maxLength="800" rows="6" value={editing.text} onChange={event=>setEditing(current=>({...current,text:event.target.value}))} /></label><small>{editing.text.length}/800 · Plain text, saved privately</small><Alert type={message.type}>{message.text}</Alert><div className="modal__actions"><Button type="button" variant="ghost" disabled={busy} onClick={()=>setEditing(null)}>Cancel</Button><Button disabled={busy}>{busy ? 'Saving…' : 'Save memory'}</Button></div></form></ModalBackdrop>}
    {revisited && <ModalBackdrop onClose={() => setRevisited(null)}><section className="modal memory-source" role="dialog" aria-modal="true" aria-labelledby="memory-source-title"><h2 id="memory-source-title">Revisit your memory</h2><p dir="auto">{revisited.text}</p><h3>Your original words</h3><blockquote dir="auto">{revisited.source_excerpt}</blockquote><small>{revisited.source_exchange_id ? 'Saved from your reading conversation.' : 'Source conversation was reset; this saved excerpt remains.'}</small><div className="modal__actions"><Button variant="ghost" onClick={()=>setRevisited(null)}>Close memory</Button><a className="button" href={`#/community/books/${revisited.book_id}`}>Open companion</a></div></section></ModalBackdrop>}
  </section>;
}
