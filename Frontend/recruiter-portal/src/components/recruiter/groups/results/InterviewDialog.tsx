import { useState } from 'react';
import { ConfirmDialog } from './ConfirmDialog';
import { myTimeZone, planOf, planProblem, type PlanForm } from './interviewPlan';
import type { ResultItem } from './queueRules';

const field = 'mt-1 w-full rounded-xl border border-[#777680] bg-white px-3 py-2 text-sm text-[#1B1B1F] focus:outline-2 focus:outline-[#4F55C9]';

export function InterviewDialog({ people, onConfirm, onCancel }: {
    people: ResultItem[];
    onConfirm: (plan: PlanForm) => void;
    onCancel: () => void;
}) {
    const [plan, setPlan] = useState(() => planOf(people));
    const set = (change: Partial<PlanForm>) => setPlan({ ...plan, ...change });
    const problem = planProblem(plan);
    const title = people.length === 1 ? `Live interview for ${people[0].name}` : `Live interview for ${people.length} people`;
    return (
        <ConfirmDialog title={title} confirm="Save and email" pending={!!problem} onCancel={onCancel} onConfirm={() => onConfirm(plan)}>
            <div className="flex flex-col gap-3 text-left">
                {people.length > 1 && <p>{people.map((i) => i.name).join(', ')} get the same plan. It replaces any time they already have.</p>}
                <label className="text-sm">Date and time, {myTimeZone()}
                    <input className={field} type="datetime-local" value={plan.when} onChange={(e) => set({ when: e.target.value })} />
                </label>
                <p className="text-sm">{plan.when ? 'They can join from 15 minutes before.' : 'Leave it empty to let them join at any time.'}</p>
                {plan.when && (
                    <label className="text-sm">Length in minutes
                        <input className={field} type="number" min={5} max={480} value={plan.minutes} onChange={(e) => set({ minutes: e.target.value })} />
                    </label>
                )}
                <label className="text-sm">Meeting link, only if it is not in the candidate portal
                    <input className={field} type="url" placeholder="https://" value={plan.link} onChange={(e) => set({ link: e.target.value })} />
                </label>
                {problem && <p role="alert" className="text-sm text-[#BA1A1A]">{problem}</p>}
            </div>
        </ConfirmDialog>
    );
}
