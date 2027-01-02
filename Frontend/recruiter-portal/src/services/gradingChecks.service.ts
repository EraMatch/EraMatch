import { fetchAPI } from './client';
import type { CheckSet, GradedQuestion } from '../components/recruiter/groups/results/checkRules';

const BASE = '/recruiter/grading/checks';
const post = (path: string, body: unknown) => fetchAPI<CheckSet>(path, { method: 'POST', body: JSON.stringify(body) });

export const gradingChecksService = {
    versions: (questionText: string) => fetchAPI<CheckSet[]>(`${BASE}?question_text=${encodeURIComponent(questionText)}`),
    // without checks the model drafts them, with checks they are saved as written
    draft: (question: GradedQuestion, checks?: { text: string; weight: number }[]) =>
        post(`${BASE}/generate`, {
            question_text: question.text, rubric: question.rubric, reference_answer: question.reference, checks,
        }),
    approve: (checkSetId: string, checks: { text: string; weight: number }[]) =>
        post(`${BASE}/${checkSetId}/approve`, { checks }),
};
