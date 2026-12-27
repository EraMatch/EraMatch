import { describe, it, expect } from 'vitest';
import { tabOf, checkDecision, parseScore, sendable, describeResult, toCsv, resultStage, type ResultItem } from './queueRules';
import { ApiError } from '../../../../services/apiError';

const item = (over: Partial<ResultItem> = {}): ResultItem => ({
    application_id: 'a', candidate_id: 'c', name: 'Mona', email: 'm@example.test', grading_status: 'graded',
    ai_score: 80, human_score: null, human_score_reason: null, effective_score: 80, verdict: 'meets',
    grading_error: null, decision: 'undecided', decision_reason: null, decided_by_name: null,
    decision_at: null, sent_at: null, can_undo: false, evidence_url: null, ...over,
});

describe('review queue', () => {
    it('never puts a failed grading with the graded ones', () => {
        expect(tabOf(item({ grading_status: 'grading_failed', effective_score: null }))).toBe('needs_you');
        expect(tabOf(item({ grading_status: 'grading' }))).toBeNull();
        expect(tabOf(item({ grading_status: 'not_completed' }))).toBe('not_completed');
        expect(tabOf(item({ decision: 'held', grading_status: 'grading_failed' }))).toBe('decided');
    });

    it('asks for a score and a reason where the rules need them', () => {
        expect(checkDecision('advanced', [item({ effective_score: null, name: 'Omar' })]).blocked).toEqual(['Omar']);
        expect(checkDecision('advanced', [item({ verdict: 'below' })]).needsReason).toBe(true);
        expect(checkDecision('advanced', [item()]).needsReason).toBe(false);
        expect(checkDecision('rejected', [item()]).needsReason).toBe(true);
        expect(checkDecision('held', [item({ verdict: 'below' })]).needsReason).toBe(false);
    });

    it('shows a real zero as a score', () => {
        expect(describeResult(item({ effective_score: 0, verdict: 'below' }), 50)).toBe('0%, below the 50% pass mark');
        expect(describeResult(item({ effective_score: null, grading_error: 'AI timeout' }), 50)).toBe('No score. AI timeout');
    });

    it('says checks are not approved only when the server says so', () => {
        const waiting = item({ grading_status: 'needs_review', effective_score: null });
        expect(describeResult(waiting, 50)).toBe('No score. Needs a person to score it');
        expect(describeResult({ ...waiting, review_reason: 'checks_not_approved' }, 50)).toBe('No score. Checks not approved');
    });

    it('never sends hold and validates scores', () => {
        const items = [item({ decision: 'held' }), item({ decision: 'rejected' }), item({ decision: 'advanced', sent_at: 'x' })];
        expect(sendable(items).map((i) => i.decision)).toEqual(['rejected']);
        expect([parseScore(''), parseScore('101'), parseScore('0'), parseScore('abc')]).toEqual([null, null, 0, null]);
        expect(resultStage('ai-interview')).toBe('ai_interview');
    });

    it('escapes formula cells in the export', () => {
        expect(toCsv([item({ name: '=SUM(A1)' })])).toContain('"\'=SUM(A1)"');
    });

    it('keeps the server message and ids from a refused decision', () => {
        const error = new ApiError(422, 'Unprocessable', { code: 'no_score', message: 'Score first', application_ids: ['a'] });
        expect([error.message, error.code, error.applicationIds]).toEqual(['API Error: Score first', 'no_score', ['a']]);
    });
});
