/* oxlint-disable react/set-state-in-effect -- effects intentionally initiate remote resource loading */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api";
import { submitOnEnter } from "./forms";
import heroArt from "./assets/hero.png";
import ReadingCompanion from "./ReadingCompanion";
import ReadingMemories from "./ReadingMemories";
import AvailableBooks from './CatalogueBrowse';
import { automaticLocationKey, refreshAutomaticLocation, saveLocationMode } from './locationRefresh';
import { ViewStateProvider, useScrollRestoration, useViewState } from './viewState';
import { changeProgressMode, progressDraft, progressPercent } from './shelfProgress';
import ShelfQuickAction, { ShelfActionsProvider } from './ShelfActions';
import {authErrors} from './authValidation';
import { BookReviews, CommunityHub, PublicReader, ReaderSettings, ShelfVisibility } from './CommunitySocial';
import {
  Alert, BookCover, Button, EmptyState, Icon, ModalBackdrop, PageHeader, Spinner,
  StatusPill, formatDate, formatFee,
} from "./components";
import "./App.css";

const TOKEN_KEY = "bookaround_access_token";
const localDate = (value) => `${value.getFullYear()}-${String(value.getMonth() + 1).padStart(2, "0")}-${String(value.getDate()).padStart(2, "0")}`;
const today = () => localDate(new Date());
const nextDay = (value) => { const date = new Date(`${value}T12:00:00`); date.setDate(date.getDate() + 1); return localDate(date); };
const futureDate = (days) => {
  const value = new Date();
  value.setDate(value.getDate() + days);
  return localDate(value);
};

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve();
  const existing = document.querySelector('script[data-bookaround-razorpay]');
  if (existing) {
    return new Promise((resolve, reject) => {
      existing.addEventListener("load", resolve, { once: true });
      existing.addEventListener("error", () => reject(new Error("Unable to load Razorpay Checkout.")), { once: true });
    });
  }
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.dataset.bookaroundRazorpay = "true";
    script.onload = resolve;
    script.onerror = () => { script.remove(); reject(new Error("Unable to load Razorpay Checkout. Please retry.")); };
    document.head.appendChild(script);
  });
}

