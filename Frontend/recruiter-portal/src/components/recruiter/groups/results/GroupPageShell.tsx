import { useState, useMemo, useCallback } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';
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
import { ConfigWizardV2 } from '../../live-interview-v2/ConfigWizardV2';

interface GroupPageShellProps {
    groupId: string;
    onBack: () => void;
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
    onOpenSuspectReview,
}: GroupPageShellProps) {
    const [searchParams, setSearchParams] = useSearchParams();
    const [openProfile, setOpenProfile] = useState<OpenProfileState | null>(null);
    const [closing, setClosing] = useState(false);
    const [checksFor, setChecksFor] = useState<string | null>(null);
    const [showActivity, setShowActivity] = useState(false);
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
    const statusLabel = (groupDetail as any)?.status ?? '';
    const groupStatus = (groupDetail as any)?.status ?? 'active';
    const candidates = (groupDetail as any)?.candidates ?? [];

    const view: GroupViewParams = useMemo(() => {
        const hasParams = searchParams.has('stage') || searchParams.has('mode');
        if (!hasParams) {
            const d = deriveDefaultStage({ groupStatus, stages: lifecycleStages });
            return { stage: d.stage as StageKey, mode: d.mode };
        }
        return parseGroupViewParams(searchParams);
    }, [searchParams, groupStatus, lifecycleStages]);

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

    const handleStartStage = useCallback(async () => {
        try {
            await startStage.mutateAsync({ groupId, stage: view.stage });
            qc.invalidateQueries({ queryKey: queryKeys.groups.stageMonitoring(groupId, view.stage) });
            showToast(`${stageLabel(view.stage)} stage started — invitations sent`);
        } catch (err: any) {
            showToast(err?.message || 'Failed to start stage — please try again', 'err');
        }
    }, [startStage, groupId, view.stage, qc, showToast, stageLabel]);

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
                        <div className="flex items-center gap-3">
                            <h1 className="text-[24px] font-bold text-gray-900">{groupName}</h1>
                            <span className="rounded-full bg-gray-100 px-3 py-1 text-[12px] font-medium text-gray-600">
                                {statusLabel}
                            </span>
                        </div>
                        <p className="text-[14px] text-gray-500">{positionTitle}</p>
                        <div className="flex items-center gap-2 mt-3">
                            <button
                                type="button"
                                onClick={() => setShowActivity((v) => !v)}
                                className="flex items-center gap-1.5 rounded-[8px] border border-gray-200 bg-white px-3 py-1.5 text-[12px] font-medium text-gray-600 hover:bg-gray-50 transition-colors shadow-sm"
                            >
                                <Clock size={13} />
                                {showActivity ? 'Hide Activity' : 'Activity'}
                            </button>
                        </div>
                    </header>

                    <div className="mb-4">
                        <StageNavigator
                            items={navItems}
                            selected={view.stage}
                            onSelect={(stage) => setView({ ...view, stage })}
                            onConfigure={(stage) => setView({ stage, mode: 'configure' })}
                        />
                    </div>

                    <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                        <ModeToggle mode={view.mode} onChange={(mode: ViewMode) => setView({ ...view, mode })} />

                        {view.stage !== 'overview' && currentLifecycle === 'configured_not_started' && (
                            <button
                                type="button"
                                onClick={handleStartStage}
                                disabled={startStage.isPending}
                                className="flex items-center gap-2 rounded-[8px] bg-[#6366f1] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#5558e3] disabled:bg-[#9ca3af] disabled:cursor-not-allowed transition-colors shadow-sm"
                            >
                                {startStage.isPending ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />}
                                {startStage.isPending ? 'Starting…' : 'Start Stage'}
                            </button>
                        )}

                        {view.stage !== 'overview' && currentLifecycle === 'active' && (
                            <button
                                type="button"
                                onClick={() => setClosing(true)}
                                className="flex items-center gap-2 rounded-[8px] bg-[#ef4444] px-4 py-2 text-[13px] font-semibold text-white hover:bg-[#dc2626] transition-colors shadow-sm"
                            >
                                <XCircle size={14} />
                                Close Stage
                            </button>
                        )}
                    </div>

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
                        ) : view.mode === 'configure' ? (
                            view.stage === 'live-interview' ? (
                                <ConfigWizardV2
                                    groupId={groupId}
                                    stageId="live_interview"
                                    onComplete={() => setView({ ...view, mode: 'results' })}
                                />
                            ) : (
                                <FiltrationFlowConfigModal
                                    groupData={groupDetail}
                                    onClose={() => setView({ ...view, mode: 'results' })}
                                    onSave={(_flow, _count) => setView({ ...view, mode: 'results' })}
                                />
                            )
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
