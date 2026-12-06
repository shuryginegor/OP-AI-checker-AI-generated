import React, { useMemo, useState } from 'react';
import { AlertTriangle, FolderPlus, Loader2, Plus, X } from 'lucide-react';
import { TeacherGroupItem, TeacherItem } from '../types';

interface AddExternalLessonModalProps {
  isOpen: boolean;
  authToken: string;
  teachers: TeacherItem[];
  groups: TeacherGroupItem[];
  onClose: () => void;
  onCreated: () => Promise<void> | void;
}

export const AddExternalLessonModal: React.FC<AddExternalLessonModalProps> = ({
  isOpen,
  authToken,
  teachers,
  groups,
  onClose,
  onCreated,
}) => {
  const [yandexFolderUrl, setYandexFolderUrl] = useState('');
  const [selectedTeacher, setSelectedTeacher] = useState<string>(teachers.length === 0 ? '__new__' : '');
  const [newTeacherName, setNewTeacherName] = useState('');
  const [selectedGroup, setSelectedGroup] = useState<string>('__new__');
  const [newGroupName, setNewGroupName] = useState('');
  const [subject, setSubject] = useState('');
  const [title, setTitle] = useState('');
  const [lessonDate, setLessonDate] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const resolvedTeacher = selectedTeacher === '__new__' ? newTeacherName.trim() : selectedTeacher.trim();

  const teacherGroups = useMemo(() => {
    if (!resolvedTeacher) return [];
    const low = resolvedTeacher.toLowerCase();
    return groups.filter((g) => (g.teacherName || '').trim().toLowerCase() === low);
  }, [groups, resolvedTeacher]);

  if (!isOpen) return null;

  const handleTeacherSelect = (val: string) => {
    setSelectedTeacher(val);
    if (val !== '__new__') {
      setNewTeacherName('');
      const matchGroups = groups.filter((g) => (g.teacherName || '').trim().toLowerCase() === val.toLowerCase());
      setSelectedGroup(matchGroups.length > 0 ? matchGroups[0].groupName : '__new__');
    } else {
      setSelectedGroup('__new__');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');

    const finalTeacher = resolvedTeacher;
    const finalGroup = selectedGroup === '__new__' ? newGroupName.trim() : selectedGroup.trim();

    if (!yandexFolderUrl.trim()) {
      setErrorMsg('Укажите публичную ссылку на папку или видео на Яндекс.Диске.');
      return;
    }
    if (!finalTeacher) {
      setErrorMsg('Выберите или укажите ФИО преподавателя.');
      return;
    }
    if (!finalGroup) {
      setErrorMsg('Выберите или введите учебную группу.');
      return;
    }
    if (!subject.trim()) {
      setErrorMsg('Укажите предмет / дисциплину.');
      return;
    }

    setSubmitting(true);
    try {
      const res = await fetch('/api/lessons', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          yandexFolderUrl: yandexFolderUrl.trim(),
          teacherName: finalTeacher,
          groupName: finalGroup,
          subject: subject.trim(),
          title: title.trim(),
          lessonDate: lessonDate.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setErrorMsg(data.message || 'Не удалось добавить занятие.');
        return;
      }

      setYandexFolderUrl('');
      setNewTeacherName('');
      setNewGroupName('');
      setSubject('');
      setTitle('');
      setLessonDate('');
      await onCreated();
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
        <div className="px-6 py-4 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-[#FF5252]/15 border border-[#FF5252]/30 flex items-center justify-center text-[#FF5252]">
              <FolderPlus className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-base font-bold text-[var(--text-primary)]">Добавить занятие с Яндекс.Диска</h3>
              <p className="text-xs text-[var(--text-muted)]">Для занятий, записанных вне Контур.Толка</p>
            </div>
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
          {errorMsg && (
            <div className="p-3 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-xl text-xs text-rose-800 dark:text-rose-300 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600 dark:text-rose-400" />
              <span>{errorMsg}</span>
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
              Публичная ссылка на папку или файл Яндекс.Диска *
            </label>
            <input
              type="url"
              value={yandexFolderUrl}
              onChange={(e) => setYandexFolderUrl(e.target.value)}
              placeholder="https://disk.yandex.ru/d/... или https://disk.yandex.ru/i/..."
              required
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] font-mono placeholder-[var(--text-muted)] focus:outline-none focus:border-teal-500"
            />
            <p className="text-[11px] text-[var(--text-muted)] mt-1">
              Если в папке есть видео и текстовый транскрипт, проверка автоматически учтёт оба файла.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                Преподаватель *
              </label>
              <select
                value={selectedTeacher}
                onChange={(e) => handleTeacherSelect(e.target.value)}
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
                <option value="__new__">+ Новый преподаватель...</option>
              </select>
            </div>

            {selectedTeacher === '__new__' && (
              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                  ФИО нового преподавателя *
                </label>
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
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                Группа / параллель *
              </label>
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
                  <option value="__new__">+ Новая группа...</option>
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
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                  Название новой группы *
                </label>
                <input
                  type="text"
                  value={newGroupName}
                  onChange={(e) => setNewGroupName(e.target.value)}
                  placeholder="Например: 9 класс Олимпиада"
                  required
                  className="w-full bg-[var(--bg-inset)] border border-emerald-500/50 rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                Предмет / дисциплина *
              </label>
              <input
                type="text"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
                placeholder="Олимпиадная математика"
                required
                className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                Дата и время занятия
              </label>
              <input
                type="text"
                value={lessonDate}
                onChange={(e) => setLessonDate(e.target.value)}
                placeholder="2026-12-05 18:00 (необязательно)"
                className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] font-mono focus:outline-none focus:border-teal-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
              Название темы занятия (необязательно)
            </label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Автоматически возьмётся из папки Яндекс.Диска, если оставить пустым"
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
            />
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
              {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
              <span>Сохранить карточку</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
