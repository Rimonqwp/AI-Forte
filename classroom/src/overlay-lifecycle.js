// Exiting and entering dialogs can overlap. Releasing one must not unlock the
// document (or steal focus) while the next dialog is already active.
export function createScrollLock(doc) {
  let owners = 0, original;
  return () => {
    if (owners++ === 0) { original = doc.body.style.overflow; doc.body.style.overflow = 'hidden'; }
    let released = false;
    return () => {
      if (released) return;
      released = true;
      if (--owners === 0) doc.body.style.overflow = original;
    };
  };
}

let acquire;
export function lockPageScroll() {
  acquire ||= createScrollLock(document);
  return acquire();
}

export function restoreOverlayFocus(target, closingRoot, doc = document) {
  const active = doc.activeElement;
  if (target?.isConnected && (!active || active === doc.body || closingRoot?.contains(active))) target.focus({preventScroll:true});
}
