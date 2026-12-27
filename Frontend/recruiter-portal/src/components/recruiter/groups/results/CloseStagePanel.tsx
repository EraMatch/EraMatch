import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { resultsService } from '../../../../services/results.service';
import { m3 } from '../../../../lib/m3';
import type { ResultStage } from './queueRules';

export function CloseStagePanel({ groupId, stage, onDone }: { groupId: string; stage: ResultStage; onDone: (message?: string) => void }) {
    const queryClient = useQueryClient();
    const [hours, setHours] = useState('48');
    const preview = useQuery({
        queryKey: ['groups', 'close-preview', groupId, stage],
        queryFn: () => resultsService.close(groupId, stage, true),
        staleTime: 0,
        gcTime: 0,
    });
    const unfinished = preview.data?.unfinished ?? [];
    const run = useMutation({
        mutationFn: async (extend: boolean) => {
            if (extend) await resultsService.extend(groupId, stage, unfinished.map((u) => u.application_id), Number(hours));
            else await resultsService.close(groupId, stage, false);
        },
        onSuccess: (_res, extend) => {
            queryClient.invalidateQueries({ queryKey: ['groups'] });
            onDone(extend ? `Gave ${unfinished.length} people ${hours} more hours` : 'Stage closed');
        },
    });
    const error = preview.error || run.error;

    return (
        <div className={`${m3.card} mb-4 flex flex-col gap-3`} role="region" aria-label="Close stage">
            <h3 className="font-medium">Close this stage</h3>
            {preview.isFetching && <p className={m3.supporting}>Checking who has not finished...</p>}
            {preview.isSuccess && !preview.isFetching && (
                <p className="text-sm">
                    {unfinished.length === 0
                        ? 'Everyone has finished.'
                        : `${unfinished.length} have not finished and will be marked not completed, with no score: ${unfinished.map((u) => u.name).join(', ')}`}
                </p>
            )}
            {error && <p role="alert" className={m3.error}>{error.message}</p>}
            <div className="flex flex-wrap items-center gap-2">
                <button type="button" className={m3.filled} disabled={!preview.isSuccess || preview.isFetching || run.isPending}
                    onClick={() => run.mutate(false)}>Close stage</button>
                {unfinished.length > 0 && (
                    <>
                        <input type="number" min={1} aria-label="Extra hours" className="w-24 rounded-xl border border-[#777680] px-3 py-2 text-sm"
                            value={hours} onChange={(e) => setHours(e.target.value)} />
                        <button type="button" className={m3.outlined} disabled={Number(hours) < 1 || run.isPending}
                            onClick={() => run.mutate(true)}>Give more time</button>
                    </>
                )}
                <button type="button" className={m3.outlined} onClick={() => onDone()}>Cancel</button>
            </div>
        </div>
    );
}
