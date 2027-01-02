import { Button } from '../../ui/button';

export function ErrorState({ error, onRetry }: { error: unknown; onRetry: () => void }) {
    return (
        <div role="alert" className="rounded-2xl border border-red-200 bg-red-50 p-6">
            <p className="font-medium text-red-800">Could not load this</p>
            <p className="mt-1 text-sm text-red-700">{error instanceof Error ? error.message : 'Unknown error'}</p>
            <Button variant="outline" className="mt-3" onClick={onRetry}>Try again</Button>
        </div>
    );
}

export function EmptyState({ reason }: { reason: string }) {
    return <p className="rounded-2xl border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-600">{reason}</p>;
}

export function Loading() {
    return <p role="status" className="p-6 text-sm text-slate-600">Loading...</p>;
}