function pathFromHash() {
  const raw = window.location.hash.replace(/^#/, "") || "/home";
  const [pathname, query] = raw.split("?");
  const clean = pathname.replace(/\/+$/, "") || "/home";
  let path = clean;
  if (clean === "/library") path = "/borrow-lend";
  else if (clean === "/memories") path = "/bookshelf/memories";
  else if (clean.startsWith("/community/books/")) path = clean.replace("/community/books/", "/bookshelf/books/");
  else if (clean.startsWith("/readers/")) path = `/community${clean}`;
  return path + (query ? `?${query}` : "");
}

function go(path) {
  window.location.hash = path;
}

function useRoute() {
  const [path, setPath] = useState(pathFromHash);
  useEffect(() => {
    const update = () => {
      const next = pathFromHash();
      if (window.location.hash !== `#${next}`) window.history.replaceState(null, "", `#${next}`);
      setPath(next);
    };
    update();
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return path;
}

function LocationPicker({ value, onChange, required=true }) {
  const [query, setQuery] = useState(value?.name || "");
  const [results, setResults] = useState([]);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(false);
  const requestId = useRef(0);

  useEffect(() => {
    const trimmed = query.trim();
    const id = ++requestId.current;
    if (value?.name === trimmed || trimmed.length < 3) {
      setResults([]); setLoading(false);
      return undefined;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setLoading(true);
      setStatus("");
      try {
        const matches = await api(`/locations/search?q=${encodeURIComponent(trimmed)}`, { signal: controller.signal });
        if (id !== requestId.current) return;
        setResults(matches);
        if (matches.length === 0) setStatus("No locations found. Try a nearby locality, city or PIN code.");
      } catch (error) {
        if (id === requestId.current) setStatus(error.message);
      } finally {
        if (id === requestId.current) setLoading(false);
      }
    }, 400);
    return () => { clearTimeout(timer); controller.abort(); requestId.current = id + 1; };
  }, [query, value?.name]);

  const choose = (location, automatic = false) => {
    setQuery(location.name);
    setResults([]);
    setStatus("Location selected. Coordinates are stored privately for distance calculations.");
    onChange({...location,automatic});
  };

  const locate = () => {
    if (!navigator.geolocation) {
      setStatus("Current location is not supported by this browser. Search for your locality instead.");
      return;
    }
    setLoading(true);
    setResults([]);
    setStatus("Finding your current location…");
    navigator.geolocation.getCurrentPosition(async ({ coords }) => {
      try {
        const location = await api(`/locations/reverse?latitude=${encodeURIComponent(coords.latitude)}&longitude=${encodeURIComponent(coords.longitude)}`);
        choose(location,true);
      } catch (error) {
        setStatus(error.message);
      } finally {
        setLoading(false);
      }
    }, (error) => {
      setLoading(false);
      setStatus(error.code === 1
        ? "Location permission was denied. Search for your locality, city or PIN code instead."
        : "Your current location is unavailable. Search for it instead.");
    }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
  };

  return <div className="location-picker">
    <label>Locality, city or PIN code
      <div className="location-search"><input required={required} value={query} onChange={(event) => { setQuery(event.target.value); onChange(null); }} placeholder="Start typing, for example Indiranagar" autoComplete="off" />{loading && <span className="spinner spinner--small" />}</div>
    </label>
    {results.length > 0 && <div className="location-results" aria-label="Location suggestions">{results.map((location) => <button type="button" key={`${location.latitude}-${location.longitude}`} onClick={() => choose(location)}><Icon name="pin" size={16} /><span>{location.name}</span></button>)}</div>}
    <button type="button" className="text-button" onClick={locate} disabled={loading}><Icon name="pin" size={16} /> Use my current location</button>
    <small>Choosing current location enables one automatic refresh on future app opens when permission is already granted. Choosing a search result keeps that location fixed.</small>
    {status && <small role="status">{status}</small>}
    <small className="location-attribution">Location data © OpenStreetMap contributors, powered by <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Geoapify</a>.</small>
  </div>;
}

function AuthField({label,field,error,hint,...props}) {
  return <label htmlFor={`auth-${field}`}>{label}<input id={`auth-${field}`} aria-invalid={!!error} aria-describedby={[hint?`${field}-help`:'',error?`${field}-error`:''].filter(Boolean).join(' ')||undefined} {...props}/>{hint&&<small id={`${field}-help`}>{hint}</small>}{error&&<small className="field-error" id={`${field}-error`} role="alert">{error}</small>}</label>;
}

function AuthPage({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors,setFieldErrors]=useState({});
  const [form, setForm] = useState({
    name: "", username: "", email: "", password: "", location: null,
  });

  const update = (field) => (event) => {setForm((current) => ({ ...current, [field]: event.target.value }));setFieldErrors(current=>({...current,[field]:''}));};

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    const errors=authErrors(form,mode);setFieldErrors(errors);
    if(Object.keys(errors).length){document.getElementById(`auth-${Object.keys(errors)[0]}`)?.focus();return;}
    setBusy(true);
    setError("");
    try {
      if (mode === "register") {
        await api("/users", {
          method: "POST",
          body: {
            name: form.name.trim(), username: form.username.trim(),
            email: form.email.trim(), password: form.password,
            latitude: form.location?.latitude??null, longitude: form.location?.longitude??null,
            location_name: form.location?.name??null,
          },
        });
      }
      const session = await api("/auth/login", {
        method: "POST",
        body: { email: form.email.trim(), password: form.password },
      });
      localStorage.setItem(TOKEN_KEY, session.access_token);
      const user = await api("/auth/me", { token: session.access_token });
      if(mode==='register')saveLocationMode(user.user_id,!!form.location?.automatic);
      onAuthenticated(session.access_token, user);
    } catch (caught) {
      setFieldErrors(caught.fields||{});
      setError(caught.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="auth-page">
      <section className="auth-story">
        <a className="brand brand--light" href="#/home"><span className="brand__mark">b</span>bookaround</a>
        <div className="auth-story__content">
          <span className="eyebrow eyebrow--light">Your neighbourhood bookshelf</span>
          <h1>Good books deserve<br />more than one reader.</h1>
          <p>List books you love, borrow from readers nearby, and keep every story in motion.</p>
          <div className="auth-proof"><span>01</span><p>Find a nearby copy</p><span>02</span><p>Agree on the dates</p><span>03</span><p>Read, return, repeat</p></div>
        </div>
        <img src={heroArt} alt="" className="auth-story__art" />
      </section>
      <section className="auth-panel">
        <div className="auth-card">
          <div className="auth-tabs" role="tablist">
            <button role="tab" aria-selected={mode === "login"} disabled={busy} className={mode === "login" ? "is-active" : ""} onClick={() => { setMode("login"); setError("");setFieldErrors({}); }}>Sign in</button>
            <button role="tab" aria-selected={mode === "register"} disabled={busy} className={mode === "register" ? "is-active" : ""} onClick={() => { setMode("register"); setError("");setFieldErrors({}); }}>Create account</button>
          </div>
          <h2>{mode === "login" ? "Welcome back" : "Join bookaround"}</h2>
          <p>{mode === "login" ? "Continue your reading journey." : "Create your reader profile in a minute."}</p>
          <Alert>{error}</Alert>
          <form className="form-stack" onSubmit={submit} noValidate>
            {mode === "register" && <>
              <AuthField label="Full name" field="name" error={fieldErrors.name} hint="Required, up to 100 characters." required maxLength="200" autoComplete="name" value={form.name} onChange={update("name")} placeholder="Ananya Rao"/>
              <AuthField label="Username" field="username" error={fieldErrors.username} hint="3–30 lowercase letters, numbers or underscores." required minLength="3" maxLength="30" pattern="[a-z0-9_]+" autoComplete="username" value={form.username} onChange={update("username")} placeholder="ananya_reads"/>
            </>}
            <AuthField label="Email address" field="email" error={fieldErrors.email} hint={mode==='register'?'A valid email address, used to sign in.':null} required type="email" value={form.email} onChange={update("email")} placeholder="you@example.com" autoComplete="email"/>
            <AuthField label="Password" field="password" error={fieldErrors.password} hint={mode==='register'?'8–128 characters. Spaces and Unicode are allowed.':null} required type="password" minLength={mode==='register'?8:1} maxLength="256" value={form.password} onChange={update("password")} placeholder={mode==='register'?'Choose a private password':'Your account password'} autoComplete={mode==='register'?'new-password':'current-password'}/>
            {mode === "register" && <fieldset className="location-fields">
              <legend>Location for nearby books (optional)</legend>
              <LocationPicker required={false} value={form.location} onChange={(location) => setForm((current) => ({ ...current, location }))} />
            </fieldset>}
            <Button type="submit" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Sign in to bookaround" : "Create my account"}</Button>
          </form>
        </div>
      </section>
    </main>
  );
}

const navItems = [
  ["/home", "home", "Home"], ["/discover", "search", "Discover"],
  ["/bookshelf", "book", "My Bookshelf"], ["/community", "users", "Community"],
  ["/borrow-lend", "book", "Borrow & Lend"],
  ["/profile", "user", "Profile"],
];

function AppShell({ path: currentPath, user, onLogout, children }) {
  const path = currentPath.split("?")[0];
  const isActive = href => path === href || path.startsWith(`${href}/`);
  useScrollRestoration(currentPath);
  return (
    <div className="app-shell"><a className="skip-link" href="#main-content" onClick={(event) => { event.preventDefault(); document.getElementById("main-content")?.focus(); }}>Skip to content</a>
      <aside className="sidebar">
        <a className="brand" href="#/home"><span className="brand__mark">b</span>bookaround</a>
        <nav aria-label="Main navigation">{navItems.map(([href, icon, label]) => (
          <a key={href} href={`#${href}`} aria-current={isActive(href) ? "page" : undefined} className={isActive(href) ? "is-active" : ""}><Icon name={icon} />{label}</a>
        ))}</nav>
        <a className={`sidebar__lend${path === "/lend" ? " is-active" : ""}`} aria-current={path === "/lend" ? "page" : undefined} href="#/lend"><Icon name="plus" /> List a book</a>
        <div className="sidebar__profile">
          <span className="avatar">{user.name.slice(0, 1).toUpperCase()}</span>
          <span><strong>{user.name}</strong><small>@{user.username}</small></span>
          <button onClick={onLogout} title="Sign out">↗</button>
        </div>
      </aside>
      <div className="mobile-bar"><a className="brand" href="#/home"><span className="brand__mark">b</span>bookaround</a><a className={`mobile-lend${path === "/lend" ? " is-active" : ""}`} aria-current={path === "/lend" ? "page" : undefined} href="#/lend"><Icon name="plus" /> List a book</a></div>
      <main className="app-content" id="main-content" tabIndex="-1">{children}</main>
      <nav className="mobile-nav" aria-label="Mobile navigation">{navItems.map(([href, icon, label]) => (
        <a key={href} href={`#${href}`} aria-current={isActive(href) ? "page" : undefined} className={isActive(href) ? "is-active" : ""}><Icon name={icon} size={19} /><span>{label}</span></a>
      ))}</nav>
    </div>
  );
}

const MAX_RECORDING_MS = 30_000;
const MAX_AUDIO_BYTES = 5 * 1024 * 1024;

function VoiceSearch({ token, onTranscript }) {
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const recorderRef = useRef(null);
  const streamRef = useRef(null);
  const chunksRef = useRef([]);
  const timerRef = useRef(null);
  const recordingAttempt = useRef(0);
  const requestingMic = useRef(false);
  const [permissionPending, setPermissionPending] = useState(false);
  const uploadRequest = useRef(null);

  const releaseMicrophone = () => {
    if (timerRef.current) window.clearTimeout(timerRef.current);
    timerRef.current = null;
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  };

  const uploadRecording = async (blob, mimeType) => {
    const attempt = recordingAttempt.current;
    if (!blob.size) {
      setMessage({ type: "error", text: "No audio was captured. Please try again." });
      return;
    }
    if (blob.size > MAX_AUDIO_BYTES) {
      setMessage({ type: "error", text: "The recording is too large. Keep it under 30 seconds." });
      return;
    }

    setTranscribing(true);
    setMessage({ type: "", text: "" });
    try {
      const extension = mimeType.includes("ogg") ? "ogg" : mimeType.includes("mp4") ? "m4a" : "webm";
      const form = new FormData();
      form.append("file", blob, `voice-search.${extension}`);
      form.append("language_code", "en-IN");
      uploadRequest.current = new AbortController();
      const result = await api("/voice/transcribe", { method: "POST", token, body: form, signal: uploadRequest.current.signal });
      if (attempt !== recordingAttempt.current) return;
      const transcript = result.transcript?.trim();
      if (!transcript) throw new Error("No speech was detected. Please try again.");
      await onTranscript(transcript);
      setMessage({ type: "success", text: `Searching for “${transcript}”` });
    } catch (caught) {
      if (attempt === recordingAttempt.current) setMessage({ type: "error", text: caught.message });
    } finally {
      if (attempt === recordingAttempt.current) setTranscribing(false);
    }
  };

  const stopRecording = () => {
    const recorder = recorderRef.current;
    if (recorder?.state === "recording") recorder.stop();
  };

  const startRecording = async () => {
    if (requestingMic.current || recorderRef.current || transcribing) return;
    const attempt = ++recordingAttempt.current;
    setMessage({ type: "", text: "" });
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      setMessage({ type: "error", text: "Voice search is not supported in this browser." });
      return;
    }

    requestingMic.current = true; setPermissionPending(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (attempt !== recordingAttempt.current) { stream.getTracks().forEach(track => track.stop()); return; }
      streamRef.current = stream;
      const preferredType = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"]
        .find((type) => MediaRecorder.isTypeSupported(type));
      const recorder = new MediaRecorder(stream, preferredType ? { mimeType: preferredType } : undefined);
      recorderRef.current = recorder;
      chunksRef.current = [];
      recorder.ondataavailable = ({ data }) => { if (data.size) chunksRef.current.push(data); };
      recorder.onerror = () => { recorder.onstop = null; releaseMicrophone(); recorderRef.current = null; setRecording(false); setMessage({ type: "error", text: "Recording failed. Please try again." }); };
      recorder.onstop = () => {
        const mimeType = recorder.mimeType || preferredType || "audio/webm";
        const blob = new Blob(chunksRef.current, { type: mimeType });
        chunksRef.current = [];
        recorderRef.current = null;
        setRecording(false);
        releaseMicrophone();
        uploadRecording(blob, mimeType);
      };
      recorder.start(250);
      setRecording(true);
      timerRef.current = window.setTimeout(stopRecording, MAX_RECORDING_MS);
    } catch (caught) {
      if (attempt !== recordingAttempt.current) return;
      releaseMicrophone();
      const denied = caught?.name === "NotAllowedError" || caught?.name === "SecurityError";
      setMessage({
        type: "error",
        text: denied ? "Microphone permission was denied. Allow access and try again." : "Unable to start the microphone.",
      });
    } finally { requestingMic.current = false; if (attempt === recordingAttempt.current) setPermissionPending(false); }
  };

  useEffect(() => () => {
    recordingAttempt.current++; uploadRequest.current?.abort();
    const recorder = recorderRef.current;
    if (recorder) {
      recorder.onstop = null;
      if (recorder.state === "recording") recorder.stop();
    }
    releaseMicrophone();
  }, []);

  return <div className="voice-search">
    <button
      type="button"
      className={`mic-button ${recording ? "is-recording" : ""}`}
      onClick={recording ? stopRecording : startRecording}
      disabled={transcribing || permissionPending}
      aria-label={recording ? "Stop voice recording" : "Start voice search"}
      title={recording ? "Stop recording" : "Search by voice in English"}
    >
      {transcribing ? <span className="spinner spinner--small" /> : <Icon name="mic" size={18} />}
      <span className="sr-only">{transcribing ? "Transcribing" : recording ? "Stop" : "English voice search"}</span>
    </button>
    {recording && <span className="recording-status" role="status">Listening… up to 30 seconds</span>}
    {message.text && <span className={`voice-message voice-message--${message.type}`} role={message.type === "error" ? "alert" : "status"}>{message.text}</span>}
  </div>;
}

function HomePage({ token, user }) {
  const [books, setBooks] = useState([]);
  const [search, setSearch] = useViewState('home-search',"");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [offset, setOffset] = useState(0);
  const [activeSearch, setActiveSearch] = useViewState('home-submitted-search',"");
  const [visibleCount,setVisibleCount]=useViewState('home-visible-count',24);
  const restore=useRef({term:activeSearch,count:visibleCount});
  const [loadingTerm, setLoadingTerm] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const requestRef = useRef({ id: 0, controller: null, term: null });
  const pageSize = 24;
  const [selectionSeed]=useState(()=>{
    const key=`bookaround-catalogue-seed:${user?.user_id||'reader'}`;
    let seed=sessionStorage.getItem(key);
    if(!seed||!seed.startsWith(today())){seed=`${today()}-${crypto.randomUUID()}`;sessionStorage.setItem(key,seed);}
    return seed;
  });

  const loadBooks = useCallback(async (term = "", nextOffset = 0, count = pageSize) => {
    if (requestRef.current.controller && requestRef.current.term === term) return;
    requestRef.current.controller?.abort();
    const id = requestRef.current.id + 1;
    const controller = new AbortController();
    requestRef.current = { id, controller, term };
    setLoading(true); setLoadingTerm(term); setError("");
    const query = new URLSearchParams({ limit: String(count), offset: String(nextOffset) });
    if (term) query.set("search", term);
    else query.set('selection_seed',selectionSeed);
    try {
      const page = await api(`/books?${query}`, { token, signal: controller.signal });
      if (id !== requestRef.current.id) return;
      setBooks((current) => nextOffset ? [...current, ...page] : page);
      setOffset(nextOffset+page.length);setVisibleCount(nextOffset+page.length); setActiveSearch(term); setHasMore(page.length === count);
    } catch (caught) { if (id === requestRef.current.id && caught.name !== "AbortError") setError(caught.message); }
    finally { if (id === requestRef.current.id) { setLoading(false); requestRef.current.controller = null; } }
  }, [token,selectionSeed,setActiveSearch,setVisibleCount]);

  useEffect(() => { loadBooks(restore.current.term,0,Math.max(24,Math.min(100,restore.current.count))); return () => { requestRef.current.id++; requestRef.current.controller?.abort(); requestRef.current.controller = null; }; }, [loadBooks]);

  return <>
    <section className="hero">
      <div><span className="eyebrow eyebrow--light">Read locally · Share freely</span><h1>Your next great read<br />is closer than you think.</h1><p>Browse books shared by readers around you and borrow them directly.</p></div>
      <img src={heroArt} alt="Stacked bookaround books" />
    </section>
    <AvailableBooks token={token} user={user}/>
    <section className="content-section">
      <div className="section-heading"><div><span className="eyebrow">The community shelf</span><h2>Explore all books</h2></div>
        <div className="catalog-search">
          <form className="search-box" onSubmit={(event) => { event.preventDefault(); loadBooks(search.trim()); }}><Icon name="search" /><input aria-label="Search catalogue" maxLength="500" value={search} onKeyDown={event=>{if(event.key==='Enter'&&(event.repeat||event.nativeEvent.isComposing))event.preventDefault();}} onChange={(event) => setSearch(event.target.value)} placeholder="Title, author, subject or ISBN" /><VoiceSearch token={token} onTranscript={async (transcript) => { setSearch(transcript); await loadBooks(transcript); }} /><button disabled={loading && loadingTerm === search.trim()}>Search</button></form>
        </div>
      </div>
      <div className="catalog-status"><Alert>{error}</Alert>
      {loading && <Spinner label="Opening the shelves…" />}</div>
      {!loading && !error && books.length === 0 ? <EmptyState title="No books found" text="Try another title, author, subject or ISBN." /> :
        <div className="book-grid">{books.map((book) => <article className="catalog-card" key={book.book_id}>
          <BookCover title={book.title} coverUrl={book.cover_url} />
          <div className="catalog-card__body"><small>{book.publication_year || "Year unavailable"} · {book.metadata_source === "OPEN_LIBRARY" ? "Open Library" : "Community added"}</small><h3>{book.title}</h3><p>{book.author || "Author not listed"}</p><p>{book.available_copy_count ? `${book.available_copy_count} local ${book.available_copy_count === 1 ? "copy" : "copies"}` : "Catalogue only — no local copy yet"}</p><ShelfQuickAction token={token} bookId={book.book_id} /><button className="card-link" onClick={() => go(`/books/${book.book_id}`)}>View book <Icon name="arrow" size={16} /></button></div>
        </article>)}</div>}
      {!loading && hasMore && <div className="catalog-load-more"><Button variant="ghost" onClick={() => loadBooks(activeSearch, offset)}>Load more books</Button></div>}
    </section>
  </>;
}

function BookDetailsPage({ token, bookId }) {
  const [book, setBook] = useState(null);
  const [copies, setCopies] = useState([]);
  const [copyError,setCopyError]=useState('');
  const [filters, setFilters] = useViewState(`book-filters:${bookId}`,{ distance: "", fee: "" });
  const [request, setRequest] = useState({ copyId: null, start: today(), end: futureDate(7) });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const loadRequest = useRef(null);
  const cachedBook = useRef(null);
  const [message, setMessage] = useState({ type: "", text: "" });

  const load = useCallback(async () => {
    loadRequest.current?.abort();
    const controller = new AbortController(); loadRequest.current = controller;
    setLoading(true); setCopyError(''); setMessage({ type: "", text: "" });
    const query = new URLSearchParams();
    if (filters.distance) query.set("max_distance_km", filters.distance);
    if (filters.fee) query.set("max_fee", filters.fee);
    try {
      const [bookResult, copyResult] = await Promise.allSettled([
        cachedBook.current ? Promise.resolve(cachedBook.current) : api(`/books/${bookId}`, { token, signal: controller.signal }),
        api(`/books/${bookId}/copies${query.size ? `?${query}` : ""}`, { token, signal: controller.signal }),
      ]);
      if (controller.signal.aborted) return;
      if(bookResult.status==='rejected')throw bookResult.reason;
      cachedBook.current = bookResult.value;
      setBook(bookResult.value);
      if(copyResult.status==='fulfilled')setCopies(copyResult.value);
      else {setCopies([]);setCopyError(copyResult.reason.message);}
    } catch (caught) { if (!controller.signal.aborted) setMessage({ type: "error", text: caught.message }); }
    finally { if (!controller.signal.aborted) setLoading(false); }
  }, [bookId, filters.distance, filters.fee, token]);

  useEffect(() => { load(); return () => loadRequest.current?.abort(); }, [load]);

  const sendRequest = async (event) => {
    event.preventDefault(); if (busy) return; setBusy(true); setMessage({ type: "", text: "" });
    try {
      const loan = await api("/borrows", { method: "POST", token, body: { copy_id: request.copyId, start_date: request.start, end_date: request.end } });
      setRequest((current) => ({ ...current, copyId: null }));
      setMessage({ type: "success", text: `Request #${loan.loan_id} sent. Track it in Borrow & Lend.` });
    } catch (caught) { setMessage({ type: "error", text: caught.message }); }
    finally { setBusy(false); }
  };

  if (loading && !book) return <div className="content-section"><Spinner label="Finding nearby copies…" /></div>;
  return <section className="content-section">
    <button className="back-link" onClick={() => go("/home")}>← Back to the shelf</button>
    <Alert type={message.type}>{message.text}</Alert>
    {book && <div className="book-detail-head"><BookCover title={book.title} coverUrl={book.cover_url} /><div><span className="eyebrow">Book details</span><h1>{book.title}</h1><p className="book-detail-head__author">by {book.authors?.join(", ") || book.author || "Unknown author"}</p><div className="meta-row">{(book.isbn_13 || book.isbn_10 || book.isbn) && <span>ISBN {book.isbn_13 || book.isbn_10 || book.isbn}</span>}{book.publication_year && <span>{book.publication_year}</span>}{book.languages?.length > 0 && <span>{book.languages.join(", ").toUpperCase()}</span>}</div>{book.description && <p className="book-description">{book.description}</p>}{book.subjects?.length > 0 && <div className="subject-list">{book.subjects.slice(0, 8).map((subject) => <span key={subject}>{subject}</span>)}</div>}<ShelfQuickAction token={token} bookId={book.book_id} /></div></div>}
    <div className="section-heading copies-heading"><div><span className="eyebrow">Near you</span><h2>Available copies</h2></div><div className="compact-filters"><label>Within<select value={filters.distance} onChange={(event) => setFilters((f) => ({ ...f, distance: event.target.value }))}><option value="">Any distance</option><option value="2">2 km</option><option value="5">5 km</option><option value="10">10 km</option></select></label><label>Fee<select value={filters.fee} onChange={(event) => setFilters((f) => ({ ...f, fee: event.target.value }))}><option value="">Any fee</option><option value="0">Free only</option><option value="50">Up to ₹50</option><option value="100">Up to ₹100</option></select></label></div></div>
    {!loading && copyError ? <EmptyState icon="pin" title="Nearby copies unavailable" text={`${copyError}. Book details, shelf actions and reviews are still available.`} action={<a className="button button--ghost" href="#/profile">Check location settings</a>} /> : !loading && copies.length === 0 ? <EmptyState icon="pin" title="No available copies nearby" text="Try widening your filters or check back later." /> : <div className="copy-list">{copies.map((copy) => <article className="copy-card" key={copy.copy_id}>
      <div className="copy-card__icon"><Icon name="book" size={24} /></div><div className="copy-card__main"><StatusPill status={copy.status} /><h3>{copy.condition.replaceAll("_", " ").toLowerCase()}</h3><p><span><Icon name="pin" size={16} /> {copy.pickup_locality || "Public meetup"} · {copy.distance_km} km</span><span><Icon name="clock" size={16} /> Up to {copy.lending_days} days</span></p></div><strong className="copy-card__fee">{formatFee(copy.fee)}</strong><Button onClick={() => setRequest({ copyId: copy.copy_id, start: today(), end: futureDate(Math.min(7, copy.lending_days)) })}>Request</Button>
    </article>)}</div>}
    {book && <BookReviews key={`${token}-${bookId}`} token={token} bookId={bookId} />}
    {request.copyId && <ModalBackdrop busy={busy} onClose={() => setRequest(current => ({ ...current, copyId: null }))} onMouseDown={() => !busy && setRequest((current) => ({ ...current, copyId: null }))}><form className="modal" role="dialog" aria-modal="true" aria-label="Borrow request" onSubmit={sendRequest} onMouseDown={(event) => event.stopPropagation()}><span className="eyebrow">Borrow request</span><h2>Choose your reading dates</h2><p>The owner will confirm these exact dates before handover.</p><div className="field-row"><label>Start date<input required type="date" min={today()} value={request.start} onChange={(event) => setRequest((r) => ({ ...r, start: event.target.value }))} /></label><label>End date<input required type="date" min={nextDay(request.start || today())} value={request.end} onChange={(event) => setRequest((r) => ({ ...r, end: event.target.value }))} /></label></div><div className="modal__actions"><Button type="button" variant="ghost" disabled={busy} onClick={() => setRequest((r) => ({ ...r, copyId: null }))}>Cancel</Button><Button disabled={busy}>{busy ? "Sending…" : "Send request"}</Button></div></form></ModalBackdrop>}
  </section>;
}

function LendPage({ token }) {
  const [books, setBooks] = useState([]);
  const [mode, setMode] = useState("existing");
  const [form, setForm] = useState({ bookId: "", isbn: "", title: "", author: "", condition: "GOOD", fee: "0", lendingDays: "14", pickupLocality: "", pickupDetails: "" });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const [catalogSearch, setCatalogSearch] = useState("");
  const [searching, setSearching] = useState(false);
  const catalogRequest = useRef(null);
  const catalogTimer = useRef(null);
  const catalogTerm = useRef(null);
  const searchCatalog = useCallback(async (term = "") => {
    clearTimeout(catalogTimer.current);
    if(catalogRequest.current&&!catalogRequest.current.signal.aborted&&catalogTerm.current===term)return;
    catalogRequest.current?.abort();
    const controller = new AbortController(); catalogRequest.current = controller;
    catalogTerm.current=term;
    setSearching(true); setMessage({ type: "", text: "" });
    try { const page = await api(`/books?limit=50${term ? `&search=${encodeURIComponent(term)}` : ""}`, { signal: controller.signal });
      if (!controller.signal.aborted) setBooks(page);
    } catch (error) { if (!controller.signal.aborted) setMessage({ type: "error", text: error.message }); }
    finally { if (!controller.signal.aborted) {setSearching(false);if(catalogRequest.current===controller)catalogRequest.current=null;} }
  }, []);
  useEffect(() => { catalogTimer.current=setTimeout(()=>searchCatalog(catalogSearch.trim()),300); return () => {clearTimeout(catalogTimer.current);catalogRequest.current?.abort();}; }, [searchCatalog,catalogSearch]);
  const [selectedBook,setSelectedBook]=useState(null);
  const change = (field) => (event) => setForm((current) => ({ ...current, [field]: event.target.value }));
  const submit = async (event) => {
    event.preventDefault(); if (busy) return;
    if(mode==='existing'&&!form.bookId){setMessage({type:'error',text:'Choose a catalogue result before listing this copy.'});return;}
    setBusy(true); setMessage({ type: "", text: "" });
    try {
      let bookId = Number(form.bookId);
      if (mode === "new") {
        const book = await api("/books", { method: "POST", token, body: { isbn: form.isbn || null, title: form.title.trim(), author: form.author.trim() || null } });
        bookId = book.book_id;
      }
      await api("/copies", { method: "POST", token, body: { book_id: bookId, fee: Number(form.fee), condition: form.condition, lending_days: Number(form.lendingDays), pickup_locality: form.pickupLocality.trim(), pickup_details: form.pickupDetails.trim() } });
      setMessage({ type: "success", text: "Your copy is now listed on bookaround." });
      setForm((current) => ({ ...current, bookId: "", isbn: "", title: "", author: "" }));
      setSelectedBook(null);
    } catch (caught) { setMessage({ type: "error", text: caught.message }); }
    finally { setBusy(false); }
  };
  return <section className="content-section narrow-section">
    <PageHeader eyebrow="Share a shelf" title="List a book" description="Make a physical copy available to readers near you." />
    <Alert type={message.type}>{message.text}</Alert>
    <form className="surface-form" onSubmit={submit}>
      <div className="segmented"><button type="button" className={mode === "existing" ? "is-active" : ""} onClick={() => setMode("existing")}>Choose from catalogue</button><button type="button" className={mode === "new" ? "is-active" : ""} onClick={() => setMode("new")}>Book not found</button></div>
      {mode === "existing" ? <><label>Search catalogue<div className="inline-search"><input aria-label="Find a book to list" maxLength="500" onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); if (!event.nativeEvent.isComposing && !event.repeat) searchCatalog(catalogSearch.trim()); } }} value={catalogSearch} onChange={(event) => {catalogRequest.current?.abort();setCatalogSearch(event.target.value);setForm(current=>({...current,bookId:''}));setSelectedBook(null);setBooks([]);setSearching(true);}} placeholder="Title, author, subject or ISBN" /><Button type="button" variant="ghost" disabled={busy} onClick={() => searchCatalog(catalogSearch.trim())}>{searching ? "Searching…" : "Search"}</Button></div></label><small>Type to search, then choose a result. Showing up to 50 matches.</small>
      {selectedBook&&<div className="catalogue-selection" role="status"><strong>Selected book: {selectedBook.title}</strong><span>{selectedBook.authors?.join(', ')||selectedBook.author||'Author not listed'}</span><Button type="button" variant="ghost" onClick={()=>{setSelectedBook(null);setForm(current=>({...current,bookId:''}));}}>Clear selection</Button></div>}
      {searching?<Spinner label="Searching catalogue…"/>:books.length===0?<Alert type="info">No matching catalogue books. Try another search before adding a book.</Alert>:<ul className="catalogue-results" aria-label="Matching catalogue books">{books.map(book=><li key={book.book_id}><button type="button" aria-pressed={String(book.book_id)===form.bookId} onClick={()=>{setSelectedBook(book);setForm(current=>({...current,bookId:String(book.book_id)}));}}><BookCover title={book.title} coverUrl={book.cover_url} compact/><span><strong>{book.title}</strong><small>{book.authors?.join(', ')||book.author||'Author not listed'}</small>{String(book.book_id)===form.bookId&&<small>✓ Selected</small>}</span></button></li>)}</ul>}</> : <><Alert type="info">Only add a book after searching the catalogue. ISBN is validated and used to prevent duplicates.</Alert><div className="form-grid"><label className="span-2">Title<input required value={form.title} onChange={change("title")} placeholder="The book title" /></label><label>Author<input value={form.author} onChange={change("author")} placeholder="Author name" /></label><label>ISBN <span>(optional)</span><input value={form.isbn} onChange={change("isbn")} placeholder="978…" /></label></div></>}
      <hr /><div className="form-grid"><label>Condition<select value={form.condition} onChange={change("condition")}><option value="LIKE_NEW">Like new</option><option value="VERY_GOOD">Very good</option><option value="GOOD">Good</option><option value="FAIR">Fair</option><option value="POOR">Poor</option></select></label><label>Rental fee (₹)<input required min="0" step="0.01" type="number" value={form.fee} onChange={change("fee")} /></label><label>Maximum lending days<input required min="1" type="number" value={form.lendingDays} onChange={change("lendingDays")} /></label><label>Public pickup area<input required minLength="2" maxLength="120" value={form.pickupLocality} onChange={change("pickupLocality")} placeholder="Central Library, Indiranagar" /></label><label className="span-2">Exact meeting details <span>(private until acceptance)</span><textarea required minLength="5" maxLength="500" value={form.pickupDetails} onChange={change("pickupDetails")} placeholder="Meet beside the staffed information desk on the ground floor." /></label></div>
      <div className="form-note"><strong>Free loans are ready immediately after acceptance.</strong><span>Paid loans use secure Razorpay test-mode Checkout after the owner accepts.</span></div>
      <Button disabled={busy || (mode==='existing'&&(searching||!form.bookId))}>{busy ? "Listing…" : "List this copy"}</Button>
    </form>
  </section>;
}

