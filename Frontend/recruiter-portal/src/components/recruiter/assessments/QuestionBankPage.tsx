import { useState, useEffect, useRef, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Search, Plus, Filter, BookOpen, Code as CodeIcon, Database, Globe, Cpu, ArrowLeft, Edit2, Trash2, Copy, Star, Clock, ChevronDown, Download, Upload, Tag, FileText, CheckCircle, XCircle, Sparkles, Inbox, Eye, AlertTriangle } from 'lucide-react';
import { api } from '../../../services/api';
import { useQuestionBank, useImportJobs, useCreateQuestion, useDeleteQuestion, useToggleQuestionFavorite, useDeleteImportJob, useUpdateQuestion, useApproveQuestion, useRegenerateQuestion } from '../../../hooks/questionBank/useQuestionBank';
import { useQueryClient } from '@tanstack/react-query';
import { queryKeys } from '../../../lib/queryKeys';
import { MCQEditor } from '../../common/MCQEditor';
import { EssayEditor } from '../../common/EssayEditor';
import { CodeEditor } from '../../common/CodeEditor';
import { QuestionImportModal } from './QuestionImportModal';
import { QuestionImportReview } from './QuestionImportReview';
import { GenerateFromJobModal } from './GenerateFromJobModal';
import { QuestionReviewPanel } from './QuestionReviewPanel';

// --- Interfaces ---

interface Question {
  id: string;
  text: string;
  category: string;
  difficulty: 'Easy' | 'Medium' | 'Hard';
  type: 'Multiple Choice' | 'Code' | 'Essay';
  tags: string[];
  usageCount: number;
  avgScore: number;
  createdAt: string;
  createdBy: string;
  isFavorite: boolean;
  // Extended properties (matching QuestionVariant somewhat)
  options?: string[];
  correctAnswer?: number | number[];
  multipleCorrect?: boolean;
  codeLanguage?: string;
  codeTemplate?: string;
  testCases?: { input: string; output: string; isHidden?: boolean; points?: number; id?: string }[];
  maxWords?: number;
  explanation?: string;
  expectedKeywords?: string[];
  rubric?: string;
  evidence?: string;
  referenceAnswer?: string;
  rubricYesNoChecks?: { id: number; check: string; weight: number }[];
  needsReview?: boolean;
  criticScore?: number;
  criticWeightedScore?: number;
  criticFeedback?: string;
  criticChecks?: { id?: number; criterion: string; verdict: "YES" | "NO"; weight?: number; weighted_value?: number }[];
  retryCount?: number;
  importType?: string;
  importJobId?: string;
  sourceFilename?: string;
  status?: 'draft' | 'reviewed' | 'approved';
  warnings?: { code: string; level: 'error' | 'warning'; message: string }[];
  // carried through the editors so saving does not drop them
  referenceAnswerCode?: string;
  starterCode?: string;
  functionName?: string;
  inputFormat?: string;
  outputFormat?: string;
  examples?: any[];
  constraints?: string[];
  topics?: string[];
}

// Interface used by the shared editors
interface QuestionVariant {
  referenceAnswerCode?: string;
  starterCode?: string;
  functionName?: string;
  inputFormat?: string;
  outputFormat?: string;
  questionExamples?: any[];
  questionConstraints?: string[];
  topics?: string[];
  id: string;
  questionText: string;
  type: 'mcq' | 'essay' | 'code';
  options?: string[];
  correctAnswer?: number | number[];
  multipleCorrect?: boolean;
  explanation?: string;
  difficulty?: 'Easy' | 'Medium' | 'Hard';
  category?: string;
  tags?: string[];
  // Essay
  expectedKeywords?: string[];
  maxWords?: number;
  rubric?: string;
  // Imported metadata
  evidence?: string;
  referenceAnswer?: string;
  rubricYesNoChecks?: Array<{ id?: number; check?: string; weight?: number }>;
  needsReview?: boolean;
  criticScore?: number;
  criticWeightedScore?: number;
  criticFeedback?: string;
  criticChecks?: Array<{ id?: number; criterion: string; verdict: 'YES' | 'NO'; reason?: string; weight?: number; weighted_value?: number }>;
  retryCount?: number;
  importType?: string;
  importJobId?: string;
  sourceFilename?: string;
  // Code
  codeTemplate?: string;
  testCases?: any[];
  language?: string;
  timeLimit?: number;
  memoryLimit?: number;
}

interface QuestionBankPageProps {
  onBack: () => void;
}

// one shared array, a new [] on every render would loop the effects below
const NO_QUESTIONS: any[] = [];

