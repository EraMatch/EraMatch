import type { Outcome } from '../services/candidate.service';

export const OUTCOME_COPY: Record<Outcome['state'], { label: string; next: string }> = {
    submitted: { label: 'Submitted', next: 'We have your answers. There is nothing you need to do.' },
    under_review: { label: 'Under review', next: 'A recruiter is reviewing your application. You will see the result here once they send it.' },
    next_stage: { label: 'Next stage', next: 'You are moving on. Your next stage appears on your home page when it opens.' },
    not_selected: { label: 'Not selected', next: 'Thank you for your time. This application is closed.' },
    offer: { label: 'Offer', next: 'Please accept or decline your offer.' },
};

// an unknown state must never read as a result
export function describeOutcome(outcome: Pick<Outcome, 'state' | 'next_step'>) {
    const copy = OUTCOME_COPY[outcome.state] ?? OUTCOME_COPY.under_review;
    return { label: copy.label, next: outcome.next_step || copy.next };
}

// the home page shows one application, match it by its position
export function outcomeFor(outcomes: Outcome[] | undefined, position?: string) {
    if (!outcomes || outcomes.length <= 1) return outcomes?.[0];
    return outcomes.find((o) => o.position_title === position);
}

export const canAnswerOffer = (outcome: Pick<Outcome, 'offer_id' | 'offer_status'>) =>
    !!outcome.offer_id && outcome.offer_status === 'sent';
