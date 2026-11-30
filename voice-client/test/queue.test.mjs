import test from 'node:test';
import assert from 'node:assert/strict';
import BlockingQueue from '../vendor/xiaozhi-blocking-queue.js';

test('unaltered official XiaoZhi queue: FIFO snapshot, capacity and clear', async () => {
  const q = new BlockingQueue();
  q.enqueue('a');
  q.enqueue('b', 'c');
  assert.equal(q.length, 3);
  assert.deepEqual(await q.dequeue(), ['a','b','c']);
  assert.equal(q.length, 0);
  q.enqueue(1);
  q.clear();
  assert.equal(q.length, 0);
});

test('unaltered official XiaoZhi queue: producer wakes a pending consumer', async () => {
  const q = new BlockingQueue();
  const p = q.dequeue(1);
  q.enqueue('packet');
  assert.deepEqual(await p, ['packet']);
  assert.equal(q.length, 0);
});

test('unaltered official XiaoZhi queue: partial batch drains on bounded timeout', async () => {
  const q = new BlockingQueue();
  q.enqueue(1);
  const p = q.dequeue(3, 12);
  assert.deepEqual(await p, [1]);
  assert.equal(q.length, 0);
});

// Upstream clear() does NOT wake a pending dequeue(). Do not use indefinite
// dequeue() inside a call that must be cancelled; P1-2 must prove session stop.
