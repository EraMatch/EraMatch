import { useState, useEffect, useMemo, useRef } from 'react';
import { Home, Briefcase, Users, Settings, Bell, BookOpen, LogOut, ClipboardCheck, AlertTriangle, Activity, ClipboardList, User, WandSparkles, ChevronRight, Sparkles, BarChart3 } from 'lucide-react';
import { NavLink, useNavigate, useLocation } from 'react-router-dom';
import { api } from '../../../services/api';
import { authService } from '../../../services/auth.service';
import { aiSettingsService } from '../../../services/aiSettings.service';

type SidebarTask = {
  id: string;
  status: string;
  type?: string;
  question?: string;
  source_filename?: string | null;
  task_category: 'video' | 'question_import' | 'github_analysis' | string;
};

const includesAny = (value: string, terms: string[]) => terms.some((term) => value.includes(term));

const normalizedTaskText = (task: SidebarTask) =>
  `${task.type || ''} ${task.question || ''} ${task.source_filename || ''}`.toLowerCase();

const isAntiCheatingTask = (task: SidebarTask) =>
  includesAny(normalizedTaskText(task), ['anti cheat', 'anti-cheat', 'cheat', 'proctor', 'suspicious', 'anomaly']);

const isGenerationTask = (task: SidebarTask) =>
  (task.task_category === 'question_import' || task.task_category === 'github_analysis') && normalizedTaskText(task).includes('generative');

const isExtractionTask = (task: SidebarTask) =>
  (task.task_category === 'question_import' || task.task_category === 'github_analysis') &&
  (normalizedTaskText(task).includes('extraction') || normalizedTaskText(task).includes('csv'));

