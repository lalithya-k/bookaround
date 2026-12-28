/* oxlint-disable react/set-state-in-effect -- authenticated remote resources */
/* oxlint-disable react/only-export-components -- shared in-memory navigation draft */
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { Alert, Button, ModalBackdrop, Spinner, formatDate } from './components';
import { ReadingPlayback, ReadingRecorder } from './ReadingVoice';

let companionDraft = null;
export function takeRevisitDraft(token,bookId) {
  const draft=companionDraft; companionDraft=null;
  return draft?.token===token && String(draft.bookId)===String(bookId) ? draft.text : '';
}

export function MemoryCapture({token,bookId,refreshKey=0}) {
  const [items,setItems]=useState([]);
  const [captured,setCaptured]=useState(false);
  const seen=useRef(null);
  useEffect(()=>{
    let cancelled=false,timer,attempts=0;
    const poll=async()=>{
      try {
        // Read the checkpoint first: once processing finishes, the next list sees its commit.
        const books=await api('/reading-memories/books',{token});
        const page=await api(`/reading-memories?book_id=${bookId}&limit=3`,{token});
        if(cancelled)return;
        const ids=page.items.map(item=>item.memory_id);
        if((seen.current && ids.some(id=>!seen.current.has(id))) || (refreshKey && page.items.some(item=>item.source_exchange_id===refreshKey))){
          setCaptured(true);window.dispatchEvent(new Event('bookaround-memories-changed'));
        }
        seen.current=new Set(ids);setItems(page.items);
        if(books.some(book=>String(book.book_id)===String(bookId) && book.pending_exchanges>0) && ++attempts<40){
          timer=setTimeout(poll,1800);
        }
      }catch{
        // Memory failures are independent of the successful conversation; focus/reopen retries.
        if(!cancelled && ++attempts<40)timer=setTimeout(poll,1800);
      }
    };
    poll();
    const focus=()=>{clearTimeout(timer);attempts=0;poll();};
    window.addEventListener('focus',focus);
    return()=>{cancelled=true;clearTimeout(timer);window.removeEventListener('focus',focus);};
  },[token,bookId,refreshKey]);
  if(!items.length)return null;
  return <aside className="memory-capture" aria-label="Captured reading memories">
    {captured && <p role="status">Memory captured · Private to you</p>}
    <details><summary>Recent Reading Memories ({items.length})</summary>{items.map(item=><p key={item.memory_id} dir="auto">{item.text}</p>)}</details>
    <a className="back-link" href={`#/bookshelf/memories?book_id=${bookId}`}>View, edit or delete memories</a>
  </aside>;
}

