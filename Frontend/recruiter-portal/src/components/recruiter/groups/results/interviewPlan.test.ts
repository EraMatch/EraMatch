import { describe, it, expect } from 'vitest';
import { describePlan, planOf, planProblem, toLocalInput, toRequest } from './interviewPlan';
import type { ResultItem } from './queueRules';

const person = (over: Partial<ResultItem>) => ({ application_id: 'a', name: 'Mona', ...over }) as ResultItem;
const now = new Date('2027-01-02T10:00:00Z');
const later = toLocalInput('2027-01-05T10:00:00Z');

describe('interview plan', () => {
    it('sends back the same moment it was given', () => {
        expect(toRequest('a', { when: later, minutes: '45', link: ' https://meet.example.com/a ' })).toMatchObject({
            scheduled_at: '2027-01-05T10:00:00.000Z', duration_minutes: 45, meeting_link: 'https://meet.example.com/a',
        });
    });

    it('sends no date when they can join at any time', () => {
        expect(toRequest('a', { when: '', minutes: '60', link: '' })).toMatchObject({ scheduled_at: null, time_zone: null, meeting_link: null });
    });

    it('refuses what the server would refuse', () => {
        const ok = { when: later, minutes: '60', link: '' };
        expect(planProblem(ok, now)).toBeNull();
        expect(planProblem({ ...ok, when: toLocalInput('2027-01-01T10:00:00Z') }, now)).toMatch('future');
        expect(planProblem({ ...ok, minutes: '4' }, now)).toMatch('5 to 480');
        for (const link of ['http://a.b', 'javascript:alert(1)', 'https://', 'https://a b']) {
            expect(planProblem({ ...ok, link }, now)).toMatch('https');
        }
    });

    it('starts from the saved plan for one person only', () => {
        const mona = person({ interview_at: '2027-01-05T10:00:00Z', interview_minutes: 30 });
        expect(planOf([mona])).toEqual({ when: later, minutes: '30', link: '' });
        expect(planOf([mona, mona]).when).toBe('');
        expect(describePlan(mona)).toMatch('30 minutes');
        expect(describePlan(person({}))).toBe('');
    });
});
