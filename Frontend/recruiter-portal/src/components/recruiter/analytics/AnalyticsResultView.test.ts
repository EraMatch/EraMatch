import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { AnalyticsResult, Metric } from '../../../services/analytics.service';
import { AnalyticsResultView } from './AnalyticsResultView';

const rate: Metric = {
    key: 'failure_rate', label: 'AI failure rate', definition: 'Failed out of finished.',
    value: null, unit: 'percent', n: 3, note: 'too few to compare (n=3)', people_count: 1,
};
const result: AnalyticsResult = {
    scope: 'your positions', range: { from: '2026-01-01', to: '2026-03-31' }, empty_reason: null,
    sections: [{ key: 'overall', title: 'Reliability', kind: 'stats', note: null, metrics: [rate] }],
};

const render = (data?: AnalyticsResult, error: unknown = null) =>
    renderToStaticMarkup(createElement(AnalyticsResultView, { data, error, onRetry: () => {}, onOpen: () => {} }));

describe('AnalyticsResultView', () => {
    it('shows an error as an error, not as numbers', () => {
        const html = render(result, new Error('API Error: 500'));
        expect(html).toContain('role="alert"');
        expect(html).toContain('API Error: 500');
        expect(html).not.toContain('AI failure rate');
    });

    it('shows why there is no data', () => {
        const html = render({ ...result, empty_reason: 'no data yet: no applications' });
        expect(html).toContain('no data yet: no applications');
        expect(html).not.toContain('AI failure rate');
    });

    it('shows definition, sample size, range and no value for a small sample', () => {
        const html = render(result);
        for (const text of ['Failed out of finished.', 'n=3', '2026-01-01 to 2026-03-31', 'too few to compare (n=3)', '--']) {
            expect(html).toContain(text);
        }
        expect(html).not.toContain('0%');
    });
});
