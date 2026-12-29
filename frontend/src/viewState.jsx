/* oxlint-disable react/only-export-components -- shared view-state provider and hooks */
import {createContext,useCallback,useContext,useLayoutEffect,useMemo,useState} from 'react';

const ViewContext=createContext(null);

export function ViewStateProvider({children}) {
  // Mounted with the authenticated token as key. No server responses or credentials are cached.
  const value=useMemo(()=>({views:new Map(),scroll:new Map()}),[]);
  return <ViewContext.Provider value={value}>{children}</ViewContext.Provider>;
}

export function useViewState(key,initial) {
  const context=useContext(ViewContext);
  const [value,setValue]=useState(()=>context?.views.has(key)?context.views.get(key):initial);
  const update=useCallback(next=>setValue(previous=>{
    const result=typeof next==='function'?next(previous):next;
    context?.views.set(key,result);return result;
  }),[context,key]);
  return [value,update];
}

export function useScrollRestoration(path) {
  const context=useContext(ViewContext);
  useLayoutEffect(()=>{
    const main=document.getElementById('main-content');
    main?.focus({preventScroll:true});
    const target=context?.scroll.get(path)||0;
    const previous=history.scrollRestoration;history.scrollRestoration='manual';
    let restoring=true,observer,timer,interval;
    const finish=()=>{restoring=false;observer?.disconnect();clearTimeout(timer);clearInterval(interval);};
    const attempt=()=>{if(document.documentElement.scrollHeight-innerHeight>=target){window.scrollTo(0,target);finish();}};
    const save=()=>{if(!restoring)context?.scroll.set(path,window.scrollY);};
    const interrupt=()=>{finish();save();};
    if(target){if(typeof ResizeObserver==='function'){observer=new ResizeObserver(attempt);observer.observe(main||document.body);}else interval=setInterval(attempt,100);timer=setTimeout(()=>{window.scrollTo(0,Math.min(target,document.documentElement.scrollHeight-innerHeight));finish();},8000);attempt();}
    else {window.scrollTo(0,0);finish();}
    window.addEventListener('scroll',save,{passive:true});
    window.addEventListener('wheel',interrupt,{passive:true});window.addEventListener('touchstart',interrupt,{passive:true});
    window.addEventListener('click',interrupt,true);window.addEventListener('keydown',interrupt,true);
    return()=>{observer?.disconnect();clearTimeout(timer);clearInterval(interval);window.removeEventListener('scroll',save);window.removeEventListener('wheel',interrupt);window.removeEventListener('touchstart',interrupt);window.removeEventListener('click',interrupt,true);window.removeEventListener('keydown',interrupt,true);history.scrollRestoration=previous;};
  },[context,path]);
}
