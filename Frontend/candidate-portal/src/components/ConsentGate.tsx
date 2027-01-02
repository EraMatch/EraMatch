import { useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { candidateService } from '../services/candidate.service';
import { m3 } from '../styles/m3';

// the stage is not mounted until consent is saved, so nothing can start capturing before it
export function ConsentGate({ children }: { children: ReactNode }) {
    const navigate = useNavigate();
    const queryClient = useQueryClient();
    const [agreed, setAgreed] = useState(false);
    const consent = useQuery({ queryKey: ['candidate', 'consent'], queryFn: candidateService.getConsent, staleTime: 0 });
    const accept = useMutation({
        mutationFn: (version: string) => candidateService.acceptConsent(version),
        onSuccess: (data) => queryClient.setQueryData(['candidate', 'consent'], data),
        onError: () => void consent.refetch(),
    });

    // the query cache is persisted, so only trust an answer fetched now
    if (consent.data?.accepted && consent.isFetchedAfterMount) return <>{children}</>;

    const error = accept.error || consent.error;
    return (
        <main className={m3.page}>
            <div className={m3.column}>
                <h1 className={m3.title}>Before you start</h1>
                {consent.isLoading && <p className={m3.supporting}>Loading...</p>}
                {error && (
                    <div role="alert" className={m3.error}>
                        {(error as Error).message}
                        <button type="button" className="ml-3 underline" onClick={() => consent.refetch()}>Retry</button>
                    </div>
                )}
                {consent.data && !consent.data.accepted && (
                    <section className={m3.card}>
                        <ul className="list-disc space-y-2 pl-5 text-sm">
                            {consent.data.text.map((line) => <li key={line}>{line}</li>)}
                        </ul>
                        <label className="mt-5 flex items-start gap-3 text-sm">
                            <input type="checkbox" className="mt-0.5 h-5 w-5" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} />
                            I have read this and agree to be recorded.
                        </label>
                        <div className="mt-5 flex flex-wrap gap-3">
                            <button type="button" className={m3.filled} disabled={!agreed || accept.isPending} onClick={() => accept.mutate(consent.data.version)}>
                                {accept.isPending ? 'Saving...' : 'Agree and continue'}
                            </button>
                            <button type="button" className={m3.outlined} onClick={() => navigate('/home')}>Not now</button>
                        </div>
                    </section>
                )}
            </div>
        </main>
    );
}
