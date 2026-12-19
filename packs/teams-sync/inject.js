// Teams sync page observer. Evaluated by the daemon (Runtime.evaluate); reports through the CDP binding __sxEmit.
// Passive: it only reads the page. No HTML injection, no style injection (Trusted Types safe), nothing is ever written to Teams.
(() => {
  if (window.__sxObserver) return 'already running';
  const SEL = {
    message: '[data-tid="chat-pane-message"][data-mid]',
    author: '[data-tid="message-author-name"]',
    title: '[data-tid="chat-title"]',
    quote: '[data-tid="quoted-reply-card"]',
    quotePreview: '[data-tid="quoted-reply-preview-content"]',
    tombstone: '[data-tid="message-tombstone"]',
    attachment: '[data-tid*="attachment"], [data-tid*="file-card"], [data-tid*="fileCard"], [data-tid*="file-preview"]',
    skip: '[data-tid="quoted-reply-card"], [data-tid="message-actions-menu-hidden-button"], [data-tid="diverse-reaction-summary"], ' +
      '[data-tid="message-undo-delete-btn"], [data-tid="message-tombstone"], button',
    caption: '[data-tid="closed-caption-text"], [data-tid="transcript-message"], [data-tid="transcript-text"]',
    captionAuthor: '[data-tid="author"], [data-tid="transcript-author"]',
    row: 'li, [role="listitem"], .ui-chat__item',
  };
  const emit = (kind, payload) => {
    try { window.__sxEmit(JSON.stringify({ kind, payload })); } catch (e) { /* binding not ready */ }
  };
  const sent = new Map(); // mid -> text signature already reported
  const sentCaption = new WeakMap(); // caption element -> text already reported

  function bodyText(el) {
    const clone = el.cloneNode(true);
    clone.querySelectorAll(SEL.skip).forEach(n => n.remove());
    return (clone.innerText || '').trim();
  }

  function scanMessages() {
    const title = (document.querySelector(SEL.title)?.innerText || '').trim();
    document.querySelectorAll(SEL.message).forEach(el => {
      const mid = el.getAttribute('data-mid');
      const time = el.querySelector('time[datetime]')?.getAttribute('datetime');
      if (!mid || !time || el.querySelector(SEL.tombstone)) return;
      const text = bodyText(el);
      const attachments = [...el.querySelectorAll(SEL.attachment)].map(a => ({ name: (a.innerText || '').trim().split('\n')[0] || null }));
      el.querySelectorAll('img[src*="/objects/"], img[itemtype*="AMSImage"]').forEach(() => attachments.push({ media: 'image', name: null }));
      const sig = text + '|' + attachments.length;
      if (sent.get(mid) === sig) return;
      sent.set(mid, sig);
      emit('message', {
        mid, ts: time, title, text, attachments,
        author: (el.closest('[data-tid="chat-pane-item"]')?.querySelector(SEL.author) || el.querySelector(SEL.author))?.innerText.trim() || '',
        quote: el.querySelector(SEL.quotePreview)?.innerText.trim() || null,
      });
    });
  }

  function scanCaptions() {
    const title = (document.querySelector(SEL.title)?.innerText || '').trim();
    document.querySelectorAll(SEL.caption).forEach(el => {
      const text = (el.innerText || '').trim();
      if (!text || sentCaption.get(el) === text) return;
      sentCaption.set(el, text);
      const row = el.closest(SEL.row);
      const author = (row?.querySelector(SEL.captionAuthor)?.innerText || '').trim();
      emit('caption', { author, text, title, at: new Date().toISOString() });
    });
  }

  let timer = null;
  const run = () => { timer = null; scanMessages(); scanCaptions(); };
  new MutationObserver(() => { if (!timer) timer = setTimeout(run, 250); })
    .observe(document.documentElement, { childList: true, subtree: true, characterData: true });
  window.__sxObserver = true;
  run();
  return 'observer started';
})();
