import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canAnswerOffer, describeOutcome, outcomeFor } from '../src/utils/outcomes.ts';

test('server next step wins and an unknown state reads as under review', () => {
    assert.equal(describeOutcome({ state: 'offer', next_step: 'Reply by Friday' }).next, 'Reply by Friday');
    assert.equal(describeOutcome({ state: 'weird' as never, next_step: null }).label, 'Under review');
});

test('only an open offer can be answered', () => {
    assert.equal(canAnswerOffer({ offer_id: '1', offer_status: 'sent' }), true);
    for (const offer_status of ['accepted', 'declined', 'expired', null] as const) {
        assert.equal(canAnswerOffer({ offer_id: '1', offer_status }), false);
    }
});

test('home never shows the outcome of another application', () => {
    const outcomes = [{ position_title: 'a' }, { position_title: 'b' }] as never;
    assert.equal(outcomeFor(outcomes, 'b')?.position_title, 'b');
    assert.equal(outcomeFor(outcomes, 'c'), undefined);
});
