import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { api } from '../../../services/api';
import { Button } from '../../ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '../../ui/dialog';

interface Cell {
  skill: string;
  level: string;
  type: string;
  language: string;
  count: number;
}

const TYPES = [['mcq', 'Multiple choice'], ['essay', 'Essay'], ['coding', 'Coding']];
const LEVELS = ['Easy', 'Medium', 'Hard'];

const toggle = (list: string[], value: string) =>
  list.includes(value) ? list.filter((v) => v !== value) : [...list, value];

export function GenerateFromJobModal({ onClose }: { onClose: () => void }) {
  const [positionId, setPositionId] = useState('');
  const [types, setTypes] = useState<string[]>(['mcq', 'essay']);
  const [levels, setLevels] = useState<string[]>(['Medium']);
  const [language, setLanguage] = useState('English');
  const [codeLanguage, setCodeLanguage] = useState('python');
  const [cells, setCells] = useState<Cell[]>([]);
  const [jobId, setJobId] = useState('');

  const positions = useQuery({ queryKey: ['positions', 'all'], queryFn: () => api.recruiter.getPositions() });

  const plan = useMutation({
    mutationFn: () =>
      api.recruiter.planBankQuestions({ position_id: positionId, types, levels, language, code_language: codeLanguage }),
    onSuccess: (data) => setCells(data.cells),
  });

  const generate = useMutation({
    mutationFn: (wanted: Cell[]) => api.recruiter.generateBankQuestions(positionId, wanted),
    onSuccess: (data) => setJobId(data.job_id),
  });

  const job = useQuery({
    queryKey: ['questionBank', 'generation', jobId],
    queryFn: () => api.recruiter.getBankGeneration(jobId),
    enabled: !!jobId,
    refetchInterval: (query) => (['completed', 'failed'].includes(query.state.data?.status) ? false : 2000),
  });

  const total = cells.reduce((sum, c) => sum + c.count, 0);
  const items: any[] = job.data?.items || [];
  const failed = items.filter((i) => i.status === 'failed');
  const finished = ['completed', 'failed'].includes(job.data?.status);
  const error = positions.error || plan.error || generate.error || job.error;
  const field = 'border border-[#e5e7eb] rounded-[8px] px-3 py-2 text-[14px]';

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-w-2xl max-h-[85vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Generate from job</DialogTitle>
        </DialogHeader>

        {!jobId && (
          <div className="space-y-4 text-[14px]">
            <select
              aria-label="Position"
              value={positionId}
              onChange={(e) => { setPositionId(e.target.value); setCells([]); }}
              className={`w-full ${field}`}
            >
              <option value="">Choose a position</option>
              {((positions.data as any[]) || []).map((p) => (
                <option key={p.id} value={p.id}>{p.jobTitle ?? p.title}</option>
              ))}
            </select>
            <div className="flex flex-wrap gap-4">
              {TYPES.map(([value, label]) => (
                <label key={value} className="flex items-center gap-1.5">
                  <input type="checkbox" checked={types.includes(value)} onChange={() => { setTypes(toggle(types, value)); setCells([]); }} />
                  {label}
                </label>
              ))}
              <span className="text-gray-300">|</span>
              {LEVELS.map((level) => (
                <label key={level} className="flex items-center gap-1.5">
                  <input type="checkbox" checked={levels.includes(level)} onChange={() => { setLevels(toggle(levels, level)); setCells([]); }} />
                  {level}
                </label>
              ))}
            </div>
            <div className="flex gap-3">
              <select aria-label="Language" value={language} onChange={(e) => { setLanguage(e.target.value); setCells([]); }} className={field}>
                <option>English</option>
                <option>Arabic</option>
              </select>
              <select aria-label="Coding language" value={codeLanguage} onChange={(e) => { setCodeLanguage(e.target.value); setCells([]); }} className={field}>
                <option value="python">Python</option>
                <option value="javascript">JavaScript</option>
              </select>
              <Button variant="outline" disabled={!positionId || !types.length || !levels.length || plan.isPending} onClick={() => plan.mutate()}>
                Build plan
              </Button>
            </div>

            {cells.length > 0 && (
              <>
                <table className="w-full text-left">
                  <thead>
                    <tr className="text-[12px] text-[#64748b]">
                      <th className="py-1">Skill</th><th>Level</th><th>Type</th><th>Questions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cells.map((cell, index) => (
                      <tr key={index} className="border-t border-gray-100">
                        <td className="py-1">{cell.skill}</td>
                        <td>{cell.level}</td>
                        <td>{cell.type}</td>
                        <td>
                          <input
                            type="number"
                            min={0}
                            max={10}
                            aria-label={`Questions for ${cell.skill} ${cell.level} ${cell.type}`}
                            value={cell.count}
                            onChange={(e) => {
                              const count = Math.max(0, Math.min(10, Math.floor(Number(e.target.value) || 0)));
                              setCells(cells.map((c, i) => (i === index ? { ...c, count } : c)));
                            }}
                            className={`w-20 ${field}`}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <Button disabled={!total || total > 60 || generate.isPending} onClick={() => generate.mutate(cells.filter((c) => c.count > 0))}>
                  Generate {total} drafts
                </Button>
                {total > 60 && <p className="text-red-700">At most 60 questions at a time.</p>}
              </>
            )}
          </div>
        )}

        {jobId && (
          <div className="space-y-3 text-[14px]">
            <p>
              {items.filter((i) => i.status === 'ok').length} of {items.length} drafts saved
              {finished ? '.' : ', working...'} Review them in the bank before they can be used.
            </p>
            <ul className="space-y-1.5">
              {items.map((item, index) => (
                <li key={index} className={`p-2 rounded-[8px] border ${item.status === 'failed' ? 'border-red-200 bg-red-50 text-red-800' : 'border-gray-200'}`}>
                  {item.cell.skill} / {item.cell.level} / {item.cell.type}: {item.status === 'failed' ? item.error : item.status === 'ok' ? `${item.warnings} warning(s)` : 'waiting'}
                </li>
              ))}
            </ul>
            {finished && failed.length > 0 && (
              <Button variant="outline" disabled={generate.isPending} onClick={() => generate.mutate(failed.map((i) => ({ ...i.cell, count: 1 })))}>
                Retry failed
              </Button>
            )}
          </div>
        )}

        {error && <p role="alert" className="text-red-700 text-[13px]">{(error as Error).message}</p>}
      </DialogContent>
    </Dialog>
  );
}
