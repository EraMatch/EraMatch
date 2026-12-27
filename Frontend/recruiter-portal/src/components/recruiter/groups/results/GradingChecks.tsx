import { useState } from 'react';
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { gradingChecksService } from '../../../../services/gradingChecks.service';
import { recruiterService } from '../../../../services/recruiter.service';
import { ApiError } from '../../../../services/apiError';
import { m3 } from '../../../../lib/m3';
import {
    essayQuestions, interviewQuestions, summarize, checkProblem, isEdited, payload, missingCount, serverDate,
    MAX_CHECKS, type Check, type CheckSet, type GradedQuestion,
} from './checkRules';
import type { ResultStage } from './queueRules';

const versionsKey = (text: string) => ['grading-checks', text];
const describeError = (error: unknown) =>
    error instanceof ApiError && (error.status === 401 || error.status === 403)
        ? 'You do not have permission to manage grading checks.'
        : (error as Error).message;

export const hasChecks = (stage: ResultStage) => stage === 'assessment' || stage === 'ai_interview';

// the questions of a stage that are graded against checks, with each one's versions
function useStageChecks(groupId: string, stage: ResultStage) {
    const group = useQuery({
        queryKey: ['groups', 'checks-setup', groupId],
        queryFn: () => recruiterService.getGroupDetails(groupId) as Promise<any>,
        staleTime: 0,
    });
    const assessmentId = stage === 'assessment' ? group.data?.assessment_config_id : null;
    const assessment = useQuery({
        queryKey: ['grading-checks', 'assessment', assessmentId],
        queryFn: () => recruiterService.getAssessment(assessmentId) as Promise<any>,
        enabled: !!assessmentId,
        staleTime: 0,
    });
    const questions = stage === 'assessment' ? essayQuestions(assessment.data)
        : stage === 'ai_interview' ? interviewQuestions(group.data?.interviews)
            : [];
    const versions = useQueries({
        queries: questions.map((q) => ({ queryKey: versionsKey(q.text), queryFn: () => gradingChecksService.versions(q.text), staleTime: 0 })),
    });
    return {
        questions,
        versions,
        isLoading: group.isLoading || assessment.isLoading || versions.some((v) => v.isLoading),
        error: group.error || assessment.error || versions.find((v) => v.error)?.error,
        retry: () => {
            group.refetch();
            if (assessmentId) assessment.refetch();
            versions.forEach((v) => v.refetch());
        },
    };
}

export function MissingChecksWarning({ groupId, stage, onOpen }: { groupId: string; stage: ResultStage; onOpen?: () => void }) {
    const { questions, versions, isLoading, error, retry } = useStageChecks(groupId, stage);
    if (!hasChecks(stage)) return null;
    if (isLoading) return <p className={m3.supporting}>Checking grading checks...</p>;
    if (error) {
        return (
            <p role="alert" className={m3.error}>
                Could not check grading checks: {describeError(error)}
                <button type="button" className="ml-3 underline" onClick={retry}>Retry</button>
            </p>
        );
    }
    const missing = missingCount(versions.map((v) => v.data ?? []));
    if (!missing) return null;
    return (
        <p role="status" className="rounded-2xl bg-[#FFE08D] p-4 text-sm text-[#241A00]">
            {missing} of {questions.length} {stage === 'assessment' ? 'essay' : 'interview'} questions have no approved checks.
            Their answers will get no score until you approve them.
            {onOpen && <button type="button" className="ml-3 font-medium underline" onClick={onOpen}>Review checks</button>}
        </p>
    );
}

export function GradingChecks({ groupId, stage, onClose }: { groupId: string; stage: ResultStage; onClose: () => void }) {
    const { questions, versions, isLoading, error, retry } = useStageChecks(groupId, stage);
    return (
        <section className="flex flex-col gap-4" aria-label="Grading checks">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-medium">Grading checks</h2>
                <button type="button" className={m3.outlined} onClick={onClose}>Close</button>
            </div>
            <p className={m3.supporting}>AI scores an answer only against approved checks. Each check is answered yes or no.</p>
            {isLoading && <p className={m3.supporting}>Loading questions...</p>}
            {error && (
                <p role="alert" className={m3.error}>
                    {describeError(error)}
                    <button type="button" className="ml-3 underline" onClick={retry}>Retry</button>
                </p>
            )}
            {!isLoading && !error && questions.length === 0 && (
                <p className={m3.supporting}>This stage has no {stage === 'assessment' ? 'essay' : 'interview'} questions set up.</p>
            )}
            {!error && questions.map((q, i) => {
                const data = versions[i]?.data;
                // remount on a new version so the editor starts from what was saved
                return data && <QuestionChecks key={`${q.text}-${data[0]?.check_set_id}-${data[0]?.status}`} question={q} versions={data} />;
            })}
        </section>
    );
}

