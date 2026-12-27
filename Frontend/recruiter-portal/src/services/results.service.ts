import { fetchAPI } from './client';
import type { ResultsResponse, ResultEvent, CloseResponse, Decision, ResultStage } from '../components/recruiter/groups/results/queueRules';

const base = (groupId: string) => `/recruiter/groups/${groupId}/results`;
const send = <T = unknown>(path: string, body: unknown, method = 'POST') =>
    fetchAPI<T>(path, { method, body: JSON.stringify(body) });

export const resultsService = {
    get: (groupId: string, stage: ResultStage) => fetchAPI<ResultsResponse>(`${base(groupId)}?stage=${stage}`),
    decide: (groupId: string, stage: ResultStage, application_ids: string[], decision: Decision, reason?: string) =>
        send(`${base(groupId)}/decisions`, { stage, application_ids, decision, reason: reason || undefined }),
    undo: (groupId: string, stage: ResultStage, application_ids: string[]) =>
        send(`${base(groupId)}/undo`, { stage, application_ids }),
    sendOutcomes: (groupId: string, stage: ResultStage, application_ids: string[]) =>
        send(`${base(groupId)}/send`, { stage, application_ids }),
    score: (groupId: string, stage: ResultStage, application_id: string, score: number, reason: string) =>
        send(`${base(groupId)}/score`, { stage, application_id, score, reason }),
    retry: (groupId: string, stage: ResultStage, application_ids: string[]) =>
        send(`${base(groupId)}/retry`, { stage, application_ids }),
    close: (groupId: string, stage: ResultStage, preview: boolean) =>
        send<CloseResponse>(`${base(groupId)}/close`, { stage, preview }),
    extend: (groupId: string, stage: ResultStage, application_ids: string[], hours: number) =>
        send(`${base(groupId)}/extend`, { stage, application_ids, hours }),
    setPassMark: (groupId: string, stage: ResultStage, value: number) =>
        send(`${base(groupId)}/pass-mark`, { stage, value }, 'PUT'),
    history: async (groupId: string, applicationId: string) => {
        const res = await fetchAPI<ResultEvent[] | { items: ResultEvent[] }>(`${base(groupId)}/history/${applicationId}`);
        return Array.isArray(res) ? res : res.items ?? [];
    },
};
