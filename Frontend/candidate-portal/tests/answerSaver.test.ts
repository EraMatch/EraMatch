import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createAnswerSaver, resumeIndex, type DraftStore } from '../src/utils/answerSaver.ts';

function memoryStore(): DraftStore {
    const map = new Map<string, string>();
    return {
        getItem: (k) => map.get(k) ?? null,
        setItem: (k, v) => void map.set(k, v),
        removeItem: (k) => void map.delete(k),
    };
}

test('restored answers are never sent back', async () => {
    const sent: string[] = [];
    const saver = createAnswerSaver('s', async (id) => sent.push(id), memoryStore());
    assert.equal(await saver.flush(), true);
    assert.deepEqual(sent, []);
});

test('unsent answers survive a reload and are sent once', async () => {
    const store = memoryStore();
    const offline = createAnswerSaver('s', async () => { throw new Error('offline'); }, store);
    offline.edit('q1', { text: 'draft' });
    assert.equal(await offline.flush(), false);

    const sent: unknown[] = [];
    const reloaded = createAnswerSaver('s', async (id, data) => sent.push([id, data]), store);
    assert.deepEqual(reloaded.drafts(), { q1: { text: 'draft' } });
    assert.equal(await reloaded.flush(), true);
    await reloaded.flush();
    assert.deepEqual(sent, [['q1', { text: 'draft' }]]);
});

test('the latest edit wins while an older one is in flight', async () => {
    const sent: unknown[] = [];
    const saver = createAnswerSaver('s', async (_id, data) => {
        sent.push(data.text);
        if (data.text === 'a') saver.edit('q1', { text: 'ab' });
    }, memoryStore());
    saver.edit('q1', { text: 'a' });
    assert.equal(await saver.flush(), true);
    assert.deepEqual(sent, ['a', 'ab']);
});

test('a second tab does not resend answers it never changed', async () => {
    const store = memoryStore();
    const sent: string[] = [];
    const first = createAnswerSaver('s', async (id) => sent.push(id), store);
    const second = createAnswerSaver('s', async (id) => sent.push(id), store);
    first.edit('q1', { text: 'one' });
    second.edit('q2', { text: 'two' });
    await first.flush();
    await second.flush();
    assert.deepEqual(sent, ['q1', 'q2']);
    assert.equal(store.getItem('answer-drafts:s'), null);
});

test('recorded interview resumes at the first unanswered question', () => {
    assert.equal(resumeIndex(['a', 'b', 'c'], []), 0);
    assert.equal(resumeIndex(['a', 'b', 'c'], [{ question_id: 'a' }]), 1);
    assert.equal(resumeIndex(['a', 'b'], [{ question_id: 'b' }, { question_id: 'a' }]), 2);
});
