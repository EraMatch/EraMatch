// rules for grading check sets, shapes follow /recruiter/grading/checks

export interface Check { id?: string; text: string; weight: number | string }

export interface CheckSet {
    check_set_id: string;
    version: number;
    status: 'draft' | 'approved';
    checks: Check[];
    model: string | null;
    approved_by_user_id: string | null;
    approved_by_name?: string | null; // not sent by the api yet
    approved_at: string | null;
}

export interface GradedQuestion {
    text: string;
    rubric: string | null;
    reference: string | null;
}

export const MIN_CHECKS = 4;
export const MAX_CHECKS = 8;

const asText = (value: unknown): string | null =>
    typeof value === 'string' ? value : value ? JSON.stringify(value) : null;

// the question text must match what the grader looks up, so it is never rewritten here
function unique(questions: GradedQuestion[]): GradedQuestion[] {
    return [...new Map(questions.filter((q) => q.text.trim()).map((q) => [q.text, q])).values()];
}

export function essayQuestions(assessment: any): GradedQuestion[] {
    return unique((assessment?.sections ?? [])
        .flatMap((s: any) => s.variants ?? [])
        .filter((v: any) => v.type === 'essay')
        .map((v: any) => ({ text: v.questionText ?? '', rubric: asText(v.rubric), reference: asText(v.referenceAnswer) })));
}

export function interviewQuestions(interviews: any[] | undefined): GradedQuestion[] {
    return unique((interviews ?? [])
        .filter((i) => i.interview_type === 'recorded')
        .flatMap((i) => {
            const q = i.questions;
            return Array.isArray(q) ? q : q?.items ?? q?.questions ?? [];
        })
        .map((q: any) => (typeof q === 'string'
            ? { text: q, rubric: null, reference: null }
            : { text: q.text ?? q.question ?? '', rubric: asText(q.rubric), reference: asText(q.reference_answer) })));
}

// versions come newest first
export function summarize(versions: CheckSet[]) {
    const latest = versions[0] ?? null;
    const approved = versions.find((v) => v.status === 'approved') ?? null;
    return { latest, approved };
}

export function checkProblem(checks: Check[]): string | null {
    if (checks.length < MIN_CHECKS || checks.length > MAX_CHECKS) return `Use ${MIN_CHECKS} to ${MAX_CHECKS} checks.`;
    const bad = checks.findIndex((c) => !c.text.trim() || !(Number(c.weight) > 0 && Number.isFinite(Number(c.weight))));
    return bad === -1 ? null : `Check ${bad + 1} needs text and a weight above 0.`;
}

export function isEdited(checks: Check[], saved: Check[]): boolean {
    const plain = (list: Check[]) => JSON.stringify(list.map((c) => [c.text.trim(), Number(c.weight)]));
    return plain(checks) !== plain(saved);
}

export const payload = (checks: Check[]) => checks.map((c) => ({ text: c.text.trim(), weight: Number(c.weight) }));

// a question counts as missing until some version of it is approved
export const missingCount = (all: CheckSet[][]) => all.filter((v) => !summarize(v).approved).length;

// server times are utc without a zone
export const serverDate = (value: string) => new Date(/(z|[+-]\d\d:?\d\d)$/i.test(value) ? value : `${value}Z`);
