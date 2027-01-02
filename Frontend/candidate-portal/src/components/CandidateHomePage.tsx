import { Bell, CheckCircle2, Clock, FileText, Video, Calendar, ArrowRight, AlertCircle, Wrench, Loader2, Lock } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Button } from './ui/button';
import { Logo } from './ui/Logo';
import { useCandidateHome } from '../hooks/candidate/useCandidateHome';
import { useQuery } from '@tanstack/react-query';
import { candidateService } from '../services/candidate.service';
import { describeOutcome, outcomeFor } from '../utils/outcomes';
import { canJoin, interviewTime } from '../utils/interview';

interface CandidateHomePageProps {
  onOpenTestingPage?: () => void;
}

interface Notification {
  id: number;
  type: 'success' | 'info' | 'warning';
  title: string;
  message: string;
  time: string;
  read: boolean;
}

interface StageData {
  stage_id: string;
  stage_type: string;
  stage_order: number;
  status: string;
  title: string;
  score: number | null;
  started_at: string | null;
  completed_at: string | null;
}

interface HomeData {
  profile: { full_name: string; email: string } | null;
  position: { job_title: string } | null;
  project: { name: string; description: string } | null;
  group: { group_name: string } | null;
  current_stage: StageData | null;
  stages: StageData[];
  notifications: Notification[];
}

const stageIcon = (type: string) => {
  switch (type) {
    case 'screening': return CheckCircle2;
    case 'assessment': return FileText;
    case 'ai_interview': return Video;
    case 'live_interview': return Calendar;
    default: return FileText;
  }
};

