import { useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { resultsService } from '../../../../services/results.service';
import { recruiterService } from '../../../../services/recruiter.service';
import { ScheduleInterviewModal } from '../ScheduleInterviewModal';
import { m3 } from '../../../../lib/m3';
import {
    TABS, tabOf, waitsForChecks, checkDecision, parseScore, sendable, describeResult, toCsv,
    type TabKey, type ResultItem, type ResultStage, type Decision,
} from './queueRules';

type Ask =
    | { kind: 'decide'; decision: Decision; items: ResultItem[] }
    | { kind: 'score'; items: ResultItem[] }
    | { kind: 'send' | 'offer' | 'extend'; items: ResultItem[] }
    | { kind: 'pass-mark'; items: ResultItem[] };

const VERB: Record<Decision, string> = { advanced: 'Advance', held: 'Hold', rejected: 'Reject' };
const field = 'w-full rounded-xl border border-[#777680] bg-white px-3 py-2 text-sm focus:outline-2 focus:outline-[#4F55C9]';

interface Props {
    groupId: string;
    stage: ResultStage;
    positionTitle: string;
    isLastStage: boolean;
    onOpenCandidate: (applicationId: string, candidateId: string) => void;
    onOpenChecks: () => void;
}

export function ReviewQueue({ groupId, stage, positionTitle, isLastStage, onOpenCandidate, onOpenChecks }: Props) {
    const queryClient = useQueryClient();
    const key = ['groups', 'results', groupId, stage];
    const { data, error, isLoading, refetch } = useQuery({ queryKey: key, queryFn: () => resultsService.get(groupId, stage), staleTime: 0 });
    const [tab, setTab] = useState<TabKey>('needs_you');
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const [ask, setAsk] = useState<Ask | null>(null);
    const [message, setMessage] = useState('');
    const [historyFor, setHistoryFor] = useState<string | null>(null);
    const [scheduleFor, setScheduleFor] = useState<ResultItem | null>(null);

    const items = data?.items ?? [];
    const shown = items.filter((i) => tabOf(i) === tab);
    const working = items.filter((i) => tabOf(i) === null).length;
    const selected = shown.filter((i) => picked.has(i.application_id));
    const passMark = data?.pass_mark ?? null;

    const action = useMutation({
        mutationFn: ({ run }: { run: () => Promise<unknown>; done: string }) => run(),
        onSuccess: (_res, { done }) => {
            setMessage(done);
            setAsk(null);
            setPicked(new Set());
        },
        onSettled: () => {
            queryClient.invalidateQueries({ queryKey: key });
            queryClient.invalidateQueries({ queryKey: ['groups'] });
        },
    });
    const act = (run: () => Promise<unknown>, done: string) => {
        setMessage('');
        action.mutate({ run, done });
    };
    const open = (next: Ask) => {
        action.reset();
        setMessage('');
        setAsk(next);
    };
    const switchTab = (next: TabKey) => {
        setTab(next);
        setPicked(new Set());
        setAsk(null);
        action.reset();
    };
    const toggle = (id: string) => {
        const next = new Set(picked);
        if (!next.delete(id)) next.add(id);
        setPicked(next);
        setAsk(null);
    };
    const ids = (list: ResultItem[]) => list.map((i) => i.application_id);

    const exportCsv = () => {
        const url = URL.createObjectURL(new Blob([toCsv(selected.length ? selected : shown)], { type: 'text/csv;charset=utf-8' }));
        const link = document.createElement('a');
        link.href = url;
        link.download = `results-${stage}-${tab}.csv`;
        link.click();
        URL.revokeObjectURL(url);
    };

    if (isLoading) return <p className={m3.supporting}>Loading results...</p>;
    if (error) {
        return (
            <div role="alert" className={m3.error}>
                {error.message}
                <button type="button" className="ml-3 underline" onClick={() => refetch()}>Retry</button>
            </div>
        );
    }

    const rowButton = (label: string, onClick: () => void) => (
        <button type="button" className={m3.outlined} disabled={action.isPending} onClick={onClick}>{label}</button>
    );
    const rowActions = (i: ResultItem): ReactNode => {
        const one = [i.application_id];
        const change = rowButton(i.effective_score === null ? 'Score by hand' : 'Change score', () => open({ kind: 'score', items: [i] }));
        if (tab === 'decided') {
            return (
                <>
                    {i.can_undo && rowButton('Undo', () => act(() => resultsService.undo(groupId, stage, one), `${i.name} is undecided again.`))}
                    {stage === 'live_interview' && i.decision === 'advanced' && rowButton('Schedule', () => setScheduleFor(i))}
                </>
            );
        }
        if (tab === 'not_completed') {
            return (
                <>
                    {rowButton('Give more time', () => open({ kind: 'extend', items: [i] }))}
                    {rowButton('Reject', () => open({ kind: 'decide', decision: 'rejected', items: [i] }))}
                </>
            );
        }
        return (
            <>
                {i.grading_status === 'grading_failed' && rowButton('Retry', () => act(() => resultsService.retry(groupId, stage, one), `Grading ${i.name} again.`))}
                {change}
                {stage === 'live_interview' && rowButton('Schedule', () => setScheduleFor(i))}
            </>
        );
    };

    const toSend = sendable(selected.length ? selected : shown);
    const offerable = (selected.length ? selected : shown).filter((i) => i.decision === 'advanced');

    return (
        <section className="flex flex-col gap-4" aria-label="Review queue">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div role="tablist" aria-label="Queue" className="flex max-w-full gap-2 overflow-x-auto">
                    {TABS.map((t) => (
                        <button key={t.key} type="button" role="tab" aria-selected={tab === t.key}
                            className={`whitespace-nowrap ${tab === t.key ? m3.filled : m3.outlined}`} onClick={() => switchTab(t.key)}>
                            {t.label} ({items.filter((i) => tabOf(i) === t.key).length})
                        </button>
                    ))}
                </div>
                <div className="flex flex-wrap gap-2">
                    <button type="button" className={m3.outlined} onClick={() => open({ kind: 'pass-mark', items: [] })}>
                        Pass mark {passMark === null ? 'not set' : `${passMark}%`}
                    </button>
                    <button type="button" className={m3.outlined} disabled={!shown.length} onClick={exportCsv}>Export CSV</button>
                </div>
            </div>

            {working > 0 && <p className={m3.supporting}>{working} still working or being graded.</p>}
            <p role="status" className="text-sm font-medium empty:hidden">{message}</p>
            {action.error && !ask && <p role="alert" className={m3.error}>{action.error.message}</p>}

            {ask && (
                <ConfirmPanel key={`${ask.kind}-${ids(ask.items).join()}`} ask={ask} passMark={passMark} positionTitle={positionTitle}
                    pending={action.isPending} error={action.error?.message} onCancel={() => setAsk(null)}
                    onConfirm={(values) => {
                        const names = ask.items.map((i) => i.name).join(', ');
                        if (ask.kind === 'decide') {
                            act(() => resultsService.decide(groupId, stage, ids(ask.items), ask.decision, values.reason),
                                `${ask.items.length} ${ask.decision}. Everyone else is unchanged.`);
                        } else if (ask.kind === 'score') {
                            act(() => resultsService.score(groupId, stage, ask.items[0].application_id, values.score!, values.reason),
                                `Saved the score for ${names}.`);
                        } else if (ask.kind === 'send') {
                            act(() => resultsService.sendOutcomes(groupId, stage, ids(ask.items)), `Outcomes sent to ${names}.`);
                        } else if (ask.kind === 'offer') {
                            act(() => recruiterService.sendOffers(groupId, {
                                application_ids: ids(ask.items), email_subject: values.subject, email_body: values.body,
                            }), `Offers sent to ${names}.`);
                        } else if (ask.kind === 'extend') {
                            act(() => resultsService.extend(groupId, stage, ids(ask.items), values.hours), `${names} has ${values.hours} more hours.`);
                        } else {
                            act(() => resultsService.setPassMark(groupId, stage, values.score!), `Pass mark is now ${values.score}%.`);
                        }
                    }}
                />
            )}

            {shown.length === 0 && <p className={m3.supporting}>Nobody here.</p>}
            <ul className="flex flex-col gap-2">
                {shown.map((i) => (
                    <li key={i.application_id} className="rounded-2xl bg-[#F3F2FA] p-4">
                        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                            {(tab === 'ready' || tab === 'decided') && (
                                <input type="checkbox" className="h-5 w-5 shrink-0" aria-label={`Select ${i.name}`}
                                    checked={picked.has(i.application_id)} onChange={() => toggle(i.application_id)} />
                            )}
                            <div className="min-w-0 flex-1">
                                <button type="button" className="font-medium hover:underline" onClick={() => onOpenCandidate(i.application_id, i.candidate_id)}>
                                    {i.name}
                                </button>
                                {i.decision !== 'undecided' && (
                                    <span className={`ml-2 ${m3.chip}`}>{i.decision}{i.sent_at ? ', sent' : ''}</span>
                                )}
                                <p className={`${m3.supporting} break-words`}>
                                    {describeResult(i, passMark)}
                                    {i.decision_reason && `. Reason: ${i.decision_reason}`}
                                    {i.decided_by_name && `. By ${i.decided_by_name}`}
                                </p>
                                {waitsForChecks(i) && (
                                    <button type="button" className="text-sm font-medium text-[#4F55C9] underline" onClick={onOpenChecks}>
                                        Approve the checks
                                    </button>
                                )}
                            </div>
                            <div className="flex flex-wrap gap-2">
                                {rowActions(i)}
                                <button type="button" className={m3.outlined} aria-expanded={historyFor === i.application_id}
                                    onClick={() => setHistoryFor(historyFor === i.application_id ? null : i.application_id)}>History</button>
                            </div>
                        </div>
                        {historyFor === i.application_id && <History groupId={groupId} applicationId={i.application_id} />}
                    </li>
                ))}
            </ul>

            {tab === 'ready' && shown.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                    <button type="button" className={m3.outlined}
                        onClick={() => setPicked(new Set(selected.length === shown.length ? [] : ids(shown)))}>
                        {selected.length === shown.length ? 'Clear selection' : 'Select all'}
                    </button>
                    {(['advanced', 'held', 'rejected'] as Decision[]).map((decision) => (
                        <button key={decision} type="button" className={decision === 'advanced' ? m3.filled : m3.outlined}
                            disabled={!selected.length || action.isPending} onClick={() => open({ kind: 'decide', decision, items: selected })}>
                            {VERB[decision]}
                        </button>
                    ))}
                    <span className={m3.supporting}>{selected.length} selected</span>
                </div>
            )}
            {tab === 'decided' && (toSend.length > 0 || (isLastStage && offerable.length > 0)) && (
                <div className="flex flex-wrap gap-2">
                    {toSend.length > 0 && (
                        <button type="button" className={m3.filled} onClick={() => open({ kind: 'send', items: toSend })}>
                            Send outcomes ({toSend.length})
                        </button>
                    )}
                    {isLastStage && offerable.length > 0 && (
                        <button type="button" className={m3.outlined} onClick={() => open({ kind: 'offer', items: offerable })}>
                            Send offers ({offerable.length})
                        </button>
                    )}
                </div>
            )}

            {scheduleFor && (
                <ScheduleInterviewModal isOpen candidateName={scheduleFor.name} applicationId={scheduleFor.application_id}
                    onClose={() => setScheduleFor(null)}
                    onSchedule={async (body) => { await recruiterService.scheduleInterview(groupId, body); }} />
            )}
        </section>
    );
}

