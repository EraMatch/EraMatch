import { ApiError } from './apiError';

const API_URL = import.meta.env.VITE_API_URL || `${window.location.protocol}//${window.location.hostname}:8000/api/v1`;

let isRedirectingToLogin = false;
let isRefreshing = false;
let refreshPromise: Promise<string> | null = null;

async function attemptTokenRefresh(): Promise<string> {
    const refreshToken = localStorage.getItem('refresh_token');
    if (!refreshToken) throw new Error('No refresh token');
    const res = await fetch(`${API_URL}/auth/refresh`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: refreshToken }),
    });
    if (!res.ok) throw new Error('Refresh failed');
    const data = await res.json();
    localStorage.setItem('token', data.access_token);
    localStorage.setItem('refresh_token', data.refresh_token);
    return data.access_token;
}

async function fetchAPI<T>(endpoint: string, options?: RequestInit): Promise<T> {
    const token = localStorage.getItem('token');
    const headers: Record<string, string> = {
        ...(token ? { 'Authorization': `Bearer ${token}` } : {}),
        ...((options?.headers as Record<string, string>) || {}),
    };

    // Only add JSON Content-Type if not sending FormData
    if (!(options?.body instanceof FormData) && !headers['Content-Type']) {
        headers['Content-Type'] = 'application/json';
    }

    const res = await fetch(`${API_URL}${endpoint}`, {
        ...options,
        headers,
    });

    if (res.status === 401) {
        let newToken: string;
        try {
            if (isRefreshing && refreshPromise) {
                newToken = await refreshPromise;
            } else {
                isRefreshing = true;
                refreshPromise = attemptTokenRefresh().finally(() => {
                    isRefreshing = false;
                    refreshPromise = null;
                });
                newToken = await refreshPromise;
            }
        } catch {
            if (!isRedirectingToLogin) {
                isRedirectingToLogin = true;
                localStorage.removeItem('token');
                localStorage.removeItem('refresh_token');
                localStorage.removeItem('user');
                const path = window.location.pathname;
                window.location.href = path.startsWith('/admin') ? '/admin/login' : '/recruiter/login';
            }
            throw new Error('Unauthorized');
        }
        const retryHeaders: Record<string, string> = {
            'Authorization': `Bearer ${newToken}`,
            ...((options?.headers as Record<string, string>) || {}),
        };
        if (!(options?.body instanceof FormData) && !retryHeaders['Content-Type']) {
            retryHeaders['Content-Type'] = 'application/json';
        }
        const retryRes = await fetch(`${API_URL}${endpoint}`, { ...options, headers: retryHeaders });
        if (!retryRes.ok) throw await toApiError(retryRes);
        if (retryRes.status === 204) return {} as T;
        return retryRes.json();
    }
    if (!res.ok) throw await toApiError(res);
    if (res.status === 204) return {} as T;
    return res.json();
}

async function toApiError(res: Response): Promise<ApiError> {
    const body = await res.json().catch(() => null);
    return new ApiError(res.status, res.statusText, body?.detail ?? body);
}

export { API_URL, fetchAPI };
