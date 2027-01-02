import { useState } from 'react';
import { AlertTriangle, XCircle } from 'lucide-react';
import { Button } from '../../ui/button';

interface Props {
  warnings: { code: string; level: 'error' | 'warning'; message: string }[];
  busy: boolean;
  onApprove: () => Promise<unknown>;
  onRegenerate: (note: string) => Promise<unknown>;
}

export function QuestionReviewPanel({ warnings, busy, onApprove, onRegenerate }: Props) {
  const [note, setNote] = useState('');
  const [error, setError] = useState('');

  const run = async (action: () => Promise<unknown>) => {
    setError('');
    try {
      await action();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Request failed');
    }
  };

  return (
    <div className="pt-4 border-t border-gray-100 space-y-3 text-[13px]">
      {warnings.length === 0 && <p className="text-[#64748b]">No warnings.</p>}
      <ul className="space-y-1.5">
        {warnings.map((w, i) => (
          <li
            key={i}
            className={`flex gap-2 p-2.5 rounded-[8px] border ${w.level === 'error' ? 'bg-red-50 border-red-200 text-red-800' : 'bg-amber-50 border-amber-200 text-amber-800'}`}
          >
            {w.level === 'error' ? <XCircle size={14} className="shrink-0 mt-0.5" /> : <AlertTriangle size={14} className="shrink-0 mt-0.5" />}
            <span>{w.message}</span>
          </li>
        ))}
      </ul>
      <Button size="sm" disabled={busy} onClick={() => run(onApprove)}>Approve</Button>
      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        maxLength={1000}
        rows={2}
        aria-label="Note for regeneration"
        placeholder="What should change?"
        className="w-full px-3 py-2 border border-[#e5e7eb] rounded-[8px] resize-none"
      />
      <Button size="sm" variant="outline" disabled={busy} onClick={() => run(() => onRegenerate(note))}>Regenerate</Button>
      {error && <p role="alert" className="text-red-700">{error}</p>}
    </div>
  );
}
