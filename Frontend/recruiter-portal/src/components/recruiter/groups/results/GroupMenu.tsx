import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { recruiterService } from '../../../../services/recruiter.service';
import { m3 } from '../../../../lib/m3';
import { ArchiveGroupModal } from '../ArchiveGroupModal';
import { GroupDeleteModal } from '../GroupDeleteModal';

const CLOSED = ['rejected', 'offered', 'hired', 'withdrawn'];

// rename, archive and delete the whole group
export function GroupMenu({ groupId, group, canArchive, onGone, onMessage }: {
    groupId: string;
    group: any;
    canArchive: boolean;
    onGone: () => void;
    onMessage: (text: string, kind?: 'ok' | 'err') => void;
}) {
    const queryClient = useQueryClient();
    const [open, setOpen] = useState<'rename' | 'archive' | 'delete' | null>(null);
    const [name, setName] = useState('');
    const candidates: { status: string }[] = group.candidates ?? [];
    const others = useQuery({
        queryKey: ['groups', 'of-position', group.position_id],
        queryFn: () => recruiterService.getPositionGroups(group.position_id),
        enabled: open === 'delete',
    });
    const otherList = ((others.data as any)?.groups ?? others.data ?? []) as any[];
    const done = () => queryClient.invalidateQueries({ queryKey: ['groups'] });

    const rename = async () => {
        try {
            await recruiterService.updateGroup(groupId, { name: name.trim() });
            await done();
            setOpen(null);
            onMessage('Group renamed');
        } catch (e: any) {
            onMessage(e.message, 'err');
        }
    };

    return (
        <>
            <button type="button" className={m3.outlined} onClick={() => { setName(group.name ?? ''); setOpen('rename'); }}>Rename</button>
            {canArchive && <button type="button" className={m3.outlined} onClick={() => setOpen('archive')}>Archive group</button>}
            <button type="button" className={m3.outlined} onClick={() => setOpen('delete')}>Delete group</button>

            {open === 'rename' && (
                <form className="flex w-full flex-wrap items-center gap-2"
                    onKeyDown={(e) => e.key === 'Escape' && setOpen(null)}
                    onSubmit={(e) => { e.preventDefault(); if (name.trim()) rename(); }}>
                    <input className="min-w-0 flex-1 rounded-xl border border-[#777680] px-3 py-2 text-sm focus:outline-2 focus:outline-[#4F55C9]"
                        aria-label="Group name" maxLength={100} autoFocus value={name} onChange={(e) => setName(e.target.value)} />
                    <button type="submit" className={m3.filled} disabled={!name.trim()}>Save name</button>
                    <button type="button" className={m3.outlined} onClick={() => setOpen(null)}>Cancel</button>
                </form>
            )}
            {open === 'archive' && (
                <ArchiveGroupModal
                    groupName={group.name}
                    nonRejectedCount={candidates.filter((c) => !CLOSED.includes(c.status)).length}
                    onClose={() => setOpen(null)}
                    onConfirm={async (sendRejections) => {
                        try {
                            const res = await recruiterService.archiveGroup(groupId, sendRejections);
                            await done();
                            setOpen(null);
                            onMessage(sendRejections ? `Group archived, ${res.rejected_count} rejected` : 'Group archived');
                            onGone();
                        } catch (e: any) {
                            setOpen(null);
                            onMessage(e.message, 'err');
                        }
                    }}
                />
            )}
            {open === 'delete' && (
                <GroupDeleteModal isOpen groupId={groupId} groupName={group.name} candidateCount={candidates.length}
                    availableGroups={otherList.filter((g) => String(g.id) !== groupId && g.status !== 'archived')}
                    onClose={() => setOpen(null)}
                    onConfirm={async () => { await done(); onGone(); }} />
            )}
        </>
    );
}
