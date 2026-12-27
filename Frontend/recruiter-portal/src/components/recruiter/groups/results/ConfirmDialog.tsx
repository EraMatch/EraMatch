import type { ReactNode } from 'react';
import {
    AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription,
    AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '../../../ui/alert-dialog';
import { m3 } from '../../../../lib/m3';

// a question before anything that can not be taken back
export function ConfirmDialog({ title, children, confirm, pending, onConfirm, onCancel }: {
    title: string;
    children: ReactNode;
    confirm: string;
    pending?: boolean;
    onConfirm: () => void;
    onCancel: () => void;
}) {
    return (
        <AlertDialog open onOpenChange={(open) => !open && onCancel()}>
            <AlertDialogContent className="z-[120]">
                <AlertDialogHeader>
                    <AlertDialogTitle>{title}</AlertDialogTitle>
                    <AlertDialogDescription asChild><div>{children}</div></AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                    <AlertDialogCancel className={m3.outlined}>Cancel</AlertDialogCancel>
                    <button type="button" className={m3.filled} disabled={pending} onClick={onConfirm}>{confirm}</button>
                </AlertDialogFooter>
            </AlertDialogContent>
        </AlertDialog>
    );
}
