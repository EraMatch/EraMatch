// saves only what the candidate changed, one at a time, and keeps it on the device until the server has it

export type AnswerData = Record<string, unknown>;

export interface DraftStore {
    getItem(key: string): string | null;
    setItem(key: string, value: string): void;
    removeItem(key: string): void;
}

export function createAnswerSaver(
    sessionId: string,
    save: (questionId: string, data: AnswerData) => Promise<unknown>,
    store: DraftStore,
) {
    const key = `answer-drafts:${sessionId}`;
    // shared between tabs, so always read before writing
    const read = (): Record<string, AnswerData> => {
        try {
            return JSON.parse(store.getItem(key) || '{}');
        } catch {
            return {};
        }
    };
    const write = (drafts: Record<string, AnswerData>) => {
        try {
            if (Object.keys(drafts).length) store.setItem(key, JSON.stringify(drafts));
            else store.removeItem(key);
        } catch {
            // storage full or blocked, the in memory copy still gets sent
        }
    };

    const pending = new Map<string, AnswerData>(Object.entries(read()));
    let chain: Promise<boolean> = Promise.resolve(true);

    const drain = async (): Promise<boolean> => {
        let failed = false;
        for (const id of [...pending.keys()]) {
            const data = pending.get(id)!;
            try {
                await save(id, data);
            } catch {
                failed = true;
                continue;
            }
            if (pending.get(id) !== data) continue;
            pending.delete(id);
            const drafts = read();
            if (JSON.stringify(drafts[id]) === JSON.stringify(data)) {
                delete drafts[id];
                write(drafts);
            }
        }
        // edits that arrived while we were sending
        return !failed && pending.size ? drain() : !failed;
    };

    return {
        drafts: () => Object.fromEntries(pending),
        edit(questionId: string, data: AnswerData) {
            pending.set(questionId, data);
            write({ ...read(), [questionId]: data });
        },
        // resolves true once nothing is left to send
        flush(): Promise<boolean> {
            chain = chain.then(drain, drain);
            return chain;
        },
    };
}

export type AnswerSaver = ReturnType<typeof createAnswerSaver>;

export function answerValue(data: AnswerData | undefined): string | number | undefined {
    const value = data?.selected_option ?? data?.text ?? data?.code;
    return typeof value === 'string' || typeof value === 'number' ? value : undefined;
}

// 0 based index of the first question without a saved response, ids.length when all are done
export function resumeIndex(questionIds: string[], responses: { question_id: string }[]): number {
    const done = new Set(responses.map((r) => String(r.question_id)));
    const next = questionIds.findIndex((id) => !done.has(String(id)));
    return next === -1 ? questionIds.length : next;
}
