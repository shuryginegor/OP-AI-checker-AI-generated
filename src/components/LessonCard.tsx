import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  ExternalLink,
  EyeOff,
  FileText,
  FolderOpen,
  Loader2,
  Play,
  RotateCcw,
  Video,
} from 'lucide-react';
import { LessonCardItem } from '../types';

interface LessonCardProps {
  lesson: LessonCardItem;
  isSenior: boolean;
  isBusyAction?: boolean;
  onOpenCheckModal: (lesson: LessonCardItem) => void;
  onOpenReportModal: (task: any) => void;
  onOpenErrorModal: (task: any) => void;
  onOpenArchiveErrorModal: (lesson: LessonCardItem) => void;
  onRetryArchive: (lessonId: string) => void;
  onToggleHidden: (lesson: LessonCardItem) => void;
}

export function formatLessonDate(isoStr?: string | null): string {
  if (!isoStr) return 'Дата не указана';
  const normalized = isoStr.includes(' ') && !isoStr.includes('T') ? isoStr.replace(' ', 'T') : isoStr;
  const d = new Date(normalized);
  if (Number.isNaN(d.getTime())) return isoStr;
  return d.toLocaleString('ru-RU', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export const LessonCard: React.FC<LessonCardProps> = ({
  lesson,
  isSenior,
  isBusyAction = false,
  onOpenCheckModal,
  onOpenReportModal,
  onOpenErrorModal,
  onOpenArchiveErrorModal,
  onRetryArchive,
  onToggleHidden,
}) => {
  const task = lesson.latestTask;
  const isCompletedValid = Boolean(
    task && task.status === 'completed' && !task.isCorrupted && typeof task.totalScore === 'number'
  );
  const isAiRunning = Boolean(
    task && ['pending', 'downloading', 'extracting', 'uploading', 'analyzing'].includes(task.status)
  );
  const isAiFailed = Boolean(task && (task.status === 'failed' || task.isCorrupted));
  const hasCritical = Boolean(
    isCompletedValid && Array.isArray(task?.criticalViolations) && task!.criticalViolations.length > 0
  );

  const isArchiving = ['pending', 'downloading', 'uploading', 'publishing'].includes(lesson.archiveStatus);
  const isArchiveFailed = lesson.archiveStatus === 'failed';
  const isSkippedTest = lesson.archiveStatus === 'skipped_test';
  const hasDiskUrl = Boolean(lesson.yandexFolderUrl);

  const teacherDisplay = lesson.teacherName || lesson.organizerName || 'Преподаватель не назначен';
  const metaParts = [
    formatLessonDate(lesson.lessonDate),
    lesson.duration || '',
    lesson.groupName || '',
    lesson.subject || '',
  ].filter(Boolean);

  return (
    <article
      data-testid={`lesson-card-${lesson.id}`}
      className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:border-[var(--border-strong)] rounded-2xl p-5 flex flex-col justify-between gap-4 transition-colors shadow-sm"
    >
      <div className="space-y-3">
        {/* Верхняя строка: источник + оценка / статус */}
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1 min-w-0">
            <div className="flex items-center gap-2 text-[11px] font-medium text-[var(--text-muted)] flex-wrap">
              <span className={lesson.sourceType === 'ktalk' ? 'text-teal-700 dark:text-teal-300 font-semibold' : 'text-amber-700 dark:text-amber-300 font-semibold'}>
                {lesson.sourceType === 'ktalk' ? 'Контур.Толк' : 'Внешняя ссылка'}
              </span>
              {lesson.roomName && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="truncate">{lesson.roomName}</span>
                </>
              )}
              {lesson.hasTranscript && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="text-emerald-700 dark:text-emerald-400 font-medium">Есть транскрипт</span>
                </>
              )}
            </div>
            <h3
              className="text-base font-bold text-[var(--text-primary)] leading-snug line-clamp-2"
              title={lesson.title}
            >
              {lesson.title || 'Онлайн-занятие'}
            </h3>
          </div>

          {/* Правый бейдж результата ИИ-проверки */}
          {isCompletedValid && task ? (
            <div className="text-right shrink-0">
              <div
                className={`px-2.5 py-1 rounded-lg font-mono font-bold text-xs tabular-nums border ${
                  hasCritical
                    ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/40'
                    : (task.totalScore ?? 0) >= 90
                    ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/40'
                    : (task.totalScore ?? 0) >= 75
                    ? 'bg-teal-500/15 text-teal-800 dark:text-teal-300 border-teal-500/40'
                    : 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/40'
                }`}
              >
                {task.totalScore} / 100
              </div>
              {hasCritical && (
                <div className="mt-1 inline-flex items-center gap-1 text-[10px] font-semibold text-rose-600 dark:text-rose-400">
                  <AlertTriangle className="w-3 h-3" />
                  <span>Крит.</span>
                </div>
              )}
            </div>
          ) : isAiRunning && task ? (
            <div className="px-2.5 py-1 rounded-lg bg-teal-500/15 border border-teal-500/40 text-teal-800 dark:text-teal-300 text-[11px] font-semibold shrink-0 inline-flex items-center gap-1.5">
              {task.status === 'pending' ? (
                <>
                  <Clock className="w-3.5 h-3.5" />
                  <span>Очередь {task.queuePosition ? `#${task.queuePosition}` : ''}</span>
                </>
              ) : (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span className="tabular-nums">{task.progressPct}%</span>
                </>
              )}
            </div>
          ) : null}
        </div>

        {/* Преподаватель и компактная мета-строка */}
        <div className="space-y-1">
          <div className="text-sm font-semibold text-[var(--text-primary)]">{teacherDisplay}</div>
          <div className="text-xs text-[var(--text-muted)] font-mono tabular-nums leading-relaxed">
            {metaParts.join(' · ')}
          </div>
          {lesson.description && (
            <p className="text-xs text-[var(--text-secondary)] line-clamp-2 pt-0.5">{lesson.description}</p>
          )}
        </div>

        {/* Блок папки Яндекс.Диска / состояния выгрузки */}
        <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3 space-y-2">
          {hasDiskUrl ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                  <FolderOpen
                    className={`w-4 h-4 shrink-0 ${
                      lesson.routingStatus === 'unsorted'
                        ? 'text-rose-600 dark:text-rose-400'
                        : lesson.routingStatus === 'fuzzy'
                        ? 'text-amber-600 dark:text-amber-300'
                        : 'text-emerald-600 dark:text-emerald-400'
                    }`}
                  />
                  <span className="text-xs font-medium text-emerald-700 dark:text-emerald-300 truncate">
                    Материалы на Яндекс.Диске
                  </span>
                  {lesson.routingStatus === 'exact' && (
                    <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[10px] font-semibold text-emerald-800 dark:text-emerald-300 shrink-0">
                      Точно
                    </span>
                  )}
                  {lesson.routingStatus === 'fuzzy' && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[10px] font-semibold text-amber-800 dark:text-amber-300 shrink-0">
                      Подобрано
                    </span>
                  )}
                  {lesson.routingStatus === 'unsorted' && (
                    <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-[10px] font-semibold text-rose-800 dark:text-rose-300 shrink-0">
                      Unsorted
                    </span>
                  )}
                </div>
                <a
                  href={lesson.yandexFolderUrl!}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs font-semibold text-teal-700 dark:text-teal-300 hover:underline inline-flex items-center gap-1 shrink-0"
                >
                  <span>Открыть папку</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
              {lesson.yandexDiskFolderPath && (
                <div
                  className="text-[11px] font-mono text-[var(--text-muted)] truncate"
                  title={lesson.yandexDiskFolderPath}
                >
                  {lesson.yandexDiskFolderPath}
                </div>
              )}
              {lesson.archiveError && (
                <div className="text-[11px] text-amber-800 dark:text-amber-300/90 whitespace-pre-wrap break-words bg-amber-500/10 border border-amber-500/25 rounded-lg p-2">
                  {lesson.archiveError}
                </div>
              )}
            </div>
          ) : isArchiving ? (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-xs text-teal-700 dark:text-teal-300">
                <span className="inline-flex items-center gap-1.5 font-medium">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>
                    {lesson.archiveStatus === 'downloading'
                      ? 'Скачиваем из Контур.Толка...'
                      : lesson.archiveStatus === 'uploading'
                      ? 'Загружаем в папку Яндекс.Диска...'
                      : lesson.archiveStatus === 'publishing'
                      ? 'Открываем публичную ссылку...'
                      : 'Ожидание выгрузки на Яндекс.Диск...'}
                  </span>
                </span>
                <span className="font-mono tabular-nums">{lesson.archiveProgressPct}%</span>
              </div>
              <div className="w-full h-1.5 bg-[var(--bg-hover)] rounded-full overflow-hidden">
                <div
                  className="h-full bg-teal-600 dark:bg-teal-400 transition-all duration-500"
                  style={{ width: `${Math.max(8, lesson.archiveProgressPct || 0)}%` }}
                />
              </div>
            </div>
          ) : isArchiveFailed ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-semibold text-amber-700 dark:text-amber-300 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                  <span>Не выгружено на Яндекс.Диск</span>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  {lesson.archiveError && (
                    <button
                      type="button"
                      onClick={() => onOpenArchiveErrorModal(lesson)}
                      className="px-2 py-1 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[11px] text-[var(--text-primary)] rounded-lg cursor-pointer"
                    >
                      Весь текст
                    </button>
                  )}
                  {lesson.sourceType === 'ktalk' && (
                    <button
                      type="button"
                      onClick={() => onRetryArchive(lesson.id)}
                      disabled={isBusyAction}
                      className="px-2.5 py-1 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-xs text-[var(--text-primary)] rounded-lg inline-flex items-center gap-1 cursor-pointer"
                    >
                      <RotateCcw className="w-3 h-3" />
                      <span>Повторить</span>
                    </button>
                  )}
                </div>
              </div>
              {lesson.archiveError && (
                <pre className="text-[11px] text-rose-800 dark:text-rose-200/90 whitespace-pre-wrap break-words leading-relaxed bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/25 rounded-lg p-2 font-mono max-h-36 overflow-y-auto">
                  {lesson.archiveError}
                </pre>
              )}
            </div>
          ) : isSkippedTest ? (
            <div className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <div className="text-xs font-semibold text-amber-700 dark:text-amber-300 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 shrink-0" />
                  <span>Пропущено в тестовом режиме</span>
                </div>
                {lesson.sourceType === 'ktalk' && (
                  <button
                    type="button"
                    onClick={() => onRetryArchive(lesson.id)}
                    disabled={isBusyAction}
                    className="px-2.5 py-1 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-xs text-[var(--text-primary)] rounded-lg inline-flex items-center gap-1 shrink-0 cursor-pointer"
                  >
                    <RotateCcw className="w-3 h-3" />
                    <span>Выгрузить</span>
                  </button>
                )}
              </div>
              {lesson.archiveError && (
                <p className="text-[11px] text-[var(--text-secondary)] whitespace-pre-wrap break-words leading-relaxed">
                  {lesson.archiveError}
                </p>
              )}
            </div>
          ) : (
            <div className="text-xs text-[var(--text-muted)] flex items-center gap-2">
              <Video className="w-4 h-4 text-[var(--text-muted)] shrink-0" />
              <span>Папка Яндекс.Диска не привязана</span>
            </div>
          )}

          {/* Прогресс или ошибка ИИ-проверки */}
          {isAiRunning && task && task.status !== 'pending' && (
            <div className="pt-1 border-t border-[var(--border-subtle)] space-y-1">
              <div className="flex items-center justify-between text-[11px] text-teal-700 dark:text-teal-300">
                <span>
                  {task.status === 'downloading'
                    ? 'Читаем материалы с диска...'
                    : task.status === 'extracting'
                    ? 'Готовим аудио и кадры...'
                    : task.status === 'uploading'
                    ? 'Передаём в модель...'
                    : 'Формируем отчёт по критериям...'}
                </span>
                <span className="font-mono tabular-nums">{task.progressPct}%</span>
              </div>
              <div className="w-full h-1.5 bg-[var(--bg-hover)] rounded-full overflow-hidden">
                <div
                  className="h-full bg-teal-600 dark:bg-teal-400 transition-all duration-500"
                  style={{ width: `${task.progressPct}%` }}
                />
              </div>
            </div>
          )}

          {isAiFailed && task && (
            <div className="pt-2 border-t border-[var(--border-subtle)] space-y-1.5 text-xs text-rose-700 dark:text-rose-300">
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-rose-700 dark:text-rose-300">
                  {task.isCorrupted ? 'Не удалось разобрать отчёт ИИ' : 'Ошибка ИИ-проверки'}
                </span>
                <button
                  type="button"
                  onClick={() => onOpenErrorModal(task)}
                  className="text-[11px] underline hover:text-[var(--text-primary)] shrink-0 cursor-pointer"
                >
                  Детали
                </button>
              </div>
              {task.errorMessage && (
                <p className="text-[11px] text-rose-800 dark:text-rose-200/90 whitespace-pre-wrap break-words leading-relaxed bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/25 rounded-lg p-2">
                  {task.errorMessage}
                </p>
              )}
            </div>
          )}

          {isCompletedValid && task && (
            <div className="pt-1 border-t border-[var(--border-subtle)] flex items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
              <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400 font-medium">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Проверено {task.aiModel || 'ИИ'}</span>
              </span>
              {isSenior && task.tokenUsage?.totalTokens ? (
                <span className="font-mono tabular-nums">
                  {Number(task.tokenUsage.totalTokens).toLocaleString('ru-RU')} ток.
                </span>
              ) : null}
            </div>
          )}
        </div>
      </div>

      {/* Нижняя панель действий карточки */}
      <div className="pt-2 border-t border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 flex-wrap">
          {isCompletedValid && task ? (
            <>
              <button
                type="button"
                onClick={() => onOpenReportModal(task)}
                className="px-3.5 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
              >
                <FileText className="w-3.5 h-3.5" />
                <span>Открыть отчёт</span>
              </button>
              <button
                type="button"
                onClick={() => onOpenCheckModal(lesson)}
                disabled={isAiRunning}
                className="px-3 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
                <span>Перепроверить</span>
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => onOpenCheckModal(lesson)}
              disabled={isAiRunning || (!lesson.yandexFolderUrl && !lesson.ktalkUrl)}
              className="px-3.5 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 transition-colors cursor-pointer"
            >
              <Play className="w-3.5 h-3.5 fill-white" />
              <span>{isAiRunning ? 'В процессе...' : isAiFailed ? 'Повторить ИИ' : 'Проверить ИИ'}</span>
            </button>
          )}

          {lesson.ktalkUrl && (
            <a
              href={lesson.ktalkUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="px-2.5 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs inline-flex items-center gap-1"
              title="Открыть оригинальную встречу в Контур.Толке"
            >
              <span>КТалк</span>
              <ExternalLink className="w-3 h-3" />
            </a>
          )}
        </div>

        <button
          type="button"
          onClick={() => onToggleHidden(lesson)}
          disabled={isBusyAction}
          className="px-2.5 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-muted)] hover:text-[var(--text-primary)] rounded-xl text-xs inline-flex items-center gap-1.5 disabled:opacity-50 transition-colors cursor-pointer"
          title={lesson.isHidden ? 'Вернуть занятие в реестр' : 'Скрыть встречу, если это не лекция'}
        >
          {lesson.isHidden ? <RotateCcw className="w-3.5 h-3.5" /> : <EyeOff className="w-3.5 h-3.5" />}
          <span>{lesson.isHidden ? 'Вернуть' : 'Не лекция'}</span>
        </button>
      </div>
    </article>
  );
};
