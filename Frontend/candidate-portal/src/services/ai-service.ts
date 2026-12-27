import { fetchAPI } from './client';

const AI_SERVICE_URL: string =
    (import.meta as any).env?.VITE_AI_SERVICE_URL || 'http://localhost:8001';

const REFRESH_MARGIN_MS = 60_000;

let cached: { token: string; expiresAt: number } | null = null;
let pending: Promise<string> | null = null;

async function getProctoringToken(): Promise<string> {
    if (cached && Date.now() < cached.expiresAt - REFRESH_MARGIN_MS) return cached.token;
    if (!pending) {
        pending = fetchAPI<{ token: string; expires_in: number }>('/candidate/proctoring-token', { method: 'POST' })
            .then(({ token, expires_in }) => {
                cached = { token, expiresAt: Date.now() + expires_in * 1000 };
                return token;
            })
            .finally(() => {
                pending = null;
            });
    }
    return pending;
}

/** Drop the cached token, so the next candidate on this browser gets their own. */
export function clearProctoringToken(): void {
    cached = null;
}

/** POST to a proctoring endpoint, e.g. postProctoring('analyze-frame', {...}). */
export async function postProctoring(endpoint: string, payload: unknown): Promise<Response> {
    const send = async () =>
        fetch(`${AI_SERVICE_URL}/proctoring/${endpoint}`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                Authorization: `Bearer ${await getProctoringToken()}`,
            },
            body: JSON.stringify(payload),
        });

    const response = await send();
    if (response.status !== 401) return response;
    clearProctoringToken();
    return send();
}

/** Open the live audio stream. The token travels as a subprotocol, never in the URL. */
export async function openAudioStream(sessionId: string): Promise<WebSocket> {
    const token = await getProctoringToken();
    const url = `${AI_SERVICE_URL.replace(/^http/, 'ws')}/proctoring/ws/audio-stream/${sessionId}`;
    return new WebSocket(url, ['bearer', token]);
}
