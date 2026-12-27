/* oxlint-disable react/set-state-in-effect -- effects manage media lifecycle */
/* oxlint-disable react/only-export-components -- audio conversion is also exercised by browser tests */
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api } from "./api";
import { Alert, Button } from "./components";

export const SPEECH_LANGUAGES = { 'en-IN':'English', 'hi-IN':'Hindi', 'bn-IN':'Bengali', 'kn-IN':'Kannada', 'ml-IN':'Malayalam', 'mr-IN':'Marathi', 'od-IN':'Odia', 'pa-IN':'Punjabi', 'ta-IN':'Tamil', 'te-IN':'Telugu', 'gu-IN':'Gujarati', 'as-IN':'Assamese', 'ur-IN':'Urdu', 'ne-IN':'Nepali', 'kok-IN':'Konkani', 'ks-IN':'Kashmiri', 'sd-IN':'Sindhi', 'sa-IN':'Sanskrit', 'sat-IN':'Santali', 'mni-IN':'Manipuri', 'brx-IN':'Bodo', 'mai-IN':'Maithili', 'doi-IN':'Dogri' };
const PLAYBACK_LANGUAGES = ['en-IN','hi-IN','bn-IN','gu-IN','kn-IN','mr-IN','pa-IN','ta-IN','te-IN','ml-IN','od-IN'];
const stopAudio = (except) => window.dispatchEvent(new CustomEvent('bookaround-stop-audio',{detail:except}));

let playbackLanguage = (() => { try { return localStorage.getItem('bookaround-audio-language') || 'en-IN'; } catch { return 'en-IN'; } })();
const languageSnapshot = () => PLAYBACK_LANGUAGES.includes(playbackLanguage) ? playbackLanguage : 'en-IN';
const subscribeLanguage = listener => { window.addEventListener('bookaround-audio-language',listener); return ()=>window.removeEventListener('bookaround-audio-language',listener); };
const usePlaybackLanguage = () => useSyncExternalStore(subscribeLanguage,languageSnapshot);

export function ReadingAudioPreference() {
  const language = usePlaybackLanguage();
  return <label className="audio-preference">Listen in<select aria-label="Playback language" value={language} onChange={event=>{
    stopAudio(); playbackLanguage=event.target.value;
    try { localStorage.setItem('bookaround-audio-language',playbackLanguage); } catch { /* Session preference still works. */ }
    window.dispatchEvent(new Event('bookaround-audio-language'));
  }}>{PLAYBACK_LANGUAGES.map(code=><option key={code} value={code}>{SPEECH_LANGUAGES[code]}</option>)}</select><small>Shared across replies and memories. Translated for audio when needed.</small></label>;
}

export function ReadingPlayback({ token, sourceKind, sourceId, text, autoPlay = false }) {
  const language = usePlaybackLanguage();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [url, setUrl] = useState('');
  const [playing, setPlaying] = useState(false);
  const audio = useRef(null);
  const generation = useRef(0);
  const busy = useRef(false);
  const autoStarted = useRef(false);
  const audioUrl = useRef('');
  const request = useRef(null);
  const owner = useRef(Symbol('reading-audio'));

  useEffect(() => {
    const element = audio.current;
    const stop = (event) => { if(event.detail===owner.current)return;generation.current++;request.current?.abort();busy.current=false;setLoading(false);if (audio.current) { audio.current.pause(); audio.current.currentTime = 0; } setPlaying(false); };
    window.addEventListener('bookaround-stop-audio', stop);
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- invalidate the latest request, while the DOM node is captured above
    return () => { generation.current++; request.current?.abort(); window.removeEventListener('bookaround-stop-audio',stop); element?.pause(); URL.revokeObjectURL(audioUrl.current); };
  }, []);
  useEffect(() => {
    generation.current++; request.current?.abort(); busy.current = false; setLoading(false); setPlaying(false); setUrl(''); setError('');
    if (audio.current) audio.current.pause();
    URL.revokeObjectURL(audioUrl.current); audioUrl.current = '';
  }, [text, language, sourceId, token]);

  const listen = async () => {
    if (busy.current || !language) return;
    stopAudio(owner.current);
    const id = generation.current;
    busy.current = true; setError('');
    try {
      let current = audioUrl.current;
      if (!current) {
        setLoading(true); request.current = new AbortController();
        const result = await api('/reading-voice/synthesize', { method:'POST', token, signal:request.current.signal, body:{source_kind:sourceKind, source_id:sourceId, language_code:language} });
        if (id !== generation.current) return;
        const bytes = Uint8Array.from(atob(result.audio), character => character.charCodeAt(0));
        current = URL.createObjectURL(new Blob([bytes],{type:result.content_type}));
        audioUrl.current = current; setUrl(current);
      }
      if (id !== generation.current) return;
      audio.current.src = current;
      await audio.current.play(); if(id===generation.current)setPlaying(true);else audio.current.pause();
    } catch (caught) { if (id === generation.current) setError(caught.name === 'NotAllowedError' ? 'Automatic playback was blocked. Select Listen or Replay to start audio.' : caught.message); }
    finally { if (id === generation.current) { busy.current = false; setLoading(false); } }
  };
  useEffect(() => {
    if (autoPlay && !autoStarted.current) {
      const timer=setTimeout(()=>{autoStarted.current=true;listen();},0);
      return ()=>clearTimeout(timer);
    }
    // Only the newly saved reply is eligible; never autoplay historical messages.
    // oxlint-disable-next-line react-hooks/exhaustive-deps
  }, [autoPlay]);

  return <div className="reading-playback">
    <div className="voice-controls">
      <Button type="button" variant="ghost" disabled={loading || !language} onClick={listen}>{loading ? 'Preparing audio…' : url ? 'Replay' : 'Listen'}</Button>
      {url && <><Button type="button" variant="ghost" onClick={async()=>{try { if(playing){audio.current.pause();setPlaying(false);}else{stopAudio(owner.current);await audio.current.play();setPlaying(true);} }catch{setError('Playback could not start. Try Listen again.');}}}>{playing ? 'Pause' : 'Resume'}</Button><Button type="button" variant="ghost" onClick={()=>stopAudio()}>Stop audio</Button></>}
    </div><audio ref={audio} preload="none" onEnded={()=>setPlaying(false)} onError={()=>{setPlaying(false);setError('Audio playback failed. Text is still available.');}} />
    <Alert>{error}</Alert>
  </div>;
}

