export interface PendingAction {
    id: string;
    kind: 'note' | 'decision';
    candidates: string[];
    created_at: string;
    payload: {
        content?: string;
        group_id?: string;
        stage?: string;
        application_ids?: string[];
        decision?: 'advanced' | 'held' | 'rejected';
        reason?: string | null;
    };
}

type Api = (path: string, options?: RequestInit) => Promise<unknown>;

/** a decision is applied through the results api first; if that fails the action stays pending */
export async function confirmAction(api: Api, action: PendingAction) {
    if (action.kind === 'decision') {
        const { group_id, stage, application_ids, decision, reason } = action.payload;
        await api(`/recruiter/groups/${group_id}/results/decisions`, {
            method: 'POST',
            body: JSON.stringify({ stage, application_ids, decision, reason: reason || undefined }),
        });
    }
    await api(`/recruiter/mcp/pending-actions/${action.id}/confirm`, { method: 'POST' });
}
