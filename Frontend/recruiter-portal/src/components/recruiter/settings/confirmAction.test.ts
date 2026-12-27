import { describe, expect, it, vi } from 'vitest';
import { confirmAction, type PendingAction } from './confirmAction';

const decision: PendingAction = {
    id: 'a1',
    kind: 'decision',
    candidates: ['Sam'],
    created_at: '2026-01-01T00:00:00Z',
    payload: { group_id: 'g', stage: 'assessment', application_ids: ['x'], decision: 'advanced', reason: null },
};

describe('confirmAction', () => {
    it('applies the decision, then marks the action confirmed', async () => {
        const api = vi.fn().mockResolvedValue({});
        await confirmAction(api, decision);
        expect(api.mock.calls.map((c) => c[0])).toEqual([
            '/recruiter/groups/g/results/decisions',
            '/recruiter/mcp/pending-actions/a1/confirm',
        ]);
    });

    it('leaves the action pending when the decision is refused', async () => {
        const api = vi.fn().mockRejectedValue(new Error('422'));
        await expect(confirmAction(api, decision)).rejects.toThrow('422');
        expect(api).toHaveBeenCalledTimes(1);
    });
});
