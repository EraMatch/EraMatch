import { useState, useMemo, useCallback } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, Clock, Play, XCircle, Loader2 } from 'lucide-react';
import { StageNavigator } from './StageNavigator';
import { ModeToggle } from './ModeToggle';
import { parseGroupViewParams, buildGroupViewSearch } from './groupViewState';
import type { StageKey, GroupViewParams } from './groupViewState';
import { deriveDefaultStage } from './deriveDefaultStage';
import type { ViewMode } from './deriveDefaultStage';
import { derivePipelineStages } from './stageLifecycle';
import {
    useGroupDetail,
    useStageMonitoring,
    useStartStage,
} from '../../../../hooks/groups/useGroups';
import { queryKeys } from '../../../../lib/queryKeys';
import { OverviewMatrixView } from './OverviewMatrixView';
import { AssessmentResultsView } from './AssessmentResultsView';
import { AIInterviewResultsView } from './AIInterviewResultsView';
import { LiveInterviewResultsView } from './LiveInterviewResultsView';
import { CandidateProfile, getRailTabForStage } from '../../candidates/CandidateProfile';
import type { RailCandidate } from './CandidateRail';
import { ReviewQueue } from './ReviewQueue';
import { CloseStagePanel } from './CloseStagePanel';
import { resultStage } from './queueRules';
import { GradingChecks, MissingChecksWarning, hasChecks } from './GradingChecks';
import { ActivityLogPanel } from '../ActivityLogPanel';
import { FiltrationFlowConfigModal } from '../FiltrationFlowConfigModal';
import { LiveInterviewMonitor } from '../../live-interview-v2/LiveInterviewMonitor';
import { LiveInterviewResults } from '../../live-interview-v2/LiveInterviewResults';
import { resultsService } from '../../../../services/results.service';
import { m3 } from '../../../../lib/m3';
import { groupActions } from './groupActions';
import { GroupMenu } from './GroupMenu';
import { StageSetupPanel } from './StageSetupPanel';
import { ConfirmDialog } from './ConfirmDialog';

interface GroupPageShellProps {
    groupId: string;
    onBack: () => void;
    // 'recruiter' is the hr recruiter, as the router names it
    recruiterType: 'recruiter' | 'technical';
    onOpenCandidate?: (applicationId: string, candidateId: string) => void;
    onOpenSuspectReview?: (applicationId: string) => void;
}

interface OpenProfileState {
    candidateId: string;
    applicationId: string;
}

