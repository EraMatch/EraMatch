import { fetchAPI } from './client';

export type AnalyticsView = 'today' | 'position' | 'admin' | 'ai-quality';

export interface Metric {
    key: string;
    label: string;
    definition: string;
    value: number | null;
    unit: 'count' | 'percent' | 'days' | 'points';
    n: number;
    note: string | null;
    people_count: number;
}

export interface AnalyticsSection {
    key: string;
    title: string;
    kind: 'rows' | 'stats' | 'funnel' | 'bars' | 'histogram';
    note: string | null;
    metrics: Metric[];
    extra?: Metric[];
    pass_mark?: number | null;
}

export interface AnalyticsResult {
    scope: string;
    range: { from?: string; to?: string; as_of?: string };
    empty_reason: string | null;
    sections: AnalyticsSection[];
}

export interface Person {
    application_id: string;
    candidate_id: string;
    name: string;
    position: string;
    note: string;
    last_change: { type: string; by: string; at: string } | null;
}

export interface AnalyticsFilters {
    position_id?: string;
    from?: string;
    to?: string;
}

const query = (params: object) => {
    const search = new URLSearchParams(
        Object.entries(params).filter(([, value]) => value) as [string, string][],
    ).toString();
    return search ? `?${search}` : '';
};

export const analyticsService = {
    getPositions: () => fetchAPI<{ id: string; title: string; status: string }[]>('/analytics/positions'),
    getView: (view: AnalyticsView, filters: AnalyticsFilters) =>
        fetchAPI<AnalyticsResult>(`/analytics/${view}${query(filters)}`),
    getPeople: (view: AnalyticsView, key: string, filters: AnalyticsFilters) =>
        fetchAPI<{ label: string; definition: string; people: Person[] }>(
            `/analytics/people${query({ view, key, ...filters })}`,
        ),
};