interface Values { reason: string; score: number | null; hours: number; subject: string; body: string }

function ConfirmPanel({ ask, passMark, positionTitle, pending, error, onConfirm, onCancel }: {
    ask: Ask;
    passMark: number | null;
    positionTitle: string;
    pending: boolean;
    error?: string;
    onConfirm: (values: Values) => void;
    onCancel: () => void;
}) {
    const [reason, setReason] = useState('');
    const [score, setScore] = useState(ask.kind === 'pass-mark' && passMark !== null ? String(passMark) : '');
    const [hours, setHours] = useState('48');
    const [subject, setSubject] = useState(`Offer for ${positionTitle || 'the position'}`);
    const [body, setBody] = useState('');

    const names = ask.items.map((i) => i.name).join(', ');
    const check = ask.kind === 'decide' ? checkDecision(ask.decision, ask.items) : null;
    const needsReason = check?.needsReason || ask.kind === 'score';
    const needsScore = ask.kind === 'score' || ask.kind === 'pass-mark';

    const title = {
        decide: ask.kind === 'decide' ? `${VERB[ask.decision]} ${ask.items.length}: ${names}` : '',
        score: `Score for ${names}`,
        send: `Send outcomes to ${ask.items.length}: ${names}`,
        offer: `Send an offer to ${ask.items.length}: ${names}`,
        extend: `More time for ${names}`,
        'pass-mark': 'Pass mark for this stage',
    }[ask.kind];

    const ready = !(check?.blocked.length)
        && (!needsReason || reason.trim())
        && (!needsScore || parseScore(score) !== null)
        && (ask.kind !== 'extend' || Number(hours) >= 1)
        && (ask.kind !== 'offer' || (subject.trim() && body.trim()));

    return (
        <form className={`${m3.card} flex flex-col gap-3`} aria-label={title}
            onKeyDown={(e) => e.key === 'Escape' && onCancel()}
            onSubmit={(e) => {
                e.preventDefault();
                if (ready) onConfirm({ reason: reason.trim(), score: parseScore(score), hours: Number(hours), subject, body });
            }}>
            <h3 className="font-medium break-words">{title}</h3>
            {!!check?.blocked.length && <p className={m3.error}>No score yet, so they cannot advance: {check.blocked.join(', ')}.</p>}
            {ask.kind === 'send' && <p className={m3.supporting}>Candidates will see the outcome. Held people are not told anything.</p>}
            {needsScore && (
                <label className="text-sm">Score, 0 to 100
                    <input className={field} type="number" min={0} max={100} autoFocus value={score} onChange={(e) => setScore(e.target.value)} />
                </label>
            )}
            {ask.kind === 'extend' && (
                <label className="text-sm">Extra hours
                    <input className={field} type="number" min={1} autoFocus value={hours} onChange={(e) => setHours(e.target.value)} />
                </label>
            )}
            {ask.kind === 'offer' && (
                <>
                    <label className="text-sm">Subject
                        <input className={field} value={subject} onChange={(e) => setSubject(e.target.value)} />
                    </label>
                    <label className="text-sm">Message
                        <textarea className={field} rows={4} autoFocus value={body} onChange={(e) => setBody(e.target.value)} />
                    </label>
                </>
            )}
            {(ask.kind === 'decide' || ask.kind === 'score') && (
                <label className="text-sm">{needsReason ? 'Reason' : 'Reason (optional)'}
                    <input className={field} maxLength={500} autoFocus={ask.kind === 'decide'} value={reason} onChange={(e) => setReason(e.target.value)} />
                </label>
            )}
            {error && <p role="alert" className={m3.error}>{error}</p>}
            <div className="flex flex-wrap gap-2">
                <button type="submit" className={m3.filled} disabled={!ready || pending}>{pending ? 'Saving...' : 'Confirm'}</button>
                <button type="button" className={m3.outlined} autoFocus={ask.kind === 'send'} onClick={onCancel}>Cancel</button>
            </div>
        </form>
    );
}

function History({ groupId, applicationId }: { groupId: string; applicationId: string }) {
    const { data, error, isLoading } = useQuery({
        queryKey: ['groups', 'results', 'history', applicationId],
        queryFn: () => resultsService.history(groupId, applicationId),
        staleTime: 0,
    });
    if (isLoading) return <p className={`mt-3 ${m3.supporting}`}>Loading history...</p>;
    if (error) return <p role="alert" className={`mt-3 ${m3.error}`}>{error.message}</p>;
    if (!data?.length) return <p className={`mt-3 ${m3.supporting}`}>No history yet.</p>;
    return (
        <ol className={`mt-3 space-y-1 ${m3.supporting}`}>
            {data.map((e) => (
                <li key={e.id}>
                    {new Date(e.created_at).toLocaleString()}: {e.type.replace(/_/g, ' ')}
                    {e.to_value && ` ${e.from_value ?? ''} -> ${e.to_value}`}
                    {` by ${e.actor_name ?? e.actor_type}`}
                    {e.reason && ` (${e.reason})`}
                </li>
            ))}
        </ol>
    );
}