export function CandidateHomePage({
  onOpenTestingPage
}: CandidateHomePageProps) {
  const navigate = useNavigate();
  const { data: rawHomeData, isLoading } = useCandidateHome();
  const { data: outcomes } = useQuery({ queryKey: ['candidate', 'outcomes'], queryFn: candidateService.getOutcomes, staleTime: 0, refetchInterval: 60_000 });
  const homeData = rawHomeData as HomeData | null ?? null;
  const remoteNotifications: Notification[] = (homeData?.notifications || []).map((n: any) => ({
    ...n,
    type: n.type as 'success' | 'info' | 'warning',
  }));
  const [notifications, setNotifications] = useState<Notification[]>([]);

  useEffect(() => {
    setNotifications(remoteNotifications);
  }, [rawHomeData]);

  if (isLoading) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-[#fafbfc]">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-600" />
      </div>
    );
  }

  // Extract data for display
  const candidateName = homeData?.profile?.full_name || 'Candidate';
  const jobTitle = homeData?.position?.job_title || 'Position';
  const projectName = homeData?.project?.name || 'Project';
  const stages = homeData?.stages || [];
  const currentStage = homeData?.current_stage;

  // with nothing to start, say the same as the outcomes page
  const outcome = outcomeFor(outcomes, homeData?.position?.job_title);
  const waiting = outcome
    ? describeOutcome(outcome)
    : { label: 'Waiting', next: 'There is nothing to do right now. Check back later.' };

  const interview = currentStage?.stage_type === 'live_interview' ? outcome : undefined;
  const early = !canJoin(interview);

  const unreadCount = notifications.filter(n => !n.read).length;

  const markAllAsRead = () => {
    console.log('Mark all read requested');
  };

  const overallStatus = !currentStage ? waiting.label : currentStage.status === 'in_progress' ? 'In progress' : 'Ready';
  const statusColors: Record<string, { bg: string; border: string; text: string }> = {
    'Offer': { bg: 'bg-emerald-50', border: 'border-emerald-200', text: 'text-emerald-600' },
    'In progress': { bg: 'bg-blue-50', border: 'border-blue-200', text: 'text-blue-600' },
    'Ready': { bg: 'bg-amber-50', border: 'border-amber-200', text: 'text-amber-600' },
  };
  const sc = statusColors[overallStatus] ?? { bg: 'bg-gray-50', border: 'border-gray-200', text: 'text-gray-600' };

  // Navigate to the right page based on stage type
  const handleStartStage = () => {
    if (!currentStage) return;
    const stageType = currentStage.stage_type;
    if (stageType === 'assessment') navigate('/assessment/technical');
    else if (stageType === 'ai_interview') navigate('/interview/video');
    else if (stageType === 'live_interview') navigate('/assessment/live');
    else navigate('/outcomes');
  };

  return (
    <div className="min-h-screen w-full overflow-auto bg-[#fafbfc]">
      {/* Header */}
      <div className="bg-white border-b border-[#e5e7eb]">
        <div className="max-w-[1200px] mx-auto px-[16px] sm:px-[48px] py-[20px] flex items-center justify-between">
          <div className="flex items-center gap-[12px]">
            <Logo size={40} />
          </div>

          {/* Notifications Bell */}
          <div className="relative flex items-center gap-[12px]">
            <a href="/outcomes" className="text-[14px] font-medium text-[#4F55C9] hover:underline">My applications</a>
            <button className="relative w-[40px] h-[40px] rounded-full hover:bg-[#f3f4f6] flex items-center justify-center transition-colors">
              <Bell size={20} className="text-[#6b7280]" />
              {unreadCount > 0 && (
                <div className="absolute top-[8px] right-[8px] w-[16px] h-[16px] bg-red-500 rounded-full flex items-center justify-center">
                  <span className="text-[10px] text-white font-bold">{unreadCount}</span>
                </div>
              )}
            </button>
          </div>
        </div>
      </div>

      <div className="max-w-[1200px] mx-auto px-[16px] sm:px-[48px] py-[32px]">
        {/* Welcome Section */}
        <div className="mb-[32px]">
          <h1 className="font-['Arimo',sans-serif] text-[32px] text-black mb-[8px]">
            Welcome back, {candidateName}
          </h1>
          <p className="font-['Arimo',sans-serif] text-[14px] text-[#6b7280]">
            Track your application progress and stay updated
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-[24px] mb-[32px]">
          {/* Application Progress */}
          <div className="min-w-0 lg:col-span-2">
            <div className="bg-white rounded-[12px] shadow-sm border border-[#e5e7eb] p-[24px]">
              <h2 className="font-['Arimo',sans-serif] text-[18px] text-black mb-[20px]">
                Application Progress
              </h2>

              {/* Active Application */}
              <div className="bg-[#fafbfc] rounded-[10px] p-[20px] border border-[#e5e7eb] mb-[24px]">
                <div className="flex items-center justify-between mb-[16px]">
                  <div>
                    <h4 className="font-['Arimo',sans-serif] text-[15px] text-black font-medium mb-[4px]">
                      {jobTitle}
                    </h4>
                    <p className="font-['Arimo',sans-serif] text-[13px] text-[#6b7280]">
                      {projectName}
                    </p>
                  </div>
                  <div className={`h-[28px] shrink-0 whitespace-nowrap px-[12px] rounded-full ${sc.bg} border ${sc.border} flex items-center`}>
                    <span className={`font-['Arimo',sans-serif] text-[12px] ${sc.text} font-medium`}>
                      {overallStatus}
                    </span>
                  </div>
                </div>

                {/* Progress Steps — REAL from API stages */}
                <div className="flex items-center gap-[8px] mb-[16px]">
                  {stages.map((stage, index) => {
                    const Icon = stageIcon(stage.stage_type);
                    const isCompleted = stage.status === 'completed';
                    const isActive = stage.status === 'in_progress' || stage.status === 'unlocked';
                    const isLocked = stage.status === 'locked';

                    return (
                      <div key={stage.stage_id} className="flex items-center gap-[8px] flex-1">
                        <div className={`w-[32px] h-[32px] rounded-full flex items-center justify-center transition-all ${
                          isCompleted
                            ? 'bg-emerald-100'
                            : isActive
                              ? 'bg-blue-100 border-2 border-blue-500'
                              : 'bg-gray-100'
                        }`}>
                          {isLocked ? (
                            <Lock size={16} className="text-gray-400" />
                          ) : (
                            <Icon size={16} className={
                              isCompleted
                                ? 'text-emerald-600'
                                : isActive
                                  ? 'text-blue-600'
                                  : 'text-gray-400'
                            } />
                          )}
                        </div>
                        {index < stages.length - 1 && (
                          <div className={`h-[2px] flex-1 ${isCompleted ? 'bg-emerald-200' : 'bg-gray-200'}`}></div>
                        )}
                      </div>
                    );
                  })}
                </div>

                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-[6px]">
                    <span className="font-['Arimo',sans-serif] text-[12px] text-[#6b7280]">
                      {currentStage ? `Current stage: ${currentStage.title}` : waiting.label}
                    </span>
                  </div>
                  <button
                    onClick={() => navigate('/outcomes')}
                    className="flex shrink-0 items-center gap-[6px] text-[#6366f1] hover:text-[#5558e3] transition-colors"
                  >
                    <span className="font-['Arimo',sans-serif] text-[13px] font-medium">
                      View Details
                    </span>
                    <ArrowRight size={14} />
                  </button>
                </div>
              </div>

              {/* Next Steps */}
              <div>
                <h3 className="font-['Arimo',sans-serif] text-[14px] text-[#6b7280] mb-[12px]">
                  Next steps
                </h3>

                <div className="bg-[#fafbfc] rounded-[10px] p-[20px] border border-[#e5e7eb]">
                  {currentStage ? (
                    /* Current stage available */
                    <>
                      <div className="flex items-start justify-between mb-[12px]">
                        <div className="flex-1">
                          <h4 className="font-['Arimo',sans-serif] text-[15px] text-black font-medium mb-[4px]">
                            {currentStage.title}
                          </h4>
                          <p className="font-['Arimo',sans-serif] text-[13px] text-[#6b7280] leading-[18px]">
                            {currentStage.status === 'in_progress'
                              ? 'You have started this stage. Continue to complete it.'
                              : 'Complete this stage to advance in your application'}
                          </p>
                          {interview?.interview_at && (
                            <p className="mt-[8px] text-[14px] font-medium text-black">{interviewTime(interview)}</p>
                          )}
                          {early && !interview?.meeting_link && (
                            <p className="text-[13px] text-[#6b7280]">You can join 15 minutes before.</p>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-[16px]">
                          <div className="flex items-center gap-[6px]">
                            {(() => { const Icon = stageIcon(currentStage.stage_type); return <Icon size={14} className="text-[#6b7280]" />; })()}
                            <span className="font-['Arimo',sans-serif] text-[12px] text-[#6b7280]">
                              {currentStage.stage_type === 'assessment' ? 'Technical Assessment'
                                : currentStage.stage_type === 'ai_interview' ? 'AI Video Interview'
                                : currentStage.stage_type === 'live_interview' ? 'Live Interview'
                                : currentStage.stage_type.replace('_', ' ')}
                            </span>
                          </div>
                        </div>

                        {interview?.meeting_link ? (
                          <a href={interview.meeting_link} target="_blank" rel="noopener noreferrer"
                            className="inline-flex items-center bg-[#6366f1] hover:bg-[#5558e3] text-white h-[36px] px-[20px] rounded-[6px] text-[14px]">
                            Open meeting link
                          </a>
                        ) : (
                        <Button
                          onClick={handleStartStage}
                          disabled={early}
                          className="bg-[#6366f1] hover:bg-[#5558e3] text-white h-[36px] px-[20px] rounded-[6px] font-['Arimo',sans-serif] text-[14px]"
                        >
                          {currentStage.status === 'in_progress' ? 'Continue' : 'Start Now'}
                        </Button>
                        )}
                      </div>
                    </>
                  ) : (
                    <div className="flex items-start gap-[16px]">
                      <div className="w-[40px] h-[40px] shrink-0 rounded-full bg-gray-100 flex items-center justify-center">
                        <Clock size={20} className="text-gray-400" />
                      </div>
                      <div>
                        <h4 className="font-['Arimo',sans-serif] text-[15px] text-black font-medium mb-[2px]">
                          {waiting.label}
                        </h4>
                        <p className="font-['Arimo',sans-serif] text-[13px] text-[#6b7280]">
                          {waiting.next}
                        </p>
                        {outcome?.offer_status === 'sent' && (
                          <Button
                            onClick={() => navigate('/outcomes')}
                            className="mt-[12px] bg-[#6366f1] hover:bg-[#5558e3] text-white h-[36px] px-[20px] rounded-[6px] text-[14px]"
                          >
                            Answer the offer
                          </Button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {import.meta.env.DEV && (
              <div className="mt-[24px] pt-[24px] border-t border-[#e5e7eb]">
                <button
                  onClick={onOpenTestingPage}
                  className="w-full h-[44px] rounded-[8px] border-2 border-dashed border-[#9ca3af] bg-[#f9fafb] hover:bg-[#f3f4f6] transition-colors flex items-center justify-center gap-[8px]"
                >
                  <Wrench size={16} className="text-[#6b7280]" />
                  <span className="font-['Arimo',sans-serif] text-[14px] text-[#6b7280] font-medium">
                    For Development Testing
                  </span>
                </button>
              </div>
              )}
            </div>
          </div>

          {/* Notification Center */}
          <div className="min-w-0">
            <div className="bg-white rounded-[12px] shadow-sm border border-[#e5e7eb] p-[24px]">
              <div className="flex items-center justify-between mb-[20px]">
                <h2 className="font-['Arimo',sans-serif] text-[18px] text-black">
                  Notifications
                </h2>
                {unreadCount > 0 && (
                  <button
                    onClick={markAllAsRead}
                    className="font-['Arimo',sans-serif] text-[12px] text-[#6366f1] hover:text-[#5558e3] transition-colors"
                  >
                    Mark all read
                  </button>
                )}
              </div>

              <div className="space-y-[12px]">
                {notifications.length === 0 ? (
                  <p className="font-['Arimo',sans-serif] text-[13px] text-[#9ca3af] text-center py-[20px]">
                    No notifications yet
                  </p>
                ) : (
                  notifications.map((notification) => (
                    <div
                      key={notification.id}
                      className={`p-[16px] rounded-[8px] border ${notification.read
                        ? 'bg-white border-[#e5e7eb]'
                        : 'bg-[#eef2ff] border-[#c7d2fe]'
                      }`}
                    >
                      <div className="flex items-start gap-[12px]">
                        <div className={`w-[32px] h-[32px] rounded-full flex items-center justify-center shrink-0 ${
                          notification.type === 'success'
                            ? 'bg-emerald-100'
                            : notification.type === 'info'
                              ? 'bg-blue-100'
                              : 'bg-amber-100'
                        }`}>
                          {notification.type === 'success' && <CheckCircle2 size={16} className="text-emerald-600" />}
                          {notification.type === 'info' && <Bell size={16} className="text-blue-600" />}
                          {notification.type === 'warning' && <AlertCircle size={16} className="text-amber-600" />}
                        </div>

                        <div className="flex-1 min-w-0">
                          <h4 className="font-['Arimo',sans-serif] text-[13px] text-black font-medium mb-[4px]">
                            {notification.title}
                          </h4>
                          <p className="font-['Arimo',sans-serif] text-[12px] text-[#6b7280] leading-[16px] mb-[8px]">
                            {notification.message}
                          </p>
                          {notification.time && (
                            <span className="font-['Arimo',sans-serif] text-[11px] text-[#9ca3af]">
                              {notification.time}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