function cardNextAction(loan, role) {
  if (loan.status === "REQUESTED") return role === "lending" ? "Review the dates and accept or reject this request." : "Waiting for the lender to review your request.";
  if (loan.status === "ACCEPTED") return role === "borrowing" ? "Complete payment to unlock handover." : "Waiting for the borrower’s verified payment.";
  if (loan.status === "READY_FOR_HANDOVER") return role === "borrowing" ? "Coordinate pickup and show your PIN only after receiving the book." : "Coordinate pickup, then verify the borrower’s PIN.";
  if (loan.status === "ACTIVE") return role === "borrowing" ? "Message the lender to arrange return when finished." : "The borrower has the book; use the conversation for return planning.";
  if (loan.status === "RETURN_REQUESTED") return role === "lending" ? "Meet the borrower and confirm receipt after getting the book." : "Return the book and wait for the lender to confirm receipt.";
  return "This transaction is complete.";
}

function CoordinationDialog({ loan, role, token, onClose, onUpdated }) {
  const [coordination, setCoordination] = useState(null);
  const poll = useRef(null);
  const [content, setContent] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const load = useCallback(async () => {
    if (poll.current) return;
    const controller = new AbortController(); poll.current = controller;
    try { const value = await api(`/borrows/${loan.loan_id}/coordination`, { token, signal: controller.signal }); if (!controller.signal.aborted) setCoordination(value); }
    catch (error) { if (!controller.signal.aborted) setMessage({ type: "error", text: error.message }); }
    finally { if (poll.current === controller) poll.current = null; }
  }, [loan.loan_id, token]);
  useEffect(() => {
    load();
    const timer = window.setInterval(() => { if (!document.hidden) load(); }, 5000);
    return () => { window.clearInterval(timer); poll.current?.abort(); poll.current = null; };
  }, [load]);
  const send = async (event) => {
    event.preventDefault(); if (busy || !content.trim()) return; setBusy(true);
    try { await api(`/borrows/${loan.loan_id}/messages`, { method: "POST", token, body: { content } }); setContent(""); await load(); }
    catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(false); }
  };
  const verifyHandover = async (event) => {
    event.preventDefault(); if (busy) return; setBusy(true); setMessage({ type: "", text: "" });
    try {
      await api(`/borrows/${loan.loan_id}/handover`, { method: "POST", token, body: { pin } });
      await onUpdated(); onClose();
    } catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(false); }
  };
  const ownId = role === "borrowing" ? loan.borrower.user_id : loan.owner.user_id;
  const writable = coordination && ["ACCEPTED", "READY_FOR_HANDOVER", "ACTIVE", "RETURN_REQUESTED"].includes(coordination.loan_status);
  return <ModalBackdrop busy={busy} onClose={onClose} onMouseDown={() => !busy && onClose()}><section className="coordination-modal" onMouseDown={(event) => event.stopPropagation()} role="dialog" aria-modal="true" aria-label="Exchange coordination">
    <div className="coordination-head"><div><span className="eyebrow">Private exchange</span><h2>{loan.title}</h2></div><button className="modal-close" disabled={busy} onClick={onClose} aria-label="Close coordination">×</button></div>
    <Alert type={message.type}>{message.text}</Alert>
    {!coordination ? <Spinner label="Opening private conversation…" /> : <>
      <div className="pickup-panel"><Icon name="pin" size={22} /><div><strong>{coordination.pickup_locality || "Pickup area not specified"}</strong><p>{coordination.pickup_details || "Ask the lender for the exact public meeting point."}</p></div></div>
      <p className="next-action"><strong>Next:</strong> {coordination.next_action}</p>
      {role === "borrowing" && coordination.handover_pin && <div className="handover-pin"><span>Your one-time handover PIN</span><strong>{coordination.handover_pin}</strong><small>Share it only in person after you receive the book.</small></div>}
      {role === "lending" && coordination.loan_status === "READY_FOR_HANDOVER" && <form className="pin-form" onSubmit={verifyHandover}><label>Borrower’s handover PIN<input required inputMode="numeric" pattern="[0-9]{6}" maxLength="6" value={pin} onChange={(event) => setPin(event.target.value.replace(/\D/g, ""))} placeholder="6 digits" /></label><Button disabled={busy || pin.length !== 6}>{busy ? "Verifying…" : "Verify PIN & hand over"}</Button><small>{coordination.pin_attempts_remaining} attempts remaining</small></form>}
      <div className="message-list" aria-live="polite">{coordination.messages.length === 0 ? <p className="message-empty">No messages yet. Agree on a safe public pickup time.</p> : coordination.messages.map((item) => <article key={item.message_id} className={`message-bubble ${item.sender.user_id === ownId ? "is-own" : ""}`}><strong>{item.sender.name}</strong><p>{item.content}</p><time>{new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", day: "numeric", month: "short" }).format(new Date(item.sent_at))}</time></article>)}</div>
      {writable && <form className="message-form" onSubmit={send}><label className="sr-only" htmlFor={`message-${loan.loan_id}`}>Message</label><input id={`message-${loan.loan_id}`} maxLength="1000" value={content} onChange={(event) => setContent(event.target.value)} placeholder="Coordinate pickup or return…" /><Button disabled={busy || !content.trim()}>{busy ? "Sending…" : "Send"}</Button></form>}
    </>}
  </section></ModalBackdrop>;
}

function LoanCard({ loan, role, onAction, onPay, onCoordinate, busy }) {
  const actions = [];
  if (role === "borrowing" && loan.status === "ACCEPTED" && Number(loan.fee_charged) > 0) actions.push([loan.payment_status === "FAILED" ? "Retry payment" : "Pay securely", "pay", "primary"]);
  if (role === "borrowing" && ["REQUESTED", "ACCEPTED", "READY_FOR_HANDOVER"].includes(loan.status)) actions.push(["Cancel request", "cancel", "ghost"]);
  if (role === "borrowing" && loan.status === "ACTIVE") actions.push(["Start return", "return-request", "primary"]);
  if (role === "lending" && loan.status === "REQUESTED") actions.push(["Reject", "reject", "ghost"], ["Accept", "accept", "primary"]);
  if (role === "lending" && loan.status === "READY_FOR_HANDOVER") actions.push(["Cancel", "cancel", "ghost"]);
  if (role === "lending" && loan.status === "ACCEPTED") actions.push(["Cancel", "cancel", "ghost"]);
  if (role === "lending" && loan.status === "RETURN_REQUESTED") actions.push(["Confirm receipt", "return", "primary"]);
  if (loan.has_conversation) actions.push([loan.status === "RETURNED" ? "View conversation" : "Coordinate exchange", "coordinate", "secondary"]);
  const person = role === "lending" ? loan.borrower : loan.owner;
  return <article className="loan-card"><BookCover title={loan.title} coverUrl={loan.cover_url} compact /><div className="loan-card__content"><div className="loan-card__top"><StatusPill status={loan.status} /><small>#{loan.loan_id}</small></div><h3>{loan.title}</h3><p>{role === "lending" ? "Borrower" : "Owner"}: <strong>{person.name}</strong> · @{person.username}</p>{loan.pickup_locality && <p><Icon name="pin" size={14} /> {loan.pickup_locality}</p>}<div className="loan-card__dates"><span>{formatDate(loan.requested_start_date)}</span><i>→</i><span>{formatDate(loan.requested_end_date)}</span><strong>{formatFee(loan.fee_charged)}</strong></div>{loan.status === "ACCEPTED" && <p className="payment-note">{role === "borrowing" ? `Payment: ${loan.payment_status.replaceAll("_", " ").toLowerCase()}.` : "Waiting for verified payment. Handover is disabled."}</p>}<p className="next-action-card">{cardNextAction(loan, role)}</p><div className="loan-card__actions">{actions.map(([label, action, variant]) => <Button key={action} variant={variant} disabled={busy !== null} onClick={() => action === "pay" ? onPay(loan) : action === "coordinate" ? onCoordinate(loan, role) : onAction(loan.loan_id, action)}>{busy === loan.loan_id ? "Updating…" : label}</Button>)}</div></div></article>;
}

function MoneyRecord({ record, earning = false }) {
  return <article className="money-record"><div><span className="eyebrow">{earning ? "Lender earning" : record.role}</span><h3>{record.title}</h3><p>Loan #{record.loan_id} · {formatDate(record.created_at)}</p></div><div className="money-record__amount"><strong>₹{(record.amount_subunits / 100).toFixed(2)}</strong><StatusPill status={record.status} /></div></article>;
}

function OwnedCopies({ token, onCount }) {
  const [copies, setCopies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const load = useCallback(async () => { setLoading(true); try { const rows=await api("/copies/mine", { token });setCopies(rows);onCount?.(rows.length); } catch (error) { setMessage({ type: "error", text: error.message }); } finally { setLoading(false); } }, [token,onCount]);
  useEffect(() => { load(); }, [load]);
  const save = async (event) => { event.preventDefault(); if (busy) return; setBusy(true); try { await api(`/copies/${editing.copy_id}`, { method: "PATCH", token, body: { fee: Number(editing.fee), condition: editing.condition, lending_days: Number(editing.lending_days), pickup_locality: editing.pickup_locality, pickup_details: editing.pickup_details } }); setEditing(null); setMessage({ type: "success", text: "Copy updated." }); load(); } catch (error) { setMessage({ type: "error", text: error.message }); } finally { setBusy(false); } };
  const unlist = async (copy) => { if (busy) return; if (!window.confirm(`Unlist ${copy.title}?`)) return; setBusy(true); try { await api(`/copies/${copy.copy_id}/unlist`, { method: "POST", token }); setMessage({ type: "success", text: "Copy unlisted." }); load(); } catch (error) { setMessage({ type: "error", text: error.message }); } finally { setBusy(false); } };
  if (loading) return <Spinner label="Loading your copies…" />;
  return <><Alert type={message.type}>{message.text}</Alert>{copies.length === 0 ? <EmptyState title="Your lending shelf is empty" text="List a copy and make it available nearby." action={<Button onClick={() => go("/lend")}>List a book</Button>} /> : <div className="owned-list">{copies.map((copy) => <article key={copy.copy_id} className="owned-card"><BookCover title={copy.title} coverUrl={copy.cover_url} compact /><div><StatusPill status={copy.status} /><h3>{copy.title}</h3><p>{copy.author || "Unknown author"} · {copy.condition.replaceAll("_", " ").toLowerCase()}</p><p><Icon name="pin" size={14} /> {copy.pickup_locality || "Pickup not configured"}</p></div><div className="owned-card__terms"><strong>{formatFee(copy.fee)}</strong><span>{copy.lending_days} days max</span></div><div className="owned-card__actions"><Button variant="ghost" disabled={busy || ["RESERVED", "BORROWED"].includes(copy.status)} onClick={() => setEditing({ ...copy })}>Edit</Button><Button variant="danger" disabled={busy || ["RESERVED", "BORROWED", "UNLISTED"].includes(copy.status)} onClick={() => unlist(copy)}>Unlist</Button></div></article>)}</div>}
    {editing && <ModalBackdrop busy={busy} onClose={() => setEditing(null)}><form className="modal" role="dialog" aria-modal="true" aria-label="Edit copy" onSubmit={save}><span className="eyebrow">Edit copy</span><h2>{editing.title}</h2><label>Condition<select value={editing.condition} onChange={(e) => setEditing((c) => ({ ...c, condition: e.target.value }))}><option value="LIKE_NEW">Like new</option><option value="VERY_GOOD">Very good</option><option value="GOOD">Good</option><option value="FAIR">Fair</option><option value="POOR">Poor</option></select></label><div className="field-row"><label>Fee (₹)<input type="number" min="0" step="0.01" value={editing.fee} onChange={(e) => setEditing((c) => ({ ...c, fee: e.target.value }))} /></label><label>Maximum days<input required type="number" min="1" value={editing.lending_days} onChange={(e) => setEditing((c) => ({ ...c, lending_days: e.target.value }))} /></label></div><label>Public pickup area<input required value={editing.pickup_locality || ""} onChange={(e) => setEditing((c) => ({ ...c, pickup_locality: e.target.value }))} /></label><label>Exact meeting details<textarea required value={editing.pickup_details || ""} onChange={(e) => setEditing((c) => ({ ...c, pickup_details: e.target.value }))} /></label><Alert type={message.type}>{message.text}</Alert><div className="modal__actions"><Button type="button" variant="ghost" disabled={busy} onClick={() => setEditing(null)}>Cancel</Button><Button disabled={busy}>{busy ? "Saving…" : "Save changes"}</Button></div></form></ModalBackdrop>}
  </>;
}

function BorrowLendPage({ token }) {
  const [tab, setTab] = useViewState('borrow-lend-tab',"borrowing");
  const [copyCount,setCopyCount]=useState(null);
  const [data, setData] = useState({ incoming: [], outgoing: [], active: { borrowing: [], lending: [] }, history: { borrowing: [], lending: [] }, payments: [], earnings: [] });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(null);
  const [coordinating, setCoordinating] = useState(null);
  const [message, setMessage] = useState({ type: "", text: "" });
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [incoming, outgoing, active, history, payments, earnings, copies] = await Promise.all([
        api("/dashboard/requests/incoming", { token }), api("/dashboard/requests/outgoing", { token }),
        api("/dashboard/loans/active", { token }), api("/dashboard/loans/history", { token }),
        api("/payments/history", { token }), api("/payments/earnings", { token }),api('/copies/mine',{token}).catch(()=>null),
      ]);
      setData({ incoming, outgoing, active, history, payments, earnings });
      setCopyCount(copies?copies.length:null);
    } catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setLoading(false); }
  }, [token]);
  useEffect(() => { load(); }, [load]);
  const act = async (loanId, action) => { if (busy !== null) return; setBusy(loanId); setMessage({ type: "", text: "" }); try { await api(`/borrows/${loanId}/${action}`, { method: "POST", token }); setMessage({ type: "success", text: "Loan updated successfully." }); await load(); } catch (error) { setMessage({ type: "error", text: error.message }); } finally { setBusy(null); } };
  const pay = async (loan) => {
    if (busy !== null) return;
    setBusy(loan.loan_id); setMessage({ type: "", text: "" });
    try {
      const order = await api(`/payments/loans/${loan.loan_id}/order`, { method: "POST", token });
      await loadRazorpayCheckout();
      await new Promise((resolve, reject) => {
        let completed = false;
        let verifying = false;
        const checkout = new window.Razorpay({
          key: order.key_id, amount: order.amount, currency: order.currency,
          name: "bookaround", description: `Borrow ${loan.title}`, order_id: order.order_id,
          handler: async (result) => {
            if (verifying || completed) return;
            verifying = true;
            try {
              await api(`/payments/loans/${loan.loan_id}/verify`, {
                method: "POST", token,
                body: {
                  razorpay_order_id: result.razorpay_order_id,
                  razorpay_payment_id: result.razorpay_payment_id,
                  razorpay_signature: result.razorpay_signature,
                },
              });
              completed = true; resolve();
            } catch (error) { reject(error); }
          },
          modal: { ondismiss: () => { if (!completed && !verifying) reject(new Error("Payment was not completed. You can retry when ready.")); } },
          theme: { color: "#6d315f" },
        });
        checkout.on("payment.failed", (result) => { if (!verifying && !completed) { checkout.close(); reject(new Error(result.error?.description || "Payment failed. Please retry.")); } });
        checkout.open();
      });
      setMessage({ type: "success", text: "Payment verified. Your book is ready for handover." });
      await load();
    } catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(null); }
  };
  const borrowing = [...data.outgoing, ...data.active.borrowing];
  const lending = [...data.incoming, ...data.active.lending];
  const history = [...data.history.borrowing.map((loan) => ({ ...loan, viewRole: "borrowing" })), ...data.history.lending.map((loan) => ({ ...loan, viewRole: "lending" }))].sort((a, b) => new Date(b.requested_at) - new Date(a.requested_at));
  const current = tab === "borrowing" ? borrowing : tab === "lending" ? lending : tab === "history" ? history : tab === "payments" ? data.payments : data.earnings;
  return <section className="content-section"><PageHeader eyebrow="Your reading loop" title="Borrow & Lend" description="Manage borrowing, lending and completed transactions in one place." action={<Button onClick={() => go("/lend")}><Icon name="plus" size={17} /> List a book</Button>} />
    <div className="library-tabs">{[["borrowing", "Borrowing", borrowing.length], ["lending", "Lending", lending.length], ["copies", "My copies", copyCount], ["history", "History", history.length], ["payments", "Payments", data.payments.length], ["earnings", "Earnings", data.earnings.length]].map(([id, label, count]) => <button key={id} className={tab === id ? "is-active" : ""} onClick={() => setTab(id)}>{label}{count !== null && <span>{count}</span>}</button>)}</div>
    <Alert type={message.type}>{message.text}</Alert>
    {tab === "copies" ? <OwnedCopies token={token} onCount={setCopyCount}/> : loading ? <Spinner label="Updating borrowing and lending…" /> : current.length === 0 ? <EmptyState icon="book" title={`No ${tab} activity yet`} text={tab === "borrowing" ? "Browse the community shelf to request your first book." : tab === "lending" ? "Incoming requests will appear after you list a book." : "Payment and completed transaction records will appear here."} /> : ["payments", "earnings"].includes(tab) ? <div className="money-list">{current.map((record) => <MoneyRecord key={`${tab}-${record.payment_transaction_id || record.earning_id}`} record={record} earning={tab === "earnings"} />)}</div> : <div className="loan-list">{current.map((loan) => <LoanCard key={`${loan.viewRole || tab}-${loan.loan_id}`} loan={loan} role={loan.viewRole || tab} onAction={act} onPay={pay} onCoordinate={(selectedLoan, role) => setCoordinating({ loan: selectedLoan, role })} busy={busy} />)}</div>}
    {coordinating && <CoordinationDialog loan={coordinating.loan} role={coordinating.role} token={token} onClose={() => setCoordinating(null)} onUpdated={load} />}
  </section>;
}

