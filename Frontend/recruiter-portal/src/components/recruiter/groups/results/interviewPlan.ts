// date, length and link of a live interview, the server checks them again
import type { ResultItem } from './queueRules';

export interface PlanForm { when: string; minutes: string; link: string }

const two = (n: number) => String(n).padStart(2, '0');

// an input of type datetime-local has no zone, it always means this browser's
export function toLocalInput(iso?: string | null): string {
    if (!iso) return '';
    const d = new Date(iso);
    return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
}

export const myTimeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

// only one person has a plan to start from
export function planOf(people: ResultItem[]): PlanForm {
    const one = people.length === 1 ? people[0] : undefined;
    return { when: toLocalInput(one?.interview_at), minutes: String(one?.interview_minutes ?? 60), link: one?.meeting_link ?? '' };
}

export function planProblem({ when, minutes, link }: PlanForm, now = new Date()): string | null {
    if (when && new Date(when) <= now) return 'Pick a time in the future.';
    const n = Number(minutes);
    if (when && (!Number.isInteger(n) || n < 5 || n > 480)) return 'The length must be 5 to 480 minutes.';
    if (link.trim() && !/^https:\/\/[^\s/]+\S*$/.test(link.trim())) return 'The meeting link must start with https://';
    return null;
}

export function toRequest(applicationId: string, { when, minutes, link }: PlanForm) {
    return {
        application_id: applicationId,
        scheduled_at: when ? new Date(when).toISOString() : null,
        time_zone: when ? myTimeZone() : null,
        duration_minutes: when ? Number(minutes) : undefined,
        meeting_link: link.trim() || null,
    };
}

export const describePlan = (i: ResultItem) =>
    i.interview_at
        ? `Interview ${new Date(i.interview_at).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}, ${i.interview_minutes ?? 60} minutes`
        : '';
