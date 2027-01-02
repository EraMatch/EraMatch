import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { analyticsService, type AnalyticsFilters, type AnalyticsView, type Metric } from '../../../services/analytics.service';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '../../ui/dialog';
import { EmptyState, ErrorState, Loading } from './states';

interface Props {
    view: AnalyticsView;
    filters: AnalyticsFilters;
    metric: Metric | null;
    onClose: () => void;
}

export function PeopleDialog({ view, filters, metric, onClose }: Props) {
    const { data, error, refetch } = useQuery({
        queryKey: ['analytics', 'people', view, metric?.key, filters],
        queryFn: () => analyticsService.getPeople(view, metric!.key, filters),
        enabled: !!metric,
    });

    return (
        <Dialog open={!!metric} onOpenChange={(open) => !open && onClose()}>
            <DialogContent className="max-h-[80vh] overflow-y-auto bg-white sm:max-w-[560px]">
                <DialogHeader>
                    <DialogTitle>{metric?.label}</DialogTitle>
                    <DialogDescription>{metric?.definition}</DialogDescription>
                </DialogHeader>
                {error ? <ErrorState error={error} onRetry={() => refetch()} /> : !data ? <Loading /> : data.people.length === 0 ? (
                    <EmptyState reason="Nobody is behind this number any more. Reload the page." />
                ) : (
                    <ul className="divide-y divide-slate-100">
                        {data.people.map((person) => (
                            <li key={person.application_id} className="py-2">
                                <Link className="font-medium text-indigo-700 hover:underline"
                                    to={`/recruiter/candidates/${person.candidate_id}?applicationId=${person.application_id}`}>
                                    {person.name}
                                </Link>
                                <p className="text-xs text-slate-600">
                                    {[person.position, person.note].filter(Boolean).join(' · ')}
                                </p>
                                {person.last_change && (
                                    <p className="text-xs text-slate-500">
                                        last change: {person.last_change.type.replace(/_/g, ' ')} by {person.last_change.by},{' '}
                                        {new Date(person.last_change.at).toLocaleDateString()}
                                    </p>
                                )}
                            </li>
                        ))}
                    </ul>
                )}
            </DialogContent>
        </Dialog>
    );
}
