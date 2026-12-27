import { useEffect, useState } from 'react';
import { toast } from 'sonner';
import { KeyRound } from 'lucide-react';
import { Card } from '../../ui/card';
import { Button } from '../../ui/button';
import { Input } from '../../ui/input';
import { Label } from '../../ui/label';
import { fetchAPI } from '../../../services/client';
import { confirmAction, type PendingAction } from './confirmAction';

interface Token {
    id: string;
    name: string;
    scope: 'read' | 'decide';
    expires_at: string;
    revoked_at: string | null;
    last_used_at: string | null;
}

const day = (value: string) => new Date(value).toLocaleDateString();
const message = (error: unknown) => (error instanceof Error ? error.message : 'Something went wrong');

export function AssistantAccess() {
    const [tokens, setTokens] = useState<Token[]>([]);
    const [actions, setActions] = useState<PendingAction[]>([]);
    const [name, setName] = useState('');
    const [scope, setScope] = useState<'read' | 'decide'>('read');
    const [days, setDays] = useState(30);
    const [created, setCreated] = useState('');
    const [busy, setBusy] = useState(false);

    const load = async () => {
        try {
            const [t, a] = await Promise.all([
                fetchAPI<Token[]>('/recruiter/mcp/tokens'),
                fetchAPI<PendingAction[]>('/recruiter/mcp/pending-actions'),
            ]);
            setTokens(t);
            setActions(a);
        } catch (error) {
            toast.error(message(error));
        }
    };

    useEffect(() => { load(); }, []);

    const run = async (task: () => Promise<unknown>, done: string) => {
        setBusy(true);
        try {
            await task();
            toast.success(done);
        } catch (error) {
            toast.error(message(error));
        } finally {
            setBusy(false);
            load();
        }
    };

    const create = () => run(async () => {
        const result = await fetchAPI<{ token: string }>('/recruiter/mcp/tokens', {
            method: 'POST',
            body: JSON.stringify({ name: name.trim(), scope, expires_in_days: days }),
        });
        setCreated(result.token);
        setName('');
    }, 'Token created');

    return (
        <div className="space-y-6">
            {actions.length > 0 && (
                <Card className="p-6">
                    <h3 className="text-gray-700 font-medium">Waiting for your confirmation</h3>
                    <p className="text-gray-500 text-sm mb-4">Prepared by an assistant. Nothing changes until you confirm.</p>
                    {actions.map((a) => (
                        <div key={a.id} className="py-3 border-b border-gray-100 flex items-start justify-between gap-4">
                            <div className="min-w-0">
                                <p className="text-gray-700 font-medium">
                                    {a.kind === 'note'
                                        ? 'Save note'
                                        : `Mark as ${a.payload.decision} (${a.payload.stage?.replace('_', ' ')})`}
                                </p>
                                <p className="text-gray-500 text-sm break-words">{a.candidates.join(', ')}</p>
                                <p className="text-gray-500 text-sm break-words whitespace-pre-wrap">
                                    {a.kind === 'note' ? a.payload.content : a.payload.reason}
                                </p>
                            </div>
                            <div className="flex gap-2">
                                <Button disabled={busy} onClick={() => run(() => confirmAction(fetchAPI, a), 'Confirmed')}>
                                    Confirm
                                </Button>
                                <Button
                                    variant="outline"
                                    disabled={busy}
                                    onClick={() => run(
                                        () => fetchAPI(`/recruiter/mcp/pending-actions/${a.id}/discard`, { method: 'POST' }),
                                        'Discarded',
                                    )}
                                >
                                    Discard
                                </Button>
                            </div>
                        </div>
                    ))}
                </Card>
            )}

            <Card className="p-6">
                <div className="flex items-center gap-3 mb-6">
                    <div className="w-10 h-10 rounded-lg flex items-center justify-center bg-indigo-50">
                        <KeyRound className="w-5 h-5 text-indigo-600" />
                    </div>
                    <div>
                        <h3 className="text-gray-700 font-medium">Access tokens</h3>
                        <p className="text-gray-500 text-sm">Let an AI assistant use EraMatch with your permissions</p>
                    </div>
                </div>

                <div className="flex flex-wrap items-end gap-3 mb-4">
                    <div className="flex-1 min-w-[160px]">
                        <Label htmlFor="token-name">Name</Label>
                        <Input id="token-name" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div>
                        <Label htmlFor="token-scope">Access</Label>
                        <select
                            id="token-scope"
                            className="block h-9 rounded-md border border-gray-200 px-2 text-sm"
                            value={scope}
                            onChange={(e) => setScope(e.target.value as 'read' | 'decide')}
                        >
                            <option value="read">Read only</option>
                            <option value="decide">Read and prepare actions</option>
                        </select>
                    </div>
                    <div>
                        <Label htmlFor="token-days">Expires in</Label>
                        <select
                            id="token-days"
                            className="block h-9 rounded-md border border-gray-200 px-2 text-sm"
                            value={days}
                            onChange={(e) => setDays(Number(e.target.value))}
                        >
                            {[7, 30, 90, 365].map((d) => <option key={d} value={d}>{d} days</option>)}
                        </select>
                    </div>
                    <Button disabled={busy || !name.trim()} onClick={create}>Create token</Button>
                </div>

                {created && (
                    <div className="mb-4 rounded-lg bg-indigo-50 p-3">
                        <p className="text-sm text-gray-700 mb-2">Copy it now. It will not be shown again.</p>
                        <div className="flex items-center gap-2">
                            <code className="flex-1 break-all text-sm">{created}</code>
                            <Button
                                variant="outline"
                                onClick={() => navigator.clipboard.writeText(created).then(
                                    () => toast.success('Copied'),
                                    () => toast.error('Could not copy'),
                                )}
                            >
                                Copy
                            </Button>
                        </div>
                    </div>
                )}

                {tokens.length === 0 && <p className="text-gray-500 text-sm">No tokens yet.</p>}
                {tokens.map((t) => {
                    const expired = new Date(t.expires_at) <= new Date();
                    return (
                        <div key={t.id} className="flex items-center justify-between py-3 border-b border-gray-100">
                            <div>
                                <p className="text-gray-700 font-medium">{t.name}</p>
                                <p className="text-gray-500 text-sm">
                                    {t.scope === 'read' ? 'Read only' : 'Read and prepare actions'}
                                    {' · '}{t.revoked_at ? 'Revoked' : expired ? 'Expired' : `Expires ${day(t.expires_at)}`}
                                    {' · '}{t.last_used_at ? `Last used ${day(t.last_used_at)}` : 'Never used'}
                                </p>
                            </div>
                            {!t.revoked_at && !expired && (
                                <Button
                                    variant="outline"
                                    disabled={busy}
                                    onClick={() => run(
                                        () => fetchAPI(`/recruiter/mcp/tokens/${t.id}`, { method: 'DELETE' }),
                                        'Token revoked',
                                    )}
                                >
                                    Revoke
                                </Button>
                            )}
                        </div>
                    );
                })}
            </Card>
        </div>
    );
}