const SHELF_LABELS = { WANT_TO_READ: "Want to Read", CURRENTLY_READING: "Currently Reading", READ: "Read" };

function BookshelfPage({ token }) {
  const [tab, setTab] = useViewState('bookshelf-tab',"WANT_TO_READ");
  const [books, setBooks] = useState([]);
  const [stats, setStats] = useState(null);
  const [loading, setLoading] = useState(true);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState({ type: "", text: "" });
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [shelf, summary] = await Promise.all([api("/bookshelf", { token }), api("/bookshelf/stats", { token })]);
      setBooks(shelf); setStats(summary);
    } catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setLoading(false); }
  }, [token]);
  useEffect(() => { load(); }, [load]);
  const save = async (event) => {
    event.preventDefault();
    if (busy) return; setBusy(true);
    const body = { reading_status: editing.reading_status };
    if (editing.reading_status !== "WANT_TO_READ") {
      if (editing.progress_touched && editing.progress_mode === "pages" && editing.progress_value !== "") body.progress_pages = Number(editing.progress_value);
      if (editing.progress_touched && editing.progress_mode === "percent" && editing.progress_value !== "") body.progress_percent = Number(editing.progress_value);
      if(editing.progress_touched&&editing.progress_value==='')body[editing.progress_mode==='pages'?'progress_pages':'progress_percent']=null;
      body.started_on = editing.started_on || null;
    }
    if (editing.reading_status === "READ") {
      delete body.progress_pages;delete body.progress_percent;
      if(editing.source.reading_status!=='READ'||editing.progress_touched){
        if(editing.progress_mode==='pages'){
          if(editing.page_length||editing.progress_value!=='')body.progress_pages=editing.page_length||Number(editing.progress_value);
        }else body.progress_percent=100;
      }
      body.completed_on = editing.completed_on || null;
    }
    try { await api(`/bookshelf/${editing.book_id}`, { method: "PUT", token, body }); setEditing(null); setMessage({ type: "success", text: "Reading record updated." }); await load(); }
    catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(false); }
  };
  const remove = async (book) => {
    if (busy || !window.confirm(`Remove ${book.title} from your bookshelf?`)) return;
    setBusy(true);
    try { await api(`/bookshelf/${book.book_id}`, { method: "DELETE", token }); setMessage({ type: "success", text: "Book removed from your shelf." }); await load(); }
    catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(false); }
  };
  const current = books.filter((book) => book.reading_status === tab);
  const edit = (book) => setEditing(progressDraft(book));
  return <section className="content-section bookshelf-page">
    <PageHeader eyebrow="Your reading life" title="My Bookshelf" description="Plan what to read, track progress, and keep a lasting reading history." action={<Button variant="ghost" onClick={() => go("/home")}>Add from catalogue</Button>} />
    <div className="bookshelf-memory-link"><a className="button button--ghost" href="#/bookshelf/memories">Reading Memories</a><small>Open the AI Reading Companion from any book below, or revisit your private memories.</small></div>
    <p className="form-note">Each shelf entry is private unless you make it public. Public entries show only the book and reading status, never progress, dates, conversations or memories. Feed activity sharing is separately controlled in your profile.</p>
    {stats && <div className="reading-stats"><div><strong>{stats.total_books}</strong><span>Total books</span></div><div><strong>{stats.currently_reading}</strong><span>In progress</span></div><div><strong>{stats.read}</strong><span>Books read</span></div><div><strong>{stats.pages_read.toLocaleString()}</strong><span>Pages read</span></div><div><strong>{stats.completed_this_year}</strong><span>Finished this year</span></div></div>}
    <div className="library-tabs" role="tablist">{Object.entries(SHELF_LABELS).map(([value, label]) => <button role="tab" aria-selected={tab === value} className={tab === value ? "is-active" : ""} key={value} onClick={() => setTab(value)}>{label}<span>{books.filter((book) => book.reading_status === value).length}</span></button>)}</div>
    <Alert type={message.type}>{message.text}</Alert>
    {loading ? <Spinner label="Opening your bookshelf…" /> : current.length === 0 ? <EmptyState icon="book" title={`No books in ${SHELF_LABELS[tab]}`} text="Add any catalogue or discovery book—borrowing is optional." action={<Button onClick={() => go("/home")}>Browse catalogue</Button>} /> : <div className="shelf-list">{current.map((book) => <article className="shelf-card" key={book.book_id}>
      <BookCover title={book.title} coverUrl={book.cover_url} compact />
      <div><span className="eyebrow">{SHELF_LABELS[book.reading_status]}</span><h3>{book.title}</h3><p>{book.authors?.join(", ") || book.author || "Author not listed"}</p>{book.progress_pages != null && <p>{book.progress_pages}{book.page_length&&book.progress_pages<=book.page_length ? ` of ${book.page_length}` : ""} pages{progressPercent(book)!=null?` · ${progressPercent(book)}% complete`:''}{book.page_length&&book.progress_pages>book.page_length?' · Catalogue total differs from saved progress':''}</p>}{book.progress_percent != null && <p>{book.progress_percent}% complete</p>}<small>{book.started_on ? `Started ${formatDate(book.started_on)}` : "Start date not set"}{book.completed_on ? ` · Finished ${formatDate(book.completed_on)}` : ""}</small></div>
      <div className="shelf-card__actions"><ShelfVisibility token={token} book={book} onChanged={load} /><Button variant="ghost" onClick={() => go(`/bookshelf/books/${book.book_id}`)}>Reading Companion</Button><Button variant="ghost" disabled={busy} onClick={() => edit(book)}>Update</Button><Button variant="danger" disabled={busy} onClick={() => remove(book)}>Remove</Button><button className="card-link" onClick={() => go(`/books/${book.book_id}`)}>View book</button></div>
    </article>)}</div>}
    {editing && <ModalBackdrop busy={busy} onClose={() => setEditing(null)}><form className="modal shelf-editor" role="dialog" aria-modal="true" aria-label="Reading record" onSubmit={save}>
      <span className="eyebrow">Reading record</span><h2>{editing.title}</h2>
      <label>Status<select aria-label="Shelf status" value={editing.reading_status} onChange={event=>setEditing(item=>({...item,reading_status:event.target.value,completed_on:event.target.value==='READ'?item.completed_on:'',progress_value:event.target.value==='READ'?(item.progress_mode==='pages'?item.page_length||item.progress_value||item.source.progress_pages||'':100):item.progress_value}))}>{Object.entries(SHELF_LABELS).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label>
      {editing.reading_status==='WANT_TO_READ'?<p className="form-note">Saving Want to Read clears this entry’s progress and reading dates. Private conversations and memories stay intact.</p>:<>
        <div className="field-row"><label>Track by<select aria-label="Progress format" value={editing.progress_mode} onChange={event=>setEditing(item=>{const next=changeProgressMode(item,event.target.value);return {...next,progress_touched:true,progress_value:item.reading_status==='READ'?(next.progress_mode==='pages'?item.page_length||item.source.progress_pages||'':100):next.progress_value};})}><option value="percent">Percentage</option>{(editing.page_length||editing.source.progress_pages!=null)&&<option value="pages">Pages</option>}</select></label><label>{editing.progress_mode==='pages'?'Current page':'Percent complete'}<input aria-label={editing.progress_mode==='pages'?'Pages read':'Percent complete'} type="number" min="0" max={editing.progress_mode==='pages'?editing.page_length||undefined:100} step={editing.progress_mode==='pages'?1:0.01} disabled={editing.reading_status==='READ'} value={editing.progress_value} placeholder={editing.progress_mode==='pages'?'For example, 80':'For example, 35'} onChange={event=>setEditing(item=>({...item,progress_value:event.target.value,progress_touched:true}))}/></label></div>
        {editing.progress_value!==''&&<p className="form-note">{editing.reading_status==='READ'?(editing.source.reading_status==='READ'&&!editing.progress_touched?'Existing saved progress is retained unless you change its format.':'Read marks progress complete.'):editing.progress_mode==='pages'&&editing.source.progress_percent!=null&&!editing.progress_touched?`${editing.source.progress_percent}% saved. Pages shown are an estimate; edit them to switch to page-based progress.`:editing.progress_mode==='pages'&&editing.page_length?`${Math.round(Number(editing.progress_value)/editing.page_length*10000)/100}% complete, derived from pages read.`:`${editing.progress_mode==='percent'?editing.progress_value+'% complete':'Saved page count; total pages unknown.'}`}</p>}
        <p className="form-note">{editing.page_length?`Catalogue total: ${editing.page_length} pages. If your edition differs, use percentage. Existing progress is preserved unless you edit it or change its format.`:'Total pages are unknown. Use percentage, or retain an existing saved page count.'}</p>
        <label>Start date <span>(optional)</span><input type="date" value={editing.started_on||''} onChange={event=>setEditing(item=>({...item,started_on:event.target.value}))}/></label>
      </>}
      {editing.reading_status==='READ'&&<label>Completion date <span>(optional)</span><input type="date" min={editing.started_on||undefined} value={editing.completed_on||''} onChange={event=>setEditing(item=>({...item,completed_on:event.target.value}))}/></label>}
      <small role="status">Changes are not saved until you choose Save Progress.</small><Alert type={message.type}>{message.text}</Alert><div className="modal__actions"><Button type="button" variant="ghost" disabled={busy} onClick={()=>setEditing(null)}>Cancel</Button><Button disabled={busy}>{busy?'Saving…':'Save Progress'}</Button></div>
    </form></ModalBackdrop>}
  </section>;
}

