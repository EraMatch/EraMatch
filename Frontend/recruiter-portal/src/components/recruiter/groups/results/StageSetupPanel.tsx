import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { recruiterService } from '../../../../services/recruiter.service';
import { m3 } from '../../../../lib/m3';
import { CreateAdvancedAssessment } from '../../assessments/CreateAdvancedAssessment';
import { RecordedInterviewSetup } from '../../interviews/RecordedInterviewSetup';
import { RecordedInterviewQuestionSetup } from '../../interviews/RecordedInterviewQuestionSetup';
import { ConfigWizardV2 } from '../../live-interview-v2/ConfigWizardV2';
import { saveGroupAssessment } from './saveAssessment';
import { ConfirmDialog } from './ConfirmDialog';
import type { ResultStage } from './queueRules';

const OVERLAY = 'fixed inset-0 z-[60] overflow-y-auto bg-white pl-20';

type Open =
    | { kind: 'assessment'; data: any }
    | { kind: 'recorded'; data: any }
    | { kind: 'questions'; data: any; settings: any }
    | null;

// set up what one stage asks of candidates, reusing the existing editors
export function StageSetupPanel({ groupId, group, stage, locked, onMessage }: {
    groupId: string;
    group: any;
    stage: ResultStage;
    locked: boolean;
    onMessage: (text: string, kind?: 'ok' | 'err') => void;
}) {
    const queryClient = useQueryClient();
    const [open, setOpen] = useState<Open>(null);
    const [removing, setRemoving] = useState<{ id: string; title: string } | null>(null);
    const assessments: any[] = group.assessments ?? [];
    const interviews: any[] = (group.interviews ?? []).filter((i: any) =>
        i.interview_type === (stage === 'ai_interview' ? 'recorded' : 'live_ai_v2'));
    const people: number = group.candidates?.length ?? 0;
    const refresh = () => queryClient.invalidateQueries({ queryKey: ['groups'] });
    const run = async (work: () => Promise<unknown>, done: string) => {
        try {
            await work();
            await refresh();
            onMessage(done);
            return true;
        } catch (e: any) {
            onMessage(e.message, 'err');
            return false;
        }
    };

    const rows = stage === 'assessment'
        ? assessments.map((a) => ({
            id: a.id, title: a.config?.title ?? a.title ?? 'Assessment',
            detail: [a.config?.duration && `${a.config.duration} min`, a.sections && `${a.sections.length} sections`, a.status].filter(Boolean).join(', '),
            edit: async () => {
                try {
                    setOpen({ kind: 'assessment', data: await recruiterService.getAssessment(a.id) });
                } catch (e: any) {
                    onMessage(e.message, 'err');
                }
            },
        }))
        : interviews.map((i) => ({
            id: i.id, title: stage === 'ai_interview' ? 'Recorded AI interview' : 'Live interview', detail: i.status ?? '',
            edit: stage === 'ai_interview' ? () => setOpen({ kind: 'recorded', data: i }) : null,
        }));

    return (
        <div className="flex flex-col gap-3">
            {locked && <p className={m3.supporting}>This stage is running. Close it before changing its setup.</p>}
            {rows.map((r) => (
                <div key={r.id} className="flex flex-wrap items-center gap-2 rounded-2xl bg-[#F3F2FA] p-4">
                    <div className="w-full min-w-0 sm:w-auto sm:flex-1">
                        <p className="font-medium break-words">{r.title}</p>
                        <p className={m3.supporting}>{r.detail}</p>
                    </div>
                    {r.edit && <button type="button" className={m3.outlined} disabled={locked} onClick={r.edit}>Edit</button>}
                    <button type="button" className={m3.outlined} disabled={locked} onClick={() => setRemoving(r)}>Delete</button>
                </div>
            ))}
            {stage !== 'live_interview' && rows.length === 0 && (
                <div>
                    <p className={`mb-2 ${m3.supporting}`}>Nothing set up yet.</p>
                    <button type="button" className={m3.filled} disabled={locked}
                        onClick={() => setOpen({ kind: stage === 'assessment' ? 'assessment' : 'recorded', data: null })}>
                        {stage === 'assessment' ? 'Create assessment' : 'Set up AI interview'}
                    </button>
                </div>
            )}
            {stage === 'live_interview' && !locked && <ConfigWizardV2 groupId={groupId} stageId="live_interview" onComplete={refresh} />}

            {removing && (
                <ConfirmDialog title={`Delete ${removing.title}?`} confirm="Delete"
                    onCancel={() => setRemoving(null)}
                    onConfirm={async () => {
                        const { id } = removing;
                        setRemoving(null);
                        await run(() => stage === 'assessment'
                            ? recruiterService.deleteAssessment(id)
                            : recruiterService.deleteInterview(groupId, id), 'Deleted');
                    }}>
                    This removes the setup for this group of {people} candidates. It can not be undone.
                </ConfirmDialog>
            )}

            {open?.kind === 'assessment' && (
                <div className={OVERLAY}>
                    <CreateAdvancedAssessment initialData={open.data} onBack={() => setOpen(null)}
                        onSave={async (assessment: any) => {
                            const ok = await run(() => saveGroupAssessment(assessment, group.position_id, groupId, assessments), 'Assessment saved');
                            if (ok) setOpen(null);
                        }} />
                </div>
            )}
            {open?.kind === 'recorded' && (
                <div className={OVERLAY}>
                    <RecordedInterviewSetup key={open.data?.id || 'new'} groupName={group.name}
                        activeFlow={(group.filtration_flow ?? []).map((s: any) => String(s.stage ?? s).replace(/_/g, '-'))}
                        initialData={open.data} onBack={() => setOpen(null)}
                        onSetupQuestions={(settings: any) => setOpen({ kind: 'questions', data: open.data, settings })} />
                </div>
            )}
            {open?.kind === 'questions' && (
                <div className={OVERLAY}>
                    <RecordedInterviewQuestionSetup key={open.data?.id || 'new'} groupName={group.name}
                        positionContext={{
                            positionTitle: group.position_title ?? '',
                            jobDescription: group.job_description ?? '',
                            requiredSkills: group.required_skills ?? [],
                            experienceLevel: group.experience_level ?? '',
                            yearsOfExperience: group.years_of_experience,
                        }}
                        initialQuestions={savedQuestions(open.data)}
                        onBack={() => setOpen({ kind: 'recorded', data: open.data })}
                        onSave={async (questions: any) => {
                            const ok = await run(() => recruiterService.assignInterview(groupId, {
                                interview_type: 'recorded', config: open.settings, id: open.data?.id, sections: questions,
                            }), 'AI interview saved');
                            if (ok) setOpen(null);
                        }} />
                </div>
            )}
        </div>
    );
}

// both stored shapes: {items: []} and {questions: []}
export function savedQuestions(interview: any) {
    const q = interview?.questions;
    const items: any[] = q?.items ?? q?.questions ?? [];
    if (!items.length) return undefined;
    return items.map((item, i) => ({
        id: item.id || String(i + 1),
        text: item.text || item.question || '',
        duration: item.duration || item.recordingTime || 120,
        rubricYesNoChecks: Array.isArray(item.rubricYesNoChecks) ? item.rubricYesNoChecks : [],
    }));
}
