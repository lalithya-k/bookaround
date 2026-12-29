/* oxlint-disable react/set-state-in-effect -- authenticated shelf lookup */
/* oxlint-disable react/only-export-components -- shelf provider and connected action */
import {createContext,useCallback,useContext,useEffect,useMemo,useState} from 'react';
import {api} from './api';
import {Alert,Button} from './components';

const ShelfContext=createContext(null);
const LABELS={WANT_TO_READ:'Want to Read',CURRENTLY_READING:'Currently Reading',READ:'Read'};

export function ShelfActionsProvider({token,children}) {
  const [items,setItems]=useState([]),[loading,setLoading]=useState(true),[error,setError]=useState('');
  const load=useCallback(async(signal)=>{setLoading(true);setError('');try{const rows=await api('/bookshelf',{token,signal});if(!signal?.aborted)setItems(rows);}catch(caught){if(!signal?.aborted)setError(caught.message);}finally{if(!signal?.aborted)setLoading(false);}},[token]);
  useEffect(()=>{const controller=new AbortController();load(controller.signal);return()=>controller.abort();},[load]);
  const value=useMemo(()=>({items,loading,error,reload:()=>load(),saved:entry=>setItems(current=>[entry,...current.filter(item=>item.book_id!==entry.book_id)])}),[items,loading,error,load]);
  return <ShelfContext.Provider value={value}>{children}</ShelfContext.Provider>;
}

export default function ShelfQuickAction({token,bookId}) {
  const shelf=useContext(ShelfContext);
  const current=shelf?.items.find(item=>String(item.book_id)===String(bookId));
  const [draft,setDraft]=useState(null),[busy,setBusy]=useState(false),[message,setMessage]=useState(null);
  const status=draft??current?.reading_status??'WANT_TO_READ';
  const dirty=!!current&&status!==current.reading_status;
  const save=async()=>{
    if(busy||shelf?.loading)return;
    if(current&&status==='WANT_TO_READ'&&current.reading_status!=='WANT_TO_READ'&&!window.confirm('Move to Want to Read? This clears this entry’s progress and reading dates. Your private conversations and memories remain.'))return;
    setBusy(true);setMessage(null);
    try{const entry=await api(`/bookshelf/${bookId}`,{method:'PUT',token,body:{reading_status:status}});shelf?.saved(entry);setDraft(null);setMessage({type:'success',text:`Saved to ${LABELS[status]}.`});}
    catch(caught){setMessage({type:'error',text:caught.message});}
    finally{setBusy(false);}
  };
  return <div className="shelf-quick-action">
    <div className="shelf-control" role="group" aria-label="Reading status and save"><select aria-label="Reading status" disabled={busy||shelf?.loading||!!shelf?.error} value={status} onChange={event=>{setDraft(event.target.value);setMessage(null);}}>{Object.entries(LABELS).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select><Button variant="ghost" disabled={busy||shelf?.loading||!!shelf?.error||!!current&&!dirty} onClick={save}>{busy?'Saving…':current?'Save Changes':'Add to Shelf'}</Button></div>
    {dirty&&<small role="status">Unsaved status change</small>}
    <Alert type={message?.type}>{message?.text}</Alert>
    {shelf?.error&&<><Alert>{shelf.error}</Alert><Button variant="ghost" onClick={shelf.reload}>Retry shelf status</Button></>}
  </div>;
}
