export function progressPercent(book) {
  if(book.progress_pages!=null)return book.page_length&&book.progress_pages<=book.page_length?Math.round(book.progress_pages/book.page_length*10000)/100:null;
  return book.progress_percent??null;
}

export function progressDraft(book) {
  const mode=book.page_length?'pages':'percent';
  const value=mode==='pages'?(book.progress_pages??(book.progress_percent!=null?Math.round(book.progress_percent*book.page_length/100):'')):(book.progress_percent??'');
  return {...book,progress_mode:mode,progress_value:value,source:book};
}

export function changeProgressMode(draft,mode) {
  let value='';
  if(draft.progress_value!==''&&draft.page_length)value=mode==='percent'?Math.round(Number(draft.progress_value)/draft.page_length*10000)/100:Math.round(Number(draft.progress_value)*draft.page_length/100);
  else if(mode==='pages')value=draft.source.progress_pages??'';
  return {...draft,progress_mode:mode,progress_value:value};
}