const DISCOVERY_STARTERS = [
  "A thoughtful science-fiction book like Dune",
  "Practical books about building better habits",
  "भारतीय इतिहास पर अच्छी किताबें सुझाइए",
  "What can I borrow nearby for under ₹100?",
  'నాకు స్ఫూర్తినిచ్చే పుస్తకాలు సూచించండి',
  'புதிய தொடக்கங்களைப் பற்றிய நாவல்கள் பரிந்துரைக்கவும்',
  'ইতিহাস সম্পর্কে ভালো বই সুপারিশ করুন',
  'चांगल्या सवयी लावण्यासाठी पुस्तके सुचवा',
  'ವಿಜ್ಞಾನದ ಬಗ್ಗೆ ಆಸಕ್ತಿದಾಯಕ ಪುಸ್ತಕಗಳನ್ನು ಸೂಚಿಸಿ',
  'મને પ્રેરણા આપતાં પુસ્તકો સૂચવો',
  'ചരിത്രത്തെക്കുറിച്ചുള്ള നല്ല പുസ്തകങ്ങൾ നിർദേശിക്കൂ',
  'ਮੈਨੂੰ ਪ੍ਰੇਰਨਾ ਦੇਣ ਵਾਲੀਆਂ ਕਿਤਾਬਾਂ ਸੁਝਾਓ',
  'ଇତିହାସ ବିଷୟରେ ଭଲ ପୁସ୍ତକ ପରାମର୍ଶ ଦିଅନ୍ତୁ',
];

