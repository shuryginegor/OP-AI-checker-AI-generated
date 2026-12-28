import React, { useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Clock,
  Cpu,
  ExternalLink,
  FileText,
  Filter,
  Layers,
  Loader2,
  Play,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  User,
  Video,
  X,
} from 'lucide-react';
import { LectureTask, LessonCardItem } from '../types';
import { getModelBadgeStyle } from '../utils/auditStyles';
import { formatLessonDate } from './LessonCard';

interface DashboardViewProps {
  tasks: LectureTask[];
  lessons: LessonCardItem[];
  isSenior: boolean;
  retryingTaskId: string | null;
  onOpenReportModal: (task: LectureTask) => void;
  onRetryTask: (e: React.MouseEvent, taskId: string) => void;
  onNavigateToRegistry: (teacherFilter?: string) => void;
}

type ScoreFilter = 'all' | 'excellent' | 'good' | 'attention' | 'critical' | 'missing_data' | 'failed' | 'active';
type SortOrder = 'date_desc' | 'date_asc' | 'score_desc' | 'score_asc';

export const DashboardView: React.FC<DashboardViewProps> = ({
  tasks,
  lessons,
  isSenior,
  retryingTaskId,
  onOpenReportModal,
  onRetryTask,
  onNavigateToRegistry,
}) => {
  const [searchQuery, setSearchQuery] = useState('');
  const [scoreFilter, setScoreFilter] = useState<ScoreFilter>('all');
  const [teacherFilter, setTeacherFilter] = useState('all');
  const [subjectFilter, setSubjectFilter] = useState('all');
  const [sortOrder, setSortOrder] = useState<SortOrder>('date_desc');

  // Разделение на завершённые и активные проверки
  const { completedTasks, activeTasks, failedTasks } = useMemo(() => {
    const completed: LectureTask[] = [];
    const active: LectureTask[] = [];
    const failed: LectureTask[] = [];

    tasks.forEach((t) => {
      if (t.status === 'completed' && !t.isCorrupted) {
        completed.push(t);
      } else if (['pending', 'downloading', 'extracting', 'uploading', 'analyzing'].includes(t.status)) {
        active.push(t);
      } else if (t.status === 'failed' || t.isCorrupted) {
        failed.push(t);
      }
    });

    return { completedTasks: completed, activeTasks: active, failedTasks: failed };
  }, [tasks]);

  // Сводные KPI
  const stats = useMemo(() => {
    const totalCompleted = completedTasks.length;
    if (totalCompleted === 0) {
      return {
        totalCompleted: 0,
        scoredCount: 0,
        missingDataCount: 0,
        avgScore: null,
        criticalFreePct: null as number | null,
        criticalCount: 0,
        highScoreCount: 0,
        goodScoreCount: 0,
        attentionCount: 0,
      };
    }

    let sum = 0;
    let scoreCount = 0;
    let missingDataCount = 0;
    let criticalCount = 0;
    let high = 0;
    let good = 0;
    let att = 0;

    completedTasks.forEach((t) => {
      const s = typeof t.totalScore === 'number' ? t.totalScore : null;
      const hasCrit = Array.isArray(t.criticalViolations) && t.criticalViolations.length > 0;
      if (s !== null) {
        sum += s;
        scoreCount += 1;
        if (hasCrit) criticalCount += 1;
        if (s >= 90 && !hasCrit) high += 1;
        else if (s >= 75 && !hasCrit) good += 1;
        else att += 1;
      } else {
        missingDataCount += 1;
      }
    });

    const avgScore = scoreCount > 0 ? (sum / scoreCount).toFixed(1) : null;
    const criticalFreePct = scoreCount > 0 ? Math.round(((scoreCount - criticalCount) / scoreCount) * 100) : null;

    return {
      totalCompleted,
      scoredCount: scoreCount,
      missingDataCount,
      avgScore,
      criticalFreePct,
      criticalCount,
      highScoreCount: high,
      goodScoreCount: good,
      attentionCount: att,
    };
  }, [completedTasks]);

  // Списки для фильтров
  const uniqueTeachers = useMemo(() => {
    const set = new Set<string>();
    tasks.forEach((t) => {
      if (t.teacherName) set.add(t.teacherName.trim());
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [tasks]);

  const uniqueSubjects = useMemo(() => {
    const set = new Set<string>();
    tasks.forEach((t) => {
      if (t.subject) set.add(t.subject.trim());
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [tasks]);

  // Фильтрация и сортировка карточек проверок
  const filteredTasks = useMemo(() => {
    let pool =
      scoreFilter === 'active'
        ? activeTasks
        : scoreFilter === 'failed'
        ? failedTasks
        : completedTasks;

    const q = searchQuery.trim().toLowerCase();
    if (q) {
      pool = pool.filter((t) => {
        const title = (t.talkMetadata?.title || '').toLowerCase();
        const teacher = (t.teacherName || '').toLowerCase();
        const subject = (t.subject || '').toLowerCase();
        const group = (t.groupName || '').toLowerCase();
        const crits = (t.criticalViolations || []).join(' ').toLowerCase();
        const recs = (t.recommendations || []).join(' ').toLowerCase();
        const errTxt = (t.errorMessage || '').toLowerCase();
        return (
          teacher.includes(q) ||
          subject.includes(q) ||
          group.includes(q) ||
          title.includes(q) ||
          crits.includes(q) ||
          recs.includes(q) ||
          errTxt.includes(q)
        );
      });
    }

    if (teacherFilter !== 'all') {
      const tfLow = teacherFilter.toLowerCase();
      pool = pool.filter((t) => (t.teacherName || '').toLowerCase() === tfLow);
    }

    if (subjectFilter !== 'all') {
      const sfLow = subjectFilter.toLowerCase();
      pool = pool.filter((t) => (t.subject || '').toLowerCase() === sfLow);
    }

    if (scoreFilter !== 'all' && scoreFilter !== 'active' && scoreFilter !== 'failed') {
      pool = pool.filter((t) => {
        const s = typeof t.totalScore === 'number' ? t.totalScore : null;
        const hasCrit = Array.isArray(t.criticalViolations) && t.criticalViolations.length > 0;
        if (scoreFilter === 'missing_data') return s === null;
        if (scoreFilter === 'critical') return s !== null && hasCrit;
        if (scoreFilter === 'excellent') return s !== null && s >= 90 && !hasCrit;
        if (scoreFilter === 'good') return s !== null && s >= 75 && s < 90 && !hasCrit;
        if (scoreFilter === 'attention') return s !== null && (s < 75 || hasCrit);
        return true;
      });
    }

    // Сортировка
    return [...pool].sort((a, b) => {
      if (sortOrder === 'score_desc') {
        const sa = typeof a.totalScore === 'number' ? a.totalScore : -1;
        const sb = typeof b.totalScore === 'number' ? b.totalScore : -1;
        return sb - sa;
      }
      if (sortOrder === 'score_asc') {
        const sa = typeof a.totalScore === 'number' ? a.totalScore : 999;
        const sb = typeof b.totalScore === 'number' ? b.totalScore : 999;
        return sa - sb;
      }
      if (sortOrder === 'date_asc') {
        const da = a.date || a.createdAt || '';
        const db = b.date || b.createdAt || '';
        return da.localeCompare(db);
      }
      // date_desc
      const da = a.date || a.createdAt || '';
      const db = b.date || b.createdAt || '';
      return db.localeCompare(da);
    });
  }, [completedTasks, activeTasks, failedTasks, scoreFilter, searchQuery, teacherFilter, subjectFilter, sortOrder]);

  const activeFiltersCount =
    (scoreFilter !== 'all' ? 1 : 0) +
    (teacherFilter !== 'all' ? 1 : 0) +
    (subjectFilter !== 'all' ? 1 : 0) +
    (searchQuery ? 1 : 0);

  const resetAllFilters = () => {
    setSearchQuery('');
    setScoreFilter('all');
    setTeacherFilter('all');
    setSubjectFilter('all');
    setSortOrder('date_desc');
  };

  return (
    <div className="space-y-6 animate-fade-in" data-testid="dashboard-view">
      {/* 1. Заголовок и сводные KPI проверок */}
      <div className="bg-[var(--bg-surface)] border border-teal-300/70 dark:border-teal-500/35 rounded-3xl p-6 shadow-sm space-y-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="px-2.5 py-0.5 rounded-md text-[10px] font-extrabold tracking-wider uppercase bg-teal-100 dark:bg-teal-500/15 text-teal-800 dark:text-teal-300 border border-teal-300 dark:border-teal-500/30">
                Методический аудит ИИ
              </span>
              <span className="text-xs text-[var(--text-muted)]">·</span>
              <span className="text-xs text-[var(--text-secondary)] font-medium">
                Sber GigaChat + 21 критерий качества
              </span>
            </div>
            <h1 className="text-xl sm:text-2xl font-black text-[var(--text-primary)]">
              Дашборд проверок занятий
            </h1>
            <p className="text-xs text-[var(--text-secondary)] max-w-3xl leading-relaxed">
              Карточки всех проверенных лекций, результаты методического анализа речи и доски, критический контроль и рекомендации
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 self-start md:self-auto">
            <button
              type="button"
              onClick={() => onNavigateToRegistry()}
              className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer transition-colors"
            >
              <span>В Реестр занятий</span>
              <ArrowRight className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
            </button>
          </div>
        </div>

        {/* 4 ключевые KPI карточки */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5" data-testid="dashboard-kpi-grid">
          {/* KPI 1: Проверено лекций */}
          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] flex items-center justify-between">
              <span>Проверено лекций</span>
              <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            </div>
            <div className="text-2xl sm:text-3xl font-black font-mono tabular-nums text-[var(--text-primary)]">
              {stats.totalCompleted}
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              {stats.missingDataCount > 0
                ? `С оценкой: ${stats.scoredCount} · без отчёта: ${stats.missingDataCount}`
                : lessons.length > 0
                ? `${Math.round((stats.totalCompleted / lessons.length) * 100)}% от реестра занятий (${lessons.length})`
                : 'Готово к просмотру отчётов'}
            </div>
          </div>

          {/* KPI 2: Средний балл */}
          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] flex items-center justify-between">
              <span>Средний балл</span>
              <TrendingUp className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            </div>
            <div className="text-2xl sm:text-3xl font-black font-mono tabular-nums text-teal-700 dark:text-teal-300 flex items-baseline gap-1">
              <span>{stats.avgScore || '—'}</span>
              {stats.avgScore && <span className="text-xs font-normal text-[var(--text-muted)]">/ 100</span>}
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              {stats.avgScore && Number(stats.avgScore) >= 90
                ? 'Отличный уровень педагогики'
                : stats.avgScore && Number(stats.avgScore) >= 75
                ? 'Хороший рабочий уровень'
                : stats.scoredCount === 0 && stats.missingDataCount > 0
                ? 'Нет сохранённых оценок'
                : 'По стандарту 21 критерия'}
            </div>
          </div>

          {/* KPI 3: Без критических замечаний */}
          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] flex items-center justify-between">
              <span>Критический контроль</span>
              <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            </div>
            <div className={`text-2xl sm:text-3xl font-black font-mono tabular-nums ${stats.criticalFreePct === null ? 'text-[var(--text-muted)]' : 'text-emerald-700 dark:text-emerald-300'}`}>
              {stats.criticalFreePct === null ? '—' : `${stats.criticalFreePct}%`}
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              {stats.criticalFreePct === null
                ? 'Нет оценок для расчёта'
                : stats.criticalCount === 0
                ? 'Все оценённые занятия без нарушений'
                : `Нарушения в ${stats.criticalCount} ${stats.criticalCount === 1 ? 'занятии' : 'занятиях'}`}
            </div>
          </div>

          {/* KPI 4: Очередь и активный анализ */}
          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1.5">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)] flex items-center justify-between">
              <span>Очередь проверок</span>
              <Clock className="w-4 h-4 text-amber-600 dark:text-amber-400" />
            </div>
            <div className="text-2xl sm:text-3xl font-black font-mono tabular-nums text-[var(--text-primary)] flex items-center gap-2">
              <span>{activeTasks.length}</span>
              {activeTasks.length > 0 && (
                <span className="w-2.5 h-2.5 rounded-full bg-amber-500 animate-ping inline-block" />
              )}
            </div>
            <div className="text-[11px] text-[var(--text-secondary)]">
              {activeTasks.length === 0
                ? 'Все лекции обработаны'
                : 'Идёт скачивание и анализ'}
            </div>
          </div>
        </div>
      </div>

      {/* 2. Живой блок активных проверок, если они идут прямо сейчас */}
      {activeTasks.length > 0 && (
        <div
          data-testid="dashboard-active-queue-banner"
          className="bg-[var(--bg-surface)] border border-amber-300/80 dark:border-amber-500/35 rounded-3xl p-5 shadow-sm space-y-3"
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Loader2 className="w-4 h-4 text-amber-600 dark:text-amber-400 animate-spin" />
              <h3 className="text-xs font-bold text-[var(--text-primary)] uppercase tracking-wider">
                Сейчас в обработке и очереди ({activeTasks.length})
              </h3>
            </div>
            <span className="text-[11px] font-mono text-[var(--text-muted)]">
              Последовательный анализ по одной лекции
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {activeTasks.map((task) => {
              const isRunning = task.status !== 'pending';
              return (
                <div
                  key={task.id}
                  data-testid={`active-task-card-${task.id}`}
                  className="p-3.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-xs text-[var(--text-primary)] truncate">
                      {task.teacherName}
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${
                        isRunning
                          ? 'bg-amber-100 dark:bg-amber-500/20 text-amber-900 dark:text-amber-200 border-amber-300 dark:border-amber-500/40'
                          : 'bg-slate-100 dark:bg-slate-800 text-[var(--text-secondary)] border-[var(--border-subtle)]'
                      }`}
                    >
                      {isRunning
                        ? task.status === 'analyzing'
                          ? 'ИИ-анализ'
                          : task.status === 'uploading'
                          ? 'Загрузка кадров'
                          : task.status === 'extracting'
                          ? 'Нарезка'
                          : 'Скачивание'
                        : `Очередь #${task.queuePosition || 1}`}
                    </span>
                  </div>

                  <div className="text-[11px] text-[var(--text-secondary)] truncate">
                    {task.subject} · {task.groupName}
                  </div>

                  {isRunning && (
                    <div className="space-y-1 pt-1">
                      <div className="w-full h-1.5 rounded-full bg-[var(--bg-hover)] overflow-hidden">
                        <div
                          className="h-full bg-amber-500 transition-all duration-300"
                          style={{ width: `${Math.max(10, task.progressPct || 0)}%` }}
                        />
                      </div>
                      <div className="flex justify-between text-[10px] font-mono text-[var(--text-muted)]">
                        <span>Прогресс</span>
                        <span>{task.progressPct || 0}%</span>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 3. Фильтры, поиск и панель инструментов дашборда */}
      <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-5 shadow-sm space-y-4">
        {/* Чипы быстрого фильтра по качеству/баллам */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setScoreFilter('all')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors cursor-pointer ${
                scoreFilter === 'all'
                  ? 'bg-teal-50 dark:bg-teal-500/15 border-teal-500 text-teal-800 dark:text-teal-300 shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-teal-400'
              }`}
            >
              Все проверенные ({completedTasks.length})
            </button>

            <button
              type="button"
              onClick={() => setScoreFilter('excellent')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                scoreFilter === 'excellent'
                  ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-500 text-emerald-800 dark:text-emerald-300 shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-emerald-700 dark:text-emerald-300 hover:border-emerald-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-emerald-500" />
              <span>Отлично 90–100 ({stats.highScoreCount})</span>
            </button>

            <button
              type="button"
              onClick={() => setScoreFilter('good')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                scoreFilter === 'good'
                  ? 'bg-teal-50 dark:bg-teal-950/60 border-teal-500 text-teal-800 dark:text-teal-300 shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-teal-700 dark:text-teal-300 hover:border-teal-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-teal-500" />
              <span>Хорошо 75–89 ({stats.goodScoreCount})</span>
            </button>

            <button
              type="button"
              onClick={() => setScoreFilter('attention')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                scoreFilter === 'attention'
                  ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-500 text-amber-800 dark:text-amber-300 shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-amber-700 dark:text-amber-300 hover:border-amber-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-amber-500" />
              <span>Требуют внимания &lt;75 ({stats.attentionCount})</span>
            </button>

            {stats.criticalCount > 0 && (
              <button
                type="button"
                onClick={() => setScoreFilter('critical')}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                  scoreFilter === 'critical'
                    ? 'bg-rose-50 dark:bg-rose-950/60 border-rose-500 text-rose-800 dark:text-rose-300 shadow-sm'
                    : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-rose-700 dark:text-rose-300 hover:border-rose-400'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-rose-500" />
                <span>Критические ({stats.criticalCount})</span>
              </button>
            )}

            {stats.missingDataCount > 0 && (
              <button
                type="button"
                data-testid="dashboard-filter-missing-data"
                onClick={() => setScoreFilter('missing_data')}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                  scoreFilter === 'missing_data'
                    ? 'bg-slate-200 dark:bg-slate-700/60 border-slate-500 text-[var(--text-primary)] shadow-sm'
                    : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-slate-400'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-slate-400" />
                <span>Без отчёта ({stats.missingDataCount})</span>
              </button>
            )}

            {failedTasks.length > 0 && (
              <button
                type="button"
                data-testid="dashboard-filter-failed"
                onClick={() => setScoreFilter('failed')}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                  scoreFilter === 'failed'
                    ? 'bg-rose-50 dark:bg-rose-950/60 border-rose-500 text-rose-800 dark:text-rose-300 shadow-sm'
                    : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-rose-700 dark:text-rose-300 hover:border-rose-400'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-rose-500" />
                <span>Ошибки ({failedTasks.length})</span>
              </button>
            )}

            {activeTasks.length > 0 && (
              <button
                type="button"
                onClick={() => setScoreFilter('active')}
                className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                  scoreFilter === 'active'
                    ? 'bg-sky-50 dark:bg-sky-950/60 border-sky-500 text-sky-800 dark:text-sky-300 shadow-sm'
                    : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-sky-700 dark:text-sky-300 hover:border-sky-400'
                }`}
              >
                <span className="w-2 h-2 rounded-full bg-sky-500 animate-pulse" />
                <span>В очереди ({activeTasks.length})</span>
              </button>
            )}
          </div>

          {activeFiltersCount > 0 && (
            <button
              type="button"
              onClick={resetAllFilters}
              className="text-xs text-[var(--text-muted)] hover:text-rose-600 dark:hover:text-rose-400 inline-flex items-center gap-1 cursor-pointer transition-colors"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Сбросить ({activeFiltersCount})</span>
            </button>
          )}
        </div>

        {/* Строка поиска и выпадающие списки преподавателя, предмета и сортировки */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="lg:col-span-5 relative">
            <Search className="w-4 h-4 text-[var(--text-muted)] absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Поиск по преподавателю, предмету, группе или замечаниям..."
              className="w-full pl-10 pr-4 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-teal-500 transition-colors"
            />
            {searchQuery && (
              <button
                type="button"
                onClick={() => setSearchQuery('')}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="lg:col-span-3">
            <select
              value={teacherFilter}
              onChange={(e) => setTeacherFilter(e.target.value)}
              aria-label="Фильтр проверок по преподавателю"
              className="w-full px-3.5 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500 cursor-pointer"
            >
              <option value="all">Все преподаватели ({uniqueTeachers.length})</option>
              {uniqueTeachers.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-2">
            <select
              value={subjectFilter}
              onChange={(e) => setSubjectFilter(e.target.value)}
              aria-label="Фильтр проверок по предмету"
              className="w-full px-3.5 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500 cursor-pointer"
            >
              <option value="all">Все предметы ({uniqueSubjects.length})</option>
              {uniqueSubjects.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-2">
            <select
              value={sortOrder}
              onChange={(e) => setSortOrder(e.target.value as SortOrder)}
              aria-label="Сортировка карточек"
              className="w-full px-3.5 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500 cursor-pointer font-medium"
            >
              <option value="date_desc">Сначала новые</option>
              <option value="date_asc">Сначала старые</option>
              <option value="score_desc">Балл: по убыванию</option>
              <option value="score_asc">Балл: по возрастанию</option>
            </select>
          </div>
        </div>
      </div>

      {/* 4. Сетка карточек проверенных лекций */}
      {filteredTasks.length === 0 ? (
        <div
          data-testid="dashboard-empty-state"
          className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-12 text-center space-y-4 shadow-sm"
        >
          <div className="w-14 h-14 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] flex items-center justify-center mx-auto text-[var(--text-muted)]">
            <BarChart3 className="w-7 h-7" />
          </div>
          <div className="space-y-1">
            <h3 className="text-base font-bold text-[var(--text-primary)]">
              {completedTasks.length === 0
                ? 'Проверенных лекций пока нет'
                : 'По выбранным критериям ничего не найдено'}
            </h3>
            <p className="text-xs text-[var(--text-secondary)] max-w-md mx-auto leading-relaxed">
              {completedTasks.length === 0
                ? 'Чтобы запустить проверку видеозаписи через ИИ, откройте Реестр занятий и нажмите «Проверить через ИИ» на карточке урока.'
                : 'Попробуйте сбросить фильтры по баллам, преподавателю или очистить строку поиска.'}
            </p>
          </div>
          <div className="pt-2">
            {completedTasks.length === 0 ? (
              <button
                type="button"
                onClick={() => onNavigateToRegistry()}
                className="px-5 py-2.5 bg-teal-600 hover:bg-teal-500 text-white rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer shadow-sm transition-colors"
              >
                <span>Перейти в Реестр занятий</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            ) : (
              <button
                type="button"
                onClick={resetAllFilters}
                className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer transition-colors"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Сбросить все фильтры</span>
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4" data-testid="dashboard-task-grid">
          {filteredTasks.map((task) => {
            const isFailedTask = task.status === 'failed' || Boolean(task.isCorrupted);
            const hasScore = !isFailedTask && typeof task.totalScore === 'number';
            const isMissingLegacyReport = !isFailedTask && !hasScore;
            const score = hasScore ? task.totalScore! : 0;
            const hasCritical = hasScore && Array.isArray(task.criticalViolations) && task.criticalViolations.length > 0;
            const hasCriteria = Array.isArray(task.criteria) && task.criteria.length > 0;

            const scoreTheme = isFailedTask
              ? {
                  badge:
                    'bg-rose-100 dark:bg-rose-500/20 text-rose-800 dark:text-rose-200 border-rose-300 dark:border-rose-500/40',
                  scoreText: 'text-rose-700 dark:text-rose-300',
                  label: 'Ошибка проверки',
                  border: 'hover:border-rose-300/80 dark:hover:border-rose-500/50',
                }
              : isMissingLegacyReport
              ? {
                  badge:
                    'bg-slate-100 dark:bg-slate-800/80 text-[var(--text-secondary)] border-[var(--border-subtle)]',
                  scoreText: 'text-[var(--text-secondary)]',
                  label: 'Нет оценки',
                  border: 'hover:border-slate-400/70 dark:hover:border-slate-500/60',
                }
              : hasCritical || score < 75
              ? {
                  badge:
                    'bg-rose-100 dark:bg-rose-500/20 text-rose-800 dark:text-rose-200 border-rose-300 dark:border-rose-500/40',
                  scoreText: 'text-rose-700 dark:text-rose-300',
                  label: hasCritical ? 'Критический дефект' : 'Требует внимания',
                  border: 'hover:border-rose-300/80 dark:hover:border-rose-500/50',
                }
              : score >= 90
              ? {
                  badge:
                    'bg-emerald-100 dark:bg-emerald-500/20 text-emerald-800 dark:text-emerald-200 border-emerald-300 dark:border-emerald-500/40',
                  scoreText: 'text-emerald-700 dark:text-emerald-300',
                  label: 'Отлично',
                  border: 'hover:border-emerald-300/80 dark:hover:border-emerald-500/50',
                }
              : {
                  badge:
                    'bg-teal-100 dark:bg-teal-500/20 text-teal-800 dark:text-teal-200 border-teal-300 dark:border-teal-500/40',
                  scoreText: 'text-teal-700 dark:text-teal-300',
                  label: 'Хорошо',
                  border: 'hover:border-teal-300/80 dark:hover:border-teal-500/50',
                };

            const modelBadge = getModelBadgeStyle(task.aiModel || '');
            const isRetrying = retryingTaskId === task.id;

            return (
              <article
                key={task.id}
                data-testid={`dashboard-card-${task.id}`}
                className={`bg-[var(--bg-surface)] border border-[var(--border-subtle)] ${scoreTheme.border} rounded-3xl p-5 flex flex-col justify-between gap-4 transition-all shadow-sm`}
              >
                {/* 1. Верхняя строка: преподаватель, предмет и крупный бейдж оценки */}
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-mono text-[var(--text-muted)]">
                        <span>{formatLessonDate(task.date || task.createdAt)}</span>
                        {task.groupName && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="truncate">{task.groupName}</span>
                          </>
                        )}
                        {task.subject && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="text-[var(--text-primary)] font-semibold truncate">
                              {task.subject}
                            </span>
                          </>
                        )}
                      </div>

                      <h3 className="text-base font-bold text-[var(--text-primary)] truncate">
                        {task.teacherName || 'Преподаватель не указан'}
                      </h3>
                      {task.talkMetadata?.title && task.talkMetadata.title !== task.subject && (
                        <p className="text-xs text-[var(--text-secondary)] line-clamp-1">
                          {task.talkMetadata.title}
                        </p>
                      )}
                    </div>

                    {/* Оценка урока */}
                    <div className="text-right shrink-0">
                      <div
                        className={`px-3 py-1.5 rounded-2xl border ${scoreTheme.badge} text-center space-y-0.5`}
                      >
                        <div className={`text-xl font-black font-mono tabular-nums leading-none ${scoreTheme.scoreText}`}>
                          {hasScore ? score : '—'}
                          <span className="text-[10px] font-normal opacity-75"> / 100</span>
                        </div>
                        <div className="text-[10px] font-bold uppercase tracking-wider">
                          {scoreTheme.label}
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* 2. Статусы: критический контроль / отсутствие данных / модель ИИ */}
                  <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-[var(--border-subtle)]">
                    {isFailedTask ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] font-bold bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-200 border border-rose-300 dark:border-rose-500/40">
                        <AlertTriangle className="w-3.5 h-3.5 text-rose-600 dark:text-rose-400 shrink-0" />
                        <span>{task.isCorrupted ? 'Не удалось разобрать ответ ИИ' : 'Проверка завершилась ошибкой'}</span>
                      </span>
                    ) : isMissingLegacyReport ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-200 border border-amber-300 dark:border-amber-500/40">
                        <Clock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400 shrink-0" />
                        <span>Отчёт не сохранён</span>
                      </span>
                    ) : hasCritical ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] font-bold bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-200 border border-rose-300 dark:border-rose-500/40">
                        <ShieldAlert className="w-3.5 h-3.5 text-rose-600 dark:text-rose-400 shrink-0" />
                        <span>Критическое нарушение: {task.criticalViolations[0]}</span>
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-xl text-[11px] font-bold bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-200 border border-emerald-300 dark:border-emerald-500/40">
                        <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                        <span>Критический контроль пройден</span>
                      </span>
                    )}

                    {task.aiModel && (
                      <span
                        className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-[10px] font-bold border font-mono ${modelBadge.badgeClass}`}
                        title="Модель, проводившая анализ"
                      >
                        <span className={`w-1.5 h-1.5 rounded-full ${modelBadge.dotClass}`} />
                        <span>{task.aiModel}</span>
                      </span>
                    )}

                    {isSenior && task.tokenUsage?.totalTokens && (
                      <span className="px-2 py-0.5 rounded-md text-[10px] font-mono bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)]">
                        {Number(task.tokenUsage.totalTokens).toLocaleString('ru-RU')} ток.
                      </span>
                    )}
                  </div>

                  {/* 3. Причина ошибки, пояснение по старой записи или краткие тезисы методиста */}
                  {isFailedTask && task.errorMessage ? (
                    <p className="text-[11px] text-rose-800 dark:text-rose-200/90 whitespace-pre-wrap break-words leading-relaxed bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/25 rounded-xl p-2.5">
                      {task.errorMessage}
                    </p>
                  ) : isMissingLegacyReport ? (
                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-2.5">
                      Результат проверки не сохранился в прежней версии сервера — нажмите «Перепроверить», чтобы сформировать полный отчёт с оценкой и критериями.
                    </p>
                  ) : (
                    (task.positiveHighlights?.length > 0 || task.recommendations?.length > 0) && (
                      <div className="space-y-1.5 pt-1 text-xs">
                        {task.positiveHighlights && task.positiveHighlights.length > 0 && (
                          <div className="flex items-start gap-2 text-emerald-800 dark:text-emerald-300">
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5 text-emerald-600 dark:text-emerald-400" />
                            <span className="line-clamp-2 leading-relaxed text-[var(--text-secondary)]">
                              <strong className="text-emerald-700 dark:text-emerald-400 font-semibold">
                                Сильные стороны:{' '}
                              </strong>
                              {task.positiveHighlights[0]}
                            </span>
                          </div>
                        )}

                        {task.recommendations && task.recommendations.length > 0 && (
                          <div className="flex items-start gap-2 text-amber-800 dark:text-amber-300">
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                            <span className="line-clamp-2 leading-relaxed text-[var(--text-secondary)]">
                              <strong className="text-amber-700 dark:text-amber-400 font-semibold">
                                Рекомендация:{' '}
                              </strong>
                              {task.recommendations[0]}
                            </span>
                          </div>
                        )}
                      </div>
                    )
                  )}
                </div>

                {/* 4. Нижняя панель действий карточки */}
                <div className="pt-3 border-t border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2.5">
                  <div className="flex items-center gap-2">
                    {task.lectureUrl && (
                      <a
                        href={task.lectureUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-xs font-semibold text-teal-700 dark:text-teal-300 hover:underline inline-flex items-center gap-1 font-mono"
                      >
                        <Video className="w-3.5 h-3.5" />
                        <span>
                          {/(disk\.yandex\.|yadi\.sk)/i.test(task.lectureUrl)
                            ? 'Папка Диска'
                            : 'Запись Толка'}
                        </span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>

                  <div className="flex items-center gap-2 ml-auto">
                    {isMissingLegacyReport || isFailedTask ? (
                      <>
                        {(hasCriteria || task.rawBrokenResponse) && (
                          <button
                            type="button"
                            data-testid={`open-report-btn-${task.id}`}
                            onClick={() => onOpenReportModal(task)}
                            className="px-3 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer transition-colors"
                          >
                            <FileText className="w-3.5 h-3.5" />
                            <span>Детали</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={(e) => onRetryTask(e, task.id)}
                          disabled={isRetrying}
                          title="Повторить анализ лекции через нейросеть"
                          className="px-4 py-2 bg-teal-600 hover:bg-teal-500 text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer shadow-sm disabled:opacity-50 transition-colors"
                        >
                          <RotateCcw className={`w-3.5 h-3.5 ${isRetrying ? 'animate-spin' : ''}`} />
                          <span>{isRetrying ? 'В очереди...' : isFailedTask ? 'Повторить' : 'Перепроверить'}</span>
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          onClick={(e) => onRetryTask(e, task.id)}
                          disabled={isRetrying}
                          title="Повторить анализ лекции через нейросеть"
                          className="px-3 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer disabled:opacity-50 transition-colors"
                        >
                          <RotateCcw className={`w-3.5 h-3.5 text-teal-600 dark:text-teal-400 ${isRetrying ? 'animate-spin' : ''}`} />
                          <span>{isRetrying ? 'В очереди...' : 'Перепроверить'}</span>
                        </button>

                        <button
                          type="button"
                          data-testid={`open-report-btn-${task.id}`}
                          onClick={() => onOpenReportModal(task)}
                          className="px-4 py-2 bg-teal-600 hover:bg-teal-500 text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer shadow-sm transition-colors"
                        >
                          <FileText className="w-3.5 h-3.5" />
                          <span>Открыть отчёт</span>
                        </button>
                      </>
                    )}
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
};
