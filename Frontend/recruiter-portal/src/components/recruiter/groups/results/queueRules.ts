// pure rules behind the review queue, the server stays the authority

export type ResultStage = 'assessment' | 'ai_interview' | 'live_interview';
export type Decision = 'advanced' | 'held' | 'rejected';
export type GradingStatus =
    | 'not_started' | 'in_progress' | 'not_completed' | 'grading' | 'graded' | 'needs_review' | 'grading_failed';

export interface ResultItem {
    application_id: string;
    candidate_id: string;
    name: string;
    email: string;
    grading_status: GradingStatus;
    ai_score: number | null;
    human_score: number | null;
    human_score_reason: string | null;
    effective_score: number | null;
    verdict: 'not_graded' | 'meets' | 'below';
    grading_error: string | null;
    decision: Decision | 'undecided';
    decision_reason: string | null;
    decided_by_name: string | null;
    decision_at: string | null;
    sent_at: string | null;
    can_undo: boolean;
    evidence_url: string | null;
    // why it has no score, not sent by the api yet
    review_reason?: string | null;
    // the plan of a live interview that is still open
    interview_at?: string | null;
    interview_time_zone?: string | null;
    interview_minutes?: number | null;
    meeting_link?: string | null;
}

export interface ResultsResponse {
    stage: string;
    pass_mark: number | null;
    counts: Record<TabKey, number>;
    items: ResultItem[];
}

export interface ResultEvent {
    id: string;
    type: string;
    from_value: string | null;
    to_value: string | null;
    reason: string | null;
    actor_type: 'person' | 'system' | 'ai';
    actor_name?: string | null;
    created_at: string;
}

export interface CloseResponse {
    unfinished?: { application_id: string; name: string }[];
}

export type TabKey = 'needs_you' | 'ready' | 'held' | 'decided' | 'not_completed';
export const TABS: { key: TabKey; label: string }[] = [
    { key: 'needs_you', label: 'Needs you' },
    { key: 'ready', label: 'Ready to decide' },
    { key: 'held', label: 'On hold' },
    { key: 'decided', label: 'Decided' },
    { key: 'not_completed', label: 'Not completed' },
];

export function resultStage(stageKey: string): ResultStage {
    return stageKey.replace(/-/g, '_') as ResultStage;
}

export function tabOf(item: ResultItem): TabKey | null {
    if (item.decision === 'held') return 'held';
    if (item.decision !== 'undecided') return 'decided';
    switch (item.grading_status) {
        case 'grading_failed':
        case 'needs_review':
            return 'needs_you';
        case 'graded':
            return 'ready';
        case 'not_completed':
            return 'not_completed';
        default:
            return null; // still working or being graded
    }
}

// only the server knows why, never inferred here
export const waitsForChecks = (item: ResultItem) =>
    item.effective_score === null && item.review_reason === 'checks_not_approved';

export interface DecisionCheck {
    // names of people who cannot be advanced until someone scores them
    blocked: string[];
    needsReason: boolean;
}

export function checkDecision(decision: Decision, items: ResultItem[]): DecisionCheck {
    const blocked = decision === 'advanced' ? items.filter((i) => i.effective_score === null).map((i) => i.name) : [];
    const needsReason = decision === 'rejected' || (decision === 'advanced' && items.some((i) => i.verdict === 'below'));
    return { blocked, needsReason };
}

export function parseScore(value: string): number | null {
    if (!value.trim()) return null;
    const n = Number(value);
    return Number.isFinite(n) && n >= 0 && n <= 100 ? n : null;
}

// hold is never sent
export function sendable(items: ResultItem[]): ResultItem[] {
    return items.filter((i) => (i.decision === 'advanced' || i.decision === 'rejected') && !i.sent_at);
}

export function describeResult(item: ResultItem, passMark: number | null): string {
    if (waitsForChecks(item)) return 'No score. Checks not approved';
    if (item.effective_score === null) {
        const why = item.grading_error
            || (item.grading_status === 'needs_review' ? 'Needs a person to score it' : '')
            || item.grading_status.replace(/_/g, ' ');
        return `No score. ${why}`;
    }
    const verdict = item.verdict === 'not_graded' || passMark === null
        ? ''
        : `, ${item.verdict === 'meets' ? 'meets' : 'below'} the ${passMark}% pass mark`;
    const human = item.human_score === null
        ? ''
        : `. Scored by a person: ${item.human_score_reason ?? 'no reason given'}`
            + (item.ai_score === null ? '' : ` (AI: ${item.ai_score}%)`);
    return `${item.effective_score}%${verdict}${human}`;
}

const cell = (value: unknown) => {
    let text = value === null || value === undefined ? '' : String(value);
    // spreadsheets run cells that start like a formula
    if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return `"${text.replace(/"/g, '""')}"`;
};

export function toCsv(items: ResultItem[]): string {
    const rows = items.map((i) =>
        [i.name, i.email, i.grading_status, i.effective_score, i.decision, i.decision_reason].map(cell).join(','));
    return ['Name,Email,Grading,Score,Decision,Reason', ...rows].join('\n');
}