function intentConstraints(intent) {
  if (!intent) return [];
  const constraints = [];
  if (intent.reference_books?.length) constraints.push(`Similar to ${intent.reference_books.join(", ")}`);
  if (intent.subject) constraints.push(`Subject: ${intent.subject}`);
  if (intent.language) constraints.push(`Language: ${intent.language.toUpperCase()}`);
  if (intent.available_only) constraints.push("Available to borrow");
  if (intent.max_distance_km != null) constraints.push(`Within ${intent.max_distance_km} km`);
  if (intent.max_fee != null) constraints.push(`Up to ${formatFee(intent.max_fee)}`);
  if (intent.publication_year_from || intent.publication_year_to) constraints.push(
    `Published ${intent.publication_year_from || "before"}–${intent.publication_year_to || "now"}`,
  );
  return constraints;
}

function DiscoveryRecommendation({ recommendation, token }) {
  const { book, explanation } = recommendation;
  const availability = book.availability || {};
  const available = availability.available_copy_count > 0;
  return <article className="discovery-card">
    <BookCover title={book.title} coverUrl={book.cover_url} />
    <div className="discovery-card__body">
      <div className="discovery-card__status"><span className={available ? "is-available" : "is-catalogue"}>{available ? `${availability.available_copy_count} available` : "Catalogue only"}</span>{book.publication_year && <small>{book.publication_year}</small>}</div>
      <h3>{book.title}</h3>
      <p className="discovery-card__author">{book.authors?.join(", ") || "Author not listed"}</p>
      <p className="discovery-card__reason" dir="auto"><span>Why this fits</span>{explanation}</p>
      <div className="discovery-card__facts">
        {available && <span>{availability.min_fee == null ? "Fee unavailable" : `From ${formatFee(availability.min_fee)}`}</span>}
        {availability.nearest_distance_km != null && <span><Icon name="pin" size={14} /> {availability.nearest_distance_km} km away</span>}
      </div>
      <ShelfQuickAction token={token} bookId={book.book_id} />
      <Button onClick={() => go(`/books/${book.book_id}`)}>{available ? "View & borrow" : "View book"} <Icon name="arrow" size={16} /></Button>
    </div>
  </article>;
}

