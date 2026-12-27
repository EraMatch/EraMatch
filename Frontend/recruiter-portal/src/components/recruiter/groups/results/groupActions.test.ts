import { describe, it, expect } from 'vitest';
import { canDecide, groupActions, topN, canOpenInterview, type Stage } from './groupActions';
import type { ResultItem } from './queueRules';

const hr = { role: 'hr', userId: 'a', assignedHrId: 'a' };
const tech = { role: 'technical', userId: 't', assignedHrId: 'a' };
const stages = (...l: Stage['lifecycle'][]): Stage[] => l.map((lifecycle, i) => ({ key: `s${i}`, lifecycle }));
const item = (name: string, effective_score: number | null) => ({ name, effective_score }) as ResultItem;

describe('canDecide', () => {
    it('follows the server rule', () => {
        expect(canDecide(hr)).toBe(true);
        expect(canDecide({ ...hr, userId: 'b' })).toBe(false);
        expect(canDecide({ ...hr, userId: 'b', assignedHrId: null })).toBe(true);
        expect(canDecide(tech)).toBe(false);
    });
});

describe('groupActions', () => {
    it('lets a technical recruiter start only the first stage that is next in line', () => {
        const list = stages('closed_awaiting_decision', 'configured_not_started', 'configured_not_started');
        expect(groupActions(tech, 'active', list, 's1').start).toBe(true);
        expect(groupActions(tech, 'active', list, 's2').start).toBe(false);
        expect(groupActions(tech, 'active', list, 's0').next).toBe('s1');
        expect(groupActions(hr, 'active', list, 's1').start).toBe(false);
    });
    it('offers no start while a stage runs', () => {
        const list = stages('active', 'configured_not_started');
        expect(groupActions(tech, 'active', list, 's1').start).toBe(false);
        expect(groupActions(tech, 'active', list, 's0').close).toBe(true);
        expect(groupActions(hr, 'active', list, 's0').close).toBe(false);
    });
    it('offers archive to the decider once every stage is closed', () => {
        const done = stages('closed_awaiting_decision', 'closed_awaiting_decision');
        expect(groupActions(hr, 'active', done, 's0').archive).toBe(true);
        expect(groupActions(tech, 'active', done, 's0').archive).toBe(false);
        expect(groupActions(hr, 'active', stages('closed_awaiting_decision', 'active'), 's0').archive).toBe(false);
        expect(groupActions(hr, 'active', [], 'overview').archive).toBe(false);
    });
    it('offers nothing that changes an archived group', () => {
        const a = groupActions(hr, 'archived', stages('closed_awaiting_decision'), 's0');
        expect([a.decide, a.manage, a.archive, a.setup, a.start, a.close, a.next]).toEqual([false, false, false, false, false, false, null]);
    });
});

describe('topN', () => {
    const list = [item('c', 70), item('none', null), item('a', 90), item('b', 70), item('d', 0)];
    const names = (n: number) => topN(list, n).map((i) => i.name);
    it('includes everyone tied at the cut', () => {
        expect(names(2)).toEqual(['a', 'c', 'b']);
    });
    it('never picks someone without a score, and keeps a real zero', () => {
        expect(names(10)).toEqual(['a', 'c', 'b', 'd']);
    });
    it('picks nobody for a bad n', () => {
        expect([names(0), names(1.5), names(NaN)]).toEqual([[], [], []]);
    });
});

describe('canOpenInterview', () => {
    it('skips held and rejected people', () => {
        const by = (decision: string) => canOpenInterview({ decision } as ResultItem);
        expect(['undecided', 'advanced', 'held', 'rejected'].map(by)).toEqual([true, true, false, false]);
    });
});
