import React, { useState } from 'react';
import { BarChart3, ChevronRight, FileSpreadsheet, Layers, Users } from 'lucide-react';
import { AnalyticsSummary } from '../types';

interface AnalyticsViewProps {
  analytics: AnalyticsSummary | null;
  onExportExcel: () => void;
  onDrillDownTeacher: (teacherName: string) => void;
  onDrillDownGroup: (teacherName: string, groupName: string) => void;
}

export const AnalyticsView: React.FC<AnalyticsViewProps> = ({
  analytics,
  onExportExcel,
  onDrillDownTeacher,
  onDrillDownGroup,
}) => {
  const [mode, setMode] = useState<'teachers' | 'groups'>('teachers');

  const totals = analytics?.totals || { totalLessons: 0, readyOnDisk: 0, checkedCount: 0, teachersCount: 0 };
  const teacherStats = analytics?.teacherStats || [];
  const groupStats = analytics?.groupStats || [];

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Преподавателей в реестре</div>
          <div className="text-2xl font-extrabold text-[var(--text-primary)] mt-1 tabular-nums">{totals.teachersCount}</div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Всего занятий</div>
          <div className="text-2xl font-extrabold text-[var(--text-primary)] mt-1 tabular-nums">{totals.totalLessons}</div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Папок на Яндекс.Диске</div>
          <div className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1 tabular-nums">
            {totals.readyOnDisk}
          </div>
        </div>
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-[var(--text-muted)]">Оценено ИИ</div>
          <div className="text-2xl font-extrabold text-teal-700 dark:text-teal-300 mt-1 tabular-nums">
            {totals.checkedCount}
          </div>
        </div>
      </div>

      <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl overflow-hidden shadow-sm">
        <div className="px-6 py-4 border-b border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <h2 className="text-base font-bold text-[var(--text-primary)]">Аналитика по преподавателям и группам</h2>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-1">
              <button
                type="button"
                onClick={() => setMode('teachers')}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer ${
                  mode === 'teachers'
                    ? 'bg-teal-600 text-white'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Users className="w-3.5 h-3.5" />
                <span>По преподавателям ({teacherStats.length})</span>
              </button>
              <button
                type="button"
                onClick={() => setMode('groups')}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer ${
                  mode === 'groups'
                    ? 'bg-teal-600 text-white'
                    : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
                }`}
              >
                <Layers className="w-3.5 h-3.5" />
                <span>По группам ({groupStats.length})</span>
              </button>
            </div>

            <button
              type="button"
              onClick={onExportExcel}
              className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer"
            >
              <FileSpreadsheet className="w-4 h-4" />
              <span>Выгрузить в Excel (.xlsx)</span>
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          {mode === 'teachers' ? (
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] uppercase text-[10px] tracking-wider border-b border-[var(--border-subtle)]">
                <tr>
                  <th className="px-6 py-3">Преподаватель</th>
                  <th className="px-6 py-3">Предметы</th>
                  <th className="px-6 py-3 text-center">Группы</th>
                  <th className="px-6 py-3 text-center">Занятий</th>
                  <th className="px-6 py-3 text-center">На Диске</th>
                  <th className="px-6 py-3 text-center">Проверено ИИ</th>
                  <th className="px-6 py-3 text-center">Средний балл</th>
                  <th className="px-6 py-3 text-center">Крит.</th>
                  <th className="px-6 py-3 text-right">Реестр</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {teacherStats.map((row) => (
                  <tr
                    key={row.teacherName}
                    onClick={() => onDrillDownTeacher(row.teacherName)}
                    className="hover:bg-[var(--bg-hover)]/45 cursor-pointer transition-colors"
                  >
                    <td className="px-6 py-3.5 font-bold text-[var(--text-primary)]">{row.teacherName}</td>
                    <td className="px-6 py-3.5 text-[var(--text-secondary)]">{row.subjects.join(', ') || '—'}</td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-[var(--text-secondary)]">
                      {row.groupsCount}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-[var(--text-primary)]">
                      {row.totalLessons}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-emerald-600 dark:text-emerald-400">
                      {row.readyOnDiskCount}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-teal-700 dark:text-teal-300">
                      {row.checkedCount}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums font-bold">
                      {row.avgScore !== null ? (
                        <span className={row.avgScore >= 85 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-700 dark:text-amber-300'}>
                          {row.avgScore} / 100
                        </span>
                      ) : (
                        <span className="text-[var(--text-muted)]">—</span>
                      )}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums">
                      {row.criticalCount > 0 ? (
                        <span className="text-rose-600 dark:text-rose-400 font-bold">{row.criticalCount}</span>
                      ) : (
                        <span className="text-[var(--text-muted)]">0</span>
                      )}
                    </td>
                    <td className="px-6 py-3.5 text-right text-teal-700 dark:text-teal-300 font-semibold">
                      <span className="inline-flex items-center gap-1">
                        <span>Открыть</span>
                        <ChevronRight className="w-3.5 h-3.5" />
                      </span>
                    </td>
                  </tr>
                ))}
                {teacherStats.length === 0 && (
                  <tr>
                    <td colSpan={9} className="px-6 py-10 text-center text-[var(--text-muted)]">
                      Пока недостаточно данных для сводки по преподавателям.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] uppercase text-[10px] tracking-wider border-b border-[var(--border-subtle)]">
                <tr>
                  <th className="px-6 py-3">Преподаватель</th>
                  <th className="px-6 py-3">Группа</th>
                  <th className="px-6 py-3">Предмет</th>
                  <th className="px-6 py-3 text-center">Занятий</th>
                  <th className="px-6 py-3 text-center">На Диске</th>
                  <th className="px-6 py-3 text-center">Проверено ИИ</th>
                  <th className="px-6 py-3 text-center">Средний балл</th>
                  <th className="px-6 py-3 text-center">Крит.</th>
                  <th className="px-6 py-3 text-right">Реестр</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {groupStats.map((row) => (
                  <tr
                    key={`${row.teacherName}__${row.groupName}`}
                    onClick={() => onDrillDownGroup(row.teacherName, row.groupName)}
                    className="hover:bg-[var(--bg-hover)]/45 cursor-pointer transition-colors"
                  >
                    <td className="px-6 py-3.5 font-bold text-[var(--text-primary)]">{row.teacherName}</td>
                    <td className="px-6 py-3.5 text-teal-700 dark:text-teal-300 font-medium">{row.groupName}</td>
                    <td className="px-6 py-3.5 text-[var(--text-secondary)]">{row.subject || '—'}</td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-[var(--text-primary)]">
                      {row.totalLessons}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-emerald-600 dark:text-emerald-400">
                      {row.readyOnDiskCount}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums text-teal-700 dark:text-teal-300">
                      {row.checkedCount}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums font-bold">
                      {row.avgScore !== null ? (
                        <span className={row.avgScore >= 85 ? 'text-emerald-600 dark:text-emerald-400' : 'text-amber-700 dark:text-amber-300'}>
                          {row.avgScore} / 100
                        </span>
                      ) : (
                        <span className="text-[var(--text-muted)]">—</span>
                      )}
                    </td>
                    <td className="px-6 py-3.5 text-center font-mono tabular-nums">
                      {row.criticalCount > 0 ? (
                        <span className="text-rose-600 dark:text-rose-400 font-bold">{row.criticalCount}</span>
                      ) : (
                        <span className="text-[var(--text-muted)]">0</span>
                      )}
                    </td>
                    <td className="px-6 py-3.5 text-right text-teal-700 dark:text-teal-300 font-semibold">
                      <span className="inline-flex items-center gap-1">
                        <span>Занятия</span>
                        <ChevronRight className="w-3.5 h-3.5" />
                      </span>
                    </td>
                  </tr>
                ))}
                {groupStats.length === 0 && (
                  <tr>
                    <td colSpan={9} className="px-6 py-10 text-center text-[var(--text-muted)]">
                      Пока нет учебных групп для аналитики.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
};
