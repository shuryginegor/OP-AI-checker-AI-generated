import React, { useMemo } from 'react';
import { AlertTriangle, EyeOff, Filter, Plus, RefreshCw, RotateCcw, Search, Video, X } from 'lucide-react';
import { KtalkSyncStatusInfo, LessonCardItem, TeacherGroupItem, TeacherItem } from '../types';
import { formatLessonDate, LessonCard } from './LessonCard';

interface LessonRegistryViewProps {
  lessons: LessonCardItem[];
  teachers: TeacherItem[];
  groups: TeacherGroupItem[];
  subjects: string[];
  ktalkSyncStatus: KtalkSyncStatusInfo | null;
  yandexDiskConfigured: boolean;
  testingMode: boolean;
  queueStats?: { isProcessing?: boolean; queuedCount?: number } | null;
  isSenior: boolean;
  isLoading: boolean;
  isSyncingKtalk: boolean;
  busyLessonId: string | null;
  notice: string;
  onDismissNotice: () => void;
  // Фильтры
  searchQuery: string;
  onSearchQueryChange: (val: string) => void;
  selectedTeacher: string;
  onSelectedTeacherChange: (val: string) => void;
  selectedGroup: string;
  onSelectedGroupChange: (val: string) => void;
  selectedSubject: string;
  onSelectedSubjectChange: (val: string) => void;
  selectedStatus: string;
  onSelectedStatusChange: (val: string) => void;
  selectedSource: string;
  onSelectedSourceChange: (val: string) => void;
  showHidden: boolean;
  onToggleShowHidden: () => void;
  onResetFilters: () => void;
  // Действия
  onSyncKtalk: () => void;
  onOpenAddExternalModal: () => void;
  onOpenCheckModal: (lesson: LessonCardItem) => void;
  onOpenReportModal: (task: any) => void;
  onOpenErrorModal: (task: any) => void;
  onOpenArchiveErrorModal: (lesson: LessonCardItem) => void;
  onRetryArchive: (lessonId: string) => void;
  onToggleHiddenLesson: (lesson: LessonCardItem) => void;
}

