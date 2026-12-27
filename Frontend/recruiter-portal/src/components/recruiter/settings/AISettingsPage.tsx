import { useCallback, useEffect, useState } from 'react';
import { toast } from 'sonner';
import { Button } from '../../ui/button';
import { Card } from '../../ui/card';
import { Input } from '../../ui/input';
import { Label } from '../../ui/label';
import {
    aiSettingsService,
    type AISettings,
    type AISettingsState,
    type HistoryEntry,
    type ModelChoice,
    type SettingChange,
    type TaskModel,
} from '../../../services/aiSettings.service';

const SELECT = 'h-9 rounded-md border border-gray-200 bg-white px-2 text-sm disabled:opacity-60';
const label = (value: string) => value.replace(/_/g, ' ');
const show = (value: unknown) => (value === null || value === undefined ? 'default' : String(value));
const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong');

function Changes({ changes }: { changes: SettingChange[] }) {
    return (
        <table className="w-full text-sm">
            <thead className="text-left text-gray-500">
                <tr><th>Setting</th><th>Before</th><th>After</th></tr>
            </thead>
            <tbody>
                {changes.map((c) => (
                    <tr key={c.path} className="border-t border-gray-100">
                        <td className="py-1">{label(c.path)}</td>
                        <td>{show(c.before)}</td>
                        <td>{show(c.after)}</td>
                    </tr>
                ))}
            </tbody>
        </table>
    );
}

