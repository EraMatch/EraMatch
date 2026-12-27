// what each role may be offered in each state, the server stays the authority
import type { StageLifecycle } from './deriveDefaultStage';
import type { ResultItem } from './queueRules';

export interface Who { role: string; userId: string; assignedHrId: string | null }
export interface Stage { key: string; lifecycle: StageLifecycle }

// same rule as the server: an admin, or the assigned hr, or any hr when nobody is assigned
export const canDecide = ({ role, userId, assignedHrId }: Who) =>
    role === 'admin' || (role === 'hr' && (!assignedHrId || assignedHrId === userId));

export function groupActions(who: Who, groupStatus: string, stages: Stage[], selected: string) {
    const archived = groupStatus === 'archived';
    const decides = !archived && canDecide(who);
    const runs = !archived && (who.role === 'technical' || who.role === 'admin');
    const index = stages.findIndex((s) => s.key === selected);
    const current = stages[index];
    const busy = stages.some((s) => s.lifecycle === 'active');
    const closed = (s: Stage) => s.lifecycle === 'closed_awaiting_decision';
    const startable = (i: number) =>
        !busy && stages[i]?.lifecycle === 'configured_not_started' && stages.slice(0, i).every(closed);
    return {
        archived,
        decide: decides,
        manage: decides,
        archive: decides && stages.length > 0 && stages.every(closed),
        setup: runs,
        start: runs && startable(index),
        close: runs && current?.lifecycle === 'active',
        // the stage to offer right after this one has been decided
        next: runs && current && closed(current) && startable(index + 1) ? stages[index + 1].key : null,
    };
}

// the best n by score, everyone tied with the last one included, nobody without a score
export function topN(items: ResultItem[], n: number): ResultItem[] {
    const scored = items
        .filter((i): i is ResultItem & { effective_score: number } => i.effective_score !== null)
        .sort((a, b) => b.effective_score - a.effective_score);
    if (!Number.isInteger(n) || n < 1 || !scored.length) return [];
    const cut = scored[Math.min(n, scored.length) - 1].effective_score;
    return scored.filter((i) => i.effective_score >= cut);
}

// a live interview can be opened for people who are still moving forward
export const canOpenInterview = (i: ResultItem) => i.decision === 'undecided' || i.decision === 'advanced';
