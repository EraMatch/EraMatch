import { fetchAPI } from './client';

// Live Interview V2 service — session token + room management
// API_URL base = http://localhost:8000/api/v1 — paths below are relative to that
export const liveInterviewService = {
    /**
     * Candidate: Get a LiveKit JWT to join their interview room.
     * The backend verifies the frozen bank, creates a session, and dispatches the agent.
     *
     * Returns: { token, url, room_name, session_id }
     */
    getSessionToken: async () => fetchAPI('/live-interview-v2/session/token'),
};
