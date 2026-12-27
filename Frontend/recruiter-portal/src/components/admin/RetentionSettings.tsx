import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { fetchAPI } from '../../services/client';
import { Card } from '../ui/card';
import { Button } from '../ui/button';
import { Input } from '../ui/input';
import { Label } from '../ui/label';
import { Switch } from '../ui/switch';

interface Retention { days: number | null; enabled: boolean }
interface Preview { rows: number; files: number }

export function RetentionSettings() {
    const queryClient = useQueryClient();
    const { data, error } = useQuery({ queryKey: ['admin', 'retention'], queryFn: () => fetchAPI<Retention>('/admin/retention') });
    const [days, setDays] = useState('');
    const [enabled, setEnabled] = useState(false);

    useEffect(() => {
        if (!data) return;
        setDays(data.days ? String(data.days) : '');
        setEnabled(data.enabled);
    }, [data]);

    const value = Number(days);
    const valid = Number.isInteger(value) && value >= 1 && value <= 3650;

    const preview = useMutation({ mutationFn: (d: number) => fetchAPI<Preview>(`/admin/retention/preview?days=${d}`) });
    const save = useMutation({
        mutationFn: () => fetchAPI<Retention>('/admin/retention', { method: 'PUT', body: JSON.stringify({ days: value, enabled }) }),
        onSuccess: (saved) => queryClient.setQueryData(['admin', 'retention'], saved),
    });
    const problem = error || preview.error || save.error;

    return (
        <Card className="rounded-3xl p-6">
            <h3 className="mb-1 font-medium text-gray-700">Data retention</h3>
            <p className="mb-4 text-sm text-gray-500">
                When on, recordings, interview transcripts and monitoring events older than this are deleted daily and cannot be restored.
                Scores, decisions, written answers and CVs are kept.
            </p>
            <div className="flex flex-col gap-4">
                <div className="max-w-[200px]">
                    <Label htmlFor="retention-days">Keep for (days)</Label>
                    <Input id="retention-days" type="number" min={1} max={3650} value={days}
                        onChange={(e) => { setDays(e.target.value); preview.reset(); save.reset(); }} />
                </div>
                <label className="flex items-center gap-3 text-sm">
                    <Switch checked={enabled} onCheckedChange={(v) => { setEnabled(v); save.reset(); }} />
                    Delete expired data automatically
                </label>
                <div className="flex flex-wrap gap-3">
                    <Button variant="outline" className="rounded-full" disabled={!valid || preview.isPending} onClick={() => preview.mutate(value)}>
                        Preview what would be deleted
                    </Button>
                    <Button className="rounded-full" disabled={!valid || !data || save.isPending} onClick={() => save.mutate()}>
                        {save.isPending ? 'Saving...' : 'Save'}
                    </Button>
                </div>
                <p role="status" className="text-sm text-gray-600">
                    {preview.data && `Right now this would delete or clear ${preview.data.rows} records and ${preview.data.files} files.`}
                    {save.isSuccess && ' Saved.'}
                </p>
                {problem && <p role="alert" className="text-sm text-red-700">{problem.message}</p>}
            </div>
        </Card>
    );
}
