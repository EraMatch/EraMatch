import { ArrowLeft } from 'lucide-react';
import { Button } from '../ui/button';

export interface GroupAnalytics {
  analysis: { cvMatch: number | null; totalCandidates: number; flaggedCandidates: number };
  technicalAI: {
    tech: { avgScore: number | null; passRate: number | null; completed: number };
    ai: { avgScore: number | null; passRate: number | null; completed: number };
  };
  risks: { high: number; medium: number; low: number; cheatingDetected: number };
}

const MIN_SAMPLE = 5;

// an average or rate, only shown when there is enough behind it
export function sampled(value: number | null, n: number, suffix = ''): { value: string; note: string } {
  if (value === null || n === 0) return { value: '--', note: 'no data yet: nothing scored' };
  if (n < MIN_SAMPLE) return { value: '--', note: `too few to compare (n=${n})` };
  return { value: `${value}${suffix}`, note: `n=${n}` };
}

function Stat({ label, definition, value, note }: { label: string; definition: string; value: string | number; note?: string }) {
  return (
    <div className="bg-white rounded-3xl p-6 shadow-sm">
      <div className="text-gray-500 text-sm">{label}</div>
      <div className="text-4xl text-gray-900 my-1">{value}</div>
      {note && <div className="text-xs text-gray-700">{note}</div>}
      <div className="text-xs text-gray-500">{definition}</div>
    </div>
  );
}

interface Props {
  subtitle: string;
  data: GroupAnalytics;
  onBack: () => void;
}

export function GroupInsights({ subtitle, data, onBack }: Props) {
  const { analysis, technicalAI, risks } = data;
  const phases = [
    { title: 'Assessment', stats: technicalAI.tech },
    { title: 'AI interview', stats: technicalAI.ai },
  ];

  return (
    <div className="px-4 md:px-12 py-8 space-y-6">
      <div>
        <button onClick={onBack} className="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-4">
          <ArrowLeft size={20} />
          <span className="text-sm">Back to Groups</span>
        </button>
        <h1 className="text-gray-900 text-3xl mb-2">Group Insights</h1>
        <p className="text-gray-500">{subtitle}. All candidates in the group, as of now.</p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        <Stat label="Candidates" definition="Applications in this group." value={analysis.totalCandidates} />
        <Stat label="CV match" definition="Mean CV match score of the group." value={analysis.cvMatch ?? '--'}
          note={analysis.cvMatch === null ? 'no data yet: no CV has been analysed' : undefined} />
        <Stat label="Candidates with flags" definition="Candidates with at least one integrity flag." value={analysis.flaggedCandidates} />
      </div>

      {phases.map(({ title, stats }) => (
        <section key={title}>
          <h2 className="text-gray-900 mb-3">{title}</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
            <Stat label="Scored" definition="Candidates with a score for this stage." value={stats.completed} />
            <Stat label="Average score" definition="Mean stage score." {...sampled(stats.avgScore, stats.completed)} />
            <Stat label="Pass rate" definition="Share of recorded results marked passed." {...sampled(stats.passRate, stats.completed, '%')} />
          </div>
        </section>
      ))}

      <section>
        <h2 className="text-gray-900 mb-3">Integrity flags</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
          <Stat label="High severity" definition="Number of flags, not candidates." value={risks.high} />
          <Stat label="Medium severity" definition="Number of flags, not candidates." value={risks.medium} />
          <Stat label="Low severity" definition="Number of flags, not candidates." value={risks.low} />
        </div>
      </section>

      <Button variant="outline" onClick={onBack}>Back to Groups</Button>
    </div>
  );
}