export function Sidebar() {
  const navigate = useNavigate();
  const location = useLocation();
  const [unreadCount, setUnreadCount] = useState(0);
  const [technicalReviewCount, setTechnicalReviewCount] = useState(0);
  const [user, setUser] = useState<any>(null);
  const [userRole, setUserRole] = useState<string | null>(null);
  const [runningTasks, setRunningTasks] = useState<SidebarTask[]>([]);
  const [showTaskCategoryPopover, setShowTaskCategoryPopover] = useState(false);
  const taskPopoverRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const userStr = localStorage.getItem('user');
    if (userStr) {
      try {
        const parsedUser = JSON.parse(userStr);
        setUser(parsedUser);
        setUserRole(parsedUser.role?.toLowerCase());
      } catch (e) {
        console.error("Failed to parse user from local storage", e);
      }
    }

    const fetchNotifications = async () => {
      try {
        const notifications = await api.recruiter.getNotifications();
        const count = notifications.filter((n: any) => !n.is_read).length;
        setUnreadCount(count);
      } catch (error) {
        console.error('Failed to fetch notifications count:', error);
      }
    };

    // Initial fetch
    fetchNotifications();

    // Set up polling every 30 seconds
    const interval = setInterval(fetchNotifications, 30000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (userRole !== 'technical') return;

    const fetchAssignedReviews = async () => {
      try {
        const assigned = await api.recruiter.getAssignedRequests();
        setTechnicalReviewCount(Array.isArray(assigned) ? assigned.length : 0);
      } catch (error) {
        console.error('Failed to fetch technical review count:', error);
      }
    };

    fetchAssignedReviews();
    const reviewInterval = setInterval(fetchAssignedReviews, 30000);

    const fetchRunningTasks = async () => {
      try {
        const tasks = await api.recruiter.getBackgroundTasks();
        const running = (tasks || []).filter((task: SidebarTask) => {
          const status = String(task.status || '').toLowerCase();
          return status === 'pending' || status === 'processing';
        });
        setRunningTasks(running);
      } catch (error) {
        console.error('Failed to fetch running background tasks:', error);
      }
    };

    fetchRunningTasks();
    const taskInterval = setInterval(fetchRunningTasks, 10000);
    return () => {
      oncleanup: {
        clearInterval(taskInterval);
        clearInterval(reviewInterval);
      }
    };
  }, [userRole]);

  useEffect(() => {
    const handleOutsideClick = (event: MouseEvent) => {
      if (!taskPopoverRef.current) return;
      if (!taskPopoverRef.current.contains(event.target as Node)) {
        setShowTaskCategoryPopover(false);
      }
    };

    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  useEffect(() => {
    setShowTaskCategoryPopover(false);
  }, [location.pathname]);

  const runningTaskCounts = useMemo(() => {
    const videoTasks = runningTasks.filter((task) => task.task_category === 'video');
    const questionImportTasks = runningTasks.filter((task) => task.task_category === 'question_import' || task.task_category === 'github_analysis');
    const qagTasks = runningTasks.filter((task) => task.task_category === 'qag');
    const assessmentTasks = runningTasks.filter((task) =>
      task.task_category === 'assessment_grading' || task.task_category === 'assessment_compression'
    );

    const profileTasks = questionImportTasks.filter((task) => !isGenerationTask(task) && !isExtractionTask(task));
    const questionGenerationAndExtraction = questionImportTasks.filter((task) => isGenerationTask(task) || isExtractionTask(task));

    return {
      total: runningTasks.length,
      candidateSessions: videoTasks.filter((task) => !isAntiCheatingTask(task)).length + assessmentTasks.length,
      profileProcessing: profileTasks.length,
      questionGenerationExtraction: questionGenerationAndExtraction.length,
      qagProcessing: qagTasks.length,
    };
  }, [runningTasks]);

  const isBackgroundTasksRoute = location.pathname.startsWith('/recruiter/background-tasks');

  const [canSetAI, setCanSetAI] = useState(false);
  useEffect(() => {
    aiSettingsService.access().then((r) => setCanSetAI(r.allowed)).catch(() => setCanSetAI(false));
  }, []);

  const getLinkClass = (isActive: boolean) =>
    `w-12 h-12 rounded-xl flex items-center justify-center transition-colors ${isActive
      ? "bg-indigo-50 text-indigo-600"
      : "text-gray-400 hover:bg-gray-50"
    }`;

  return (
    <div className="fixed left-0 top-0 h-full w-20 bg-white border-r border-gray-200 flex flex-col items-center gap-6 rounded-r-3xl py-8 z-[100] shadow-xl">
      
      {/* Profile & Role Badge Section */}
      {user && (
        <div className="flex flex-col items-center gap-1.5 pb-4 border-b border-gray-100 w-full px-2">
          <div className="relative group cursor-pointer">
            {/* Avatar Container */}
            <div className={`w-12 h-12 rounded-2xl flex items-center justify-center border-2 shadow-sm font-semibold text-sm transition-all duration-300 ${
              userRole === 'admin'
                ? 'border-indigo-500 bg-indigo-50 text-indigo-700 hover:bg-indigo-100'
                : userRole === 'technical'
                  ? 'border-emerald-500 bg-emerald-50 text-emerald-700 hover:bg-emerald-100'
                  : 'border-blue-500 bg-blue-50 text-blue-700 hover:bg-blue-100'
            }`}>
              {user.avatar_url ? (
                <img src={user.avatar_url} alt="Profile" className="w-full h-full rounded-2xl object-cover" />
              ) : (
                <span>
                  {((user.first_name?.[0] || '') + (user.last_name?.[0] || '')).toUpperCase() || 'UR'}
                </span>
              )}
            </div>

            {/* Role indicator status dot */}
            <div className={`absolute -bottom-1 -right-1 w-4 h-4 rounded-full border-2 border-white shadow-sm flex items-center justify-center ${
              userRole === 'admin'
                ? 'bg-indigo-500'
                : userRole === 'technical'
                  ? 'bg-emerald-500'
                  : 'bg-blue-500'
            }`} />
          </div>

          {/* Role text badge */}
          <div className={`px-2 py-0.5 rounded-full text-[9px] font-bold uppercase tracking-wider text-center ${
            userRole === 'admin'
              ? 'bg-indigo-50 text-indigo-600 border border-indigo-200'
              : userRole === 'technical'
                ? 'bg-emerald-50 text-emerald-600 border border-emerald-200'
                : 'bg-blue-50 text-blue-600 border border-blue-200'
          }`}
          title={`${user.first_name || ''} ${user.last_name || ''} (${user.email || ''})`}
          >
            {userRole === 'technical' ? 'Tech' : userRole === 'admin' ? 'Admin' : 'HR'}
          </div>
        </div>
      )}

      <div className="flex-1 flex flex-col gap-4 w-full items-center justify-center">

        {/* Home Button */}
        <NavLink to="/recruiter/dashboard" className={({ isActive }) => getLinkClass(isActive)} title="Home">
          <Home size={24} />
        </NavLink>

        {/* Projects Button */}
        <NavLink to="/recruiter/projects" className={({ isActive }) => getLinkClass(isActive)} title="Projects">
          <Briefcase size={24} />
        </NavLink>

        {/* Alerts Button */}
        <NavLink to="/recruiter/alerts" className={({ isActive }) => getLinkClass(isActive)} title="Alerts">
          <div className="relative">
            <Bell size={24} />
            {unreadCount > 0 && (
              <div className="absolute -top-1 -right-1 w-[14px] h-[14px] rounded-full bg-[#ef4444] flex items-center justify-center">
                <span className="font-['Arimo',sans-serif] text-[8px] text-white font-bold">{unreadCount > 9 ? '9+' : unreadCount}</span>
              </div>
            )}
          </div>
        </NavLink>

        {/* Candidates Button */}
        <NavLink to="/recruiter/candidates" className={({ isActive }) => getLinkClass(isActive)} title="Candidates">
          <Users size={24} />
        </NavLink>

        <NavLink to="/recruiter/analytics" className={({ isActive }) => getLinkClass(isActive)} title="Analytics">
          <BarChart3 size={24} />
        </NavLink>

        {/* Question Bank Button - Technical Only */}
        {userRole === 'technical' && (
          <NavLink to="/recruiter/question-bank" className={({ isActive }) => getLinkClass(isActive)} title="Question Bank">
            <BookOpen size={24} />
          </NavLink>
        )}

        {/* Reviews Button - Technical Only */}
        {userRole === 'technical' && (
          <NavLink to="/recruiter/reviews" className={({ isActive }) => getLinkClass(isActive)} title="Reviews">
            <div className="relative">
              <ClipboardCheck size={24} />
              {technicalReviewCount > 0 && (
                <div className="absolute -top-1 -right-1 min-w-[16px] h-[16px] px-1 rounded-full bg-[#ef4444] flex items-center justify-center">
                  <span className="font-['Arimo',sans-serif] text-[9px] text-white font-bold leading-none">
                    {technicalReviewCount > 99 ? '99+' : technicalReviewCount}
                  </span>
                </div>
              )}
            </div>
          </NavLink>
        )}

        {/* Suspicious Assessment - Technical Only */}
        {userRole === 'technical' && (
          <NavLink to="/recruiter/suspicious-activity" className={({ isActive }) => getLinkClass(isActive)} title="Suspicious Assessment">
            <AlertTriangle size={24} />
          </NavLink>
        )}

        {/* Background Tasks - Technical Only */}
        {userRole === 'technical' && (
          <div className="relative" ref={taskPopoverRef}>
            <button
              onClick={() => setShowTaskCategoryPopover((prev) => !prev)}
              className={getLinkClass(isBackgroundTasksRoute)}
              title="Background Tasks"
            >
              <div className="relative">
                <Activity size={24} />
                {runningTaskCounts.total > 0 && (
                  <div className="absolute -top-1 -right-1 min-w-[16px] h-[16px] px-1 rounded-full bg-[#ef4444] flex items-center justify-center">
                    <span className="font-['Arimo',sans-serif] text-[9px] text-white font-bold leading-none">
                      {runningTaskCounts.total > 99 ? '99+' : runningTaskCounts.total}
                    </span>
                  </div>
                )}
              </div>
            </button>

            {showTaskCategoryPopover && (
              <div className="absolute left-[64px] top-1/2 -translate-y-1/2 w-[290px] rounded-[14px] border border-[#e5e7eb] bg-white shadow-xl p-3 z-[130]">
                <div className="px-2 py-1.5 border-b border-[#f1f5f9] mb-2">
                  <div className="text-[13px] font-semibold text-[#111827] font-['Arimo',sans-serif]">Running Background Tasks</div>
                  <div className="text-[12px] text-[#6b7280] font-['Arimo',sans-serif]">Total running: {runningTaskCounts.total}</div>
                </div>

                <div className="space-y-1">
                  <div className="flex items-center justify-between px-2 py-2 rounded-[10px] bg-[#f8fafc]">
                    <div className="flex items-center gap-2 text-[13px] text-[#334155]">
                      <ClipboardList size={14} />
                      <span>Candidate Sessions Tasks</span>
                    </div>
                    <span className="text-[13px] font-semibold text-[#111827]">{runningTaskCounts.candidateSessions}</span>
                  </div>
                  <div className="flex items-center justify-between px-2 py-2 rounded-[10px] bg-[#f8fafc]">
                    <div className="flex items-center gap-2 text-[13px] text-[#334155]">
                      <User size={14} />
                      <span>Profile Processing</span>
                    </div>
                    <span className="text-[13px] font-semibold text-[#111827]">{runningTaskCounts.profileProcessing}</span>
                  </div>
                  <div className="flex items-center justify-between px-2 py-2 rounded-[10px] bg-[#f8fafc]">
                    <div className="flex items-center gap-2 text-[13px] text-[#334155]">
                      <WandSparkles size={14} />
                      <span>Question Generation & Extraction</span>
                    </div>
                    <span className="text-[13px] font-semibold text-[#111827]">{runningTaskCounts.questionGenerationExtraction}</span>
                  </div>
                  <div className="flex items-center justify-between px-2 py-2 rounded-[10px] bg-[#f8fafc]">
                    <div className="flex items-center gap-2 text-[13px] text-[#334155]">
                      <Sparkles size={14} />
                      <span>Position Pre-Matching Score</span>
                    </div>
                    <span className="text-[13px] font-semibold text-[#111827]">{runningTaskCounts.qagProcessing}</span>
                  </div>
                </div>

                <button
                  onClick={() => {
                    setShowTaskCategoryPopover(false);
                    navigate('/recruiter/background-tasks/categories');
                  }}
                  className="mt-3 w-full h-[36px] rounded-[10px] border border-[#dbeafe] bg-[#eff6ff] text-[#1d4ed8] text-[13px] font-medium flex items-center justify-center gap-2 hover:bg-[#dbeafe] transition-colors"
                >
                  <span>Open Background Tasks</span>
                  <ChevronRight size={14} />
                </button>
              </div>
            )}
          </div>
        )}

        {canSetAI && (
          <NavLink to="/recruiter/ai-settings" className={({ isActive }) => getLinkClass(isActive)} title="AI settings">
            <Sparkles size={24} />
          </NavLink>
        )}

        {/* Settings Button */}
        <NavLink to="/recruiter/settings" className={({ isActive }) => getLinkClass(isActive)} title="Settings">
          <Settings size={24} />
        </NavLink>
      </div>

      {/* Sign Out */}
      <button
        onClick={async () => {
          await authService.logout();
          window.location.href = '/recruiter/login';
        }}
        className="w-12 h-12 rounded-xl flex items-center justify-center text-gray-400 hover:bg-red-50 hover:text-red-500 transition-colors"
        title="Sign Out"
      >
        <LogOut size={24} />
      </button>

    </div>
  );
}
