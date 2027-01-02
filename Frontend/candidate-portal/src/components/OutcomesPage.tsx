import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { candidateService, type Outcome } from '../services/candidate.service';
import { canAnswerOffer, describeOutcome } from '../utils/outcomes';
import { interviewTime } from '../utils/interview';
import { m3 } from '../styles/m3';

function OfferActions({ offerId }: { offerId: string }) {
    const queryClient = useQueryClient();
    const [choice, setChoice] = useState<boolean | null>(null);
    const respond = useMutation({
        mutationFn: (accept: boolean) => candidateService.respondToOffer(offerId, accept),
        onSettled: () => queryClient.invalidateQueries({ queryKey: ['candidate', 'outcomes'] }),
    });

    if (respond.isSuccess) {
        return <p role="status" className="mt-4 text-sm font-medium">You {choice ? 'accepted' : 'declined'} this offer.</p>;
    }
    return (
        <div className="mt-4 flex flex-col gap-3">
            {respond.error && <p role="alert" className={m3.error}>{respond.error.message}</p>}
            {choice === null ? (
                <div className="flex flex-wrap gap-3">
                    <button type="button" className={m3.filled} onClick={() => setChoice(true)}>Accept offer</button>
                    <button type="button" className={m3.outlined} onClick={() => setChoice(false)}>Decline</button>
                </div>
            ) : (
                <div className="flex flex-wrap items-center gap-3">
                    <span className="text-sm">{choice ? 'Accept' : 'Decline'} this offer? This cannot be changed.</span>
                    <button type="button" className={m3.filled} disabled={respond.isPending} onClick={() => respond.mutate(choice)}>
                        {respond.isPending ? 'Sending...' : 'Confirm'}
                    </button>
                    <button type="button" className={m3.outlined} disabled={respond.isPending} onClick={() => setChoice(null)}>Back</button>
                </div>
            )}
        </div>
    );
}

function OutcomeCard({ outcome }: { outcome: Outcome }) {
    const { label, next } = describeOutcome(outcome);
    return (
        <li className={m3.card}>
            <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-medium">{outcome.position_title}</h2>
                <span className={m3.chip}>{label}</span>
            </div>
            <p className={`${m3.supporting} mt-1`}>
                {outcome.stage.replace(/[_-]/g, ' ')}
                {outcome.updated_at && ` · updated ${new Date(outcome.updated_at).toLocaleDateString()}`}
            </p>
            <p className="mt-3 text-sm">{next}</p>
            {outcome.interview_at && <p className="mt-1 text-sm font-medium">{interviewTime(outcome)}</p>}
            {outcome.meeting_link && (
                <a className={`${m3.outlined} mt-4`} href={outcome.meeting_link} target="_blank" rel="noopener noreferrer">Open meeting link</a>
            )}
            {canAnswerOffer(outcome) && <OfferActions offerId={outcome.offer_id!} />}
        </li>
    );
}

export function OutcomesPage() {
    const navigate = useNavigate();
    const { data, error, isLoading, refetch } = useQuery({ queryKey: ['candidate', 'outcomes'], queryFn: candidateService.getOutcomes, staleTime: 0 });

    return (
        <main className={m3.page}>
            <div className={m3.column}>
                <button type="button" className={`${m3.outlined} self-start`} onClick={() => navigate('/home')}>Back to home</button>
                <h1 className={m3.title}>Your applications</h1>
                {isLoading && <p className={m3.supporting}>Loading...</p>}
                {error && (
                    <div role="alert" className={m3.error}>
                        {error.message}
                        <button type="button" className="ml-3 underline" onClick={() => refetch()}>Retry</button>
                    </div>
                )}
                {data?.length === 0 && <p className={m3.supporting}>Nothing to show yet.</p>}
                <ul className="flex flex-col gap-4">
                    {data?.map((o, i) => <OutcomeCard key={o.offer_id ?? i} outcome={o} />)}
                </ul>
                <p className={m3.supporting}>Questions? Reply to your invitation email to reach the recruiting team.</p>
            </div>
        </main>
    );
}
