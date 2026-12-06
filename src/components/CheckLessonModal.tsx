import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ExternalLink, FolderOpen, Loader2, Play, X } from 'lucide-react';
import { LessonCardItem, TeacherGroupItem, TeacherItem } from '../types';
import { formatLessonDate } from './LessonCard';

interface CheckLessonModalProps {
  lesson: LessonCardItem | null;
  authToken: string;
  teachers: TeacherItem[];
  groups: TeacherGroupItem[];
  onClose: () => void;
  onSubmitted: (message: string) => Promise<void> | void;
}

export const CheckLessonModal: React.FC<CheckLessonModalProps> = ({
  lesson,
  authToken,
  teachers,
  groups,
  onClose,
  onSubmitted,
}) => {
  const [selectedTeacher, setSelectedTeacher] = useState('');
  const [newTeacherName, setNewTeacherName] = useState('');
  const [selectedGroup, setSelectedGroup] = useState('__new__');
  const [newGroupName, setNewGroupName] = useState('');
  const [subject, setSubject] = useState('');
  const [additionalInfo, setAdditionalInfo] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  useEffect(() => {
    if (!lesson) return;
    setErrorMsg('');
    setAdditionalInfo('');
    const existingTeacher = (lesson.teacherName || '').trim();
    const matchedTeacher = teachers.find((t) => t.fullName.toLowerCase() === existingTeacher.toLowerCase());
    if (matchedTeacher) {
      setSelectedTeacher(matchedTeacher.fullName);
      setNewTeacherName('');
    } else if (existingTeacher) {
      setSelectedTeacher('__new__');
      setNewTeacherName(existingTeacher);
    } else {
      setSelectedTeacher(teachers.length === 0 ? '__new__' : '');
      setNewTeacherName('');
    }

    const existingGroup = (lesson.groupName || '').trim();
    const teacherGroupsForInit = groups.filter(
      (g) => (g.teacherName || '').trim().toLowerCase() === existingTeacher.toLowerCase()
    );
    if (existingGroup && teacherGroupsForInit.some((g) => g.groupName.toLowerCase() === existingGroup.toLowerCase())) {
      setSelectedGroup(existingGroup);
      setNewGroupName('');
    } else {
      setSelectedGroup('__new__');
      setNewGroupName(existingGroup);
    }

    setSubject(lesson.subject || '');
  }, [lesson, teachers, groups]);

  const resolvedTeacher = selectedTeacher === '__new__' ? newTeacherName.trim() : selectedTeacher.trim();
  const teacherGroups = useMemo(() => {
    if (!resolvedTeacher) return [];
    const low = resolvedTeacher.toLowerCase();
    return groups.filter((g) => (g.teacherName || '').trim().toLowerCase() === low);
  }, [groups, resolvedTeacher]);

  if (!lesson) return null;

  const sourceUrl = lesson.yandexFolderUrl || lesson.ktalkUrl || '';
  const isFromDisk = Boolean(lesson.yandexFolderUrl);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    const finalTeacher = resolvedTeacher;
    const finalGroup = selectedGroup === '__new__' ? newGroupName.trim() : selectedGroup.trim();

    if (!finalTeacher) {
      setErrorMsg('Выберите или введите ФИО преподавателя.');
      return;
    }
    if (!finalGroup) {
      setErrorMsg('Укажите учебную группу или параллель.');
      return;
    }
    if (!subject.trim()) {
      setErrorMsg('Укажите предмет / дисциплину.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await fetch(`/api/lessons/${encodeURIComponent(lesson.id)}/check`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          teacherName: finalTeacher,
          groupName: finalGroup,
          subject: subject.trim(),
          additionalInfo: additionalInfo.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setErrorMsg(data.message || 'Не удалось запустить проверку.');
        return;
      }
      await onSubmitted(data.message || 'ИИ-проверка поставлена в очередь.');
      onClose();
    } catch (err: any) {
      setErrorMsg(err?.message || 'Ошибка соединения с сервером.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/65 dark:bg-black/80 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={onClose}
    >
      <div
        className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl max-w-xl w-full max-h-[92vh] flex flex-col shadow-2xl animate-fade-in overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-4 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-start justify-between gap-3">
          <div>
            <div className="text-[11px] font-bold uppercase tracking-wider text-teal-700 dark:text-teal-300">
              Запуск проверки занятия
            </div>
            <h3 className="text-base font-bold text-[var(--text-primary)] mt-0.5">{lesson.title || 'Онлайн-занятие'}</h3>
            <div className="text-xs text-[var(--text-muted)] font-mono mt-0.5">{formatLessonDate(lesson.lessonDate)}</div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-2 text-[var(--text-muted)] hover:text-[var(--text-primary)] rounded-xl hover:bg-[var(--bg-hover)] cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4 overflow-y-auto">
          <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3.5 space-y-1.5">
            <div className="flex items-center justify-between gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-700 dark:text-emerald-300">
                <FolderOpen className="w-4 h-4" />
                <span>{isFromDisk ? 'Источник медиа: папка Яндекс.Диска' : 'Источник медиа: Контур.Толк'}</span>
              </span>
              {lesson.hasTranscript && (
                <span className="text-[11px] text-teal-700 dark:text-teal-300 font-medium">Транскрипт найден</span>
              )}
            </div>
            {sourceUrl && (
              <a
                href={sourceUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="text-xs font-mono text-teal-700 dark:text-teal-300 hover:underline inline-flex items-center gap-1 break-all"
              >
                <span>{sourceUrl}</span>
                <ExternalLink className="w-3 h-3 shrink-0" />
              </a>
            )}
          </div>

          {errorMsg && (
            <div className="p-3 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-xl text-xs text-rose-800 dark:text-rose-300 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600 dark:text-rose-400" />
              <span>{errorMsg}</span>
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">Преподаватель *</label>
              <select
                value={selectedTeacher}
                onChange={(e) => {
                  const val = e.target.value;
                  setSelectedTeacher(val);
                  if (val !== '__new__') {
                    setNewTeacherName('');
                  }
                }}
                required
                className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
              >
                <option value="" disabled>
                  Выберите преподавателя...
                </option>
                {teachers.map((t) => (
                  <option key={t.id} value={t.fullName}>
                    {t.fullName}
                  </option>
                ))}
                <option value="__new__">+ Ввести нового преподавателя...</option>
              </select>
            </div>

            {selectedTeacher === '__new__' && (
              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">ФИО преподавателя *</label>
                <input
                  type="text"
                  value={newTeacherName}
                  onChange={(e) => setNewTeacherName(e.target.value)}
                  placeholder="Иван Петров"
                  required
                  className="w-full bg-[var(--bg-inset)] border border-emerald-500/50 rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">Группа / параллель *</label>
              {teacherGroups.length > 0 ? (
                <select
                  value={selectedGroup}
                  onChange={(e) => setSelectedGroup(e.target.value)}
                  className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                >
                  {teacherGroups.map((g) => (
                    <option key={g.id} value={g.groupName}>
                      {g.groupName}
                    </option>
                  ))}
                  <option value="__new__">+ Другая группа...</option>
                </select>
              ) : (
                <input
                  type="text"
                  value={newGroupName}
                  onChange={(e) => {
                    setSelectedGroup('__new__');
                    setNewGroupName(e.target.value);
                  }}
                  placeholder="Например: 10 класс Всеросс"
                  required
                  className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              )}
            </div>

            {teacherGroups.length > 0 && selectedGroup === '__new__' && (
              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">Название группы *</label>
                <input
                  type="text"
                  value={newGroupName}
                  onChange={(e) => setNewGroupName(e.target.value)}
                  placeholder="Например: 11 класс Сборная"
                  required
                  className="w-full bg-[var(--bg-inset)] border border-emerald-500/50 rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              </div>
            )}

            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">Предмет / дисциплина *</label>
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Олимпиадная математика"
                required
                className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
              />
            </div>

            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                Особенности формата (необязательно)
              </label>
              <textarea
                rows={2}
                value={additionalInfo}
                onChange={(e) => setAdditionalInfo(e.target.value)}
                placeholder="Например: Индивидуальная консультация, без презентации..."
                className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
              />
            </div>
          </div>

          <div className="pt-2 flex items-center justify-end gap-3 border-t border-[var(--border-subtle)]">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] rounded-xl text-xs font-semibold cursor-pointer"
            >
              Отмена
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="px-5 py-2.5 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer"
            >
              {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4 fill-white" />}
              <span>Запустить ИИ-проверку</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