// Decode the browser's WebM/MP4 recording locally, then send verifiable PCM WAV.
export async function recordingWav(blob) {
  const Context = window.AudioContext || window.webkitAudioContext;
  const context = new Context();
  try {
    const decoded = await context.decodeAudioData(await blob.arrayBuffer());
    if (!decoded.duration || decoded.duration > 30) throw new Error('Recording must be 30 seconds or shorter. Please retry.');
    const frames = Math.floor(decoded.duration * 16000);
    const buffer = new ArrayBuffer(44 + frames * 2); const view = new DataView(buffer);
    const string = (offset, value) => [...value].forEach((character,index)=>view.setUint8(offset+index,character.charCodeAt(0)));
    string(0,'RIFF');view.setUint32(4,36+frames*2,true);string(8,'WAVE');string(12,'fmt ');view.setUint32(16,16,true);view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,16000,true);view.setUint32(28,32000,true);view.setUint16(32,2,true);view.setUint16(34,16,true);string(36,'data');view.setUint32(40,frames*2,true);
    const channels = Array.from({length:decoded.numberOfChannels},(_,index)=>decoded.getChannelData(index));
    for(let i=0;i<frames;i++) {
      const position=i*decoded.sampleRate/16000;const low=Math.floor(position);const fraction=position-low;
      const sample=channels.reduce((sum,channel)=>sum+(channel[low]||0)*(1-fraction)+(channel[Math.min(low+1,channel.length-1)]||0)*fraction,0)/channels.length;
      view.setInt16(44+i*2,Math.round(Math.max(-1,Math.min(1,sample))*32767),true);
    }
    return new Blob([buffer],{type:'audio/wav'});
  } finally { await context.close(); }
}

