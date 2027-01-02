import { test } from 'node:test';
import assert from 'node:assert/strict';
import { canJoin, interviewTime } from '../src/utils/interview.ts';

const at = '2027-01-05T10:00:00Z';
const clock = (time: string) => new Date(`2027-01-05T${time}Z`).getTime();

test('joining opens 15 minutes before the interview', () => {
    assert.equal(canJoin({ interview_at: at }, clock('09:44:59')), false);
    assert.equal(canJoin({ interview_at: at }, clock('09:45:00')), true);
    assert.equal(canJoin({ interview_at: at }, clock('11:00:00')), true);
});

test('without a date they can join at any time', () => {
    assert.equal(canJoin(undefined), true);
    assert.equal(canJoin({ interview_at: null }), true);
    assert.equal(interviewTime({ interview_at: null }), '');
    assert.match(interviewTime({ interview_at: at, interview_minutes: 30 }), /30 minutes/);
});