function DiscoverPage({ token, userId }) {
  const [exampleOffset,setExampleOffset]=useState(()=>{const key=`bookaround-discovery-examples:${userId}`;const value=Number(sessionStorage.getItem(key)||0);sessionStorage.setItem(key,String(value+1));return value;});
  const indianExamples=DISCOVERY_STARTERS.filter((_,index)=>index===2||index>=4);
  const examples=[DISCOVERY_STARTERS[exampleOffset%2],...Array.from({length:3},(_,i)=>indianExamples[(exampleOffset*3+i)%indianExamples.length])];
  const [lastQuery,setLastQuery]=useViewState('discovery-last-query','');
  const [draft,setDraft]=useViewState('discovery-draft','');
  const [input, setInputLocal] = useState(draft||lastQuery);
  const setInput=value=>{setInputLocal(value);setDraft(value);};
  const [conversation, setConversation] = useState([]);
  const [previousIntent, setPreviousIntent] = useState(null);
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const requestRef = useRef({ id: 0, controller: null });

  const reset = () => {
    requestRef.current.controller?.abort();
    requestRef.current = { id: requestRef.current.id + 1, controller: null };
    setInput(""); setConversation([]); setPreviousIntent(null); setResult(null);
    setBusy(false); setError(""); setLastQuery("");
  };

  useEffect(() => () => requestRef.current.controller?.abort(), [userId]);

  const submit = async (queryText) => {
    const query = (queryText ?? input).trim();
    if (!query || requestRef.current.controller || busy) return;
    const id = requestRef.current.id + 1;
    requestRef.current.controller?.abort();
    const controller = new AbortController();
    requestRef.current = { id, controller };
    setBusy(true); setError(""); setLastQuery(query);
    try {
      const response = await api("/discovery/conversation", {
        method: "POST", token, signal: controller.signal,
        body: { message: query, context: conversation.slice(-6), previous_intent: previousIntent, limit: 6 },
      });
      if (requestRef.current.id !== id) return;
      const nextConversation = [...conversation,
        { role: "user", content: query },
        { role: "assistant", content: response.response_message },
      ].slice(-6);
      setConversation(nextConversation); setPreviousIntent(response.intent); setResult(response); setInput("");
    } catch (caught) {
      if (requestRef.current.id === id) setError(caught.message);
    } finally {
      if (requestRef.current.id === id) { setBusy(false); requestRef.current.controller = null; }
    }
  };

  const constraints = intentConstraints(result?.intent);
  return <section className="content-section discovery-page">
    <PageHeader eyebrow="AI-powered book discovery" title="What should you read next?" description="Describe a mood, topic, goal or book you already love. Every recommendation links to a real bookaround catalogue record." action={<Button variant="ghost" onClick={reset}>New conversation</Button>} />
    <div className="discovery-hero">
      <div className="discovery-hero__copy"><span><Icon name="search" size={22} /></span><div><strong>Ask naturally, in your language</strong><p>Discover in English, Hindi, Telugu, Tamil, Bengali, Marathi, Kannada, Gujarati, Malayalam, Punjabi or Odia. Try a title, ISBN, theme or reading goal.</p></div></div>
      <form className="discovery-composer" onSubmit={(event) => { event.preventDefault(); submit(); }}>
        <label htmlFor="discovery-query">Your reading request</label>
        <textarea id="discovery-query" dir="auto" rows="3" maxLength="500" value={input} onChange={(event) => setInput(event.target.value)} onKeyDown={submitOnEnter} aria-describedby="discovery-help" placeholder={conversation.length ? "Refine these results…" : "I want a hopeful novel about starting over…"} disabled={busy} />
        <div><small id="discovery-help">{input.length}/500 · Enter to search · Shift+Enter for a new line</small><Button disabled={busy || !input.trim()}>{busy ? "Finding books…" : conversation.length ? "Refine recommendations" : "Discover books"}</Button></div>
      </form>
      {conversation.length === 0 && <div className="starter-queries"><span>Try an example in your language</span><Button type="button" variant="ghost" disabled={busy} onClick={()=>setExampleOffset(value=>value+1)}>More examples</Button><div>{examples.map((starter) => <button type="button" key={starter} dir="auto" onClick={() => submit(starter)} disabled={busy}>{starter}</button>)}</div></div>}
    </div>

    {conversation.length > 0 && <div className="conversation-strip" aria-label="Conversation"><span>Conversation</span>{conversation.map((message, index) => <p dir="auto" className={`conversation-strip__${message.role}`} key={`${message.role}-${index}`}>{message.content}</p>)}</div>}
    {busy && !result && <div className="discovery-loading"><Spinner label={conversation.length ? "Refining your recommendations…" : "Reading between the lines…"} /><p>Searching real catalogue metadata and local availability.</p></div>}
    {!busy && error && <div className="discovery-error"><Alert>{error}</Alert><Button variant="ghost" onClick={() => submit(lastQuery)}>Try again</Button></div>}
    {result && <div aria-busy={busy}>
      <div className="discovery-response"><div><span className="eyebrow">bookaround suggests</span><h2 dir="auto">{result.response_message}</h2></div>{constraints.length > 0 && <div className="applied-constraints" aria-label="Applied constraints"><span>Applied</span>{constraints.map((constraint) => <small key={constraint}>{constraint}</small>)}</div>}</div>
      {result.intent?.soft_preferences?.length > 0 && <p className="form-note" dir="auto">Reading direction (flexible): {result.intent.soft_preferences.join(", ")}</p>}
      {result.notices?.map((notice) => <Alert key={notice} type="info">{notice}</Alert>)}
      {result.unsupported_constraints?.length > 0 && <Alert type="info">I couldn’t apply: {result.unsupported_constraints.join(", ")}. The recommendations use the supported constraints shown above.</Alert>}
      {result.recommendations.length === 0 ? <EmptyState icon="search" title={result.outcome === "clarification" ? "One detail will help" : "No matching books yet"} text={result.outcome === "clarification" ? "Reply above so we can resolve that reference or conflicting request." : "Your explicit filters stay applied. Try changing one or exploring a related topic."} action={<Button variant="ghost" onClick={() => document.getElementById("discovery-query")?.focus()}>Refine your request</Button>} /> : <div className="discovery-grid">{result.recommendations.map((recommendation) => <DiscoveryRecommendation key={recommendation.book.book_id} recommendation={recommendation} token={token} />)}</div>}
    </div>}
  </section>;
}

