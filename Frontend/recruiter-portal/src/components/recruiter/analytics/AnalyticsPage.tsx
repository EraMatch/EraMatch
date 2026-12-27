import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import { analyticsService, type AnalyticsFilters, type AnalyticsView, type Metric } from '../../../services/analytics.service';
import { AnalyticsResultView } from './AnalyticsResultView';
import { PeopleDialog } from './PeopleDialog';
import { EmptyState, ErrorState, Loading } from './states';

const TABS: { view: AnalyticsView; label: string; adminOnly?: boolean }[] = [
    { view: 'today', label: 'Today' },
    { view: 'position', label: 'Position' },
    { view: 'admin', label: 'Admin', adminOnly: true },
    { view: 'ai-quality', label: 'AI quality' },
];

const isAdmin = () => {
    try {
        return String(JSON.parse(localStorage.getItem('user') ?? '{}').role).toLowerCase() === 'admin';
    } catch {
        return false;
    }
};

const field = 'mt-1 block h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm';

export function AnalyticsPage() {
    const [params, setParams] = useSearchParams();
    const [metric, setMetric] = useState<Metric | null>(null);
    const tabs = TABS.filter((tab) => !tab.adminOnly || isAdmin());
    const view = tabs.find((tab) => tab.view === params.get('view'))?.view ?? 'today';

    const set = (key: string, value: string) => {
        const next = new URLSearchParams(params);
        if (value) next.set(key, value); else next.delete(key);
        setParams(next, { replace: true });
    };

    const positions = useQuery({
        queryKey: ['analytics', 'positions'],
        queryFn: analyticsService.getPositions,
        enabled: view === 'position',
    });
    const positionId = params.get('position') || positions.data?.[0]?.id;
    const filters: AnalyticsFilters = view === 'today' ? {} : {
        from: params.get('from') || undefined,
        to: params.get('to') || undefined,
        position_id: view === 'position' ? positionId : undefined,
    };
    const ready = view !== 'position' || !!positionId;
    const result = useQuery({
        queryKey: ['analytics', view, filters],
        queryFn: () => analyticsService.getView(view, filters),
        enabled: ready,
    });

    return (
        <div className="space-y-4 p-4 md:p-8">
            <h1 className="text-2xl font-semibold text-slate-900">Analytics</h1>
            <div role="tablist" className="flex gap-1 overflow-x-auto border-b border-slate-200">
                {tabs.map((tab) => (
                    <button key={tab.view} type="button" role="tab" aria-selected={view === tab.view}
                        onClick={() => set('view', tab.view)}
                        className={`h-11 shrink-0 border-b-2 px-4 text-sm ${view === tab.view
                            ? 'border-indigo-600 text-indigo-700' : 'border-transparent text-slate-600'}`}>
                        {tab.label}
                    </button>
                ))}
            </div>

            {view !== 'today' && (
                <div className="flex flex-wrap gap-3">
                    {view === 'position' && (
                        <label className="text-xs text-slate-600">
                            Position
                            <select className={field} value={positionId ?? ''} onChange={(e) => set('position', e.target.value)}>
                                {positions.data?.map((p) => <option key={p.id} value={p.id}>{p.title} ({p.status})</option>)}
                            </select>
                        </label>
                    )}
                    <label className="text-xs text-slate-600">
                        From
                        <input type="date" className={field} value={filters.from ?? result.data?.range.from ?? ''}
                            onChange={(e) => set('from', e.target.value)} />
                    </label>
                    <label className="text-xs text-slate-600">
                        To
                        <input type="date" className={field} value={filters.to ?? result.data?.range.to ?? ''}
                            onChange={(e) => set('to', e.target.value)} />
                    </label>
                </div>
            )}

            {ready ? (
                <AnalyticsResultView data={result.data} error={result.error} onRetry={() => result.refetch()} onOpen={setMetric} />
            ) : positions.error ? (
                <ErrorState error={positions.error} onRetry={() => positions.refetch()} />
            ) : positions.data ? (
                <EmptyState reason="no data yet: there are no positions to show" />
            ) : <Loading />}

            <PeopleDialog view={view} filters={filters} metric={metric} onClose={() => setMetric(null)} />
        </div>
    );
}
