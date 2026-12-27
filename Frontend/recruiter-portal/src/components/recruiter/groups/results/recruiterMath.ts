// small score rules shared by the older recruiter screens

interface StageScores {
    assessmentScore: number;
    aiInterviewScore?: number;
    liveInterviewScore?: number;
}

// stage keys show up as ai_interview, ai-interview, live_interview and live-interview
export function stageScore(candidate: StageScores, stage: string): number {
    switch (stage.replace(/_/g, '-')) {
        case 'ai-interview':
            return candidate.aiInterviewScore ?? 0;
        case 'live-interview':
            return candidate.liveInterviewScore ?? 0;
        case 'assessment':
            return candidate.assessmentScore;
        default:
            return Math.max(candidate.assessmentScore, candidate.aiInterviewScore ?? 0, candidate.liveInterviewScore ?? 0);
    }
}

// a failed candidate still finished the stage and counts in its statistics
export function finishedStage(
    candidate: { assessment?: string; aiInterview?: string; liveInterview?: string },
    stage: string,
): boolean {
    const key = stage.replace(/_/g, '-');
    const status = key === 'assessment' ? candidate.assessment
        : key === 'ai-interview' ? candidate.aiInterview
            : key === 'live-interview' ? candidate.liveInterview
                : undefined;
    return status === 'completed' || status === 'failed';
}

// interview scores are stored out of 100 and shown out of 10
export function scoreOutOfTen(value: unknown): string {
    const n = Number(value);
    if (value === null || value === undefined || !Number.isFinite(n) || n < 0) return 'N/A';
    const out = n / 10;
    return Number.isInteger(out) ? String(out) : out.toFixed(1);
}
