import { useState, type ReactNode } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { resultsService } from '../../../../services/results.service';
import { recruiterService } from '../../../../services/recruiter.service';
import { CandidateNotes } from './CandidateNotes';
import { ConfirmDialog } from './ConfirmDialog';
import { topN, canOpenInterview } from './groupActions';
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
    // only the assigned hr or an admin decides, sends and offers
    canDecide: boolean;
    canExtend: boolean;
    archived: boolean;
    onOpenCandidate: (applicationId: string, candidateId: string) => void;
    onOpenChecks: () => void;
}

export function ReviewQueue({ groupId, stage, positionTitle, isLastStage, canDecide, canExtend, archived, onOpenCandidate, onOpenChecks }: Props) {
    const queryClient = useQueryClient();
    const key = ['groups', 'results', groupId, stage];
    const { data, error, isLoading, refetch } = useQuery({ queryKey: key, queryFn: () => resultsService.get(groupId, stage), staleTime: 0 });
    const [tab, setTab] = useState<TabKey>('needs_you');
    const [picked, setPicked] = useState<Set<string>>(new Set());
    const [ask, setAsk] = useState<Ask | null>(null);
    const [message, setMessage] = useState('');
    const [historyFor, setHistoryFor] = useState<string | null>(null);
    const [notesFor, setNotesFor] = useState<string | null>(null);
    const [interviewFor, setInterviewFor] = useState<ResultItem[] | null>(null);
    const [top, setTop] = useState('');

    const items = data?.items ?? [];
    // best score first, people without one last
    const shown = items.filter((i) => tabOf(i) === tab)
        .sort((a, b) => (b.effective_score ?? -1) - (a.effective_score ?? -1));
    const waiting = items.filter((i) => tabOf(i) === null);
    const working = waiting.length;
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

    const pick = (list: ResultItem[]) => {
        setPicked(new Set(ids(list)));
        setAsk(null);
    };
    const live = stage === 'live_interview' && !archived;
    // one at a time, so one refusal does not hide what the others did
    const openInterviews = async (people: ResultItem[]) => {
        const failed: string[] = [];
        for (const person of people) {
            try {
                await recruiterService.scheduleInterview(groupId, {
                    application_id: person.application_id, scheduled_at: new Date().toISOString(), duration_minutes: 60,
                });
            } catch (e: any) {
                failed.push(`${person.name}: ${e.message}`);
            }
        }
        if (failed.length) throw new Error(failed.join('; '));
    };
    const toInterview = selected.filter(canOpenInterview);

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
        if (archived) return null;
        const one = [i.application_id];
        const change = rowButton(i.effective_score === null ? 'Score by hand' : 'Change score', () => open({ kind: 'score', items: [i] }));
        const interview = live && canOpenInterview(i) && rowButton('Open interview', () => setInterviewFor([i]));
        const decideOne = (label: string, decision: Decision) =>
            canDecide && rowButton(label, () => open({ kind: 'decide', decision, items: [i] }));
        const undo = canDecide && i.can_undo && rowButton('Undo', () => act(() => resultsService.undo(groupId, stage, one), `${i.name} is undecided again.`));
        if (tab === 'decided') return <>{undo}{interview}</>;
        if (tab === 'held') return <>{decideOne('Advance', 'advanced')}{decideOne('Reject', 'rejected')}{undo}</>;
        if (tab === 'not_completed') {
            return (
                <>
                    {canExtend && rowButton('Give more time', () => open({ kind: 'extend', items: [i] }))}
                    {decideOne('Reject', 'rejected')}
                </>
            );
        }
        return (
            <>
                {i.grading_status === 'grading_failed' && rowButton('Retry', () => act(() => resultsService.retry(groupId, stage, one), `Grading ${i.name} again.`))}
                {change}
                {interview}
            </>
        );
    };

    const toSend = sendable(selected.length ? selected : shown);
    const offerable = (selected.length ? selected : shown).filter((i) => i.decision === 'advanced');

    return (
        <section className="flex flex-col gap-4" aria-label="Review queue">
            <div className="flex flex-wrap items-center justify-between gap-3">
                <div role="tablist" aria-label="Queue" className="flex max-w-full flex-wrap gap-2">
                    {TABS.map((t) => (
                        <button key={t.key} type="button" role="tab" aria-selected={tab === t.key}
                            className={`whitespace-nowrap ${tab === t.key ? m3.filled : m3.outlined}`} onClick={() => switchTab(t.key)}>
                            {t.label} ({items.filter((i) => tabOf(i) === t.key).length})
                        </button>
                    ))}
                </div>
                <div className="flex flex-wrap gap-2">
                    <button type="button" className={m3.outlined} disabled={archived} onClick={() => open({ kind: 'pass-mark', items: [] })}>
                        Pass mark {passMark === null ? 'not set' : `${passMark}%`}
                    </button>
                    <button type="button" className={m3.outlined} disabled={!shown.length} onClick={exportCsv}>Export CSV</button>
                </div>
            </div>

            {working > 0 && !live && <p className={m3.supporting}>{working} still working or being graded.</p>}
            {working > 0 && live && (
                <div className={`${m3.card} flex flex-col gap-2`}>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                        <h3 className="font-medium">Waiting for their live interview ({working})</h3>
                        <button type="button" className={m3.outlined} disabled={action.isPending}
                            onClick={() => setInterviewFor(waiting)}>Open for all {working}</button>
                    </div>
                    <ul className="flex flex-col gap-2">
                        {waiting.map((i) => (
                            <li key={i.application_id} className="flex flex-wrap items-center gap-2">
                                <span className="w-full min-w-0 break-words font-medium sm:w-auto sm:flex-1">{i.name}</span>
                                {rowButton('Open interview', () => setInterviewFor([i]))}
                                <button type="button" className={m3.outlined} aria-expanded={notesFor === i.application_id}
                                    onClick={() => setNotesFor(notesFor === i.application_id ? null : i.application_id)}>Notes</button>
                                {notesFor === i.application_id && <div className="w-full"><CandidateNotes applicationId={i.application_id} /></div>}
                            </li>
                        ))}
                    </ul>
                </div>
            )}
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
                            {(tab === 'ready' || tab === 'decided') && (canDecide || live) && (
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
                                    {i.decision_reason && `. Reason: ${i.decision_reason.replace(/\.+$/, "")}`}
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
                                <button type="button" className={m3.outlined} aria-expanded={notesFor === i.application_id}
                                    onClick={() => setNotesFor(notesFor === i.application_id ? null : i.application_id)}>Notes</button>
                                <button type="button" className={m3.outlined} aria-expanded={historyFor === i.application_id}
                                    onClick={() => setHistoryFor(historyFor === i.application_id ? null : i.application_id)}>History</button>
                            </div>
                        </div>
                        {notesFor === i.application_id && <CandidateNotes applicationId={i.application_id} />}
                        {historyFor === i.application_id && <History groupId={groupId} applicationId={i.application_id} />}
                    </li>
                ))}
            </ul>

            {tab === 'ready' && shown.length > 0 && canDecide && (
                <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); pick(topN(shown, Number(top))); }}>
                    <label className="text-sm">Top
                        <input type="number" min={1} className="mx-2 w-20 rounded-xl border border-[#777680] px-3 py-2 text-sm focus:outline-2 focus:outline-[#4F55C9]"
                            value={top} onChange={(e) => setTop(e.target.value)} />
                    </label>
                    <button type="submit" className={m3.outlined} disabled={!topN(shown, Number(top)).length}>Select top</button>
                    <button type="button" className={m3.outlined} disabled={passMark === null}
                        onClick={() => pick(shown.filter((i) => i.verdict === 'meets'))}>Select all meeting the pass mark</button>
                    <span className={m3.supporting}>Ties at the cut are included.</span>
                </form>
            )}
            {tab === 'ready' && shown.length > 0 && (canDecide || live) && (
                <div className="flex flex-wrap items-center gap-2">
                    <button type="button" className={m3.outlined}
                        onClick={() => pick(selected.length === shown.length ? [] : shown)}>
                        {selected.length === shown.length ? 'Clear selection' : 'Select all'}
                    </button>
                    {canDecide && (['advanced', 'held', 'rejected'] as Decision[]).map((decision) => (
                        <button key={decision} type="button" className={decision === 'advanced' ? m3.filled : m3.outlined}
                            disabled={!selected.length || action.isPending} onClick={() => open({ kind: 'decide', decision, items: selected })}>
                            {VERB[decision]}
                        </button>
                    ))}
                    <span className={m3.supporting}>{selected.length} selected</span>
                </div>
            )}
            {live && toInterview.length > 0 && (tab === 'ready' || tab === 'decided') && (
                <div>
                    <button type="button" className={m3.outlined} onClick={() => setInterviewFor(toInterview)}>
                        Open interviews ({toInterview.length})
                    </button>
                </div>
            )}
            {tab === 'decided' && canDecide && (toSend.length > 0 || (isLastStage && offerable.length > 0)) && (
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

            {interviewFor && (
                <ConfirmDialog title={`Open the live interview for ${interviewFor.length}?`} confirm="Open"
                    onCancel={() => setInterviewFor(null)}
                    onConfirm={() => {
                        const people = interviewFor;
                        setInterviewFor(null);
                        act(() => openInterviews(people), `Live interview opened for ${people.map((i) => i.name).join(', ')}.`);
                    }}>
                    {interviewFor.map((i) => i.name).join(', ')} can join from the candidate portal once opened.
                    A date, time or meeting link can not be saved yet, so tell them when to join.
                </ConfirmDialog>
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
