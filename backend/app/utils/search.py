"""Search-only normalization. Never use this to store conversation text."""
import re
import unicodedata
from difflib import SequenceMatcher

from app.schemas.book import compact_isbn


def normalize_search(value: str | None) -> str:
    # Keep internal punctuation (C++, O'Reilly, ISBN hyphens), letters and marks.
    # Sentence stops commonly added by speech recognition are query boundaries.
    text = unicodedata.normalize("NFC", value or "").strip()
    text = re.sub(r"[.!?。！？।॥…]+$", "", text).strip()
    # Use the same lowercase operation as PostgreSQL catalogue matching.
    return " ".join(text.lower().split())


def escape_like(value: str) -> str:
    """A reader's percent/underscore is literal, never a SQL wildcard."""
    return value.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


STOPWORDS = {'a','an','and','are','as','at','be','by','for','from','in','is','it',
             'of','on','or','that','the','this','to','with','में','और','की','का','के'}
UNITS = dict(zip('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(), range(20)))
TENS = dict(zip('twenty thirty forty fifty sixty seventy eighty ninety'.split(), range(20,100,10)))
SCALES = {'hundred':100,'thousand':1000,'million':1000000,'billion':1000000000}


def search_key(value):
    """An alternate matching key; never replace stored/display/embedding text.

    Keep distinguishing symbols in C++, C#, percentages and literal underscores.
    Treat other punctuation as word boundaries, retaining Unicode letters/marks.
    Cardinal-number folding is generic English grammar, not title mappings.
    """
    text = re.sub(r'(?<=\d),(?=\d{3}(?:\D|$))','',normalize_search(value))
    words = ''.join(' ' if unicodedata.category(c)[0] in 'PS' and c not in '+#%_' else c for c in text).split()
    result=[]; index=0
    while index<len(words):
        word=words[index]
        if word=='a' and index+1<len(words) and words[index+1] in SCALES:
            index+=1; word=words[index]
        if word not in UNITS and word not in TENS and word not in SCALES:
            result.append(str(int(word)) if word.isdecimal() else word); index+=1; continue
        total=current=0; previous_kind=None
        while index<len(words):
            word=words[index]
            if word in UNITS:
                if previous_kind=='unit': break
                current+=UNITS[word]; previous_kind='unit'
            elif word in TENS:
                if previous_kind in {'unit','tens'}: break
                current+=TENS[word]; previous_kind='tens'
            elif word=='hundred': current=max(current,1)*100; previous_kind='scale'
            elif word in SCALES: total+=max(current,1)*SCALES[word]; current=0; previous_kind='scale'
            elif word=='and' and index+1<len(words) and words[index+1] in (UNITS|TENS):
                index+=1; continue
            else: break
            index+=1
        result.append(str(total+current))
    return ' '.join(result)


def close_token(query, candidate):
    if query==candidate: return True
    # Never fuzz numbers, significant symbols or short words (C vs C++, 1 vs 10).
    if min(len(query),len(candidate))<4 or not query.isalpha() or not candidate.isalpha(): return False
    if candidate.startswith(query): return True
    allowance=1 if max(len(query),len(candidate))<9 else 2
    if abs(len(query)-len(candidate))>allowance: return False
    # Bounded optimal-string-alignment distance also covers adjacent transpositions.
    previous=list(range(len(candidate)+1)); before=None
    for i,left in enumerate(query,1):
        current=[i]
        for j,right in enumerate(candidate,1):
            cost=0 if left==right else 1
            value=min(current[-1]+1,previous[j]+1,previous[j-1]+cost)
            if before is not None and j>1 and left==candidate[j-2] and query[i-2]==right:
                value=min(value,before[j-2]+1)
            current.append(value)
        if min(current)>allowance: return False
        before,previous=previous,current
    return previous[-1]<=allowance


def rank_catalogue(query, title, authors=(), subjects=(), isbns=(), *, require_all=False):
    raw=normalize_search(query); key=search_key(raw); title_key=search_key(title)
    author_keys=[search_key(a) for a in authors or [] if a]
    subject_keys=[search_key(s) for s in subjects or [] if s]
    isbn=compact_isbn(raw)
    exact_isbn=bool(isbn and isbn in isbns)
    if isbn and len(isbn) in (10,13) and not exact_isbn:
        return None,(False,)*4
    exact_title=bool(key and key==title_key)
    exact_author=bool(key and key in author_keys)
    tokens={t for t in key.split() if t not in STOPWORDS} or set(key.split())
    fuzzy=len(tokens)<=8 and len(key)<=100
    def covers(value, allow_fuzzy=True):
        values=value.split()
        return bool(tokens) and all(t in values or (allow_fuzzy and fuzzy and any(close_token(t,v) for v in values)) for t in tokens)
    literal=bool(raw and any(raw in normalize_search(v) for v in [title,*(authors or []),*(subjects or [])] if v))
    title_match=covers(title_key)
    author_match=any(covers(v) for v in author_keys)
    subject_match=any(covers(v,False) for v in subject_keys)
    protected={t for t in tokens if any(c.isdigit() or c in '+#%_' for c in t)}
    strong_title=not exact_title and bool(key) and protected<=set(title_key.split()) and (title_match or (len(title_key)>=4 and title_key in key)
        or (len(key)>=4 and SequenceMatcher(None,key,title_key).ratio()>=.84))
    if require_all and not (exact_isbn or literal or strong_title or title_match or author_match or subject_match):
        return None,(exact_isbn,exact_title,exact_author,strong_title)
    overlap=lambda value:len(tokens & set(value.split()))/max(len(tokens),1)
    score=overlap(title_key)*6+max((overlap(v) for v in author_keys),default=0)*4+max((overlap(v) for v in subject_keys),default=0)*2
    if key and any(key in v for v in author_keys): score+=3
    if key and any(key in v for v in subject_keys): score+=1.5
    if author_match and not exact_author:score+=2
    score+=100*exact_isbn+50*exact_title+20*exact_author+10*strong_title
    if literal and not score: score=1
    return (score if score>0 else None),(exact_isbn,exact_title,exact_author,strong_title)


def match_priority(flags):
    return next((4-i for i,flag in enumerate(flags) if flag),0)