export function AISettingsPage() {
    const [state, setState] = useState<AISettingsState | null>(null);
    const [draft, setDraft] = useState<AISettings | null>(null);
    const [history, setHistory] = useState<HistoryEntry[]>([]);
    const [error, setError] = useState('');
    const [password, setPassword] = useState('');
    const [token, setToken] = useState('');
    const [review, setReview] = useState<SettingChange[] | null>(null);
    const [tests, setTests] = useState<Record<string, { ok: boolean; message: string }>>({});
    const [busy, setBusy] = useState(false);

    const load = useCallback(async () => {
        try {
            const [next, log] = await Promise.all([aiSettingsService.read(), aiSettingsService.history()]);
            setState(next);
            setDraft(next.settings);
            setHistory(log);
            setReview(null);
        } catch (e) {
            setError(message(e));
        }
    }, []);

    useEffect(() => { load(); }, [load]);

    if (error) return <div className="p-10 text-sm text-red-600">{error}</div>;
    if (!state || !draft) return <div className="p-10 text-sm text-gray-500">Loading AI settings...</div>;

    const locked = !token;
    const run = async (action: () => Promise<void>) => {
        setBusy(true);
        try {
            await action();
        } catch (e) {
            // the unlock expires after a few minutes, keep the draft and ask again
            if (message(e).includes('Enter your password again')) setToken('');
            toast.error(message(e));
        } finally {
            setBusy(false);
        }
    };

    const edit = (next: AISettings) => {
        setDraft(next);
        setReview(null);
    };

    const setTask = (task: string, value: TaskModel | undefined) => {
        const models = { ...draft.models };
        if (value) models[task] = value;
        else delete models[task];
        edit({ ...draft, models });
    };

    const test = (slot: string, choice: ModelChoice) => run(async () => {
        const result = await aiSettingsService.test(choice, token);
        setTests((all) => ({ ...all, [slot]: result }));
    });

    const savedModel = (slot: string) => {
        const [task, fallback] = slot.split(' ');
        const saved = state.settings.models[task];
        return fallback ? saved?.fallback?.model : saved?.model;
    };

    // a fallback has no default of its own
    const defaultLabel = (slot: string) => (state.defaults?.[slot] ? `default (${state.defaults[slot]})` : 'default');

    const modelFields = (slot: string, choice: ModelChoice | undefined, onChange: (c?: ModelChoice) => void) => (
        <div className="flex flex-wrap items-center gap-2">
            <select
                className={SELECT}
                disabled={locked}
                aria-label={`${label(slot)} provider`}
                value={choice?.provider ?? ''}
                onChange={(e) => onChange(e.target.value ? { provider: e.target.value, model: choice?.model ?? '' } : undefined)}
            >
                <option value="">{defaultLabel(slot)}</option>
                {state.options.providers.map((p) => <option key={p} value={p}>{p}</option>)}
            </select>
            {choice && (
                <>
                    <Input
                        className="w-64"
                        disabled={locked}
                        aria-label={`${label(slot)} model`}
                        placeholder="model name"
                        value={choice.model}
                        onChange={(e) => onChange({ ...choice, model: e.target.value })}
                    />
                    <Button variant="outline" size="sm" disabled={locked || busy || !choice.model} onClick={() => test(slot, choice)}>
                        Test
                    </Button>
                    {state.not_served.includes(slot.replace(' ', '.'))
                        && choice.model === savedModel(slot) && (
                        <span className="text-xs text-red-600">no longer served by NVIDIA, choose another model</span>
                    )}
                    {tests[slot] && (
                        <span className={`text-xs ${tests[slot].ok ? 'text-green-600' : 'text-red-600'}`}>
                            {tests[slot].ok ? 'passed' : `failed: ${tests[slot].message}`}
                        </span>
                    )}
                </>
            )}
        </div>
    );

    const numberField = (name: string, value: number | undefined, onChange: (v?: number) => void) => (
        <Input
            type="number"
            className="w-32"
            disabled={locked}
            aria-label={name}
            placeholder={name}
            value={value ?? ''}
            onChange={(e) => onChange(e.target.value === '' ? undefined : Number(e.target.value))}
        />
    );

    return (
        <div className="px-12 py-8 space-y-6">
            <div>
                <h1 className="text-[#111827] text-[32px] mb-1">AI settings</h1>
                <p className="text-sm text-gray-500">
                    Models, limits and engines for your organization. API keys are set on the server:{' '}
                    {state.options.providers
                        .map((p) => `${p} ${state.keys[p] === null ? 'unknown' : state.keys[p] ? 'set' : 'not set'}`)
                        .join(', ')}.
                </p>
            </div>

            {locked && (
                <Card className="p-6">
                    <form
                        className="flex items-end gap-3"
                        onSubmit={(e) => {
                            e.preventDefault();
                            run(async () => {
                                const unlocked = await aiSettingsService.unlock(password);
                                setToken(unlocked.token);
                                setPassword('');
                            });
                        }}
                    >
                        <div>
                            <Label htmlFor="unlock">Enter your password again to make changes</Label>
                            <Input id="unlock" type="password" autoComplete="current-password" value={password}
                                onChange={(e) => setPassword(e.target.value)} />
                        </div>
                        <Button type="submit" disabled={busy || !password}>Unlock</Button>
                    </form>
                </Card>
            )}

            <Card className="p-6 space-y-4">
                {state.options.tasks.map((task) => {
                    const current = draft.models[task];
                    return (
                        <div key={task} className="border-b border-gray-100 pb-3 space-y-2">
                            <p className="text-sm font-medium capitalize text-gray-900">{label(task)}</p>
                            {modelFields(task, current, (c) => setTask(task, c && { ...current, ...c }))}
                            {current && (
                                <div className="flex flex-wrap items-center gap-2">
                                    {numberField('temperature', current.temperature, (v) => setTask(task, { ...current, temperature: v }))}
                                    {numberField('max tokens', current.max_tokens, (v) => setTask(task, { ...current, max_tokens: v }))}
                                    <span className="text-xs text-gray-500">fallback</span>
                                    {modelFields(`${task} fallback`, current.fallback, (c) => setTask(task, { ...current, fallback: c }))}
                                </div>
                            )}
                        </div>
                    );
                })}

                <div className="flex flex-wrap items-center gap-6 text-sm">
                    <label className="flex items-center gap-2">
                        Daily calls
                        {numberField('no limit set', draft.limits.daily_calls, (v) => edit({ ...draft, limits: { daily_calls: v } }))}
                    </label>
                    <label className="flex items-center gap-2">
                        OCR engine
                        <select className={SELECT} disabled={locked} value={draft.ocr.engine ?? ''}
                            onChange={(e) => edit({ ...draft, ocr: { engine: e.target.value || undefined } })}>
                            <option value="">default</option>
                            {state.options.ocr_engines.map((v) => <option key={v} value={v}>{label(v)}</option>)}
                        </select>
                    </label>
                    <label className="flex items-center gap-2">
                        Speech to text
                        <select className={SELECT} disabled={locked} value={draft.speech.stt ?? ''}
                            onChange={(e) => edit({ ...draft, speech: { stt: e.target.value || undefined } })}>
                            <option value="">default</option>
                            {state.options.stt_engines.map((v) => <option key={v} value={v}>{label(v)}</option>)}
                        </select>
                    </label>
                </div>

                <Button
                    disabled={locked || busy}
                    onClick={() => run(async () => {
                        const { changes } = await aiSettingsService.preview(draft, token);
                        if (changes.length) setReview(changes);
                        else toast.info('Nothing to change');
                    })}
                >
                    Review changes
                </Button>
            </Card>

            {review && !locked && (
                <Card className="p-6 space-y-4">
                    <h2 className="text-lg font-semibold">Review before applying</h2>
                    <Changes changes={review} />
                    <p className="text-xs text-gray-500">Changed models are tested again. Nothing is applied if a test fails.</p>
                    <Button
                        disabled={busy}
                        onClick={() => run(async () => {
                            const { warnings } = await aiSettingsService.apply(draft, state.version, token);
                            toast.success('Settings applied');
                            warnings.forEach((w) => toast.warning(w));
                            await load();
                        })}
                    >
                        {busy ? 'Applying...' : 'Apply'}
                    </Button>
                </Card>
            )}

            <Card className="p-6 space-y-4">
                <h2 className="text-lg font-semibold">History</h2>
                {!history.length && <p className="text-sm text-gray-500">No changes yet.</p>}
                {history.map((entry) => (
                    <div key={entry.id} className="border-t border-gray-100 pt-3 space-y-2">
                        <div className="flex items-center justify-between">
                            <p className="text-sm text-gray-700">
                                {entry.action} by {entry.updated_by}, {new Date(entry.updated_at).toLocaleString()}
                            </p>
                            <Button
                                variant="outline"
                                size="sm"
                                disabled={locked || busy}
                                onClick={() => {
                                    if (!window.confirm('Put the settings back to how they were before this change?')) return;
                                    run(async () => {
                                        const { warnings } = await aiSettingsService.rollback(entry.id, token);
                                        toast.success('Settings rolled back');
                                        warnings.forEach((w) => toast.warning(w));
                                        await load();
                                    });
                                }}
                            >
                                Undo to before this
                            </Button>
                        </div>
                        <Changes changes={entry.changes} />
                    </div>
                ))}
            </Card>
        </div>
    );
}
