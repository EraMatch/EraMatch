import type { AnalyticsResult, Metric } from '../../../services/analytics.service';
import { SectionView } from './SectionView';
import { EmptyState, ErrorState, Loading } from './states';

interface Props {
    data: AnalyticsResult | undefined;
    error: unknown;
    onRetry: () => void;
    onOpen: (metric: Metric) => void;
}

export function AnalyticsResultView({ data, error, onRetry, onOpen }: Props) {
    if (error) return <ErrorState error={error} onRetry={onRetry} />;
    if (!data) return <Loading />;

    const { range } = data;
    return (
        <div className="space-y-4">
            <p className="text-sm text-slate-600">
                {data.scope}, {range.as_of ? `as of ${new Date(range.as_of).toLocaleString()}` : `${range.from} to ${range.to}`}
            </p>
            {data.empty_reason ? <EmptyState reason={data.empty_reason} /> : (
                <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
                    {data.sections.map((section) => <SectionView key={section.key} section={section} onOpen={onOpen} />)}
                </div>
            )}
        </div>
    );
}
