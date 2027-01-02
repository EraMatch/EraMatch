import { API_URL, fetchAPI } from './client';
import type { Project, JobPosition, PositionGroup, ClosedProject, ApplicationScoreBreakdown } from './types';

export const recruiterService = {
    // Dashboard
    getDashboard: async () => {
        const [projects, groups] = await Promise.all([
            fetchAPI<Project[]>('/projects'),
            fetchAPI<PositionGroup[]>('/groups')
        ]);
        return { projects, activePositions: groups };
    },

    getDashboardAnalytics: async () => fetchAPI<any>('/recruiter/analytics'),

    // Notifications
    getNotifications: async () => fetchAPI<any[]>('/recruiter/notifications'),
    markNotificationRead: async (notificationId?: string) => 
        fetchAPI<any>('/recruiter/notifications/read', {
            method: 'POST',
            body: JSON.stringify({ notification_id: notificationId || null })
        }),

    // Project Management
    getProjects: async (status?: string) => {
        const query = status ? `?status=${status}` : '';
        return fetchAPI<Project[]>(`/recruiter/projects${query}`);
    },

    getProjectDetails: async (projectId: string) => {
        return fetchAPI<Project>(`/recruiter/projects/${projectId}`);
    },

    getProjectPositions: async (projectId: number | string) => {
        return fetchAPI<JobPosition[]>(`/recruiter/projects/${projectId}/positions`);
    },

    getClosedProjects: async () => fetchAPI<ClosedProject[]>('/projects/closed'),

    getProjectGroups: async (projectId: string) => fetchAPI<PositionGroup[]>('/groups'),

    createProject: async (data: Partial<Project> & { name?: string }) => {
        const payload = {
            ...data,
            name: data.name || data.projectName // Map projectName to name for backend
        };
        return fetchAPI<Project>('/recruiter/projects', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
    },

    updateProject: async (id: number | string, data: Partial<Project> & { name?: string }) => {
        // Ensure 'name' is sent if 'projectName' is provided, or allow 'name' in data
        const payload = {
            ...data,
            name: data.name || data.projectName // Map projectName to name for backend
        };
        return fetchAPI(`/recruiter/projects/${id}`, { // Updated endpoint to /recruiter/projects
            method: 'PATCH', // Changed to PATCH as per backend
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
    },

    deleteProject: async (id: number | string) => {
        return fetchAPI(`/recruiter/projects/${id}`, {
            method: 'DELETE'
        });
    },

    // Position Management
    getPositions: async () => fetchAPI<JobPosition[]>('/recruiter/positions'),

    getPosition: async (positionId: string) => fetchAPI<any>(`/recruiter/positions/${positionId}`),

    createPosition: async (data: Partial<JobPosition>) => {
        return fetchAPI<JobPosition>('/recruiter/positions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    updatePosition: async (id: number | string, data: Partial<JobPosition>) => {
        return fetchAPI(`/recruiter/positions/${id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    deletePosition: async (id: number | string) => {
        return fetchAPI(`/recruiter/positions/${id}`, {
            method: 'DELETE'
        });
    },

    getPositionDetails: async (positionId: string) => fetchAPI(`/recruiter/positions/${positionId}/details`),

    getPositionInsights: async (positionId: string) => fetchAPI(`/recruiter/positions/${positionId}/insights`),

    getFiltrationFlowConfig: async (positionId: string) => fetchAPI(`/recruiter/positions/${positionId}/filtration-flow`),

    getPositionGroups: async (positionId: string, archived = false) => fetchAPI(`/recruiter/positions/${positionId}/groups${archived ? '?archived=true' : ''}`),

    getSkillClusters: async (positionId: string) => fetchAPI(`/recruiter/positions/${positionId}/skills`),

    // Candidate Management
    getCandidates: async (status?: string) => {
        const query = status ? `?status=${encodeURIComponent(status)}` : '';
        return fetchAPI<any[]>(`/recruiter/candidates${query}`);
    },

    getGroupCandidates: async () => fetchAPI('/groups/candidates/all'),

    getCandidate: async (candidateId: string) => fetchAPI<any>(`/candidates/${candidateId}`),
    getApplicationScoreBreakdown: async (applicationId: string) =>
        fetchAPI<ApplicationScoreBreakdown>(`/recruiter/applications/${applicationId}/score-breakdown`),
    saveGithubAnalysisReview: async (
        candidateId: string,
        payload: {
            review_notes?: string | null;
            questions: Array<{
                questionText: string;
                type: string;
                difficulty: string;
                sourceFile?: string | null;
                referenceAnswer?: string | null;
                rubric?: string | null;
                rubricYesNoChecks?: Array<{ id?: number; check?: string; weight?: number }>;
                selectionReason?: string | null;
                jdRelation?: string | null;
                evidence?: string | null;
                selected?: boolean;
            }>;
        }
    ) => {
        return fetchAPI(`/candidates/${candidateId}/github-analysis/review`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
    },
    resetApplicationAssessmentTrial: async (applicationId: string) =>
        fetchAPI<{
            application_id: string;
            sessions_deleted: number;
            answers_deleted: number;
            assigned_questions_deleted: number;
            proctoring_flags_deleted: number;
            progress_reset: number;
            message: string;
        }>(`/recruiter/applications/${applicationId}/assessment/reset`, {
            method: 'POST',
        }),
    archiveApplication: async (applicationId: string) =>
        fetchAPI(`/recruiter/applications/${applicationId}/archive`, {
            method: 'POST'
        }),
    deleteApplication: async (applicationId: string) =>
        fetchAPI(`/recruiter/applications/${applicationId}`, {
            method: 'DELETE'
        }),
    bulkArchiveApplications: async (applicationIds: string[]) =>
        fetchAPI<{ archived_count: number }>('/recruiter/applications/bulk-archive', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ application_ids: applicationIds })
        }),
    bulkDeleteApplications: async (applicationIds: string[]) =>
        fetchAPI<{ deleted_count: number }>('/recruiter/applications/bulk-delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ application_ids: applicationIds })
        }),
    startCandidateGithubAnalysis: async (candidateId: string) =>
        fetchAPI<{ job_id: string; status: string; message: string }>(`/candidates/${candidateId}/github-analysis/start`, {
            method: 'POST'
        }),

    reanalyzeGitHubProfile: async (candidateId: string) =>
        fetchAPI<{ job_id: string; status: string; message: string }>(`/candidates/${candidateId}/github-analysis/reanalyze`, {
            method: 'POST'
        }),

    getSuspectReview: async (candidateId: string, applicationId?: string) => {
        const query = applicationId ? `?application_id=${encodeURIComponent(applicationId)}` : '';
        return fetchAPI(`/candidates/${candidateId}/suspect-review${query}`);
    },

    persistSuspectDecompressionArtifacts: async (
        candidateId: string,
        payload: {
            application_id?: string;
            suspicious_timestamps: number[];
            window_seconds?: number;
        },
    ) => {
        return fetchAPI(`/candidates/${candidateId}/suspect-review/decompression-artifacts`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
    },

    getSuspiciousActivity: async (since?: string, limit = 100) => {
        const query = new URLSearchParams();
        if (since) query.set('since', since);
        query.set('limit', String(limit));
        const suffix = query.toString() ? `?${query.toString()}` : '';
        return fetchAPI<{ records: any[]; cursor: string | null; server_time: string }>(`/recruiter/suspicious-activity/poll${suffix}`);
    },

    getSuspiciousActivityStreamUrl: (since?: string) => {
        const token = localStorage.getItem('token');
        const query = since ? `?since=${encodeURIComponent(since)}` : '';
        return {
            url: `${API_URL}/recruiter/suspicious-activity/stream${query}`,
            token,
        };
    },

    getCandidateSkills: async (candidateIds: number[]) => {
        const res = await fetch(`${API_URL}/candidates/skills`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(candidateIds)
        });
        return res.json();
    },

    // Recruiter Management
    getRecruiters: async () => {
        const [hr, tech] = await Promise.all([
            fetchAPI<string[]>('/recruiter/hr'),
            fetchAPI<string[]>('/recruiter/technical')
        ]);
        const mapToObj = (names: string[], role: string) => names.map((n, i) => ({ id: `${role}-${i}`, name: n, role }));
        return [...mapToObj(hr, 'HR Recruiter'), ...mapToObj(tech, 'Technical Recruiter')];
    },

    // Group Management
    getGroupDetails: async (groupId: string) => fetchAPI(`/recruiter/groups/${groupId}`),

    getGroupOverviewV2: async (groupId: string) => fetchAPI(`/recruiter/groups/${groupId}`),

    getStageMonitoring: async (groupId: string, stage: string) =>
        fetchAPI<any>(`/recruiter/groups/${groupId}/stages/${stage}/monitoring`),

    getGroupCreationConfig: async () => fetchAPI('/groups/config/creation'),

    // Pipeline & Modules
    getPipelineTemplates: async () => fetchAPI<any[]>('/recruiter/pipeline-templates'),

    getPipelineModules: async () => fetchAPI<any[]>('/recruiter/pipeline-modules'),

    // Assessment Management
    getAssessment: async (assessmentId: string) => {
        return fetchAPI(`/assessments/${assessmentId}`);
    },

    updateAssessment: async (assessmentId: string, data: any) => {
        return fetchAPI(`/assessments/${assessmentId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    deleteAssessment: async (assessmentId: string) => {
        return fetchAPI(`/assessments/${assessmentId}`, {
            method: 'DELETE'
        });
    },

    getAssessmentDetails: async (candidateId: number) => fetchAPI(`/candidates/${candidateId}/assessment-details`),

    getAssessmentTemplates: async () => fetchAPI<any[]>('/assessments/templates'),

    getAssessmentSession: async (sessionId: string) => fetchAPI(`/assessments/sessions/${sessionId}`),

    saveAssessment: async (data: any) => {
        return fetchAPI<any>('/assessments', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // Question Bank
    getQuestionBank: async () => fetchAPI('/questions/bank'),

    createQuestionBank: async (data: any) => {
        return fetchAPI<any>('/questions/bank', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    updateQuestionBank: async (questionId: string, data: any) =>
        fetchAPI<any>(`/questions/bank/${questionId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        }),

    approveQuestion: async (questionId: string) =>
        fetchAPI<any>(`/questions/bank/${questionId}/approve`, { method: 'POST' }),

    regenerateQuestion: async (questionId: string, note: string) =>
        fetchAPI<any>(`/questions/bank/${questionId}/regenerate`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ note })
        }),

    planBankQuestions: async (data: { position_id: string; types: string[]; levels: string[]; language: string; code_language: string }) =>
        fetchAPI<any>('/questions/bank/plan', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        }),

    generateBankQuestions: async (positionId: string, cells: any[]) =>
        fetchAPI<{ job_id: string; total: number }>('/questions/bank/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ position_id: positionId, cells })
        }),

    getBankGeneration: async (jobId: string) => fetchAPI<any>(`/questions/bank/generation/${jobId}`),

    toggleQuestionFavorite: async (questionId: string) => fetchAPI(`/questions/bank/${questionId}/favorite`, { method: 'POST' }),

    deleteQuestionBank: async (questionId: string) => fetchAPI(`/questions/bank/${questionId}`, { method: 'DELETE' }),

    generateQuestionVariant: async (questionId: string) =>
        fetchAPI<any>(`/questions/bank/${questionId}/variant`, { method: 'POST' }),

    getQuestionBankVariants: async (type: string) => fetchAPI(`/questions/variants?type=${type}`),

    generateQuestionVariants: async (baseVariant: any, numVariants: number = 3) => {
        return fetchAPI<any[]>(`/questions/generate-variants?numVariants=${numVariants}`, {
            method: 'POST',
            body: JSON.stringify(baseVariant),
        });
    },

    // Interview Management
    getAIInterviewResult: async (candidateId: number | string) => fetchAPI(`/candidates/${candidateId}/ai-interview-result`),

    getAIInterviewConfig: async (interviewId: string) => fetchAPI<any>(`/interviews/${interviewId}/config`),

    getLiveInterviewQuestions: async (interviewId: string) => fetchAPI(`/interviews/${interviewId}/questions`),

    getRecordedInterviewQuestions: async (interviewId: string) => fetchAPI(`/interviews/recorded/questions/${interviewId}`),

    // Review (Technical Recruiter)
    getAssignedRequests: async () => fetchAPI<any[]>('/recruiter/requests/assigned'),

    reviewRequest: async (requestId: string, status: 'approved' | 'rejected', reviewNotes?: string) => {
        return fetchAPI<any>(`/recruiter/requests/${requestId}/review`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status, review_notes: reviewNotes })
        });
    },

    getPositionHDEvalQAG: async (positionId: string) => {
        return fetchAPI<any>(`/recruiter/positions/${positionId}/hdeval-qag`);
    },

    updatePositionHDEvalQAG: async (positionId: string, questions: any[]) => {
        return fetchAPI<any>(`/recruiter/positions/${positionId}/hdeval-qag`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ questions })
        });
    },

    approvePositionHDEvalQAG: async (positionId: string) => {
        return fetchAPI<any>(`/recruiter/positions/${positionId}/hdeval-qag/approve`, {
            method: 'POST'
        });
    },

    regeneratePositionHDEvalQAG: async (positionId: string) => {
        return fetchAPI<any>(`/recruiter/positions/${positionId}/hdeval-qag/regenerate`, {
            method: 'POST'
        });
    },

    recomputePositionPrescores: async (positionId: string) => {
        return fetchAPI<any>(`/recruiter/positions/${positionId}/prescore/recompute`, {
            method: 'POST'
        });
    },

    // JD Keywords
    generatePositionKeywords: async (positionId: string) => {
        return fetchAPI<{ keywords: Record<string, string[]>; model: string }>(
            `/recruiter/positions/${positionId}/keywords/generate`,
            { method: 'POST' }
        );
    },

    getPositionKeywords: async (positionId: string) => {
        return fetchAPI<Record<string, string[]>>(`/recruiter/positions/${positionId}/keywords`);
    },

    savePositionKeywords: async (positionId: string, keywords: Record<string, string[]>) => {
        return fetchAPI<Record<string, string[]>>(`/recruiter/positions/${positionId}/keywords`, {
            method: 'PUT',
            body: JSON.stringify({ keywords }),
        });
    },

    // Candidate Import & Group Creation
    uploadZipCandidates: async (positionId: string, files: File[]) => {
        const formData = new FormData();
        formData.append('position_id', positionId);
        files.forEach(file => {
            formData.append('files', file);
        });

        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/ingestion/zip`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${token}`
            },
            body: formData
        });
        if (!res.ok) {
            const err = await res.json();
            let errorMessage = 'Upload failed';
            if (err.detail) {
                if (typeof err.detail === 'string') {
                    errorMessage = err.detail;
                } else if (Array.isArray(err.detail)) {
                    errorMessage = err.detail.map((e: any) => e.msg).join(', ');
                } else {
                    errorMessage = JSON.stringify(err.detail);
                }
            }
            throw new Error(errorMessage);
        }
        return res.json();
    },

    createDriveSchedule: async (data: {
        position_id: string;
        drive_folder_id: string;
        drive_folder_url?: string;
        start_date: string;
        frequency_days: number;
        frequency_hours: number;
    }) => {
        const formData = new FormData();
        formData.append('position_id', data.position_id);
        formData.append('drive_folder_id', data.drive_folder_id);
        if (data.drive_folder_url) formData.append('drive_folder_url', data.drive_folder_url);
        formData.append('start_date', data.start_date);
        formData.append('frequency_days', String(data.frequency_days));
        formData.append('frequency_hours', String(data.frequency_hours));

        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/ingestion/drive-schedule`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${token}`
            },
            body: formData
        });
        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || 'Failed to create drive schedule');
        }
        return res.json();
    },

    createGroup: async (data: {
        name: string;
        position_id: string;
        candidate_ids: string[]; // Frontend likely uses string IDs, backend expects UUIDs
        description?: string;
        ai_ranking_used?: boolean;
        nlp_query?: string;
    }) => {
        return fetchAPI<any>(`/recruiter/positions/${data.position_id}/groups`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    archiveGroup: async (groupId: string, sendRejections: boolean): Promise<{ rejected_count: number }> => {
        return fetchAPI(`/recruiter/groups/${groupId}/archive`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ send_rejections: sendRejections })
        });
    },

    deleteGroup: async (groupId: string, action: 'release' | 'reject' | 'transfer' = 'release', transfer_group_id?: string) => {
        return fetchAPI(`/recruiter/groups/${groupId}`, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action, transfer_group_id })
        });
    },

    getCandidateNotes: async (applicationId: string) =>
        fetchAPI<{ id: string; content: string; author_name: string | null; created_at: string }[]>(`/recruiter/candidate_note/${applicationId}`),

    addCandidateNote: async (application_id: string, content: string) =>
        fetchAPI('/recruiter/candidate_note', { method: 'POST', body: JSON.stringify({ application_id, content }) }),

    updateGroup: async (groupId: string, data: { name?: string; status?: string; filtration_flow?: string[]; github_questions_count?: number }) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // Stage Management
    startStage: async (groupId: string, stage: string) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/stages/start`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ stage })
        });
    },

    // Activity Log
    getGroupActivityLog: async (groupId: string) => {
        return fetchAPI(`/recruiter/groups/${groupId}/activity`);
    },

    // Live Integrity Alerts (polling fallback)
    pollGroupAlerts: async (groupId: string, since?: string) => {
        const query = since ? `?since=${encodeURIComponent(since)}` : '';
        return fetchAPI<{ alerts: any[]; cursor: string | null; server_time: string }>(
            `/recruiter/groups/${groupId}/alerts/poll${query}`
        );
    },

    getGroupIntegrityMetrics: async (groupId: string, windowMinutes = 60) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/integrity/metrics?window_minutes=${windowMinutes}`);
    },

    getGroupIntegrityDecisions: async (groupId: string, stage?: string) => {
        const query = stage ? `?stage=${encodeURIComponent(stage)}` : '';
        return fetchAPI<any>(`/recruiter/groups/${groupId}/integrity/decisions${query}`);
    },

    // Interview Assignment
    assignInterview: async (groupId: string, data: {
        interview_type: 'live' | 'recorded';
        config: any;
        sections: any[];
        id?: string;
    }) => {
        // Transform the frontend data structure into the exact shape expected by the backend
        // schema `AssignInterviewRequest`
        const payload = {
            create_new: !data.id,
            interview_config_id: data.id,
            interview_config: {
                title: data.config.title || 'AI Interview',
                interview_type: data.interview_type === 'live' ? 'live_ai' : data.interview_type,
                instructions: data.config.instructions || data.config.systemPrompt || '',
                max_retakes: data.config.maxRetakes || 0,
                ...data.config,
                questions: {
                    items: data.sections,
                    extended_config: data.config
                }
            }
        };

        return fetchAPI<any>(`/recruiter/groups/${groupId}/interviews/assign`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
    },

    deleteInterview: async (groupId: string, interviewId: string) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/interviews/${interviewId}`, {
            method: 'DELETE'
        });
    },

    // Close Stage
    closeStage: async (groupId: string, stage: string) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/stages/close`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ stage })
        });
    },

    // Bulk Candidate Progression
    bulkProgressCandidates: async (groupId: string, data: {
        application_ids: string[];
        action: 'progress' | 'reject' | 'hold';
        current_stage_type?: string;
        reason?: string;
    }) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/candidates/bulk-progress`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // Bulk Progress Preview (dry-run)
    previewBulkProgress: async (groupId: string, data: {
        application_ids: string[];
        action: string;
        current_stage_type?: string;
    }) => {
        return fetchAPI<{
            selected_count: number;
            auto_hold_count: number;
            auto_hold_candidates: { application_id: string; name: string; score: number | null }[];
        }>(`/recruiter/groups/${groupId}/candidates/bulk-progress-preview`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // Resolve held candidates (reject or reactivate)
    resolveHeldCandidates: async (groupId: string, actions: { application_id: string; action: 'reject' | 'reactivate' }[]) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/candidates/held/resolve`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ actions })
        });
    },

    resetStages: async (groupId: string) => {
        return fetchAPI<{ reset_stages: boolean; candidates_reset: number }>(`/recruiter/groups/${groupId}/reset-stages`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({}),
        });
    },

    refactorQuestions: async (questionIds: string[], refactorType: string = 'all') => {
        return fetchAPI<any>('/questions/bank/refactor/batch', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ question_ids: questionIds, refactor_type: refactorType })
        });
    },

    // Send Offers
    sendOffers: async (groupId: string, data: {
        application_ids: string[];
        email_subject: string;
        email_body: string;
    }) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/offers/send`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // Settings
    getSettings: async () => fetchAPI<any>('/recruiter/settings'),

    updateProfile: async (data: any) => {
        return fetchAPI<any>('/recruiter/settings/profile', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    updatePreferences: async (data: any) => {
        return fetchAPI<any>('/recruiter/settings/preferences', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    updateAIPipeline: async (ai_pipeline_config: any) => {
        return fetchAPI<any>('/recruiter/settings/ai-pipeline', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ai_pipeline_config })
        });
    },

    // Schedule Interview
    scheduleInterview: async (groupId: string, data: {
        application_id: string;
        // empty means they can join at any time
        scheduled_at: string | null;
        time_zone?: string | null;
        duration_minutes?: number;
        meeting_link?: string | null;
    }) => {
        return fetchAPI<any>(`/recruiter/groups/${groupId}/interviews/schedule`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data)
        });
    },

    // AI Features
    generateAIQuestion: async (
        data: {
            question_type: string;
            topic: string;
            difficulty: string;
            context?: string;
            use_case?: string;
            metadata?: Record<string, any>;
        },
        signal?: AbortSignal
    ) => {
        return fetchAPI<any>('/recruiter/ai/generate-question', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
            signal
        });
    },

    refineAIQuestion: async (
        questionText: string,
        options?: { useCase?: string; metadata?: Record<string, any> }
    ) => {
        return fetchAPI<{ refinedText: string }>('/recruiter/ai/refine-question', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                question_text: questionText,
                use_case: options?.useCase || '',
                metadata: options?.metadata || undefined,
            })
        });
    },

    enhanceText: async (
        text: string,
        options?: { useCase?: string; metadata?: Record<string, any> }
    ) => {
        return fetchAPI<{ enhancedText: string }>('/recruiter/ai/enhance-text', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                text,
                use_case: options?.useCase || '',
                metadata: options?.metadata || undefined,
            })
        });
    },

    suggestQuestionRubric: async (
        questionText: string,
        options?: {
            referenceAnswer?: string;
            context?: {
                position_title?: string;
                job_description?: string;
                group_name?: string;
                experience_level?: string;
            };
        }
    ) => {
        return fetchAPI<{ rubric_checks: Array<{ id: number; check: string; weight: number }> }>(
            '/recruiter/ai/suggest-question-rubric',
            {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    question_text: questionText,
                    reference_answer: options?.referenceAnswer || undefined,
                    context: options?.context || undefined,
                }),
            }
        );
    },

    suggestJDEnrichment: async (data: {
        job_title?: string;
        gaps_and_roles: string;
        required_skills?: string[];
    }) => {
        return fetchAPI<{
            suggested_job_title: string;
            suggested_job_description: string;
            suggested_skills: string[];
            suggested_experience_level: string;
            suggested_years_of_experience: number;
            suggested_education_level: string;
            suggested_traits: string[];
        }>('/recruiter/ai/suggest-jd-enrichment', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                job_title: data.job_title,
                gaps_and_roles: data.gaps_and_roles,
                required_skills: data.required_skills,
            })
        });
    },

    // Filter Templates
    getFilterTemplates: async () => {
        return fetchAPI<any[]>('/recruiter/filters/templates');
    },

    saveFilterTemplate: async (template: { name: string, filters: any }) => {
        return fetchAPI<any>('/recruiter/filters/templates', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(template)
        });
    },

    deleteFilterTemplate: async (templateId: string) => {
        return fetchAPI(`/recruiter/filters/templates/${templateId}`, {
            method: 'DELETE'
        });
    },

    // Background Tasks
    getBackgroundTasks: async () => fetchAPI<any[]>('/background-tasks/'),
    getBackgroundTaskSloHealth: async () => fetchAPI<any>('/background-tasks/slo-health'),
    getTaskLogs: async (taskId: string) => fetchAPI<any>(`/background-tasks/${taskId}/logs`),
    stopAllVideoTasks: async () => fetchAPI<{ stopped_count: number; message: string }>('/background-tasks/stop-video', { method: 'POST' }),
    stopAllQuestionImportTasks: async () => fetchAPI<{ stopped_count: number; message: string }>('/background-tasks/stop-question-import', { method: 'POST' }),
    stopAllGithubAnalysisTasks: async () => fetchAPI<{ stopped_count: number; message: string }>('/background-tasks/stop-github-analysis', { method: 'POST' }),
    stopAllQagTasks: async () => fetchAPI<{ stopped_count: number; message: string }>('/background-tasks/stop-qag', { method: 'POST' }),
    stopAllCvIngestionTasks: async () => fetchAPI<{ stopped_count: number; message: string }>('/background-tasks/stop-cv-ingestion', { method: 'POST' }),
    stopVideoTask: async (taskId: string) =>
        fetchAPI<{ message: string; task_id: string; status: string }>(`/background-tasks/stop-video/${taskId}`, { method: 'POST' }),
    stopQuestionImportTask: async (taskId: string) =>
        fetchAPI<{ message: string; task_id: string; status: string }>(`/background-tasks/stop-question-import/${taskId}`, { method: 'POST' }),
    stopGithubAnalysisTask: async (taskId: string) =>
        fetchAPI<{ message: string; task_id: string; status: string }>(`/background-tasks/stop-github-analysis/${taskId}`, { method: 'POST' }),
    stopQagTask: async (taskId: string) =>
        fetchAPI<{ message: string; task_id: string; status: string }>(`/background-tasks/stop-qag/${taskId}`, { method: 'POST' }),
    stopCvIngestionTask: async (taskId: string) =>
        fetchAPI<{ message: string; task_id: string; status: string }>(`/background-tasks/stop-cv-ingestion/${taskId}`, { method: 'POST' }),
    deleteBackgroundTask: async (taskId: string, taskCategory: 'video' | 'question_import' | 'github_analysis' | 'qag' | 'cv_ingestion' | 'assessment_grading' | 'assessment_compression') =>
        fetchAPI<{ message: string }>(
            `/background-tasks/${taskId}?task_category=${encodeURIComponent(taskCategory)}`,
            { method: 'DELETE' }
        ),

    // ── Question Import ──────────────────────────────────────────────────────

    /**
     * Start a question import job (Celery background task).
     * @param file - The uploaded file (PDF, DOCX, CSV, XLSX, MD, TXT)
     * @param importType - "generative" | "extraction" | "csv"
     * @param numQuestions - legacy total question count fallback
     * @param contextHint - (generative only) topic hint e.g. "Python OOP"
     * @param questionTypes - comma-separated e.g. "mcq,essay"
     */
    startQuestionImport: async (
        file: File,
        importType: 'generative' | 'extraction' | 'csv',
        numQuestions: number = 10,
        contextHint: string = '',
        recruiterInstructions: string = '',
        questionTypes: string = 'mcq,essay',
        mcqCount: number = 5,
        essayCount: number = 5,
        mcqDifficulty: 'Easy' | 'Medium' | 'Hard' = 'Medium',
        essayDifficulty: 'Easy' | 'Medium' | 'Hard' = 'Medium',
        mcqEasyCount: number = 0,
        mcqMediumCount: number = 0,
        mcqHardCount: number = 0,
        essayEasyCount: number = 0,
        essayMediumCount: number = 0,
        essayHardCount: number = 0,
        processInChunks: boolean = false,
        chunkPageSize: number = 20,
        sheetName?: string,
        columnMapping?: Record<string, string>,
        applyAutoFixes: boolean = false
    ) => {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('import_type', importType);
        formData.append('num_questions', String(numQuestions));
        formData.append('context_hint', contextHint);
        formData.append('recruiter_instructions', recruiterInstructions);
        formData.append('question_types', questionTypes);
        formData.append('mcq_count', String(mcqCount));
        formData.append('essay_count', String(essayCount));
        formData.append('mcq_difficulty', mcqDifficulty);
        formData.append('essay_difficulty', essayDifficulty);
        formData.append('mcq_easy_count', String(mcqEasyCount));
        formData.append('mcq_medium_count', String(mcqMediumCount));
        formData.append('mcq_hard_count', String(mcqHardCount));
        formData.append('essay_easy_count', String(essayEasyCount));
        formData.append('essay_medium_count', String(essayMediumCount));
        formData.append('essay_hard_count', String(essayHardCount));
        formData.append('process_in_chunks', processInChunks ? 'true' : 'false');
        formData.append('chunk_page_size', String(chunkPageSize));
        if (sheetName) {
            formData.append('sheet_name', sheetName);
        }
        if (columnMapping && Object.keys(columnMapping).length > 0) {
            formData.append('column_mapping', JSON.stringify(columnMapping));
        }
        formData.append('apply_auto_fixes', applyAutoFixes ? 'true' : 'false');
        return fetchAPI<{ job_id: string; status: string; message: string; chunked?: boolean; chunk_count?: number; job_ids?: string[] }>(
            '/questions/import',
            { method: 'POST', body: formData }
        );
    },

    preflightQuestionImport: async (file: File, chunkPageSize: number = 20) => {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('chunk_page_size', String(chunkPageSize));
        return fetchAPI<{
            is_pdf: boolean;
            total_pages: number | null;
            max_pages_without_chunking: number;
            requires_chunking: boolean;
            chunk_page_size: number;
            chunk_count: number;
            message: string;
        }>('/questions/import/preflight', { method: 'POST', body: formData });
    },

    preflightSpreadsheetImport: async (file: File, sheetName?: string) => {
        const formData = new FormData();
        formData.append('file', file);
        if (sheetName) {
            formData.append('sheet_name', sheetName);
        }
        return fetchAPI<{
            sheets: string[];
            selected_sheet: string | null;
            columns: string[];
            mapping: Record<string, string | null>;
            confidence: Record<string, number>;
            uncertain_fields: string[];
            valid_rows: number;
            invalid_rows: number;
            row_errors_preview: Array<{ row: number; error: string }>;
            auto_fix_suggestions_preview: Array<{ row: number; error: string; suggestion: string; auto_fixable: boolean }>;
            auto_fixable_count: number;
            unfixable_count: number;
        }>('/questions/import/spreadsheet/preflight', { method: 'POST', body: formData });
    },

    downloadQuestionImportTemplate: async () => {
        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/questions/import/template`, {
            method: 'GET',
            headers: {
                ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
            },
        });

        if (!res.ok) {
            throw new Error(`Failed to download template: ${res.statusText}`);
        }

        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = 'eramatch_question_import_template.csv';
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.URL.revokeObjectURL(url);
    },

    /** List all import jobs for the current organization. */
    listImportJobs: async () => fetchAPI<any[]>('/questions/import/jobs'),

    /** Get draft questions for a completed import job (staging review). */
    getDraftQuestions: async (jobId: string) =>
        fetchAPI<any>(`/questions/import/jobs/${jobId}/draft`),

    downloadImportRowErrorsReport: async (jobId: string) => {
        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/questions/import/jobs/${jobId}/row-errors-report`, {
            method: 'GET',
            headers: {
                ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
            },
        });

        if (!res.ok) {
            throw new Error(`Failed to download row error report: ${res.statusText}`);
        }

        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `import_row_errors_${jobId}.csv`;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        window.URL.revokeObjectURL(url);
    },

    /** Commit approved draft questions into the live Question Bank. */
    approveImportQuestions: async (jobId: string, questions: any[]) =>
        fetchAPI<{ imported_count: number; skipped_count: number; message: string }>(
            `/questions/import/jobs/${jobId}/approve`,
            {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ questions }),
            }
        ),

    refineImportQuestion: async (jobId: string, questionIndex: number) =>
        fetchAPI<{ question_index: number; refined_question: any; message: string }>(
            `/questions/import/jobs/${jobId}/draft/refine`,
            {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ question_index: questionIndex }),
            }
        ),

    // --- CV Ingestion Methods ---

    /** Upload a ZIP of CVs and start processing job. */
    importZipCandidates: async (positionId: string, formData: FormData) => {
        // Ensure position_id is in the form data (backend expects it as a form field)
        if (!formData.has('position_id')) {
            formData.append('position_id', positionId);
        }
        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/ingestion/zip`, {
            method: 'POST',
            headers: {
                ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
            },
            body: formData,
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Failed to upload ZIP.');
        }
        return res.json();
    },

    /** Schedule a Google Drive sync. */
    scheduleDriveIngestion: async (positionId: string, formData: FormData) => {
        // Ensure position_id is in the form data (backend expects it as a form field)
        if (!formData.has('position_id')) {
            formData.append('position_id', positionId);
        }
        const token = localStorage.getItem('token');
        const res = await fetch(`${API_URL}/ingestion/drive-schedule`, {
            method: 'POST',
            headers: {
                ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
            },
            body: formData,
        });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Failed to schedule Drive ingestion.');
        }
        return res.json();
    },

    /** Cancel a Drive schedule. */
    cancelDriveSchedule: async (_positionId: string, scheduleId: string) =>
        fetchAPI<{ message: string }>(
            `/ingestion/drive-schedule/${scheduleId}`,
            { method: 'DELETE' }
        ),

    /** Rank candidates via keyword, Jina semantic, or hybrid search. */
    searchCandidates: async (payload: {
        query: string;
        mode: 'keyword' | 'semantic' | 'hybrid';
        candidates: Array<{ candidate_id: string; application_id: string }>;
    }) =>
        fetchAPI<{ ranked_ids: string[]; scores: Record<string, number>; mode_used: string }>(
            '/candidates/search',
            { method: 'POST', body: JSON.stringify(payload) }
        ),

    rankByQuery: async (payload: unknown, signal?: AbortSignal) =>
        fetchAPI<any>('/candidates/rank/query', { method: 'POST', body: JSON.stringify(payload), signal }),

    rankByJob: async (payload: unknown, signal?: AbortSignal) =>
        fetchAPI<any>('/candidates/rank/job', { method: 'POST', body: JSON.stringify(payload), signal }),
};
