import { describe, it, expect } from 'vitest';
import {
    essayQuestions, interviewQuestions, summarize, checkProblem, isEdited, missingCount, serverDate, type CheckSet,
} from './checkRules';

const set = (version: number, status: CheckSet['status']): CheckSet => ({
    check_set_id: String(version), version, status, checks: [], model: null, approved_by_user_id: null, approved_at: null,
});

describe('grading checks', () => {
    it('reads only the questions ai grades, once each, with their text untouched', () => {
        const assessment = { sections: [{ variants: [
            { type: 'essay', questionText: 'Why  queues?', rubric: 'r', referenceAnswer: null },
            { type: 'mcq', questionText: 'pick' },
            { type: 'essay', questionText: 'Why  queues?' },
        ] }] };
        expect(essayQuestions(assessment).map((q) => q.text)).toEqual(['Why  queues?']);
        const interviews = [
            { interview_type: 'recorded', questions: { items: [{ question: 'Tell me', reference_answer: 'x' }, 'Why?'] } },
            { interview_type: 'live_ai', questions: { items: ['no'] } },
        ];
        expect(interviewQuestions(interviews).map((q) => q.text)).toEqual(['Tell me', 'Why?']);
    });

    it('keeps the approved version in force while a newer draft exists', () => {
        const versions = [set(3, 'draft'), set(2, 'approved')];
        expect(summarize(versions).latest?.version).toBe(3);
        expect(summarize(versions).approved?.version).toBe(2);
        expect(missingCount([versions, [set(1, 'draft')], []])).toBe(2);
    });

    it('applies the same limits as the server', () => {
        const four = [1, 2, 3, 4].map((n) => ({ text: `c${n}`, weight: n }));
        expect(checkProblem(four)).toBeNull();
        expect(checkProblem(four.slice(1))).toMatch('4 to 8');
        expect(checkProblem([...four.slice(1), { text: ' ', weight: 1 }])).toMatch('Check 4');
        expect(checkProblem([...four.slice(1), { text: 'x', weight: '0' }])).toMatch('Check 4');
        expect(isEdited([{ text: 'a ', weight: '2' }], [{ id: '1', text: 'a', weight: 2 }])).toBe(false);
    });

    it('reads server times as utc', () => {
        expect(serverDate('2026-12-27T10:00:00').toISOString()).toBe('2026-12-27T10:00:00.000Z');
    });
});
