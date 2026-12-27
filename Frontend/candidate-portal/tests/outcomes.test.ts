import { test } from 'node:test';
import assert from 'node:assert/strict';
import { describeOutcome } from '../src/utils/outcomes.ts';

test('server next step wins and an unknown state reads as under review', () => {
    assert.equal(describeOutcome({ state: 'offer', next_step: 'Reply by Friday' }).next, 'Reply by Friday');
    assert.equal(describeOutcome({ state: 'weird' as never, next_step: null }).label, 'Under review');
});
