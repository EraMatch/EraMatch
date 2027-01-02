import { describe, it, expect } from 'vitest';
import { stageScore, finishedStage, scoreOutOfTen } from './recruiterMath';

describe('recruiter screen scores', () => {
    const c = { assessmentScore: 90, aiInterviewScore: 30 };

    it('ranks by the stage asked for, whichever way the key is spelled', () => {
        expect(stageScore(c, 'ai_interview')).toBe(30);
        expect(stageScore(c, 'ai-interview')).toBe(30);
    });

    it('counts failed and live candidates as finished', () => {
        expect(finishedStage({ assessment: 'failed' }, 'assessment')).toBe(true);
        expect(finishedStage({ liveInterview: 'completed' }, 'live-interview')).toBe(true);
        expect(finishedStage({ assessment: 'in-progress' }, 'assessment')).toBe(false);
    });

    it('does not show 8 percent as 8 out of 10', () => {
        expect(scoreOutOfTen(8)).toBe('0.8');
        expect(scoreOutOfTen(80)).toBe('8');
        expect(scoreOutOfTen(null)).toBe('N/A');
    });
});