export function MemorySuggestions({token,bookId='',refreshKey=0,onSaved}) {
  const [items,setItems]=useState([]);
  const [editing,setEditing]=useState(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const active=useRef(true);
  const version=useRef(0);
  const deciding=useRef(false);
  const load=useCallback(async()=>{
    const current=++version.current;
    try { const data=await api(`/reading-memories/suggestions${bookId ? `?book_id=${bookId}` : ''}`,{token}); if(active.current && current===version.current){setItems(data);setError('');} }
    catch(caught){if(active.current && current===version.current)setError(caught.message);}
  },[token,bookId]);
  useEffect(()=>{
    active.current=true; let timer; let attempts=0; let cancelled=false;
    const poll=async()=>{await load();if(!cancelled && refreshKey && ++attempts<18)timer=setTimeout(poll,1800);};
    poll(); window.addEventListener('focus',load);
    return()=>{cancelled=true;active.current=false;clearTimeout(timer);window.removeEventListener('focus',load);};
  },[load,refreshKey]);
  const decide=async(item,decision)=>{
    if(deciding.current)return;deciding.current=true; setBusy(true);setError('');
    try {
      let current=item;
      if(decision==='save' && editing?.memory_id===item.memory_id && editing.text!==item.text){
        current=await api(`/reading-memories/${item.memory_id}`,{method:'PATCH',token,body:{text:editing.text,category:item.category,expected_updated_at:item.updated_at}});
        if(active.current){setItems(values=>values.map(value=>value.memory_id===item.memory_id ? current : value));setEditing(current);}
      }
      await api(`/reading-memories/${item.memory_id}/decision`,{method:'POST',token,body:{decision,expected_updated_at:current.updated_at}});
      if(!active.current)return;
      version.current++;
      setItems(values=>values.filter(value=>value.memory_id!==item.memory_id));setEditing(null);
      if(decision==='save'){window.dispatchEvent(new Event('bookaround-memories-changed'));onSaved?.();}
    }catch(caught){if(active.current)setError(caught.message);}
    finally{deciding.current=false;if(active.current)setBusy(false);}
  };
  if(!items.length && !error)return null;
  return <aside className="memory-suggestions" aria-label="Memory suggestions"><h2>A moment worth remembering.</h2><p>Your words, saved only if you choose. Suggestions stay private.</p><Alert>{error}</Alert>{error && <Button variant="ghost" disabled={busy} onClick={load}>Retry suggestions</Button>}{items.map(item=><article key={item.memory_id} className="memory-suggestion"><small>{item.book_title}</small>{editing?.memory_id===item.memory_id ? <label>Edit this moment<textarea aria-label="Suggested memory text" minLength={20} maxLength={800} value={editing.text} onChange={event=>setEditing({...editing,text:event.target.value})} /></label> : <p dir="auto">{item.text}</p>}<div className="memory-card__actions"><Button type="button" disabled={busy || (editing?.memory_id===item.memory_id && editing.text.trim().length<20)} onClick={()=>decide(item,'save')}>Save memory</Button><Button type="button" variant="ghost" disabled={busy} onClick={()=>setEditing({...item})}>Edit suggestion</Button><Button type="button" variant="ghost" disabled={busy} onClick={()=>{setEditing(null);decide(item,'dismiss');}}>Dismiss</Button></div></article>)}</aside>;
}

export function MemoryRevisit({token,item,scheduled=false,onClose,onComplete}) {
  const [session,setSession]=useState(null);
  const [original,setOriginal]=useState(null);
  const [answer,setAnswer]=useState('');
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const [result,setResult]=useState(null);
  const active=useRef(true);
  const start=useCallback(async()=>{
    setBusy(true);setError('');
    try {const value=await api(`/reading-memories/${item.memory_id}/revisit`,{method:'POST',token,body:{scheduled}});if(active.current)setSession(value);}
    catch(caught){if(active.current)setError(caught.message);}
    finally{if(active.current)setBusy(false);}
  },[token,item.memory_id,scheduled]);
  useEffect(()=>{active.current=true;start();return()=>{active.current=false;};},[start]);
  const action=async(kind)=>{
    if(busy || !session)return;setBusy(true);setError('');
    try {
      const value=await api(`/reading-memories/${item.memory_id}/revisits/${session.revisit_id}/${kind}`,{method:'POST',token});
      if(!active.current)return;
      if(kind==='reveal')setOriginal(value);else{setResult(value);onComplete?.();}
    }catch(caught){if(active.current)setError(caught.message);}
    finally{if(active.current)setBusy(false);}
  };
  return <ModalBackdrop busy={busy} onClose={onClose}><section className="modal memory-source" role="dialog" aria-modal="true" aria-labelledby="revisit-title">
    <h2 id="revisit-title">Revisit a Memory</h2><h3>{item.book_title}</h3>
    <small>{scheduled ? 'Scheduled revisit' : 'Revisit now · your schedule stays unchanged'}</small><Alert>{error}</Alert>
    {!session ? <>{busy ? <Spinner label="Opening reflection…"/> : <Button onClick={start}>Retry revisit</Button>}</> : <>
      <p>{session.prompt}</p>{!original ? <>
        <label>What comes to mind? (optional)<textarea aria-label="Your revisit reflection" dir="auto" maxLength={1000} rows={4} value={answer} onChange={event=>setAnswer(event.target.value)} /></label>
        <ReadingRecorder token={token} bookId={item.book_id} memoryId={item.memory_id} disabled={busy} onTranscript={text=>{if(answer.length+text.length+1>1000){setError('Keep your reflection under 1000 characters.');return false;}setAnswer(current=>[current,text].filter(Boolean).join('\n'));return true;}} />
        <small>No scoring or comparison. This draft stays on this screen unless you choose to discuss it.</small>
        <Button disabled={busy} onClick={()=>action('reveal')}>{answer.trim() ? 'See my original reflection' : 'Reveal original reflection'}</Button>
      </> : <>
        <h3>Your saved reflection</h3><blockquote dir="auto">{original.text}</blockquote>
        {original.is_edited && <details><summary>Your original words</summary><p dir="auto">{original.source_excerpt}</p></details>}
        <ReadingPlayback token={token} sourceKind="memory" sourceId={item.memory_id} text={original.text} />
        {result ? <p role="status">Revisit complete. {result.schedule_advanced ? `Next scheduled revisit: ${formatDate(result.memory.next_review_at)}.` : 'Your scheduled date is unchanged.'}</p> : <Button disabled={busy} onClick={()=>action('complete')}>Complete revisit</Button>}
        <a className="back-link" href={`#/bookshelf/books/${item.book_id}`} onClick={()=>{companionDraft={token,bookId:item.book_id,text:`I'd like to revisit my saved reflection: ${original.text}${answer ? `\nToday I thought: ${answer}` : ''}`.slice(0,2000)};}}>Continue in Reading Companion</a>
        <small>The book must be on My Bookshelf to continue its companion discussion. Complete the revisit here before leaving if you want to record it.</small>
      </>}
    </>}
    <div className="modal__actions"><Button variant="ghost" disabled={busy} onClick={onClose}>Close revisit</Button></div>
  </section></ModalBackdrop>;
}

export function HomeReadingMemories({token}) {
  const [data,setData]=useState(null);
  const [error,setError]=useState('');
  const [revisit,setRevisit]=useState(null);
  const load=useCallback(async()=>{try{setData(await api('/reading-memories/review-summary',{token}));setError('');}catch(caught){setError(caught.message);}},[token]);
  useEffect(()=>{let active=true;api('/reading-memories/review-summary',{token}).then(value=>{if(active)setData(value);}).catch(caught=>{if(active)setError(caught.message);});return()=>{active=false;};},[token]);
  return <section className="content-section home-memories"><div><span className="eyebrow">Your reading life</span><h2>Revisit a Memory</h2>{!data && !error ? <Spinner label="Checking your reading memories…"/> : data?.due_count ? <p>{data.due_count} {data.due_count===1 ? 'reflection is' : 'reflections are'} ready to return to.</p> : data && <p>{data.next_review_at ? `Nothing due yet. Next scheduled revisit: ${formatDate(data.next_review_at)}. Revisit any memory now.` : 'Save a meaningful moment from Reading Companion, then return to it here.'}</p>}<Alert>{error}</Alert></div><div>{data?.memory && <Button onClick={()=>setRevisit({item:data.memory,scheduled:!!data.due_count})}>{data.due_count ? 'Start scheduled revisit' : 'Revisit now'}</Button>}<a className="back-link" href="#/bookshelf/memories">Your Reading Memories →</a>{error && <Button variant="ghost" onClick={load}>Retry</Button>}</div>{revisit && <MemoryRevisit token={token} item={revisit.item} scheduled={revisit.scheduled} onClose={()=>setRevisit(null)} onComplete={load}/>}</section>;
}
