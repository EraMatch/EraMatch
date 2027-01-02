import { fetchAPI } from './client';

export interface Consent {
    version: string;
    text: string[];
    accepted: boolean;
}

export interface Outcome {
    position_title: string;
    stage: string;
    state: 'submitted' | 'under_review' | 'next_stage' | 'not_selected' | 'offer';
    updated_at: string | null;
    next_step: string | null;
    // needed to answer an offer
    offer_id?: string;
    offer_status?: 'sent' | 'accepted' | 'declined' | 'expired' | null;
    // the plan of a live interview that is still open
    interview_at?: string | null;
    interview_minutes?: number | null;
    meeting_link?: string | null;
}

export const candidateService = {
    getConsent: async () => fetchAPI<Consent>('/candidate/consent'),
    acceptConsent: async (version: string) =>
        fetchAPI<Consent>('/candidate/consent', { method: 'POST', body: JSON.stringify({ version }) }),
    getOutcomes: async () => fetchAPI<Outcome[]>('/candidate/outcomes'),
    respondToOffer: async (offerId: string, accept: boolean) =>
        fetchAPI(`/candidate/offers/${offerId}/respond`, { method: 'POST', body: JSON.stringify({ accept }) }),
    getHome: async () => fetchAPI('/candidate/home'),
    getAssessments: async () => fetchAPI('/candidate/assessments'),
    getProfile: async () => fetchAPI('/candidate/profile'),

    // Assessment endpoints
    getAssessmentConfig: async () => fetchAPI('/assessment/config'),
    startAssessment: async (data: { assessment_id: string; stage_id: string; browser_info?: Record<string, unknown> }) =>
        fetchAPI('/assessment/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    saveAnswer: async (data: {
        session_id: string;
        question_id: string;
        answer_data: Record<string, unknown>;
        time_spent_seconds?: number;
    }) =>
        fetchAPI('/assessment/answer', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    runCode: async (data: { code: string; language: string; stdin?: string }) =>
        fetchAPI('/assessment/run-code', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    runTests: async (data: { session_id: string; question_id: string; code: string; language: string }) =>
        fetchAPI('/assessment/run-tests', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    submitAssessment: async (data: { session_id: string }) =>
        fetchAPI('/assessment/submit', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    uploadAssessmentRecording: async (sessionId: string, recording: Blob, recordingType: 'screen' | 'webcam' = 'screen') => {
        const form = new FormData();
        form.append('session_id', sessionId);
        form.append('recording_type', recordingType);
        form.append('recording', recording, `assessment-${sessionId}-${recordingType}.webm`);
        return fetchAPI<{ recording_url: string; message: string }>('/assessment/recording', {
            method: 'POST',
            body: form,
        });
    },
    heartbeat: async (sessionId: string) =>
        fetchAPI(`/assessment/heartbeat/${sessionId}`),
    reportIntegrityEvent: async (data: {
        session_id: string;
        event_type: string;
        severity?: 'low' | 'medium' | 'high';
        source?: string;
        confidence?: number;
        timestamp_seconds?: number;
        evidence?: string;
        metadata?: Record<string, unknown>;
    }) =>
        fetchAPI<{
            flag_id: string;
            status: string;
            message: string;
            enforcement_action?: 'none' | 'warn' | 'pause' | 'terminate';
            enforcement_reason?: string | null;
        }>('/assessment/integrity-event', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    getAssessmentIntegrityDecision: async (sessionId: string) =>
        fetchAPI(`/assessment/integrity-decision/${sessionId}`),

    // Interview endpoints
    getInterviewConfig: async () => fetchAPI('/interview/config'),
    startInterview: async (data: { config_id: string }) =>
        fetchAPI('/interview/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    getInterviewStatus: async (sessionId: string) =>
        fetchAPI(`/interview/status/${sessionId}`),
    completeInterview: async (data: { session_id: string }) =>
        fetchAPI('/interview/complete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    uploadInterviewResponse: async (data: {
        session_id: string;
        question_id: string;
        question_text: string;
        video: Blob;
    }) => {
        const form = new FormData();
        form.append('session_id', data.session_id);
        form.append('question_id', data.question_id);
        form.append('question_text', data.question_text);
        form.append('video', data.video, `${data.question_id}.webm`);

        return fetchAPI('/interview/response', {
            method: 'POST',
            body: form,
        });
    },
    reportInterviewIntegrityEvent: async (data: {
        session_id: string;
        event_type: string;
        severity?: 'low' | 'medium' | 'high';
        source?: string;
        confidence?: number;
        timestamp_seconds?: number;
        evidence?: string;
        metadata?: Record<string, unknown>;
    }) =>
        fetchAPI<{
            flag_id: string;
            status: string;
            message: string;
            enforcement_action?: 'none' | 'warn' | 'pause' | 'terminate';
            enforcement_reason?: string | null;
        }>('/interview/integrity-event', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(data),
        }),
    getInterviewIntegrityDecision: async (sessionId: string) =>
        fetchAPI(`/interview/integrity-decision/${sessionId}`),
};
