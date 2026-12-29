/* oxlint-disable react/set-state-in-effect -- authenticated remote catalogue state */
import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import { Alert, BookCover, Button, EmptyState, Spinner, formatFee } from './components';
import {useViewState} from './viewState';

export default function AvailableBooks({token,user,full=false}) {
  const [page,setPage]=useState(null);
  const [sort,setSort]=useViewState(full?'available-sort':'home-available-sort','nearest');
  const [free,setFree]=useViewState(full?'available-free':'home-available-free',false);
  const [distance,setDistance]=useViewState(full?'available-distance':'home-available-distance','');
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const request=useRef(null);
  const load=useCallback(async(offset=0)=>{
    request.current?.abort();const controller=new AbortController();request.current=controller;
    setBusy(true);setError('');
    if(!offset)setPage(null);
    try {
      const query=new URLSearchParams({sort,free_only:String(free),limit:full?'20':'4',offset:String(offset)});
      if(distance)query.set('max_distance_km',distance);
      const value=await api(`/books/available?${query}`,{token,signal:controller.signal});
      if(!controller.signal.aborted)setPage(current=>({...value,items:offset?[...(current?.items||[]),...value.items]:value.items}));
    }catch(caught){if(!controller.signal.aborted)setError(caught.message);}
    finally{if(!controller.signal.aborted)setBusy(false);}
  },[token,sort,free,distance,full]);
  useEffect(()=>{load();return()=>request.current?.abort();},[load,user?.latitude,user?.longitude]);
  return <section className="content-section available-section" aria-label="Available near you">
    <div className="section-heading"><div><span className="eyebrow">Borrow from local readers</span><h2>Available near you</h2></div>{full?<a className="back-link" href="#/home">Back to Overview</a>:<a className="button button--ghost" href="#/home/available">View All</a>}</div>
    <p>{page?.has_location ? `Distances from ${user?.location_name || 'your saved location'}.` : 'Add a location in Profile to see distances. You can still browse available copies by fee.'} Your own copies and unavailable copies are excluded.</p>
    <div className="available-filters"><label>Sort copies<select aria-label="Sort available copies" value={sort} onChange={event=>setSort(event.target.value)}><option value="nearest">Nearest first</option><option value="fee">Lowest borrowing fee</option></select></label><label>Distance<select aria-label="Available copy distance" value={distance} onChange={event=>setDistance(event.target.value)}><option value="">Any distance</option><option value="5">Within 5 km</option><option value="10">Within 10 km</option><option value="25">Within 25 km</option></select></label><label className="free-filter"><input type="checkbox" checked={free} onChange={event=>setFree(event.target.checked)}/>Free to borrow</label></div>
    <Alert>{error}</Alert>{error&&<Button variant="ghost" onClick={()=>load()}>Retry available books</Button>}
    {busy&&<Spinner label="Finding available copies…"/>}
    {!busy&&!error&&page?.items.length===0&&<EmptyState title="No available copies found" text={distance?'Try any distance or turn off Free to borrow. Unknown distances cannot match a distance filter.':'Try changing your filters or check back as readers list more copies.'} action={<a href="#/profile" className="button button--ghost">Check location</a>}/>}
    <div className="available-grid" aria-busy={busy}>{!busy&&page?.items.map(copy=><article className="available-card" key={copy.copy_id}>
      <BookCover title={copy.title} coverUrl={copy.cover_url} compact/><div><span className="available-label">Available</span><h3>{copy.title}</h3><p>{copy.authors?.join(', ')||copy.author||'Author not listed'}</p><p>{copy.distance_km==null?'Distance unavailable':`${copy.distance_km} km away`}{copy.pickup_locality?` · ${copy.pickup_locality}`:''}</p><strong>{formatFee(copy.fee)}</strong><small>Up to {copy.lending_days} days</small><a className="button button--ghost" href={`#/books/${copy.book_id}`}>View & borrow</a></div>
    </article>)}</div>
    {full&&!busy&&page?.has_more&&<Button variant="ghost" onClick={()=>load(page.next_offset)}>Load more available copies</Button>}
  </section>;
}