export function ReadingRecorder({ token, bookId, memoryId, disabled, onTranscript }) {
  const [language,setLanguage] = useState('en-IN');
  const [phase,setPhase] = useState('idle');
  const [seconds,setSeconds] = useState(0);
  const [error,setError] = useState('');
  const [preview,setPreview] = useState('');
  const [canRetry,setCanRetry] = useState(false);
  const recorder = useRef(null); const stream = useRef(null); const timer = useRef(null);
  const attempt = useRef(0); const wav = useRef(null); const request = useRef(null); const started = useRef(0);
  const supported = !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && (window.AudioContext || window.webkitAudioContext));
  const cleanup = () => { clearInterval(timer.current); stream.current?.getTracks().forEach(track=>track.stop()); stream.current=null; };
  const cancel = () => { attempt.current++; request.current?.abort(); if(recorder.current?.state==='recording')recorder.current.stop(); cleanup();wav.current=null;setCanRetry(false);setPhase('idle');setError('');setPreview(''); };
  useEffect(()=>()=>{attempt.current++;request.current?.abort();if(recorder.current?.state==='recording')recorder.current.stop();cleanup();wav.current=null;},[]);

  const transcribe = async (blob, id, code) => {
    setPhase('processing'); request.current=new AbortController();
    try {
      const body=new FormData();body.append('file',blob,'recording.wav');body.append('book_id',String(bookId));body.append('language_code',code);
      if(memoryId)body.append('memory_id',String(memoryId));
      const result=await api('/reading-voice/transcribe',{method:'POST',token,body,signal:request.current.signal});
      if(id!==attempt.current)return;
      setPreview(result.transcript);wav.current=null;setCanRetry(false);setPhase('review');
    }catch(caught){if(id===attempt.current){setError(caught.message);setPhase('error');}}
  };
  const start = async () => {
    if (!['idle','error','review'].includes(phase) || disabled) return;
    const id=++attempt.current;setError('');setPreview('');wav.current=null;setCanRetry(false);setPhase('permission');stopAudio();
    try {
      const media=await navigator.mediaDevices.getUserMedia({audio:true});
      if(id!==attempt.current){media.getTracks().forEach(track=>track.stop());return;}
      stream.current=media;
      const mime=['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(type=>MediaRecorder.isTypeSupported(type));
      recorder.current=new MediaRecorder(media,mime ? {mimeType:mime} : undefined);
      const chunks=[];
      recorder.current.ondataavailable=event=>{if(event.data.size)chunks.push(event.data);};
      recorder.current.onerror=()=>{if(id===attempt.current){recorder.current.onstop=null;cleanup();setError('Recording failed. Please retry, or type your message.');setPhase('error');}};
      recorder.current.onstop=async()=>{
        cleanup();if(id!==attempt.current)return;setPhase('processing');
        try {
          const blob=new Blob(chunks,{type:recorder.current.mimeType});
          if(blob.size>5*1024*1024)throw new Error('Recording is too large. Try a shorter message.');
          const converted=await recordingWav(blob);if(id!==attempt.current)return;
          wav.current={blob:converted,language};setCanRetry(true);await transcribe(converted,id,language);
        }catch(caught){if(id===attempt.current){setError(caught.message || 'This browser could not decode the recording. Please use text.');setPhase('error');}}
      };
      recorder.current.start();started.current=Date.now();setSeconds(0);setPhase('recording');
      timer.current=setInterval(()=>{const value=(Date.now()-started.current)/1000;setSeconds(Math.floor(value));if(value>=29 && recorder.current?.state==='recording'){clearInterval(timer.current);recorder.current.stop();}},200);
    }catch(caught){if(id===attempt.current){cleanup();setPhase('error');setError(caught.name==='NotAllowedError' ? 'Microphone permission was denied. Allow microphone access in browser settings, or keep typing.' : 'Microphone unavailable. Use HTTPS or localhost and a supported browser, or keep typing.');}}
  };

  if(!supported)return <p className="voice-hint">Voice recording is unavailable in this browser. You can still type your message.</p>;
  return <section className="reading-recorder" aria-label="Voice message"><div className="voice-controls"><label>Speak in<select aria-label="Recording language" value={language} disabled={!['idle','error','review'].includes(phase) || disabled} onChange={event=>setLanguage(event.target.value)}><option value="unknown">Detect language</option>{Object.entries(SPEECH_LANGUAGES).map(([code,name])=><option key={code} value={code}>{name}</option>)}</select></label>
    {['idle','error','review'].includes(phase) && <Button type="button" variant="ghost" disabled={disabled} onClick={start}>{phase==='idle' ? 'Record message' : 'Record again'}</Button>}
    {phase==='recording' && <><span role="status">Recording {seconds}s / 29s</span><Button type="button" onClick={()=>{clearInterval(timer.current);if(recorder.current?.state==='recording')recorder.current.stop();}}>Stop recording</Button></>}
    {phase==='permission' && <span role="status">Waiting for microphone permission…</span>}{phase==='processing' && <span role="status">Transcribing…</span>}
    {phase!=='idle' && <Button type="button" variant="ghost" onClick={cancel}>Cancel recording</Button>}
    {phase==='error' && canRetry && <Button type="button" disabled={disabled} onClick={()=>{setError('');transcribe(wav.current.blob,attempt.current,wav.current.language);}}>Retry transcription</Button>}
  </div><small className="voice-hint">Up to 29 seconds. Recording is sent to Sarvam only after stopping, is not saved by bookaround, and is never sent as a chat message automatically.</small><Alert>{error}</Alert>
    {phase==='review' && <div className="transcription-review"><label>Review and edit transcription<textarea aria-label="Edit transcription" dir="auto" rows="3" value={preview} onChange={event=>setPreview(event.target.value)} /></label><small>{preview.length}/2000 · Review recognition, language and names before sending.</small><Button type="button" variant="ghost" disabled={disabled || !preview.trim() || preview.length>2000} onClick={()=>{if(onTranscript(preview.trim())!==false){setPreview('');setPhase('idle');}}}>Use transcription</Button></div>}
  </section>;
}
