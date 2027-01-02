import type { Outcome } from '../services/candidate.service';

type Plan = Pick<Outcome, 'interview_at' | 'interview_minutes'>;

// same rule as the server, it refuses an early join too
const JOIN_EARLY = 15 * 60 * 1000;

export const canJoin = (plan: Plan | undefined, now = Date.now()) =>
    !plan?.interview_at || now >= new Date(plan.interview_at).getTime() - JOIN_EARLY;

export const interviewTime = (plan: Plan | undefined) =>
    plan?.interview_at
        ? `${new Date(plan.interview_at).toLocaleString([], {
            weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
        })}, ${plan.interview_minutes ?? 60} minutes`
        : '';