export const LessonRegistryView: React.FC<LessonRegistryViewProps> = ({
  lessons,
  teachers,
  groups,
  subjects,
  ktalkSyncStatus,
  yandexDiskConfigured,
  testingMode,
  queueStats,
  isSenior,
  isLoading,
  isSyncingKtalk,
  busyLessonId,
  notice,
  onDismissNotice,
  searchQuery,
  onSearchQueryChange,
  selectedTeacher,
  onSelectedTeacherChange,
  selectedGroup,
  onSelectedGroupChange,
  selectedSubject,
  onSelectedSubjectChange,
  selectedStatus,
  onSelectedStatusChange,
  selectedSource,
  onSelectedSourceChange,
  showHidden,
  onToggleShowHidden,
  onResetFilters,
  onSyncKtalk,
  onOpenAddExternalModal,
  onOpenCheckModal,
  onOpenReportModal,
  onOpenErrorModal,
  onOpenArchiveErrorModal,
  onRetryArchive,
  onToggleHiddenLesson,
}) => {
  const teacherOptions = useMemo(() => {
    const names = new Set<string>();
    teachers.forEach((t) => {
      if (t.fullName) names.add(t.fullName);
    });
    lessons.forEach((l) => {
      if (l.teacherName) names.add(l.teacherName);
    });
    return Array.from(names).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [teachers, lessons]);

  const groupOptions = useMemo(() => {
    const set = new Set<string>();
    const tLow = selectedTeacher !== 'all' ? selectedTeacher.trim().toLowerCase() : '';
    groups.forEach((g) => {
      if (!tLow || (g.teacherName || '').trim().toLowerCase() === tLow) {
        if (g.groupName) set.add(g.groupName);
      }
    });
    lessons.forEach((l) => {
      if (!tLow || (l.teacherName || '').trim().toLowerCase() === tLow) {
        if (l.groupName) set.add(l.groupName);
      }
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [groups, lessons, selectedTeacher]);

  const subjectOptions = useMemo(() => {
    const set = new Set<string>(subjects);
    lessons.forEach((l) => {
      if (l.subject) set.add(l.subject);
    });
    return Array.from(set).sort((a, b) => a.localeCompare(b, 'ru'));
  }, [subjects, lessons]);

  const filteredLessons = useMemo(() => {
    const qLow = searchQuery.trim().toLowerCase();
    return lessons.filter((item) => {
      if (selectedTeacher !== 'all' && (item.teacherName || '').trim().toLowerCase() !== selectedTeacher.toLowerCase()) {
        return false;
      }
      if (selectedGroup !== 'all' && (item.groupName || '').trim().toLowerCase() !== selectedGroup.toLowerCase()) {
        return false;
      }
      if (selectedSubject !== 'all' && (item.subject || '').trim().toLowerCase() !== selectedSubject.toLowerCase()) {
        return false;
      }
      if (selectedSource !== 'all' && item.sourceType !== selectedSource) {
        return false;
      }
      if (selectedStatus !== 'all') {
        if (selectedStatus === 'checked' && item.cardStatus !== 'checked') return false;
        if (selectedStatus === 'unchecked' && item.cardStatus === 'checked') return false;
        if (selectedStatus === 'ready_for_check' && item.cardStatus !== 'ready_for_check') return false;
        if (selectedStatus === 'in_progress' && !['ai_in_progress', 'archiving'].includes(item.cardStatus)) {
          return false;
        }
        if (selectedStatus === 'failed' && !['ai_failed', 'archive_failed'].includes(item.cardStatus)) {
          return false;
        }
      }
      if (qLow) {
        const hay = [
          item.title,
          item.description,
          item.teacherName,
          item.organizerName,
          item.groupName,
          item.subject,
          item.roomName,
          item.yandexFolderUrl,
          item.ktalkUrl,
        ]
          .filter(Boolean)
          .join(' ')
          .toLowerCase();
        if (!hay.includes(qLow)) return false;
      }
      return true;
    });
  }, [lessons, searchQuery, selectedTeacher, selectedGroup, selectedSubject, selectedSource, selectedStatus]);

  const totalCount = lessons.length;
  const readyOnDiskCount = lessons.filter((l) => Boolean(l.yandexFolderUrl)).length;
  const checkedCount = lessons.filter((l) => l.cardStatus === 'checked').length;
  const inProgressCount = lessons.filter((l) => l.cardStatus === 'ai_in_progress').length;

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    selectedTeacher !== 'all' ||
    selectedGroup !== 'all' ||
    selectedSubject !== 'all' ||
    selectedStatus !== 'all' ||
    selectedSource !== 'all';

  return (
    <div className="space-y-6 animate-fade-in">
      {notice && (
        <div className="p-3.5 bg-teal-50 dark:bg-teal-500/10 border border-teal-300 dark:border-teal-500/35 rounded-2xl text-xs text-teal-800 dark:text-teal-200 flex items-start justify-between gap-2">
          <span className="whitespace-pre-wrap break-words">{notice}</span>
          <button
            type="button"
            onClick={onDismissNotice}
            className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {testingMode && (
        <div
          data-testid="testing-mode-banner"
          className="p-3.5 bg-amber-50 dark:bg-amber-500/10 border border-amber-300 dark:border-amber-500/35 rounded-2xl text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5"
        >
          <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div className="whitespace-pre-wrap break-words">
            <strong className="font-bold">Тестовый режим (TESTING_MODE=true):</strong> при запуске сервера и автосинхронизации ни одна лекция с Контур.Толка не отправляется на Яндекс.Диск автоматически. Любую нужную запись можно выгрузить вручную с карточки.
          </div>
        </div>
      )}

      {!yandexDiskConfigured && (
        <div
          data-testid="yandex-token-missing-banner"
          className="p-3.5 bg-amber-50 dark:bg-amber-500/10 border border-amber-300 dark:border-amber-500/40 rounded-2xl text-xs text-amber-900 dark:text-amber-200 flex items-start gap-2.5"
        >
          <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div className="whitespace-pre-wrap break-words">
            <strong className="text-amber-800 dark:text-amber-300">Яндекс.Диск не настроен для автовыгрузки:</strong> в .env на сервере не задан <span className="font-mono">YANDEX_DISK_TOKEN</span>. Записи из Контур.Толка не смогут автоматически переноситься на Диск, однако внешние публичные ссылки на папки Яндекс.Диска продолжают работать.
          </div>
        </div>
      )}

      {ktalkSyncStatus?.lastError && (
        <div
          data-testid="ktalk-sync-error-banner"
          className="p-3.5 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/40 rounded-2xl text-xs text-rose-900 dark:text-rose-200 flex items-start gap-2.5"
        >
          <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
          <div className="space-y-0.5 min-w-0">
            <div className="font-bold text-rose-800 dark:text-rose-300">Ошибка синхронизации с Контур.Толком:</div>
            <div className="whitespace-pre-wrap break-words">{ktalkSyncStatus.lastError}</div>
          </div>
        </div>
      )}

      {/* Верхняя панель KPI */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Всего занятий</div>
          <div className="text-2xl font-extrabold text-[var(--text-primary)] mt-1 tabular-nums">{totalCount}</div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">На Яндекс.Диске</div>
          <div className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1 tabular-nums">
            {readyOnDiskCount}
          </div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Проверено ИИ</div>
          <div className="text-2xl font-extrabold text-teal-700 dark:text-teal-300 mt-1 tabular-nums">
            {checkedCount}
          </div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">В очереди ИИ</div>
          <div className="text-2xl font-extrabold text-amber-700 dark:text-amber-300 mt-1 tabular-nums">
            {Math.max(inProgressCount, queueStats?.queuedCount || 0)}
          </div>
        </div>
      </div>

      {/* Верхний блок управления реестром и фильтрации */}
      <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-5 space-y-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-[var(--text-primary)] flex items-center gap-2">
              <Video className="w-5 h-5 text-teal-600 dark:text-teal-400" />
              <span>{showHidden ? 'Скрытые встречи (не лекции)' : 'Единый реестр проведённых занятий'}</span>
            </h2>
            <div className="text-xs text-[var(--text-muted)] mt-0.5 font-mono tabular-nums">
              {ktalkSyncStatus?.lastSyncedAt
                ? `Контур.Толк синхронизирован: ${formatLessonDate(ktalkSyncStatus.lastSyncedAt)}`
                : ktalkSyncStatus?.configured
                ? 'Ожидание синхронизации Контур.Толка'
                : 'Контур.Толк: ручной или внешний режим'}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={onToggleShowHidden}
              className={`px-3 py-2 rounded-xl text-xs font-semibold border inline-flex items-center gap-1.5 transition-colors cursor-pointer ${
                showHidden
                  ? 'bg-teal-500/15 border-teal-500 text-teal-800 dark:text-teal-200'
                  : 'bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border-[var(--border-subtle)] text-[var(--text-secondary)]'
              }`}
            >
              <EyeOff className="w-3.5 h-3.5" />
              <span>{showHidden ? 'К активному реестру' : 'Скрытые'}</span>
            </button>

            <button
              type="button"
              onClick={onSyncKtalk}
              disabled={isSyncingKtalk}
              className="px-3.5 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-teal-600 dark:text-teal-400 ${isSyncingKtalk ? 'animate-spin' : ''}`} />
              <span>{isSyncingKtalk ? 'Обновление...' : 'Синхронизировать КТалк'}</span>
            </button>

            <button
              type="button"
              onClick={onOpenAddExternalModal}
              data-testid="add-external-lesson-btn"
              className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 shadow-md shadow-[#FF5252]/20 cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              <span>Добавить занятие</span>
            </button>
          </div>
        </div>

        {/* Фильтры по преподавателю, группе, предмету, статусу и источнику */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="relative lg:col-span-2">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-3" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearchQueryChange(e.target.value)}
              placeholder="Поиск по теме, преподавателю, группе или ссылке..."
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl pl-9 pr-3 py-2 text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-teal-500"
            />
          </div>

          <select
            value={selectedTeacher}
            onChange={(e) => {
              onSelectedTeacherChange(e.target.value);
              onSelectedGroupChange('all');
            }}
            aria-label="Фильтр по преподавателю"
            className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
          >
            <option value="all">Все преподаватели</option>
            {teacherOptions.map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>

          <select
            value={selectedGroup}
            onChange={(e) => onSelectedGroupChange(e.target.value)}
            aria-label="Фильтр по группе"
            className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
          >
            <option value="all">Все группы</option>
            {groupOptions.map((g) => (
              <option key={g} value={g}>
                {g}
              </option>
            ))}
          </select>

          <select
            value={selectedSubject}
            onChange={(e) => onSelectedSubjectChange(e.target.value)}
            aria-label="Фильтр по предмету"
            className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
          >
            <option value="all">Все предметы</option>
            {subjectOptions.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <div className="flex items-center gap-2">
            <select
              value={selectedStatus}
              onChange={(e) => onSelectedStatusChange(e.target.value)}
              aria-label="Фильтр по статусу"
              className="flex-1 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
            >
              <option value="all">Все статусы</option>
              <option value="ready_for_check">Готово к проверке</option>
              <option value="unchecked">Без оценки ИИ</option>
              <option value="checked">Проверено ИИ</option>
              <option value="in_progress">В работе</option>
              <option value="failed">Ошибки</option>
            </select>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={onResetFilters}
                title="Сбросить фильтры"
                className="p-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl cursor-pointer shrink-0"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Быстрый переключатель источника */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--text-muted)]">
          <div className="flex items-center gap-2">
            <Filter className="w-3.5 h-3.5 text-[var(--text-muted)]" />
            <span>Источник:</span>
            {[
              { id: 'all', label: 'Все' },
              { id: 'ktalk', label: 'Контур.Толк' },
              { id: 'external', label: 'Внешние папки' },
            ].map((src) => (
              <button
                key={src.id}
                type="button"
                onClick={() => onSelectedSourceChange(src.id)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium transition-colors cursor-pointer ${
                  selectedSource === src.id
                    ? 'bg-teal-600 text-white'
                    : 'bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
                }`}
              >
                {src.label}
              </button>
            ))}
          </div>
          <div className="font-mono tabular-nums">Показано: {filteredLessons.length}</div>
        </div>
      </div>

      {/* Сетка карточек занятий */}
      {isLoading && lessons.length === 0 ? (
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl py-14 text-center text-xs text-[var(--text-muted)]">
          Загружаем карточки занятий...
        </div>
      ) : filteredLessons.length === 0 ? (
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl py-14 px-6 text-center space-y-3">
          <Video className="w-8 h-8 text-[var(--text-muted)] mx-auto" />
          <div className="text-sm font-bold text-[var(--text-primary)]">
            {lessons.length === 0
              ? showHidden
                ? 'Скрытых встреч нет'
                : 'Карточек занятий пока нет'
              : 'По выбранным фильтрам занятия не найдены'}
          </div>
          <p className="text-xs text-[var(--text-muted)] max-w-md mx-auto">
            {lessons.length === 0
              ? 'Синхронизируйте встречи Контур.Толка или добавьте внешнее занятие с публичной ссылкой на папку Яндекс.Диска.'
              : 'Измените параметры поиска или сбросьте фильтры.'}
          </p>
          <div className="flex items-center justify-center gap-3 pt-1">
            {hasActiveFilters && (
              <button
                type="button"
                onClick={onResetFilters}
                className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-semibold cursor-pointer"
              >
                Сбросить фильтры
              </button>
            )}
            {!showHidden && (
              <button
                type="button"
                onClick={onOpenAddExternalModal}
                className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Добавить занятие</span>
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filteredLessons.map((lesson) => (
            <LessonCard
              key={lesson.id}
              lesson={lesson}
              isSenior={isSenior}
              isBusyAction={busyLessonId === lesson.id}
              onOpenCheckModal={onOpenCheckModal}
              onOpenReportModal={onOpenReportModal}
              onOpenErrorModal={onOpenErrorModal}
              onOpenArchiveErrorModal={onOpenArchiveErrorModal}
              onRetryArchive={onRetryArchive}
              onToggleHidden={onToggleHiddenLesson}
            />
          ))}
        </div>
      )}
    </div>
  );
};
