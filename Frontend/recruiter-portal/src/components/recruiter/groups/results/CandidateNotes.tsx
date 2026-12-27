import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { recruiterService } from '../../../../services/recruiter.service';
import { m3 } from '../../../../lib/m3';

// notes the team shares on one application
export function CandidateNotes({ applicationId }: { applicationId: string }) {
    const queryClient = useQueryClient();
    const key = ['candidate-notes', applicationId];
    const notes = useQuery({ queryKey: key, queryFn: () => recruiterService.getCandidateNotes(applicationId), staleTime: 0 });
    const [text, setText] = useState('');
    const add = useMutation({
        mutationFn: (content: string) => recruiterService.addCandidateNote(applicationId, content),
        onSuccess: () => {
            setText('');
            return queryClient.invalidateQueries({ queryKey: key });
        },
    });
    const error = notes.error || add.error;

    return (
        <div className="mt-3 flex flex-col gap-2">
            {notes.isLoading && <p className={m3.supporting}>Loading notes...</p>}
            {notes.data?.length === 0 && <p className={m3.supporting}>No notes yet.</p>}
            {!!notes.data?.length && (
                <ul className="flex flex-col gap-1">
                    {notes.data.map((n) => (
                        <li key={n.id} className="text-sm break-words">
                            <span className="whitespace-pre-wrap">{n.content}</span>
                            <span className={`block text-xs ${m3.supporting}`}>
                                {n.author_name ?? 'Admin'}, {new Date(`${n.created_at}Z`).toLocaleString()}
                            </span>
                        </li>
                    ))}
                </ul>
            )}
            <form className="flex flex-col items-start gap-2" onSubmit={(e) => {
                e.preventDefault();
                if (text.trim()) add.mutate(text.trim());
            }}>
                <textarea className="w-full rounded-xl border border-[#777680] bg-white px-3 py-2 text-sm focus:outline-2 focus:outline-[#4F55C9]"
                    rows={2} maxLength={2000} aria-label="New note" placeholder="Add a note for your team"
                    value={text} onChange={(e) => setText(e.target.value)} />
                <button type="submit" className={m3.outlined} disabled={!text.trim() || add.isPending}>Add note</button>
            </form>
            {error && <p role="alert" className={m3.error}>{error.message}</p>}
        </div>
    );
}