function QuestionChecks({ question, versions }: { question: GradedQuestion; versions: CheckSet[] }) {
    const queryClient = useQueryClient();
    const { latest, approved } = summarize(versions);
    const [checks, setChecks] = useState<Check[]>(latest?.checks ?? []);
    const edited = isEdited(checks, latest?.checks ?? []);
    const problem = checks.length ? checkProblem(checks) : null;
    const refresh = () => queryClient.invalidateQueries({ queryKey: versionsKey(question.text) });

    const save = useMutation({
        mutationFn: (how: 'ai' | 'draft' | 'approve') => {
            if (how === 'ai') return gradingChecksService.draft(question);
            if (how === 'draft') return gradingChecksService.draft(question, payload(checks));
            return gradingChecksService.approve(latest!.check_set_id, payload(checks));
        },
        onSettled: refresh,
    });
    const change = (index: number, patch: Partial<Check>) => setChecks(checks.map((c, i) => (i === index ? { ...c, ...patch } : c)));

    const status = !latest ? 'No checks yet'
        : latest.status === 'approved' ? `Approved, version ${latest.version}`
            : `Draft, version ${latest.version}`;

    return (
        <article className={`${m3.card} flex flex-col gap-3`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
                <h3 className="min-w-0 flex-1 whitespace-pre-wrap break-words text-sm font-medium">{question.text}</h3>
                <span className={m3.chip}>{status}</span>
            </div>
            {approved && (
                <p className={m3.supporting}>
                    Version {approved.version} approved
                    {approved.approved_by_name && ` by ${approved.approved_by_name}`}
                    {approved.approved_at && ` on ${serverDate(approved.approved_at).toLocaleString()}`}.
                    {latest !== approved && ' It stays in use until this draft is approved.'}
                </p>
            )}
            <ul className="flex flex-col gap-2">
                {checks.map((c, i) => (
                    <li key={i} className="flex flex-wrap items-center gap-2 sm:flex-nowrap">
                        <input aria-label={`Check ${i + 1}`} className="min-w-0 flex-1 basis-full rounded-xl border border-[#777680] bg-white px-3 py-2 text-sm sm:basis-0"
                            value={c.text} onChange={(e) => change(i, { text: e.target.value })} />
                        <input aria-label={`Weight of check ${i + 1}`} type="number" min={0} step="any"
                            className="w-20 rounded-xl border border-[#777680] bg-white px-3 py-2 text-sm"
                            value={c.weight} onChange={(e) => change(i, { weight: e.target.value })} />
                        <button type="button" className={m3.outlined} onClick={() => setChecks(checks.filter((_, n) => n !== i))}>Remove</button>
                    </li>
                ))}
            </ul>
            {edited && latest?.status === 'approved' && (
                <p role="status" className="rounded-2xl bg-[#FFE08D] p-3 text-sm text-[#241A00]">
                    Saving puts these changes in a new draft that needs approval. Version {latest.version} keeps grading until then.
                </p>
            )}
            {problem && <p className="text-sm text-[#BA1A1A]">{problem}</p>}
            {save.error && <p role="alert" className={m3.error}>{describeError(save.error)}</p>}
            <div className="flex flex-wrap gap-2">
                <button type="button" className={m3.outlined} disabled={checks.length >= MAX_CHECKS}
                    onClick={() => setChecks([...checks, { text: '', weight: 1 }])}>Add check</button>
                <button type="button" className={m3.outlined} disabled={save.isPending || edited} onClick={() => save.mutate('ai')}>
                    {save.isPending && save.variables === 'ai' ? 'Drafting...' : 'Draft with AI'}
                </button>
                <button type="button" className={m3.outlined} disabled={save.isPending || !edited || !checks.length || !!problem}
                    onClick={() => save.mutate('draft')}>Save draft</button>
                {latest?.status === 'draft' && (
                    <button type="button" className={m3.filled} disabled={save.isPending || !!checkProblem(checks)}
                        onClick={() => save.mutate('approve')}>Approve</button>
                )}
            </div>
        </article>
    );
}
