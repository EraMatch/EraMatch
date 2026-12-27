// keeps what the server actually said, including {code, message, application_ids}
export class ApiError extends Error {
    status: number;
    code?: string;
    applicationIds: string[];

    constructor(status: number, statusText: string, detail: unknown) {
        const body = (detail && typeof detail === 'object' && !Array.isArray(detail) ? detail : {}) as Record<string, unknown>;
        const text = typeof detail === 'string'
            ? detail
            : Array.isArray(detail)
                ? detail.map((i: any) => i?.msg || JSON.stringify(i)).join('; ')
                : typeof body.message === 'string' ? body.message : '';
        super(text ? `API Error: ${text}` : `API Error: ${status} ${statusText}`);
        this.status = status;
        this.code = typeof body.code === 'string' ? body.code : undefined;
        this.applicationIds = Array.isArray(body.application_ids) ? body.application_ids.map(String) : [];
    }
}
