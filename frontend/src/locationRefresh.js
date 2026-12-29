import { api } from './api';

export const automaticLocationKey = userId => `bookaround-auto-location:${userId}`;

export function saveLocationMode(userId,automatic) {
  localStorage.setItem(automaticLocationKey(userId),String(!!automatic));
  window.dispatchEvent(new Event('bookaround-location-mode-changed'));
}

export async function refreshAutomaticLocation(token,userId,signal,onUpdated) {
  const enabled=()=>!signal.aborted&&localStorage.getItem(automaticLocationKey(userId))==='true';
  // Permission queries never prompt. Unsupported/denied/prompt states retain saved location.
  if(!enabled()||!navigator.permissions?.query||!navigator.geolocation)return;
  try {
    const permission=await navigator.permissions.query({name:'geolocation'});
    if(permission.state!=='granted'||!enabled())return;
    const position=await new Promise((resolve,reject)=>navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:false,timeout:8000,maximumAge:300000}));
    if(!enabled())return;
    const location=await api(`/locations/reverse?latitude=${encodeURIComponent(position.coords.latitude)}&longitude=${encodeURIComponent(position.coords.longitude)}`,{signal});
    if(!enabled())return;
    const updated=await api('/users/me/location',{method:'PUT',token,body:location,signal});
    if(enabled())onUpdated(updated);
  }catch{/* Timeout, permission, network and reverse-geocoding failures retain the saved location. */}
}
