import { API_URL } from './client';
import { queryClient } from '../lib/queryClient';
import { clearProctoringToken } from './ai-service';

function clearCandidateCache() {
    queryClient.clear();
    localStorage.removeItem('eramatch-candidate-cache');
}

function getUserIdFromToken(token: string): string {
    try {
        const payload = JSON.parse(atob(token.split('.')[1]))
        return String(payload.sub ?? payload.user_id ?? payload.id ?? '')
    } catch { return '' }
}

async function post(path: string, body: object): Promise<void> {
    const res = await fetch(`${API_URL}${path}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
    }).catch(() => { throw new Error('We could not reach the server. Try again.'); });
    if (res.ok) return;
    const { detail } = await res.json().catch(() => ({ detail: '' }));
    throw new Error(typeof detail === 'string' && detail ? detail : 'Something went wrong. Try again.');
}

export const authService = {
    forgotPassword: (email: string) => post('/candidate/forgot-password', { email }),
    resetPassword: (token: string, password: string) => post('/candidate/reset-password', { token, password }),
    login: async (username: string, pass: string) => {
        const payload = { username, password: pass };

        const res = await fetch(`${API_URL}/candidate/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error('Invalid username or password');
        const data = await res.json();
        // Clear cache when a different user logs in
        const newUserId = getUserIdFromToken(data.access_token) || 'guest'
        const prevOwner = localStorage.getItem('eramatch-candidate-cache-owner')
        if (!prevOwner || prevOwner !== newUserId) clearCandidateCache();
        localStorage.setItem('eramatch-candidate-cache-owner', newUserId)
        clearProctoringToken();
        localStorage.setItem('access_token', data.access_token);
        if (data.refresh_token) {
            localStorage.setItem('refresh_token', data.refresh_token);
        }
        return data;
    },
    getToken: () => localStorage.getItem('access_token'),
    logout: () => {
        clearProctoringToken();
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
    },
    isAuthenticated: () => !!localStorage.getItem('access_token'),
};
