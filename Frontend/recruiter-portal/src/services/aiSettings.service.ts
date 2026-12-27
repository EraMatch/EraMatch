import { fetchAPI } from './client';

export type ModelChoice = { provider: string; model: string };
export type TaskModel = ModelChoice & { temperature?: number; max_tokens?: number; fallback?: ModelChoice };
export type AISettings = {
    models: Record<string, TaskModel>;
    limits: { daily_calls?: number };
    ocr: { engine?: string };
    speech: { stt?: string };
};
export type AISettingsState = {
    settings: AISettings;
    version: string | null;
    options: { tasks: string[]; providers: string[]; ocr_engines: string[]; stt_engines: string[] };
    keys: Record<string, boolean | null>;
    not_served: string[];
    defaults: Record<string, string>;
};
export type SettingChange = { path: string; before: unknown; after: unknown };
export type HistoryEntry = {
    id: string;
    action: string;
    updated_by: string;
    updated_at: string;
    changes: SettingChange[];
};
export type Grant = { user_id: string; name: string; email: string; role: string; granted: boolean };

const BASE = '/technical-settings';
const post = <T>(path: string, body?: unknown, token?: string) =>
    fetchAPI<T>(`${BASE}${path}`, {
        method: 'POST',
        body: body === undefined ? undefined : JSON.stringify(body),
        headers: token ? { 'X-Elevated-Token': token } : undefined,
    });

export const aiSettingsService = {
    access: () => fetchAPI<{ allowed: boolean }>(`${BASE}/access`),
    read: () => fetchAPI<AISettingsState>(BASE),
    history: () => fetchAPI<HistoryEntry[]>(`${BASE}/history`),
    unlock: (password: string) => post<{ token: string; expires_in: number }>('/unlock', { password }),
    test: (choice: ModelChoice, token: string) =>
        post<{ ok: boolean; message: string }>('/test', { provider: choice.provider, model: choice.model }, token),
    preview: (settings: AISettings, token: string) =>
        post<{ changes: SettingChange[] }>('/preview', settings, token),
    apply: (settings: AISettings, version: string | null, token: string) =>
        post<{ version: string; warnings: string[] }>('/apply', { settings, version }, token),
    rollback: (id: string, token: string) => post<{ version: string; warnings: string[] }>(`/rollback/${id}`, undefined, token),
    grants: () => fetchAPI<Grant[]>(`${BASE}/grants`),
    setGrant: (userId: string, granted: boolean) =>
        fetchAPI(`${BASE}/grants/${userId}`, { method: 'PUT', body: JSON.stringify({ granted }) }),
};