function ProfilePage({ user, token, onUserUpdated, onLogout }) {
  const [editing, setEditing] = useState(false);
  const [location, setLocation] = useState(user.location_name ? { name: user.location_name, latitude: user.latitude, longitude: user.longitude,automatic:localStorage.getItem(automaticLocationKey(user.user_id))==='true' } : null);
  const [message, setMessage] = useState({});
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!location) { setMessage({ type: "error", text: "Select a location from the suggestions first." }); return; }
    setBusy(true);
    try {
      const automatic=location.automatic??(localStorage.getItem(automaticLocationKey(user.user_id))==='true');
      saveLocationMode(user.user_id,automatic);
      const updated = await api("/users/me/location", { method: "PUT", token, body: {name:location.name,latitude:location.latitude,longitude:location.longitude} });
      onUserUpdated(updated); setEditing(false);
      setMessage({ type: "success", text: `Your location was updated. ${automatic?'Automatic refresh is enabled on this browser.':'This manually selected location stays fixed.'}` });
    } catch (error) { setMessage({ type: "error", text: error.message }); }
    finally { setBusy(false); }
  };
  return <section className="content-section narrow-section"><PageHeader eyebrow="Account settings · private" title={user.name} description={`@${user.username}`} /><div className="profile-card"><span className="profile-avatar">{user.name.slice(0, 1).toUpperCase()}</span><div><h2>{user.name}</h2><p>{user.email}</p></div><dl><div><dt>Location</dt><dd>{user.location_name || (user.latitude != null ? "Saved location (name unavailable)" : "Not provided")}</dd></div><div><dt>Privacy</dt><dd>Your coordinates are used privately for distance calculations and are never shown in public copy results.</dd></div></dl><Alert type={message.type}>{message.text}</Alert>{editing ? <div className="profile-location-editor"><LocationPicker value={location} onChange={setLocation} /><div className="modal__actions"><Button variant="ghost" onClick={() => { setEditing(false); setLocation(user.location_name ? { name: user.location_name, latitude: user.latitude, longitude: user.longitude } : null); }}>Cancel</Button><Button onClick={save} disabled={busy || !location}>{busy ? "Saving…" : "Save location"}</Button></div></div> : <Button variant="ghost" onClick={() => setEditing(true)}>Update location</Button>}<Button variant="ghost" onClick={onLogout}>Sign out</Button></div><ReaderSettings token={token} username={user.username} /></section>;
}

export default function BookaroundApp() {
  const path = useRoute();
  const [session, setSession] = useState({ token: localStorage.getItem(TOKEN_KEY), user: null, loading: true });
  const [restoreError, setRestoreError] = useState("");
  const [restoreAttempt, setRestoreAttempt] = useState(0);
  useEffect(()=>{
    if(!session.user?.user_id||!session.token)return;
    const controller=new AbortController();
    const stop=()=>controller.abort();window.addEventListener('bookaround-location-mode-changed',stop);
    refreshAutomaticLocation(session.token,session.user.user_id,controller.signal,user=>setSession(current=>({...current,user})));
    return()=>{controller.abort();window.removeEventListener('bookaround-location-mode-changed',stop);};
  },[session.user?.user_id,session.token]);
  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) { setSession({ token: null, user: null, loading: false }); return; }
    const controller = new AbortController();
    setSession({ token, user: null, loading: true }); setRestoreError("");
    api("/auth/me", { token, signal: controller.signal }).then((user) => {
      if (!controller.signal.aborted && localStorage.getItem(TOKEN_KEY) === token) setSession({ token, user, loading: false });
    }).catch((error) => {
      if (controller.signal.aborted || localStorage.getItem(TOKEN_KEY) !== token) return;
      if (error.status === 401) { localStorage.removeItem(TOKEN_KEY); setSession({ token: null, user: null, loading: false }); }
      else { setSession({ token, user: null, loading: false }); setRestoreError(error.message); }
    });
    return () => controller.abort();
  }, [restoreAttempt]);
  useEffect(() => {
    const expire = (event) => {
      if (event.detail !== session.token) return;
      localStorage.removeItem(TOKEN_KEY); setSession({ token: null, user: null, loading: false });
    };
    const storage = (event) => { if (event.key === TOKEN_KEY && event.newValue !== session.token) { setSession({ token: null, user: null, loading: false }); } };
    window.addEventListener("bookaround-session-expired", expire);
    window.addEventListener("storage", storage);
    return () => { window.removeEventListener("bookaround-session-expired", expire); window.removeEventListener("storage", storage); };
  }, [session.token]);
  const authenticate = (token, user) => { setSession({ token, user, loading: false }); go("/home"); };
  const logout = () => { localStorage.removeItem(TOKEN_KEY); setRestoreError(""); setSession({ token: null, user: null, loading: false }); };
  const content = useMemo(() => {
    if(path==='/home/available')return <AvailableBooks token={session.token} user={session.user} full/>;
    if (path.startsWith("/books/")) return <BookDetailsPage key={`${session.user?.user_id}-${path.split('/')[2]}`} token={session.token} bookId={path.split("/")[2]} />;
    if (path === "/lend") return <LendPage token={session.token} />;
    if (path.split("?")[0] === "/borrow-lend") return <BorrowLendPage token={session.token} />;
    if (path === "/discover") return <DiscoverPage key={session.user?.user_id} token={session.token} userId={session.user?.user_id} />;
    if (path.startsWith("/bookshelf/books/")) return <ReadingCompanion key={`${session.user?.user_id}-${path.split("/")[3]}`} token={session.token} bookId={path.split("/")[3]} />;
    if (path.split("?")[0] === "/bookshelf/memories") return <ReadingMemories key={`${session.user?.user_id}-${path}`} token={session.token} initialBookId={new URLSearchParams(path.split('?')[1]).get('book_id') || ''} />;
    if (path.startsWith('/community/readers/')) return <PublicReader key={`${session.user?.user_id}-${path}`} token={session.token} username={path.split('?')[0].split('/')[3]} />;
    if (path.split("?")[0] === "/bookshelf") return <BookshelfPage token={session.token} />;
    if (["/community", "/community/readers"].includes(path.split("?")[0])) return <CommunityHub token={session.token} user={session.user} path={path.split("?")[0]} />;
    if (path === "/profile") return <ProfilePage user={session.user} token={session.token} onUserUpdated={(user) => setSession((current) => ({ ...current, user }))} onLogout={logout} />;
    return <HomePage token={session.token} user={session.user} />;
  }, [path, session.token, session.user]);
  if (session.loading) return <div className="boot-screen"><span className="brand__mark">b</span><Spinner label="Opening bookaround…" /></div>;
  if (restoreError) return <main className="boot-screen"><Alert>{restoreError}</Alert><Button onClick={() => setRestoreAttempt(value => value + 1)}>Retry connection</Button><Button variant="ghost" onClick={logout}>Sign out</Button></main>;
  if (!session.user) return <AuthPage onAuthenticated={authenticate} />;
  return <ViewStateProvider key={session.token}><AppShell key={session.user.user_id} path={path} user={session.user} onLogout={logout}><ShelfActionsProvider key={path} token={session.token}>{content}</ShelfActionsProvider></AppShell></ViewStateProvider>;
}
