import { test } from 'node:test';
import assert from 'node:assert/strict';
import { passwordProblem } from '../src/utils/password.ts';

test('a new password has the limits of the server', () => {
    assert.equal(passwordProblem('long enough', 'long enough'), '');
    assert.match(passwordProblem('short', 'short'), /8 characters/);
    assert.match(passwordProblem('long enough', 'long enougH'), /not the same/);
    assert.match(passwordProblem('م'.repeat(40), 'م'.repeat(40)), /too long/);
});