export function GroupPageShell({
    groupId,
    onBack,
    recruiterType,
}: GroupPageShellProps) {
    const [searchParams, setSearchParams] = useSearchParams();
    const [openProfile, setOpenProfile] = useState<OpenProfileState | null>(null);
    const [closing, setClosing] = useState(false);
    const [checksFor, setChecksFor] = useState<string | null>(null);
    const [showActivity, setShowActivity] = useState(false);
    const [starting, setStarting] = useState<string | null>(null);
    const [monitor, setMonitor] = useState(false);
    const [liveSession, setLiveSession] = useState<string | null>(null);
    const [toast, setToast] = useState<{ msg: string; kind: 'ok' | 'err' } | null>(null);
    const qc = useQueryClient();
    const { data: groupDetail, isLoading: groupLoading } = useGroupDetail(groupId);

    const startStage = useStartStage();

    const showToast = useCallback((msg: string, kind: 'ok' | 'err' = 'ok') => {
        setToast({ msg, kind });
        setTimeout(() => setToast(null), 3500);
    }, []);

    const { navItems, lifecycleStages } = useMemo(
        () =>
            groupDetail
                ? derivePipelineStages(groupDetail)
                : { navItems: [], lifecycleStages: [] },
        [groupDetail],
    );

    const groupName = (groupDetail as any)?.name ?? 'Group';
    const positionTitle = (groupDetail as any)?.position_title ?? '';
    const held = ((groupDetail as any)?.candidates ?? []).filter((c: any) => c.status === 'holded').length;
    const statusLabel = (groupDetail as any)?.status ?? '';
    const groupStatus = (groupDetail as any)?.status ?? 'active';
    const candidates = (groupDetail as any)?.candidates ?? [];

    const rawView: GroupViewParams = useMemo(() => {
        const hasParams = searchParams.has('stage') || searchParams.has('mode');
        if (!hasParams) {
            const d = deriveDefaultStage({ groupStatus, stages: lifecycleStages });
            return { stage: d.stage as StageKey, mode: d.mode };
        }
        return parseGroupViewParams(searchParams);
    }, [searchParams, groupStatus, lifecycleStages]);

    const who = {
        role: recruiterType === 'technical' ? 'technical' : 'hr',
        userId: JSON.parse(localStorage.getItem('user') || '{}').user_id ?? '',
        assignedHrId: (groupDetail as any)?.assigned_hr?.id ?? null,
    };
    const can = groupActions(who, groupStatus, lifecycleStages, rawView.stage);
    // roles that can not set up never land on the setup view
    const view: GroupViewParams = can.setup ? rawView : { ...rawView, mode: 'results' };
    const flowMissing = !!groupDetail && !(groupDetail as any).filtration_flow?.length;
    const stageInfo = ((groupDetail as any)?.pipeline_stages ?? (groupDetail as any)?.pipelineStages ?? [])
        .find((s: any) => s.id === view.stage);
    const day = (value?: string | null) => value && new Date(`${value}Z`).toLocaleDateString();

    // Current stage's lifecycle for CTA visibility
    const currentLifecycle = lifecycleStages.find((s: any) => s.key === view.stage)?.lifecycle ?? 'locked';

    const setView = (next: GroupViewParams) => {
        const search = buildGroupViewSearch(next);
        setSearchParams(search ? new URLSearchParams(search) : {}, { replace: false });
    };

    // Rail candidates: fetch current stage monitoring (cached by React Query — same key as results view)
    const currentStageForRail = view.stage !== 'overview' ? view.stage : undefined;
    const { data: monitoringData } = useStageMonitoring(groupId, currentStageForRail);

    const railCandidates = useMemo<RailCandidate[]>(() => {
        const mc = (monitoringData as any)?.candidates ?? [];
        return mc.map((c: any) => ({
            candidateId: String(c.candidate_id),
            applicationId: String(c.application_id),
            name: c.name ?? '',
            score: c.score ?? null,
            verdict: c.verdict ?? null,
        }));
    }, [monitoringData]);

    const stageKeys = navItems.filter((n: any) => n.key !== 'overview').map((n: any) => n.key);
    const isLastStage = stageKeys[stageKeys.length - 1] === view.stage;

    const stageLabel = useCallback(
        (key: string) => navItems.find((n: any) => n.key === key)?.label ?? key,
        [navItems],
    );

    // how many people a start would invite: everyone open at first, later only those advanced
    const previousStage = starting ? stageKeys[stageKeys.indexOf(starting) - 1] : undefined;
    const previous = useQuery({
        queryKey: ['groups', 'results', groupId, previousStage && resultStage(previousStage)],
        queryFn: () => resultsService.get(groupId, resultStage(previousStage!)),
        enabled: !!previousStage,
        staleTime: 0,
    });
    const openStatus = (c: any) => c.status === 'applied' || c.status === 'screening';
    const open = new Set(candidates.filter(openStatus).map((c: any) => String(c.application_id)));
    const inviteCount: number | null = !previousStage
        ? open.size
        : previous.data && !previous.isFetching
            ? previous.data.items.filter((i) => i.decision === 'advanced' && open.has(i.application_id)).length
            : null;

    const handleStartStage = async (stage: string) => {
        setStarting(null);
        try {
            const res: any = await startStage.mutateAsync({ groupId, stage });
            qc.invalidateQueries({ queryKey: ['groups'] });
            showToast(`${stageLabel(stage)} stage started, ${res.invitations_sent} invited`);
            setView({ stage: stage as StageKey, mode: 'results' });
        } catch (err: any) {
            showToast(err?.message || 'Failed to start stage, please try again', 'err');
        }
    };

    const handleOpenCandidate = useCallback(
        (applicationId: string, candidateId: string) => {
            setOpenProfile({ candidateId, applicationId });
        },
        [],
    );

    const navigate = useNavigate();
    const handleOpenSuspectReview = useCallback(
        (applicationId: string, candidateId: string) => {
            navigate(
                `/recruiter/suspect-review?candidateId=${encodeURIComponent(candidateId)}&applicationId=${encodeURIComponent(applicationId)}`
            );
        },
        [navigate],
    );

    return (
        <div className="relative">
            {/* Main shell content — hidden (invisible + no pointer events) when profile open */}
            <div className={openProfile ? 'invisible pointer-events-none' : undefined}>
                <div className="mx-auto max-w-[1280px] px-4 py-6 sm:px-6">
                    <button
                        type="button"
                        onClick={onBack}
                        className="mb-4 flex items-center gap-1 text-[14px] font-medium text-[#6366f1] hover:underline"
                    >
                        <ChevronLeft size={16} /> Back to Position Dashboard
                    </button>

                    <header className="mb-5">
                        <div className="flex flex-wrap items-center gap-3">
                            <h1 className="min-w-0 break-words text-[24px] font-bold text-gray-900">{groupName}</h1>
                            <span className="rounded-full bg-gray-100 px-3 py-1 text-[12px] font-medium text-gray-600">
                                {statusLabel}
                            </span>
                        </div>
                        <p className="text-[14px] text-gray-500">{positionTitle}</p>
                        <div className="mt-3 flex flex-wrap items-center gap-2">
                            <button type="button" className={m3.outlined} aria-expanded={showActivity} onClick={() => setShowActivity((v) => !v)}>
                                <Clock size={14} className="mr-1.5" />
                                {showActivity ? 'Hide activity' : 'Activity'}
                            </button>
                            {can.setup && flowMissing && (
                                <button type="button" className={m3.filled} onClick={() => setView({ stage: 'overview', mode: 'configure' })}>
                                    Configure flow
                                </button>
                            )}
                            {can.manage && !!groupDetail && (
                                <GroupMenu groupId={groupId} group={groupDetail} canArchive={can.archive} onGone={onBack} onMessage={showToast} />
                            )}
                        </div>
                        {held > 0 && (
                            <p role="status" className="mt-3 text-sm font-medium text-amber-800">
                                {held} on hold. Each stage lists its own under On hold.
                            </p>
                        )}
                    </header>

                    <div className="mb-4">
                        <StageNavigator
                            items={navItems}
                            selected={view.stage}
                            onSelect={(stage) => setView({ ...view, stage })}
                            onConfigure={can.setup ? (stage) => setView({ stage, mode: 'configure' }) : undefined}
                        />
                    </div>

                    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                        {can.setup ? <ModeToggle mode={view.mode} onChange={(mode: ViewMode) => setView({ ...view, mode })} /> : <span />}
                        {stageInfo?.start_date && (
                            <span className={m3.supporting}>
                                Started {day(stageInfo.start_date)}{stageInfo.actual_end_date && `, closed ${day(stageInfo.actual_end_date)}`}
                            </span>
                        )}

                        {can.start && (
                            <button type="button" className={m3.filled} disabled={startStage.isPending} onClick={() => setStarting(view.stage)}>
                                {startStage.isPending ? <Loader2 size={14} className="mr-1.5 animate-spin" /> : <Play size={14} className="mr-1.5" />}
                                {startStage.isPending ? 'Starting...' : 'Start stage'}
                            </button>
                        )}
                        {can.next && (
                            <button type="button" className={m3.filled} disabled={startStage.isPending} onClick={() => setStarting(can.next)}>
                                <Play size={14} className="mr-1.5" />
                                Start {stageLabel(can.next)}
                            </button>
                        )}
                        {can.close && (
                            <button type="button" className={m3.outlined} onClick={() => setClosing(true)}>
                                <XCircle size={14} className="mr-1.5" />
                                Close stage
                            </button>
                        )}
                        {view.stage === 'live-interview' && view.mode === 'results' && (
                            <button type="button" className={m3.outlined} onClick={() => setMonitor(true)}>Live monitor</button>
                        )}
                    </div>

                    {starting && (
                        <ConfirmDialog title={`Start ${stageLabel(starting)}?`} confirm="Start stage"
                            pending={inviteCount === null} onCancel={() => setStarting(null)} onConfirm={() => handleStartStage(starting)}>
                            {inviteCount === null
                                ? 'Counting who will be invited...'
                                : `${inviteCount} ${inviteCount === 1 ? 'candidate is' : 'candidates are'} invited by email. This can not be undone.`}
                        </ConfirmDialog>
                    )}

                    {closing && view.stage !== 'overview' && (
                        <CloseStagePanel
                            key={view.stage}
                            groupId={groupId}
                            stage={resultStage(view.stage)}
                            onDone={(message) => {
                                setClosing(false);
                                if (message) showToast(message);
                            }}
                        />
                    )}

                    {view.stage !== 'overview' && hasChecks(resultStage(view.stage)) && checksFor !== view.stage && (
                        <div className="mb-4 flex flex-col items-start gap-3">
                            <button type="button" className="text-[13px] font-medium text-[#6366f1] underline" onClick={() => setChecksFor(view.stage)}>
                                Grading checks
                            </button>
                            {currentLifecycle === 'configured_not_started' && (
                                <MissingChecksWarning groupId={groupId} stage={resultStage(view.stage)} onOpen={() => setChecksFor(view.stage)} />
                            )}
                        </div>
                    )}

                    {/* Main content area */}
                    <div className="min-h-[400px]">
                        {groupLoading ? (
                            <div className="space-y-3">
                                {[...Array(4)].map((_, i) => (
                                    <div key={i} className="h-14 animate-pulse rounded-[12px] bg-gray-100" />
                                ))}
                            </div>
                        ) : view.stage !== 'overview' && checksFor === view.stage ? (
                            <GradingChecks groupId={groupId} stage={resultStage(view.stage)} onClose={() => setChecksFor(null)} />
                        ) : view.mode === 'configure' && (view.stage === 'overview' || flowMissing) ? (
                            flowMissing ? (
                                <FiltrationFlowConfigModal
                                    groupData={groupDetail}
                                    onClose={() => setView({ ...view, mode: 'results' })}
                                    onSave={() => {
                                        qc.invalidateQueries({ queryKey: ['groups'] });
                                        setView({ ...view, mode: 'results' });
                                    }}
                                />
                            ) : (
                                <p className={m3.supporting}>The flow is set and can not be changed. Pick a stage to set it up.</p>
                            )
                        ) : view.mode === 'configure' && view.stage !== 'overview' ? (
                            <StageSetupPanel key={view.stage} groupId={groupId} group={groupDetail} stage={resultStage(view.stage)}
                                locked={currentLifecycle === 'active'} onMessage={showToast} />
                        ) : view.stage === 'overview' ? (
                            <OverviewMatrixView
                                candidates={candidates}
                                onOpenCandidate={handleOpenCandidate}
                            />
                        ) : (
                            <>
                                <ReviewQueue
                                    key={view.stage}
                                    groupId={groupId}
                                    stage={resultStage(view.stage)}
                                    positionTitle={positionTitle}
                                    isLastStage={isLastStage}
                                    canDecide={can.decide}
                                    canExtend={can.decide || can.setup}
                                    archived={can.archived}
                                    onOpenCandidate={handleOpenCandidate}
                                    onOpenChecks={() => setChecksFor(view.stage)}
                                />
                                <details className="mt-6">
                                    <summary className="cursor-pointer text-[13px] font-medium text-gray-600">Stage monitoring and details</summary>
                                    <div className="mt-3">
                                        {view.stage === 'assessment' ? (
                                            <AssessmentResultsView
                                                groupId={groupId}
                                                onOpenCandidate={handleOpenCandidate}
                                                onOpenSuspectReview={handleOpenSuspectReview}
                                            />
                                        ) : view.stage === 'ai-interview' ? (
                                            <AIInterviewResultsView groupId={groupId} onOpenCandidate={handleOpenCandidate} />
                                        ) : (
                                            <LiveInterviewResultsView groupId={groupId} onOpenCandidate={handleOpenCandidate} />
                                        )}
                                    </div>
                                </details>
                            </>
                        )}
                    </div>
                </div>
            </div>

            {monitor && !liveSession && (
                <LiveInterviewMonitor groupId={groupId} groupName={groupName} onClose={() => setMonitor(false)} onViewResults={setLiveSession} />
            )}
            {liveSession && (
                <div className="fixed inset-0 z-50 overflow-y-auto bg-white pl-20">
                    <button type="button" className={`m-4 ${m3.outlined}`} onClick={() => setLiveSession(null)}>Back to monitor</button>
                    <LiveInterviewResults sessionId={liveSession} onClose={() => setLiveSession(null)} />
                </div>
            )}

            {/* Inline candidate profile overlay */}
            {openProfile && (
                <div className="absolute inset-0 z-40 bg-white overflow-y-auto min-h-screen">
                    <CandidateProfile
                        candidateId={openProfile.candidateId}
                        applicationId={openProfile.applicationId}
                        onBack={() => setOpenProfile(null)}
                        initialTab={getRailTabForStage(view.stage)}
                        rail={railCandidates.length > 0 ? {
                            candidates: railCandidates,
                            activeApplicationId: openProfile.applicationId,
                            onSelect: (candidateId, applicationId) =>
                                setOpenProfile({ candidateId, applicationId }),
                        } : undefined}
                    />
                </div>
            )}

            {/* Activity drawer */}
            {showActivity && (
                <div className="absolute right-0 top-0 z-30 h-full w-full max-w-[420px] bg-white shadow-2xl border-l border-gray-200 overflow-y-auto">
                    <ActivityLogPanel
                        groupId={groupId}
                        groupName={groupName}
                        onClose={() => setShowActivity(false)}
                        isInline={true}
                    />
                </div>
            )}

            {/* Toast */}
            {toast && (
                <div
                    className={`fixed bottom-6 left-1/2 z-[60] -translate-x-1/2 rounded-[10px] px-4 py-2.5 text-[13px] font-medium text-white shadow-lg ${
                        toast.kind === 'err' ? 'bg-[#ef4444]' : 'bg-gray-900'
                    }`}
                    role="status"
                >
                    {toast.msg}
                </div>
            )}
        </div>
    );
}