export function QuestionBankPage({ onBack }: QuestionBankPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();

  // --- TanStack Query hooks ---
  const { data: rawQuestions = NO_QUESTIONS, isLoading: loading } = useQuestionBank();
  const { data: rawImportJobs = [] } = useImportJobs();
  const createQuestionMutation = useCreateQuestion();
  const deleteQuestionMutation = useDeleteQuestion();
  const toggleFavoriteMutation = useToggleQuestionFavorite();
  const deleteImportJobMutation = useDeleteImportJob();
  const updateQuestionMutation = useUpdateQuestion();
  const approveQuestionMutation = useApproveQuestion();
  const regenerateQuestionMutation = useRegenerateQuestion();
  const [selectedStatus, setSelectedStatus] = useState<'all' | 'pending' | 'approved'>('all');
  const [showGenerate, setShowGenerate] = useState(false);

  // --- State ---
  const [viewMode, setViewMode] = useState<'list' | 'editor' | 'import-review' | 'import-review-list'>('list');
  const [editorType, setEditorType] = useState<'mcq' | 'essay' | 'code' | null>(null);
  const [editingQuestionId, setEditingQuestionId] = useState<string | null>(null);
  const [currentVariant, setCurrentVariant] = useState<QuestionVariant | null>(null);

  const [searchQuery, setSearchQuery] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [showAllCategories, setShowAllCategories] = useState(false);
  const [selectedDifficulty, setSelectedDifficulty] = useState<string>('all');
  const [selectedType, setSelectedType] = useState<string>('all');
  const [showFilters, setShowFilters] = useState(false);
  const [showCreateMenu, setShowCreateMenu] = useState(false);
  const [showOnlyIncompleteEssays, setShowOnlyIncompleteEssays] = useState(false);

  const [isActionLoading, setIsActionLoading] = useState(false);
  const [togglingFavorites, setTogglingFavorites] = useState<Record<string, boolean>>({});
  const [selectedQuestionIds, setSelectedQuestionIds] = useState<string[]>([]);
  const [expandedQuestions, setExpandedQuestions] = useState<Record<string, boolean>>({});
  const fileInputRef = useRef<HTMLInputElement>(null);

  // ── Import state ────────────────────────────────────────────────────────
  const [showImportModal, setShowImportModal] = useState(false);
  const [pendingReviewJobId, setPendingReviewJobId] = useState<string | null>(null);
  const [selectedImportJobIds, setSelectedImportJobIds] = useState<string[]>([]);
  const [deletingImportJobIds, setDeletingImportJobIds] = useState<string[]>([]);
  const [isDeletingImportJobs, setIsDeletingImportJobs] = useState(false);

  const filterPendingReviewJobs = (jobs: any[]) => {
    return (jobs || []).filter((j: any) => {
      const generated = Number(j?.total_generated || 0);
      const approved = Number(j?.total_approved || 0);
      return j?.status === 'completed' && generated > 0 && approved < generated;
    });
  };

  // --- Derived data ---
  // Memoized so the array reference is stable between renders when data hasn't
  // changed. Without this, .map() creates a new reference every render, which
  // causes the selectedQuestionIds cleanup effect to fire on every render and
  // triggers an infinite re-render loop.
  const normalizedQuestions: Question[] = useMemo(() =>
    (rawQuestions as any[]).map(q => ({
      ...q,
      options: q.options || [],
      tags: q.tags || [],
      usageCount: q.usageCount || 0,
      avgScore: q.avgScore || 0,
      createdAt: q.createdAt || new Date().toISOString().split('T')[0],
      createdBy: q.createdBy || 'System',
      isFavorite: q.isFavorite || false
    })),
    [rawQuestions]
  );
  const [questions, setQuestions] = useState<Question[]>(normalizedQuestions);
  const importJobs: any[] = filterPendingReviewJobs(rawImportJobs as any[]);

  useEffect(() => {
    setQuestions(normalizedQuestions);
  }, [normalizedQuestions]);

  // Auto-open review when arriving from Background Tasks link.
  useEffect(() => {
    const reviewJobId = searchParams.get('reviewJobId');
    const reviewImports = searchParams.get('reviewImports');

    if (reviewJobId) {
      setPendingReviewJobId(reviewJobId);
      setViewMode('import-review');
      return;
    }

    if (reviewImports === '1') {
      setPendingReviewJobId(null);
      setViewMode('import-review-list');
    }
  }, [searchParams]);

  useEffect(() => {
    const validIds = new Set(questions.map(q => q.id));
    setSelectedQuestionIds(prev => {
      const next = prev.filter(id => validIds.has(id));
      // Return same reference if nothing was removed — avoids a spurious re-render
      return next.length === prev.length ? prev : next;
    });
  }, [questions]);

  // --- Data Conversion Helpers ---

  const toVariant = (q: Question): QuestionVariant => {
    // Map Question -> QuestionVariant
    let vType: 'mcq' | 'essay' | 'code' = 'mcq';
    if (q.type === 'Multiple Choice') vType = 'mcq';
    else if (q.type === 'Code') vType = 'code';
    else if (q.type === 'Essay') vType = 'essay';

    return {
      id: q.id,
      questionText: q.text,
      type: vType,
      difficulty: q.difficulty,
      category: q.category,
      tags: q.tags,
      explanation: q.explanation,
      // MCQ
      options: q.options,
      correctAnswer: q.correctAnswer,
      multipleCorrect: q.multipleCorrect,
      // Code
      language: q.codeLanguage,
      codeTemplate: q.codeTemplate,
      testCases: q.testCases,
      referenceAnswerCode: q.referenceAnswerCode,
      starterCode: q.starterCode,
      functionName: q.functionName,
      inputFormat: q.inputFormat,
      outputFormat: q.outputFormat,
      questionExamples: q.examples,
      questionConstraints: q.constraints,
      topics: q.topics,
      // Essay
      maxWords: q.maxWords,
      expectedKeywords: q.expectedKeywords,
      rubric: q.rubric,
      // Imported metadata
      evidence: q.evidence,
      referenceAnswer: q.referenceAnswer,
      rubricYesNoChecks: q.rubricYesNoChecks,
      needsReview: q.needsReview,
      criticScore: q.criticScore,
      criticWeightedScore: q.criticWeightedScore,
      criticFeedback: q.criticFeedback,
      criticChecks: q.criticChecks?.map((check: any) => ({
        id: check?.id,
        criterion: check?.criterion || '',
        verdict: check?.verdict === 'YES' ? 'YES' : 'NO',
        reason: check?.reason,
        weight: check?.weight,
        weighted_value: check?.weighted_value,
      })),
      retryCount: q.retryCount,
      importType: q.importType,
      importJobId: q.importJobId,
      sourceFilename: q.sourceFilename
    };
  };

  const fromVariant = (v: QuestionVariant, originalId?: string): Question => {
    // Map QuestionVariant -> Question
    let qType: Question['type'] = 'Multiple Choice';
    if (v.type === 'mcq') qType = 'Multiple Choice'; // Simplified
    else if (v.type === 'code') qType = 'Code';
    else if (v.type === 'essay') qType = 'Essay';

    return {
      id: originalId || Date.now().toString(),
      text: v.questionText,
      category: v.category || '',
      difficulty: v.difficulty || 'Medium',
      type: qType,
      tags: v.tags || [],
      usageCount: 0,
      avgScore: 0,
      createdAt: new Date().toISOString().split('T')[0],
      createdBy: 'Me',
      isFavorite: false,
      // Extended fields
      options: v.options,
      correctAnswer: v.correctAnswer,
      multipleCorrect: v.multipleCorrect,
      explanation: v.explanation,
      codeLanguage: v.language,
      codeTemplate: v.codeTemplate,
      testCases: v.testCases,
      referenceAnswerCode: v.referenceAnswerCode,
      starterCode: v.starterCode,
      functionName: v.functionName,
      inputFormat: v.inputFormat,
      outputFormat: v.outputFormat,
      examples: v.questionExamples,
      constraints: v.questionConstraints,
      topics: v.topics,
      maxWords: v.maxWords,
      expectedKeywords: v.expectedKeywords,
      rubric: v.rubric,
      evidence: v.evidence,
      referenceAnswer: v.referenceAnswer,
      rubricYesNoChecks: v.rubricYesNoChecks as { id: number; check: string; weight: number }[] | undefined,
      needsReview: v.needsReview,
      criticScore: v.criticScore,
      criticWeightedScore: v.criticWeightedScore,
      criticFeedback: v.criticFeedback,
      criticChecks: v.criticChecks,
      retryCount: v.retryCount,
      importType: v.importType,
      importJobId: v.importJobId,
      sourceFilename: v.sourceFilename
    };
  };

  // --- Handlers ---

  const handleCreateClick = (type: 'mcq' | 'essay' | 'code') => {
    setEditingQuestionId(null);
    setEditorType(type);
    setCurrentVariant({
      id: `new-${Date.now()}`,
      questionText: '',
      type: type,
      category: '',
      difficulty: 'Medium',
      options: type === 'mcq' ? ['', '', '', ''] : undefined,
      correctAnswer: type === 'mcq' ? 0 : undefined
    });
    setViewMode('editor');
    setShowCreateMenu(false);
  };

  const handleEditClick = (q: Question) => {
    setEditingQuestionId(q.id);
    const variant = toVariant(q);
    setEditorType(variant.type);
    setCurrentVariant(variant);
    setViewMode('editor');
  };

  const handleEditorSave = async (variant: QuestionVariant) => {
    try {
      setIsActionLoading(true);
      const questionPayload = fromVariant(variant, editingQuestionId || undefined);
      if (editingQuestionId) {
        await updateQuestionMutation.mutateAsync({ id: editingQuestionId, data: questionPayload });
      } else {
        await createQuestionMutation.mutateAsync(questionPayload);
      }
      setViewMode('list');
      setEditingQuestionId(null);
    } catch (err) {
      console.error("Failed to save question:", err);
      alert(err instanceof Error ? err.message : "Failed to save question.");
    } finally {
      setIsActionLoading(false);
    }
  };

  const handleDelete = async (id: string) => {
    if (confirm('Are you sure you want to delete this question?')) {
      try {
        setIsActionLoading(true);
        await deleteQuestionMutation.mutateAsync(id);
        setSelectedQuestionIds(prev => prev.filter(qId => qId !== id));
      } catch (err) {
        console.error("Failed to delete question:", err);
        alert("Failed to delete question.");
      } finally {
        setIsActionLoading(false);
      }
    }
  };

  const handleToggleFavorite = async (id: string) => {
    try {
      setTogglingFavorites(prev => ({ ...prev, [id]: true }));
      await toggleFavoriteMutation.mutateAsync(id);
    } catch (err) {
      console.error("Failed to toggle favorite:", err);
    } finally {
      setTogglingFavorites(prev => ({ ...prev, [id]: false }));
    }
  };

  const handleDuplicate = async (q: Question) => {
    const variant = toVariant(q);
    variant.questionText = `${variant.questionText} (Copy)`;
    const questionPayload = fromVariant(variant);
    try {
      setIsActionLoading(true);
      await createQuestionMutation.mutateAsync(questionPayload);
    } catch (err) {
      console.error("Failed to duplicate:", err);
      alert("Failed to duplicate question.");
    } finally {
      setIsActionLoading(false);
    }
  };

  const handleExport = () => {
    const dataStr = JSON.stringify(questions, null, 2);
    const blob = new Blob([dataStr], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `question_bank_export_${new Date().toISOString().split('T')[0]}.json`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handleImportClick = () => {
    fileInputRef.current?.click();
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (event) => {
      try {
        const importedData = JSON.parse(event.target?.result as string);
        if (Array.isArray(importedData)) {
          const newQuestions = importedData.map((q: any) => ({
            ...q,
            id: `import_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`,
            isFavorite: false
          }));
          queryClient.setQueryData(queryKeys.questionBank.list(), (old: any) => [...newQuestions, ...(old || [])]);
          alert(`Successfully imported ${newQuestions.length} questions.`);
        } else {
          alert('Invalid JSON format. Expected an array of questions.');
        }
      } catch (err) {
        console.error(err);
        alert('Failed to parse JSON file.');
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  // --- Render Helpers ---

  const categoryIcons = [BookOpen, CodeIcon, Globe, Cpu, Database];

  const normalizeCategoryLabel = (value?: string) => {
    const cleaned = (value || '').trim();
    if (!cleaned) return 'Uncategorized';
    return cleaned
      .split(/\s+/)
      .map(word => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
      .join(' ');
  };

  const getCategoryIcon = (category: string, index: number) => {
    const normalized = category.toLowerCase();
    if (/python|javascript|typescript|java|golang|c\+\+|c#|ruby|rust/.test(normalized)) return CodeIcon;
    if (/database|sql|postgres|mysql|mongodb/.test(normalized)) return Database;
    if (/system|architecture|design|devops|cloud/.test(normalized)) return Cpu;
    if (/frontend|web|react|html|css/.test(normalized)) return Globe;
    return categoryIcons[index % categoryIcons.length];
  };

  const categories = useMemo(() => {
    const categoryMap = questions.reduce((acc, q) => {
      const label = normalizeCategoryLabel(q.category);
      const key = label.toLowerCase();
      const existing = acc.get(key);
      if (existing) {
        existing.count += 1;
      } else {
        acc.set(key, { id: key, label, count: 1 });
      }
      return acc;
    }, new Map<string, { id: string; label: string; count: number }>());

    const sortedCategories = Array.from(categoryMap.values())
      .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label))
      .map((category, index) => ({
        ...category,
        icon: getCategoryIcon(category.label, index)
      }));

    return [
      { id: 'all', label: 'All Categories', icon: BookOpen, count: questions.length },
      ...sortedCategories
    ];
  }, [questions]);

  const categoryItems = categories.filter(c => c.id !== 'all');
  const maxCategoryCount = categoryItems[0]?.count || 1;
  const visibleCategories = showAllCategories ? categoryItems : categoryItems.slice(0, 10);

  const { incompleteEssayIds, incompleteGroups, incompleteStats } = useMemo(() => {
    const textCounts = new Map<string, number>();
    const firstOccurence = new Map<string, string>();
    questions.forEach(q => {
      if (q.type === 'Essay') {
        const txt = (q.text || '').trim().toLowerCase();
        textCounts.set(txt, (textCounts.get(txt) || 0) + 1);
        if (!firstOccurence.has(txt)) firstOccurence.set(txt, q.id);
      }
    });

    const ids = new Set<string>();
    const groups = { missingRubric: new Set<string>(), fewChecks: new Set<string>(), missingModelAnswer: new Set<string>(), duplicates: new Set<string>() };
    const stats = { missingRubric: 0, fewChecks: 0, missingModelAnswer: 0, duplicates: 0, total: 0 };

    questions.forEach(q => {
      if (q.type !== 'Essay') return;
      const txt = (q.text || '').trim().toLowerCase();
      const isDuplicate = (textCounts.get(txt) || 0) > 1 && firstOccurence.get(txt) !== q.id;
      const noRubric = !q.rubric || q.rubric.trim() === '';
      const fewChecks = !q.rubricYesNoChecks || q.rubricYesNoChecks.length < 10;
      const noModelAnswer = !q.referenceAnswer || q.referenceAnswer.trim() === '';

      if (isDuplicate || noRubric || fewChecks || noModelAnswer) {
        ids.add(q.id);
        stats.total++;
        if (noRubric) { stats.missingRubric++; groups.missingRubric.add(q.id); }
        if (fewChecks) { stats.fewChecks++; groups.fewChecks.add(q.id); }
        if (noModelAnswer) { stats.missingModelAnswer++; groups.missingModelAnswer.add(q.id); }
        if (isDuplicate) { stats.duplicates++; groups.duplicates.add(q.id); }
      }
    });
    return { incompleteEssayIds: ids, incompleteGroups: groups, incompleteStats: stats };
  }, [questions]);

  const filteredQuestions = questions.filter(q => {
    const matchesSearch = q.text.toLowerCase().includes(searchQuery.toLowerCase()) ||
      q.tags.some(tag => tag.toLowerCase().includes(searchQuery.toLowerCase()));
    const matchesCategory = selectedCategory === 'all' || normalizeCategoryLabel(q.category).toLowerCase() === selectedCategory;
    const matchesDifficulty = selectedDifficulty === 'all' || q.difficulty === selectedDifficulty;
    const matchesType = selectedType === 'all' || q.type === selectedType;

    const matchesStatus = selectedStatus === 'all' || (selectedStatus === 'approved') === (q.status === 'approved');

    if (!matchesSearch || !matchesCategory || !matchesDifficulty || !matchesType || !matchesStatus) return false;

    if (showOnlyIncompleteEssays && selectedType === 'Essay') {
      return incompleteEssayIds.has(q.id);
    }

    return true;
  });

  const filteredQuestionIds = filteredQuestions.map(q => q.id);
  const allFilteredSelected = filteredQuestionIds.length > 0 && filteredQuestionIds.every(id => selectedQuestionIds.includes(id));

  const toggleSelectQuestion = (id: string) => {
    setSelectedQuestionIds(prev => prev.includes(id) ? prev.filter(qId => qId !== id) : [...prev, id]);
  };

  const toggleSelectAllFilteredQuestions = () => {
    if (allFilteredSelected) {
      setSelectedQuestionIds(prev => prev.filter(id => !filteredQuestionIds.includes(id)));
      return;
    }

    setSelectedQuestionIds(prev => {
      const merged = new Set([...prev, ...filteredQuestionIds]);
      return Array.from(merged);
    });
  };

  const handleRefactorSelected = async (refactorType: string = 'all') => {
    let toRefactor: string[] = [];
    if (refactorType === 'all') {
      toRefactor = selectedQuestionIds.filter(id => incompleteEssayIds.has(id));
    } else if (refactorType === 'rubric') {
      toRefactor = selectedQuestionIds.filter(id => incompleteGroups.missingRubric.has(id));
    } else if (refactorType === 'checks') {
      toRefactor = selectedQuestionIds.filter(id => incompleteGroups.fewChecks.has(id));
    } else if (refactorType === 'answer') {
      toRefactor = selectedQuestionIds.filter(id => incompleteGroups.missingModelAnswer.has(id));
    }

    if (toRefactor.length === 0) return;
    
    try {
      setIsActionLoading(true);
      await api.recruiter.refactorQuestions(toRefactor, refactorType);
      alert(`Successfully queued ${toRefactor.length} questions for AI refactoring. Please check "Review Imports" to approve the results.`);
      setSelectedQuestionIds(prev => prev.filter(id => !toRefactor.includes(id)));
    } catch (err) {
      console.error(err);
      alert('Failed to queue refactoring job.');
    } finally {
      setIsActionLoading(false);
    }
  };

  const handleRemoveDuplicates = async () => {
    const toDelete = selectedQuestionIds.filter(id => incompleteGroups.duplicates.has(id));
    if (toDelete.length === 0) return;

    const confirmed = window.confirm(`Drop ${toDelete.length} duplicate question(s)? This will keep one version of each and delete the selected duplicates.`);
    if (!confirmed) return;

    try {
      setIsActionLoading(true);
      const results = await Promise.allSettled(
        toDelete.map((id) => deleteQuestionMutation.mutateAsync(id))
      );

      const successIds = toDelete.filter((_, idx) => results[idx].status === 'fulfilled');
      const failedCount = toDelete.length - successIds.length;

      if (successIds.length > 0) {
        setSelectedQuestionIds(prev => prev.filter(id => !successIds.includes(id)));
      }

      if (failedCount > 0) {
        alert(`Dropped ${successIds.length} duplicate(s). ${failedCount} failed.`);
      }
    } catch (err) {
      console.error('Failed to drop duplicates:', err);
      alert('Failed to drop duplicates.');
    } finally {
      setIsActionLoading(false);
    }
  };

  const handleDeleteSelectedQuestions = async () => {
    if (selectedQuestionIds.length === 0) return;

    const confirmed = window.confirm(`Delete ${selectedQuestionIds.length} selected question(s)? This action cannot be undone.`);
    if (!confirmed) return;

    try {
      setIsActionLoading(true);
      const results = await Promise.allSettled(
        selectedQuestionIds.map((id) => deleteQuestionMutation.mutateAsync(id))
      );

      const successIds = selectedQuestionIds.filter((_, idx) => results[idx].status === 'fulfilled');
      const failedCount = selectedQuestionIds.length - successIds.length;

      if (successIds.length > 0) {
        setSelectedQuestionIds(prev => prev.filter(id => !successIds.includes(id)));
      }

      if (failedCount > 0) {
        alert(`Deleted ${successIds.length} question(s). ${failedCount} failed to delete.`);
      }
    } catch (err) {
      console.error('Failed to delete selected questions:', err);
      alert('Failed to delete selected questions.');
    } finally {
      setIsActionLoading(false);
    }
  };

  const getDifficultyColor = (difficulty: string) => {
    switch (difficulty) {
      case 'Easy': return 'bg-emerald-100 text-emerald-700 border-emerald-200';
      case 'Medium': return 'bg-amber-100 text-amber-700 border-amber-200';
      case 'Hard': return 'bg-red-100 text-red-700 border-red-200';
      default: return 'bg-gray-100 text-gray-700 border-gray-200';
    }
  };

  // --- Main Render ---

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen bg-[#f9fafb]">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-indigo-600"></div>
      </div>
    );
  }

  if (viewMode === 'import-review' && pendingReviewJobId) {
    return (
      <QuestionImportReview
        jobId={pendingReviewJobId}
        onBack={() => {
          setViewMode('import-review-list');
          setPendingReviewJobId(null);
          const next = new URLSearchParams(searchParams);
          next.delete('reviewJobId');
          next.set('reviewImports', '1');
          setSearchParams(next);
        }}
        onApproved={() => {
          setViewMode('import-review-list');
          setPendingReviewJobId(null);
          const next = new URLSearchParams(searchParams);
          next.delete('reviewJobId');
          next.set('reviewImports', '1');
          setSearchParams(next);
          queryClient.invalidateQueries({ queryKey: queryKeys.questionBank.list() });
          queryClient.invalidateQueries({ queryKey: queryKeys.questionBank.importJobs() });
        }}
      />
    );
  }

  if (viewMode === 'import-review-list') {
    const sortedJobs = [...importJobs].sort((a: any, b: any) => {
      const aTime = new Date(a?.created_at || 0).getTime();
      const bTime = new Date(b?.created_at || 0).getTime();
      return bTime - aTime;
    });
    const sortedJobIds = sortedJobs.map((j: any) => String(j?.job_id || j?.id || '')).filter(Boolean);
    const allSelected = sortedJobIds.length > 0 && sortedJobIds.every((id: string) => selectedImportJobIds.includes(id));

    const toggleSelectAllImports = () => {
      if (allSelected) {
        setSelectedImportJobIds([]);
        return;
      }
      setSelectedImportJobIds(sortedJobIds);
    };

    const toggleSelectImport = (jobId: string) => {
      setSelectedImportJobIds(prev => prev.includes(jobId) ? prev.filter(id => id !== jobId) : [...prev, jobId]);
    };

    const handleDeleteSelectedImports = async () => {
      if (selectedImportJobIds.length === 0 || isDeletingImportJobs) return;
      const confirmed = window.confirm(`Delete ${selectedImportJobIds.length} selected import review job(s)? This action cannot be undone.`);
      if (!confirmed) return;

      setIsDeletingImportJobs(true);
      setDeletingImportJobIds(selectedImportJobIds);

      const results = await Promise.allSettled(
        selectedImportJobIds.map((jobId) => deleteImportJobMutation.mutateAsync(jobId))
      );

      const successIds = selectedImportJobIds.filter((_, idx) => results[idx].status === 'fulfilled');
      const failedCount = selectedImportJobIds.length - successIds.length;

      if (successIds.length > 0) {
        setSelectedImportJobIds(prev => prev.filter(id => !successIds.includes(id)));
        queryClient.invalidateQueries({ queryKey: queryKeys.questionBank.importJobs() });
      }

      if (failedCount > 0) {
        window.alert(`Deleted ${successIds.length} import job(s). ${failedCount} failed to delete.`);
      }

      setDeletingImportJobIds([]);
      setIsDeletingImportJobs(false);
    };

    return (
      <div className="min-h-screen p-8">
        <div className="max-w-[1200px] mx-auto">
          <button
            onClick={() => {
              setViewMode('list');
              const next = new URLSearchParams(searchParams);
              next.delete('reviewJobId');
              next.delete('reviewImports');
              setSearchParams(next);
            }}
            className="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-5 transition-colors"
          >
            <ArrowLeft size={18} />
            <span className="text-sm">Back to Question Bank</span>
          </button>

          <div className="mb-6 flex items-center justify-between">
            <div>
              <h1 className="text-[#111827] mb-2 text-[30px] font-['Arimo',sans-serif]">Review Imports</h1>
              <p className="text-[14px] text-gray-600">All pending review imports are listed below.</p>
            </div>
            <div className="flex items-center gap-3">
              {selectedImportJobIds.length > 0 && (
                <button
                  onClick={handleDeleteSelectedImports}
                  disabled={isDeletingImportJobs}
                  className="inline-flex items-center gap-2 px-3 py-2 rounded-[10px] border border-rose-200 bg-rose-50 text-rose-700 text-[13px] font-medium disabled:opacity-60 disabled:cursor-not-allowed"
                >
                  <Trash2 size={16} />
                  {isDeletingImportJobs ? 'Deleting...' : `Delete Selected (${selectedImportJobIds.length})`}
                </button>
              )}
              <div className="inline-flex items-center gap-2 px-3 py-2 rounded-[10px] border border-amber-200 bg-amber-50 text-amber-700 text-[13px] font-medium">
                <Inbox size={16} />
                {sortedJobs.length} Pending
              </div>
            </div>
          </div>

          {sortedJobs.length === 0 ? (
            <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-10 text-center shadow-sm">
              <CheckCircle size={32} className="mx-auto text-emerald-600 mb-3" />
              <h3 className="text-[18px] text-[#111827] font-medium mb-2">No Pending Imports</h3>
              <p className="text-[14px] text-gray-600">All imported questions are already reviewed.</p>
            </div>
          ) : (
            <div className="bg-white border border-[#e5e7eb] rounded-[16px] shadow-sm overflow-hidden">
              <table className="w-full text-left">
                <thead className="bg-[#f9fafb] border-b border-[#e5e7eb]">
                  <tr>
                    <th className="px-5 py-3 w-10">
                      <input
                        type="checkbox"
                        checked={allSelected}
                        onChange={toggleSelectAllImports}
                        disabled={isDeletingImportJobs}
                        aria-label="Select all import jobs"
                        className="w-4 h-4 rounded border-gray-300"
                      />
                    </th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Source</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Import Type</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Created</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Generated</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Approved</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase">Pending</th>
                    <th className="px-5 py-3 text-[12px] font-medium text-[#6b7280] uppercase text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#f3f4f6]">
                  {sortedJobs.map((job: any) => {
                    const jobId = String(job?.job_id || job?.id || '');
                    const generated = Number(job?.total_generated || 0);
                    const approved = Number(job?.total_approved || 0);
                    const pending = Math.max(0, generated - approved);
                    return (
                      <tr key={jobId} className="hover:bg-[#fafafa] transition-colors">
                        <td className="px-5 py-4" onClick={(e) => e.stopPropagation()}>
                          <input
                            type="checkbox"
                            checked={selectedImportJobIds.includes(jobId)}
                            onChange={() => toggleSelectImport(jobId)}
                            disabled={isDeletingImportJobs || deletingImportJobIds.includes(jobId)}
                            aria-label="Select import job"
                            className="w-4 h-4 rounded border-gray-300"
                          />
                        </td>
                        <td className="px-5 py-4 text-[14px] text-[#111827]">{job?.source_filename || 'Uploaded file'}</td>
                        <td className="px-5 py-4 text-[13px] text-[#374151] capitalize">{String(job?.import_type || 'unknown')}</td>
                        <td className="px-5 py-4 text-[13px] text-[#6b7280]">{job?.created_at ? new Date(job.created_at).toLocaleString() : 'N/A'}</td>
                        <td className="px-5 py-4 text-[13px] text-[#374151]">{generated}</td>
                        <td className="px-5 py-4 text-[13px] text-emerald-700">{approved}</td>
                        <td className="px-5 py-4 text-[13px] text-amber-700 font-medium">{pending}</td>
                        <td className="px-5 py-4 text-right">
                          <button
                            onClick={() => {
                              if (!jobId) return;
                              setPendingReviewJobId(jobId);
                              setViewMode('import-review');
                              const next = new URLSearchParams(searchParams);
                              next.set('reviewJobId', jobId);
                              next.set('reviewImports', '1');
                              setSearchParams(next);
                            }}
                            className="inline-flex items-center gap-2 px-3 py-2 rounded-[10px] bg-indigo-600 text-white text-[13px] hover:bg-indigo-700"
                          >
                            <Sparkles size={14} /> Review
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    );
  }

  if (viewMode === 'editor' && currentVariant) {
    // Render the specific editor
    return (
      <div className="relative">
        {isActionLoading && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-white/50 backdrop-blur-sm">
            <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-indigo-600"></div>
          </div>
        )}
        {editorType === 'mcq' && <MCQEditor variant={currentVariant} onSave={handleEditorSave} onCancel={() => setViewMode('list')} />}
        {editorType === 'essay' && <EssayEditor variant={currentVariant as any} onSave={handleEditorSave} onCancel={() => setViewMode('list')} />}
        {editorType === 'code' && <CodeEditor variant={currentVariant as any} onSave={handleEditorSave} onCancel={() => setViewMode('list')} />}
      </div>
    );
  }

  return (
    <div className="min-h-screen p-8 relative" onClick={() => setShowCreateMenu(false)}>
      {isActionLoading && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-white/50 backdrop-blur-sm">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-indigo-600"></div>
        </div>
      )}
      <div className="max-w-[1600px] mx-auto">
        {/* Header */}
        <div className="mb-8">
          <button
            onClick={onBack}
            className="flex items-center gap-2 text-gray-600 hover:text-gray-900 mb-4 transition-colors"
          >
            <ArrowLeft size={20} />
            <span className="text-sm">Back to Dashboard</span>
          </button>

          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-[#111827] mb-2 text-[32px] font-['Arimo',sans-serif]">Question Bank</h1>
              <p className="font-['Arimo',sans-serif] text-[14px] text-gray-600">Manage and organize your assessment questions</p>
            </div>
            <div className="flex items-center gap-3 relative">
              {/* Legacy JSON import still wired if needed */}
              <input
                type="file"
                ref={fileInputRef}
                onChange={handleFileChange}
                className="hidden"
                accept=".json"
              />

              {/* Pending Review badge — shown when completed import jobs exist */}
              {importJobs.length > 0 && (
                <button
                  onClick={() => {
                    setPendingReviewJobId(null);
                    setViewMode('import-review-list');
                    const next = new URLSearchParams(searchParams);
                    next.delete('reviewJobId');
                    next.set('reviewImports', '1');
                    setSearchParams(next);
                  }}
                  className="flex items-center gap-2 px-4 py-2.5 rounded-[10px] transition-colors font-['Arimo',sans-serif] text-[14px]"
                  style={{ background: 'rgba(245,158,11,0.12)', border: '1px solid rgba(245,158,11,0.4)', color: '#f59e0b' }}
                  title="You have completed import jobs awaiting review"
                >
                  <Inbox size={16} />
                  <span>Review Imports</span>
                  <span style={{ background: '#f59e0b', color: '#fff', borderRadius: '9999px', padding: '0 6px', fontSize: '0.7rem', fontWeight: 700 }}>{importJobs.length}</span>
                </button>
              )}

              <button
                onClick={() => setShowGenerate(true)}
                className="flex items-center gap-2 px-4 py-2.5 bg-white border border-[#e5e7eb] rounded-[10px] hover:bg-[#f9fafb] transition-colors font-['Arimo',sans-serif] text-[14px] text-[#374151]"
              >
                <Sparkles size={16} className="text-[#6366f1]" />
                <span>Generate from job</span>
              </button>

              {/* AI Import button */}
              <button
                onClick={() => setShowImportModal(true)}
                className="flex items-center gap-2 px-4 py-2.5 rounded-[10px] transition-colors font-['Arimo',sans-serif] text-[14px]"
                style={{ background: 'linear-gradient(135deg,#8b5cf6,#6366f1)', color: '#fff', border: 'none' }}
              >
                <Sparkles size={16} />
                <span>AI Import</span>
              </button>
              <button
                onClick={handleExport}
                className="flex items-center gap-2 px-4 py-2.5 bg-white border border-[#e5e7eb] rounded-[10px] hover:bg-[#f9fafb] transition-colors font-['Arimo',sans-serif] text-[14px] text-[#374151]"
              >
                <Download size={18} className="text-[#6b7280]" />
                <span>Export</span>
              </button>

              <div className="relative">
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setShowCreateMenu(!showCreateMenu);
                  }}
                  className="flex items-center gap-2 px-6 py-2.5 bg-[#6366f1] text-white rounded-[10px] hover:bg-[#5558e3] transition-colors font-['Arimo',sans-serif] text-[14px]"
                >
                  <Plus size={18} />
                  <span>Create Question</span>
                  <ChevronDown size={16} />
                </button>

                {showCreateMenu && (
                  <div className="absolute right-0 top-full mt-2 w-48 bg-white rounded-[10px] shadow-xl border border-[#e5e7eb] py-1 z-20">
                    <button
                      onClick={() => handleCreateClick('mcq')}
                      className="w-full text-left px-4 py-2 text-[14px] text-[#374151] hover:bg-[#f3f4f6] hover:text-[#6366f1] flex items-center gap-2"
                    >
                      <CheckCircle size={16} />
                      Multiple Choice
                    </button>
                    <button
                      onClick={() => handleCreateClick('code')}
                      className="w-full text-left px-4 py-2 text-[14px] text-[#374151] hover:bg-[#f3f4f6] hover:text-[#6366f1] flex items-center gap-2"
                    >
                      <CodeIcon size={16} />
                      Coding
                    </button>
                    <button
                      onClick={() => handleCreateClick('essay')}
                      className="w-full text-left px-4 py-2 text-[14px] text-[#374151] hover:bg-[#f3f4f6] hover:text-[#6366f1] flex items-center gap-2"
                    >
                      <FileText size={16} />
                      Essay
                    </button>
                  </div>
                )}
              </div>
            </div>

            {showGenerate && (
              <GenerateFromJobModal
                onClose={() => {
                  setShowGenerate(false);
                  queryClient.invalidateQueries({ queryKey: queryKeys.questionBank.list() });
                }}
              />
            )}

            {/* AI Import Modal */}
            {showImportModal && (
              <QuestionImportModal
                onClose={() => setShowImportModal(false)}
                onJobQueued={(_jobId) => {
                  // Keep modal open so user sees the Step 3 success confirmation,
                  // but invalidate the import jobs cache shortly after queueing.
                  setTimeout(() => {
                    queryClient.invalidateQueries({ queryKey: queryKeys.questionBank.importJobs() });
                  }, 3000);
                }}
              />
            )}
          </div>
        </div>

        {/* Stats Cards */}
        <div className="grid grid-cols-4 gap-6 mb-8">
          <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-6 shadow-sm">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-lg bg-indigo-50 flex items-center justify-center">
                <BookOpen className="w-5 h-5 text-indigo-600" />
              </div>
              <div className="font-['Arimo',sans-serif] text-[14px] text-gray-600">Total Questions</div>
            </div>
            <div className="text-[32px] font-['Arimo',sans-serif] text-[#111827]">{questions.length}</div>
          </div>

          <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-6 shadow-sm">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-lg bg-purple-50 flex items-center justify-center">
                <Star className="w-5 h-5 text-purple-600" />
              </div>
              <div className="font-['Arimo',sans-serif] text-[14px] text-gray-600">Favorites</div>
            </div>
            <div className="text-[32px] font-['Arimo',sans-serif] text-[#111827]">
              {questions.filter(q => q.isFavorite).length}
            </div>
          </div>

          <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-6 shadow-sm">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-lg bg-emerald-50 flex items-center justify-center">
                <Clock className="w-5 h-5 text-emerald-600" />
              </div>
              <div className="font-['Arimo',sans-serif] text-[14px] text-gray-600">Avg Usage</div>
            </div>
            <div className="text-[32px] font-['Arimo',sans-serif] text-[#111827]">
              {Math.round(questions.reduce((sum, q) => sum + q.usageCount, 0) / (questions.length || 1))}
            </div>
          </div>

          <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-6 shadow-sm">
            <div className="flex items-center gap-3 mb-3">
              <div className="w-10 h-10 rounded-lg bg-amber-50 flex items-center justify-center">
                <Tag className="w-5 h-5 text-amber-600" />
              </div>
              <div className="font-['Arimo',sans-serif] text-[14px] text-gray-600">Categories</div>
            </div>
            <div className="text-[32px] font-['Arimo',sans-serif] text-[#111827]">
              {categoryItems.length}
            </div>
          </div>
        </div>

        <div className="flex gap-6">
          {/* Categories Sidebar */}
          <div className="w-64 flex-shrink-0">
            <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-4 shadow-sm">
              <div className="flex items-center justify-between mb-4">
                <h3 className="font-['Arimo',sans-serif] text-[14px] font-medium text-[#111827]">Categories</h3>
                <span className="text-[12px] text-[#6b7280] font-['Arimo',sans-serif]">{categoryItems.length}</span>
              </div>
              <div className="space-y-1">
                <button
                  onClick={() => setSelectedCategory('all')}
                  className={`w-full flex items-center justify-between px-3 py-2.5 rounded-[8px] transition-colors font-['Arimo',sans-serif] ${selectedCategory === 'all'
                    ? 'bg-[#f5f3ff] text-[#6366f1]'
                    : 'text-[#374151] hover:bg-[#f9fafb]'
                    }`}
                >
                  <div className="flex items-center gap-3">
                    <BookOpen size={18} />
                    <span className="text-[14px]">All Categories</span>
                  </div>
                  <span className={`text-[12px] px-2 py-0.5 rounded-full ${selectedCategory === 'all'
                    ? 'bg-[#ede9fe] text-[#6366f1]'
                    : 'bg-[#f3f4f6] text-[#6b7280]'
                    }`}>
                    {questions.length}
                  </span>
                </button>

                {visibleCategories.map(category => {
                  const Icon = category.icon;
                  const percentage = Math.round((category.count / (questions.length || 1)) * 100);
                  return (
                    <button
                      key={category.id}
                      onClick={() => setSelectedCategory(category.id)}
                      className={`w-full flex items-center justify-between px-3 py-2.5 rounded-[8px] transition-colors font-['Arimo',sans-serif] ${selectedCategory === category.id
                        ? 'bg-[#f5f3ff] text-[#6366f1]'
                        : 'text-[#374151] hover:bg-[#f9fafb]'
                        }`}
                    >
                      <div className="flex items-center gap-3 min-w-0 flex-1">
                        <Icon size={18} className="shrink-0" />
                        <div className="min-w-0 flex-1 text-left">
                          <div className="text-[14px] truncate">{category.label}</div>
                          <div className="h-1.5 bg-[#f3f4f6] rounded-full mt-1.5 overflow-hidden">
                            <div
                              className={`h-full rounded-full ${selectedCategory === category.id ? 'bg-[#6366f1]' : 'bg-[#d1d5db]'}`}
                              style={{ width: `${Math.max(8, (category.count / maxCategoryCount) * 100)}%` }}
                            />
                          </div>
                        </div>
                      </div>
                      <div className="ml-3 text-right">
                        <div className={`text-[12px] px-2 py-0.5 rounded-full ${selectedCategory === category.id
                          ? 'bg-[#ede9fe] text-[#6366f1]'
                          : 'bg-[#f3f4f6] text-[#6b7280]'
                          }`}>
                          {category.count}
                        </div>
                        <div className="text-[11px] text-[#9ca3af] mt-1">{percentage}%</div>
                      </div>
                    </button>
                  );
                })}

                {categoryItems.length > 10 && (
                  <button
                    onClick={() => setShowAllCategories(prev => !prev)}
                    className="w-full mt-2 px-3 py-2 text-[13px] rounded-[8px] border border-[#e5e7eb] text-[#4f46e5] hover:bg-[#f8faff] transition-colors font-['Arimo',sans-serif]"
                  >
                    {showAllCategories ? 'Show Top 10' : `Show All (${categoryItems.length})`}
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Main Content */}
          <div className="flex-1">
            {/* Search and Filters */}
            <div className="bg-white border border-[#e5e7eb] rounded-[16px] p-4 mb-6 shadow-sm">
              <div className="flex items-center gap-4">
                <div className="flex-1 relative">
                  <Search className="absolute left-3 top-1/2 transform -translate-y-1/2 text-[#9ca3af]" size={20} />
                  <input
                    type="text"
                    placeholder="Search questions by text or tags..."
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    className="w-full h-[44px] pl-10 pr-4 border border-[#e5e7eb] rounded-[10px] bg-white font-['Arimo',sans-serif] text-[14px] focus:outline-none focus:ring-2 focus:ring-[#6366f1] focus:border-transparent"
                  />
                </div>
                <button
                  onClick={() => setShowFilters(!showFilters)}
                  className={`flex items-center gap-2 h-[44px] px-4 border rounded-[10px] transition-colors font-['Arimo',sans-serif] text-[14px] ${showFilters
                    ? 'bg-[#f5f3ff] border-[#6366f1] text-[#6366f1]'
                    : 'border-[#e5e7eb] bg-white text-[#374151] hover:bg-[#f9fafb]'
                    }`}
                >
                  <Filter size={18} />
                  <span>Filters</span>
                </button>
              </div>

              {/* Filter Options */}
              {showFilters && (
                <div className="mt-4 pt-4 border-t border-[#e5e7eb] flex items-center gap-4 animate-in fade-in slide-in-from-top-2 duration-200">
                  <div className="flex-1">
                    <label className="text-[13px] font-medium font-['Arimo',sans-serif] text-[#374151] mb-1.5 block">Difficulty</label>
                    <div className="relative">
                      <select
                        value={selectedDifficulty}
                        onChange={(e) => setSelectedDifficulty(e.target.value)}
                        className="w-full h-[40px] pl-3 pr-10 bg-white border border-[#e5e7eb] rounded-[8px] font-['Arimo',sans-serif] text-[14px] text-[#111827] focus:outline-none focus:ring-2 focus:ring-[#6366f1] focus:border-transparent appearance-none"
                      >
                        <option value="all">All Difficulties</option>
                        <option value="Easy">Easy</option>
                        <option value="Medium">Medium</option>
                        <option value="Hard">Hard</option>
                      </select>
                      <ChevronDown size={14} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#9ca3af] pointer-events-none" />
                    </div>
                  </div>
                  <div className="flex-1">
                    <label className="text-[13px] font-medium font-['Arimo',sans-serif] text-[#374151] mb-1.5 block">Question Type</label>
                    <div className="relative">
                      <select
                        value={selectedType}
                        onChange={(e) => setSelectedType(e.target.value)}
                        className="w-full h-[40px] pl-3 pr-10 bg-white border border-[#e5e7eb] rounded-[8px] font-['Arimo',sans-serif] text-[14px] text-[#111827] focus:outline-none focus:ring-2 focus:ring-[#6366f1] focus:border-transparent appearance-none"
                      >
                        <option value="all">All Types</option>
                        <option value="Multiple Choice">Multiple Choice</option>
                        <option value="Code">Code</option>
                        <option value="Essay">Essay</option>
                      </select>
                      <ChevronDown size={14} className="absolute right-3 top-1/2 -translate-y-1/2 text-[#9ca3af] pointer-events-none" />
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* Results Summary */}
            <div className="mb-4 flex flex-col gap-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-4">
                  <p className="text-sm text-gray-600">
                    Showing <span className="font-medium text-gray-900">{filteredQuestions.length}</span> questions
                  </p>
                  {selectedType === 'Essay' && incompleteStats.total > 0 && (
                    <label className="flex items-center gap-2 text-[13px] text-amber-700 bg-amber-50 px-3 py-1.5 rounded-full border border-amber-200 cursor-pointer hover:bg-amber-100 transition-colors">
                      <input 
                        type="checkbox" 
                        checked={showOnlyIncompleteEssays}
                        onChange={(e) => setShowOnlyIncompleteEssays(e.target.checked)}
                        className="rounded border-amber-300 text-amber-600 focus:ring-amber-500"
                      />
                      <AlertTriangle size={14} />
                      <span>{incompleteStats.total} Incomplete Essays</span>
                    </label>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <label className="inline-flex items-center gap-2 px-3 py-2 rounded-[10px] border border-[#e5e7eb] bg-white text-[13px] text-[#374151]">
                    <input
                      type="checkbox"
                      checked={allFilteredSelected}
                      onChange={toggleSelectAllFilteredQuestions}
                      disabled={filteredQuestions.length === 0 || isActionLoading}
                      className="w-4 h-4 rounded border-gray-300"
                    />
                    <span>Select all shown</span>
                  </label>
                  {selectedQuestionIds.length > 0 && (
                    <button
                      onClick={handleDeleteSelectedQuestions}
                      disabled={isActionLoading}
                      className="inline-flex items-center gap-2 px-3 py-2 rounded-[10px] border border-rose-200 bg-rose-50 text-rose-700 text-[13px] font-medium disabled:opacity-60 disabled:cursor-not-allowed"
                    >
                      <Trash2 size={14} />
                      {isActionLoading ? 'Deleting...' : `Delete Selected (${selectedQuestionIds.length})`}
                    </button>
                  )}
                </div>
              </div>

              {selectedType === 'Essay' && showOnlyIncompleteEssays && incompleteStats.total > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-[12px] p-4 animate-in fade-in duration-200">
                  <div className="flex items-start justify-between">
                    <div>
                      <h4 className="text-amber-800 font-medium text-[14px] flex items-center gap-2 mb-2">
                        <AlertTriangle size={16} />
                        Incomplete Essays Breakdown
                      </h4>
                      <ul className="text-[13px] text-amber-700 space-y-2 ml-6 list-disc">
                        {incompleteStats.missingRubric > 0 && (
                          <li>
                            <div className="flex items-center gap-4">
                              <span className="w-40">Missing Rubric: {incompleteStats.missingRubric}</span>
                              {selectedQuestionIds.some(id => incompleteGroups.missingRubric.has(id)) && (
                                <button onClick={() => handleRefactorSelected('rubric')} className="px-2 py-0.5 bg-amber-100 border border-amber-300 rounded hover:bg-amber-200 text-amber-800 text-[11px] font-medium">Refactor Selected</button>
                              )}
                            </div>
                          </li>
                        )}
                        {incompleteStats.fewChecks > 0 && (
                          <li>
                            <div className="flex items-center gap-4">
                              <span className="w-40">&lt; 10 Yes/No Checks: {incompleteStats.fewChecks}</span>
                              {selectedQuestionIds.some(id => incompleteGroups.fewChecks.has(id)) && (
                                <button onClick={() => handleRefactorSelected('checks')} className="px-2 py-0.5 bg-amber-100 border border-amber-300 rounded hover:bg-amber-200 text-amber-800 text-[11px] font-medium">Refactor Selected</button>
                              )}
                            </div>
                          </li>
                        )}
                        {incompleteStats.missingModelAnswer > 0 && (
                          <li>
                            <div className="flex items-center gap-4">
                              <span className="w-40">Missing Model Answer: {incompleteStats.missingModelAnswer}</span>
                              {selectedQuestionIds.some(id => incompleteGroups.missingModelAnswer.has(id)) && (
                                <button onClick={() => handleRefactorSelected('answer')} className="px-2 py-0.5 bg-amber-100 border border-amber-300 rounded hover:bg-amber-200 text-amber-800 text-[11px] font-medium">Refactor Selected</button>
                              )}
                            </div>
                          </li>
                        )}
                        {incompleteStats.duplicates > 0 && (
                          <li>
                            <div className="flex items-center gap-4">
                              <span className="w-40">Duplicate Questions: {incompleteStats.duplicates}</span>
                              {selectedQuestionIds.some(id => incompleteGroups.duplicates.has(id)) && (
                                <button onClick={handleRemoveDuplicates} className="px-2 py-0.5 bg-rose-100 border border-rose-300 rounded hover:bg-rose-200 text-rose-800 text-[11px] font-medium">Drop Selected Duplicates</button>
                              )}
                            </div>
                          </li>
                        )}
                      </ul>
                    </div>
                    <div className="flex flex-col gap-2">
                      <button
                        onClick={() => {
                          const newSelected = new Set(selectedQuestionIds);
                          incompleteEssayIds.forEach(id => newSelected.add(id));
                          setSelectedQuestionIds(Array.from(newSelected));
                        }}
                        className="px-4 py-2 bg-white border border-amber-300 text-amber-700 text-[13px] rounded-[8px] hover:bg-amber-50 transition-colors font-medium text-center"
                      >
                        Select All Incomplete
                      </button>
                      {selectedQuestionIds.some(id => incompleteEssayIds.has(id)) && (
                        <button
                          onClick={() => handleRefactorSelected('all')}
                          disabled={isActionLoading}
                          className="flex items-center justify-center gap-2 px-4 py-2 bg-amber-600 text-white text-[13px] rounded-[8px] hover:bg-amber-700 transition-colors font-medium disabled:opacity-50 disabled:cursor-not-allowed"
                        >
                          <Sparkles size={14} />
                          {isActionLoading ? 'Queueing...' : 'Refactor All Selected'}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2 mb-4">
              {([['all', 'All'], ['pending', 'Needs approval'], ['approved', 'Approved']] as const).map(([value, label]) => (
                <button
                  key={value}
                  onClick={() => setSelectedStatus(value)}
                  className={`px-3 py-1.5 text-[13px] rounded-[8px] border ${selectedStatus === value ? 'bg-[#f5f3ff] border-[#6366f1] text-[#6366f1]' : 'bg-white border-[#e5e7eb] text-[#374151]'}`}
                >
                  {label} ({value === 'all' ? questions.length : questions.filter(q => (value === 'approved') === (q.status === 'approved')).length})
                </button>
              ))}
            </div>

            {/* Questions List */}
            <div className="space-y-4">
              {filteredQuestions.map(question => (
                <div
                  key={question.id}
                  className="bg-white border border-gray-200 rounded-xl p-6 hover:border-indigo-300 hover:shadow-md transition-all"
                >
                  <div className="flex items-start justify-between mb-4">
                    <div className="flex-1">
                      <div className="flex items-center gap-3 mb-2">
                        <input
                          type="checkbox"
                          checked={selectedQuestionIds.includes(question.id)}
                          onChange={() => toggleSelectQuestion(question.id)}
                          onClick={(e) => e.stopPropagation()}
                          disabled={isActionLoading}
                          aria-label="Select question"
                          className="w-4 h-4 rounded border-gray-300"
                        />
                        <h3 className="text-[16px] font-medium font-['Arimo',sans-serif] text-[#111827] line-clamp-2 overflow-hidden">{question.text}</h3>
                        <button
                          onClick={() => handleToggleFavorite(question.id)}
                          disabled={togglingFavorites[question.id]}
                          className="focus:outline-none disabled:opacity-50"
                        >
                          {togglingFavorites[question.id] ? (
                            <div className="w-4 h-4 rounded-full border-2 border-amber-500 border-t-transparent animate-spin" />
                          ) : (
                            <Star className={`w-4 h-4 ${question.isFavorite ? 'text-amber-500 fill-amber-500' : 'text-gray-300 hover:text-amber-500 hover:fill-amber-500 transition-colors'}`} />
                          )}
                        </button>
                      </div>
                      <div className="flex items-center gap-2 flex-wrap font-['Arimo',sans-serif]">
                        <span className={`px-2.5 py-1 text-[12px] rounded-full border ${getDifficultyColor(question.difficulty)}`}>
                          {question.difficulty}
                        </span>
                        <span className="px-2.5 py-1 text-[12px] rounded-full bg-gray-100 text-gray-700 border border-gray-200">
                          {question.type}
                        </span>
                        {question.status !== 'approved' && (
                          <span className="px-2.5 py-1 text-[12px] rounded-full bg-amber-50 text-amber-800 border border-amber-200 capitalize">
                            {question.status}
                          </span>
                        )}
                        {question.tags.map(tag => (
                          <span key={tag} className="px-2.5 py-1 text-[12px] rounded-full bg-[#e0e7ff] text-[#4338ca] border border-[#c7d2fe]">
                            {tag}
                          </span>
                        ))}
                      </div>
                    </div>
                    <div className="flex items-center gap-2 ml-4">
                      {/* Action Buttons */}
                      <button
                        onClick={() => setExpandedQuestions(prev => ({ ...prev, [question.id]: !prev[question.id] }))}
                        className={`p-2 transition-colors rounded-[8px] ${expandedQuestions[question.id] ? 'bg-[#e0e7ff] text-[#6366f1]' : 'text-[#9ca3af] hover:text-[#6366f1] hover:bg-[#e0e7ff]'}`}
                        title="Preview Details"
                      >
                        <Eye size={18} />
                      </button>
                      <button
                        onClick={() => handleEditClick(question)}
                        className="p-2 text-[#9ca3af] hover:text-[#6366f1] hover:bg-[#e0e7ff] rounded-[8px] transition-colors"
                        title="Edit"
                      >
                        <Edit2 size={18} />
                      </button>
                      <button
                        onClick={() => handleDuplicate(question)}
                        className="p-2 text-[#9ca3af] hover:text-[#6366f1] hover:bg-[#e0e7ff] rounded-[8px] transition-colors"
                        title="Duplicate"
                      >
                        <Copy size={18} />
                      </button>
                      <button
                        onClick={() => handleDelete(question.id)}
                        className="p-2 text-[#9ca3af] hover:text-[#ef4444] hover:bg-[#fee2e2] rounded-[8px] transition-colors"
                        title="Delete"
                      >
                        <Trash2 size={18} />
                      </button>
                    </div>
                  </div>

                  {/* Question Stats */}
                  <div className="flex items-center gap-6 text-[13px] text-[#6b7280] pt-4 border-t border-[#f3f4f6] font-['Arimo',sans-serif]">
                    <div className="flex items-center gap-2">
                      <Clock size={16} />
                      <span>Used {question.usageCount} times</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span>Avg Score: <span className="font-medium text-[#111827]">{question.avgScore}%</span></span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span>Created by <span className="font-medium text-[#111827]">{question.createdBy}</span></span>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="text-[#9ca3af]">{question.createdAt}</span>
                    </div>
                  </div>

                  {(question.status !== 'approved' || expandedQuestions[question.id]) && (
                    <div className={`mt-4 ${question.status !== 'approved' ? 'grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]' : ''}`}>
                    <div className="pt-4 border-t border-gray-100 min-w-0 animate-in fade-in slide-in-from-top-2 duration-200">
                      {/* Type-Specific Details */}
                      {question.type === 'Multiple Choice' && question.options && question.options.length > 0 && (
                        <div className="mb-4">
                          <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-2">Options</div>
                          <ul className="space-y-1.5">
                            {question.options.map((opt, i) => {
                              const isCorrect = Array.isArray(question.correctAnswer) ? question.correctAnswer.includes(i) : question.correctAnswer === i;
                              return (
                                <li key={i} className={`text-[13px] p-2.5 rounded-[8px] ${isCorrect ? 'bg-emerald-50 text-emerald-800 border border-emerald-200 font-medium' : 'bg-gray-50 border border-gray-200 text-gray-700'}`}>
                                  {isCorrect && <CheckCircle size={14} className="inline mr-1.5 text-emerald-600 mb-0.5" />}
                                  {opt}
                                </li>
                              );
                            })}
                          </ul>
                        </div>
                      )}

                      {question.type === 'Essay' && (
                        <>
                          {question.rubric && (
                            <div className="mb-4">
                              <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Grading Rubric</div>
                              <div className="text-[13px] text-[#1f2937] whitespace-pre-wrap bg-gray-50 p-3 rounded-[8px] border border-gray-200">{question.rubric}</div>
                            </div>
                          )}
                          {(question.rubricYesNoChecks?.length || 0) > 0 && (
                            <div className="mb-4">
                              <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Yes/No Checks</div>
                              <ul className="space-y-1.5">
                                {question.rubricYesNoChecks!.map((check, i) => (
                                  <li key={i} className="text-[13px] text-[#374151] bg-gray-50 p-2.5 rounded-[8px] border border-gray-200 flex justify-between items-start">
                                    <span>{check.check}</span>
                                    <span className="text-gray-400 text-[11px] font-medium uppercase ml-4 mt-0.5 whitespace-nowrap">Wt: {check.weight}</span>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </>
                      )}

                      {question.type === 'Code' && question.testCases && question.testCases.length > 0 && (
                        <div className="mb-4">
                          <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-2">Test Cases</div>
                          <div className="grid grid-cols-2 gap-3">
                            {question.testCases.map((tc, i) => (
                              <div key={i} className="bg-gray-50 border border-gray-200 rounded-[8px] p-3 text-[12px]">
                                <div className="text-[#64748b] mb-1.5">Input: <span className="font-mono text-[#1e293b] block mt-0.5 whitespace-pre-wrap">{tc.input}</span></div>
                                <div className="text-[#64748b]">Output: <span className="font-mono text-[#1e293b] block mt-0.5 whitespace-pre-wrap">{(tc as any).expected ?? tc.output}</span></div>
                              </div>
                            ))}
                          </div>
                        </div>
                      )}

                      {/* Imported Metadata */}
                      {(question.importJobId || question.sourceFilename || question.evidence || question.referenceAnswer || question.criticFeedback || (question.criticChecks?.length || 0) > 0) && (
                        <div className="rounded-[12px] border border-[#e5e7eb] bg-[#f8fafc] p-4">
                          <div className="flex flex-wrap items-center gap-2 mb-4 pb-3 border-b border-[#e2e8f0]">
                            <span className="px-2.5 py-1 text-[12px] rounded-full bg-white text-[#334155] border border-[#cbd5e1] font-medium">
                              Imported Metadata
                            </span>
                            {question.importType && (
                              <span className="px-2.5 py-1 text-[12px] rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 capitalize">
                                {question.importType}
                              </span>
                            )}
                            {typeof question.criticWeightedScore === 'number' && (
                              <span className="px-2.5 py-1 text-[12px] rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200">
                                Critic Score {(question.criticWeightedScore * 100).toFixed(1)}%
                              </span>
                            )}
                            {question.needsReview && (
                              <span className="px-2.5 py-1 text-[12px] rounded-full bg-amber-50 text-amber-700 border border-amber-200">
                                Needs Review
                              </span>
                            )}
                            {typeof question.retryCount === 'number' && question.retryCount > 0 && (
                              <span className="px-2.5 py-1 text-[12px] rounded-full bg-white text-[#475569] border border-[#cbd5e1]">
                                Retry {question.retryCount}
                              </span>
                            )}
                          </div>

                          <div className="space-y-4">
                            {question.sourceFilename && (
                              <div>
                                <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Source Filename</div>
                                <p className="text-[13px] text-[#1f2937] break-all">{question.sourceFilename}</p>
                              </div>
                            )}

                            {question.importJobId && (
                              <div>
                                <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Import Job ID</div>
                                <p className="text-[13px] text-[#1f2937] break-all font-mono text-[12px]">{question.importJobId}</p>
                              </div>
                            )}

                            {question.referenceAnswer && (
                              <div>
                                <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Reference Answer</div>
                                <p className="text-[13px] text-[#1f2937] whitespace-pre-wrap">{question.referenceAnswer}</p>
                              </div>
                            )}

                            {question.evidence && (
                              <div>
                                <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Evidence (From Source)</div>
                                <p className="text-[13px] text-[#1f2937] whitespace-pre-wrap border-l-2 border-indigo-200 pl-3 italic text-gray-600">{question.evidence}</p>
                              </div>
                            )}

                            {question.criticFeedback && (
                              <div>
                                <div className="text-[12px] uppercase tracking-wide text-[#64748b] mb-1">Critic Feedback</div>
                                <p className="text-[13px] text-amber-800 whitespace-pre-wrap bg-amber-50 p-3 rounded-[8px] border border-amber-200">{question.criticFeedback}</p>
                              </div>
                            )}

                            {(question.criticChecks?.length || 0) > 0 && (
                              <div className="text-[13px] text-[#334155] bg-gray-100 p-2.5 rounded-[8px]">
                                <span className="font-medium text-gray-900">{question.criticChecks!.filter(c => String(c.verdict || '').toUpperCase() === 'NO').length}</span> failed checklist item(s) out of {question.criticChecks!.length}
                              </div>
                            )}
                          </div>
                        </div>
                      )}
                    </div>
                    {question.status !== 'approved' && (
                      <QuestionReviewPanel
                        warnings={question.warnings || []}
                        busy={approveQuestionMutation.isPending || regenerateQuestionMutation.isPending}
                        onApprove={() => approveQuestionMutation.mutateAsync(question.id)}
                        onRegenerate={(note) => regenerateQuestionMutation.mutateAsync({ id: question.id, note })}
                      />
                    )}
                    </div>
                  )}
                </div>
              ))}
            </div>

            {filteredQuestions.length === 0 && (
              <div className="bg-white border border-gray-200 rounded-xl p-12 text-center">
                <BookOpen className="w-12 h-12 text-gray-400 mx-auto mb-4" />
                <h3 className="text-lg font-medium text-gray-900 mb-2">No questions found</h3>
                <p className="text-gray-600">Try adjusting your search or filters</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
