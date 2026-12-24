// A private HTTP origin does not expose the secure-context UUID and clipboard APIs.
export function requestId():string {
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
}

export async function writeClipboard(text:string):Promise<void> {
  if (navigator.clipboard?.writeText) return navigator.clipboard.writeText(text);
  // Keep the copy synchronous with the user's click, including inside a modal.
  const previous = document.activeElement as HTMLElement | null;
  const selection = window.getSelection();
  const saved = selection?.rangeCount ? selection.getRangeAt(0).cloneRange() : null;
  const field = document.createElement('textarea');
  field.readOnly = true;
  field.value = text;
  field.style.cssText = 'position:fixed;top:0;left:-9999px;opacity:0';
  (previous?.closest('[role=dialog]') || document.body).appendChild(field);
  try {
    field.focus({preventScroll:true});
    field.select();
    if (!document.execCommand('copy')) throw new Error('Clipboard unavailable');
  } finally {
    field.remove();
    previous?.focus({preventScroll:true});
    if (selection && saved) {
      selection.removeAllRanges();
      selection.addRange(saved);
    }
  }
}
