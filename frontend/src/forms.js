// Multiline search/chat composers share native form submission and IME behavior.
export function submitOnEnter(event) {
  if (event.key !== "Enter" || event.shiftKey || event.nativeEvent?.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!event.repeat) event.currentTarget.form?.requestSubmit();
}
