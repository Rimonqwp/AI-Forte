import test from 'node:test';
import assert from 'node:assert/strict';
import { createScrollLock, restoreOverlayFocus } from '../src/overlay-lifecycle.js';

test('an exiting dialog cannot unlock a newly opened dialog, regardless of cleanup order', () => {
  for (const reverse of [false, true]) {
    const doc = {body:{style:{overflow:'auto'}}};
    const acquire = createScrollLock(doc), first = acquire(), second = acquire();
    (reverse ? second : first)();
    assert.equal(doc.body.style.overflow, 'hidden');
    (reverse ? first : second)();
    assert.equal(doc.body.style.overflow, 'auto');
  }
});

test('duplicate cleanup is safe and later dialogs preserve the original overflow', () => {
  const doc = {body:{style:{overflow:''}}};
  const acquire = createScrollLock(doc), release = acquire();
  release(); release();
  const next = acquire();
  assert.equal(doc.body.style.overflow, 'hidden');
  next(); assert.equal(doc.body.style.overflow, '');
});

test('closing an old dialog does not take focus from the next dialog', () => {
  let focused = 0;
  const target = {isConnected:true,focus:()=>focused++}, oldInput = {}, newDialog = {};
  const root = {contains:element=>element === oldInput};
  const doc = {body:{},activeElement:newDialog};
  restoreOverlayFocus(target, root, doc); assert.equal(focused, 0);
  doc.activeElement = oldInput;
  restoreOverlayFocus(target, root, doc); assert.equal(focused, 1);
  doc.activeElement = doc.body;
  restoreOverlayFocus(target, root, doc); assert.equal(focused, 2);
  target.isConnected = false;
  restoreOverlayFocus(target, root, doc); assert.equal(focused, 2);
});
