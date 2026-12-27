import { Bar, BarChart, CartesianGrid, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { AnalyticsSection, Metric } from '../../../services/analytics.service';

const BAR = '#4f46e5';

export function formatValue(metric: Metric): string {
    if (metric.value === null) return '--';
    if (metric.unit === 'percent') return `${metric.value}%`;
    if (metric.unit === 'days') return `${metric.value} d`;
    if (metric.unit === 'points') return `${metric.value} pts`;
    return String(metric.value);
}

type Open = (metric: Metric) => void;

function MetricRow({ metric, onOpen }: { metric: Metric; onOpen: Open }) {
    return (
        <li>
            <button
                type="button"
                disabled={metric.people_count === 0}
                onClick={() => onOpen(metric)}
                className="flex w-full items-start justify-between gap-4 px-4 py-3 text-left enabled:hover:bg-slate-50 enabled:cursor-pointer"
            >
                <span className="min-w-0">
                    <span className="block font-medium text-slate-900">{metric.label}</span>
                    <span className="block text-xs text-slate-500">{metric.definition}</span>
                    {metric.note && <span className="block text-xs text-slate-700">{metric.note}</span>}
                </span>
                <span className="shrink-0 text-right">
                    <span className="block text-2xl font-semibold text-slate-900">{formatValue(metric)}</span>
                    <span className="block text-xs text-slate-500">n={metric.n}</span>
                </span>
            </button>
        </li>
    );
}

function MetricList({ metrics, onOpen }: { metrics: Metric[]; onOpen: Open }) {
    return (
        <ul className="divide-y divide-slate-100">
            {metrics.map((metric) => <MetricRow key={metric.key} metric={metric} onOpen={onOpen} />)}
        </ul>
    );
}

function Chart({ section, onOpen }: { section: AnalyticsSection; onOpen: Open }) {
    const histogram = section.kind === 'histogram';
    const data = section.metrics.map((metric, i) => ({ metric, x: i * 10 + 5, label: metric.label, value: metric.value }));
    const open = (entry: { payload?: { metric: Metric }; metric?: Metric }) => {
        const metric = entry.metric ?? entry.payload?.metric;
        if (metric && metric.people_count > 0) onOpen(metric);
    };
    const bar = <Bar dataKey="value" fill={BAR} maxBarSize={24} cursor="pointer" onClick={open} isAnimationActive={false}
        radius={histogram || section.kind === 'bars' ? [4, 4, 0, 0] : 4} />;

    return (
        <div className="px-4" aria-hidden="true">
            <ResponsiveContainer width="100%" height={histogram ? 220 : Math.max(160, data.length * 36)}>
                {histogram ? (
                    <BarChart data={data} margin={{ top: 20, right: 8, left: -16 }}>
                        <CartesianGrid vertical={false} stroke="#e2e8f0" />
                        <XAxis dataKey="x" type="number" domain={[0, 100]} ticks={[0, 20, 40, 60, 80, 100]} tick={{ fontSize: 12 }} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 12 }} />
                        <Tooltip labelFormatter={(x) => `score ${Number(x) - 5} to ${Number(x) === 95 ? 100 : Number(x) + 4}`} />
                        {bar}
                        {section.pass_mark != null && (
                            <ReferenceLine x={section.pass_mark} stroke="#334155" strokeDasharray="4 3"
                                label={{ value: `pass mark ${section.pass_mark}`, position: 'top', fontSize: 12, fill: '#334155' }} />
                        )}
                    </BarChart>
                ) : (
                    <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16 }}>
                        <CartesianGrid horizontal={false} stroke="#e2e8f0" />
                        <XAxis type="number" allowDecimals={false} tick={{ fontSize: 12 }} />
                        <YAxis type="category" dataKey="label" width={140} tick={{ fontSize: 12 }} />
                        <Tooltip />
                        {bar}
                    </BarChart>
                )}
            </ResponsiveContainer>
        </div>
    );
}

export function SectionView({ section, onOpen }: { section: AnalyticsSection; onOpen: Open }) {
    const chart = section.kind === 'funnel' || section.kind === 'bars' || section.kind === 'histogram';
    const hasData = section.metrics.some((metric) => (metric.value ?? 0) > 0);
    // the histogram bars are listed as a compact table, empty buckets left out
    const listed = section.kind === 'histogram'
        ? [...section.metrics.filter((m) => (m.value ?? 0) > 0), ...(section.extra ?? [])]
        : section.metrics;

    return (
        <section className="overflow-hidden rounded-2xl border border-slate-200 bg-white">
            <h2 className="px-4 pt-4 pb-2 text-base font-semibold text-slate-900">{section.title}</h2>
            {section.note && <p className="px-4 pb-3 text-sm text-slate-600">{section.note}</p>}
            {chart && hasData && <Chart section={section} onOpen={onOpen} />}
            <MetricList metrics={listed} onOpen={onOpen} />
        </section>
    );
}
