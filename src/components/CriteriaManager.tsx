import React, { useState, useEffect } from 'react';
import {
  ShieldCheck,
  Plus,
  Trash2,
  Edit3,
  Search,
  Check,
  X,
  AlertTriangle,
  Loader2,
  Sliders,
  Layers,
  Save,
  RotateCcw,
  CheckCircle2,
  Info,
} from 'lucide-react';

export interface StandardCriterion {
  id: number;
  text: string;
  category: string;
}

export interface CriticalCriterion {
  id: number;
  title: string;
  desc: string;
}

interface CriteriaManagerProps {
  authToken: string;
  currentUserEmail: string;
  onConfigUpdated?: () => void;
}

const CATEGORY_OPTIONS = [
  'Педагогика',
  'Подготовка',
  'Структура',
  'Тайм-менеджмент',
  'Вовлеченность',
  'Эмпатия',
  'Психологический климат',
  'Дифференциация',
  'Методика',
  'Глубина',
  'Техническое качество',
  'Визуал',
  'Безопасность',
  'Другое',
];

export const CriteriaManager: React.FC<CriteriaManagerProps> = ({
  authToken,
  currentUserEmail,
  onConfigUpdated,
}) => {
  const [savedStandard, setSavedStandard] = useState<StandardCriterion[]>([]);
  const [savedCritical, setSavedCritical] = useState<CriticalCriterion[]>([]);

  const [draftStandard, setDraftStandard] = useState<StandardCriterion[]>([]);
  const [draftCritical, setDraftCritical] = useState<CriticalCriterion[]>([]);

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>('');
  const [successMsg, setSuccessMsg] = useState<string>('');

  const [activeSubTab, setActiveSubTab] = useState<'standard' | 'critical'>('standard');
  const [selectedCategory, setSelectedCategory] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const [isEditingStandard, setIsEditingStandard] = useState<boolean>(false);
  const [editingStandardId, setEditingStandardId] = useState<number | null>(null);
  const [stdCategoryInput, setStdCategoryInput] = useState<string>('Педагогика');
  const [stdCustomCategoryInput, setStdCustomCategoryInput] = useState<string>('');
  const [stdTextInput, setStdTextInput] = useState<string>('');

  const [isEditingCritical, setIsEditingCritical] = useState<boolean>(false);
  const [editingCriticalId, setEditingCriticalId] = useState<number | null>(null);
  const [critTitleInput, setCritTitleInput] = useState<string>('');
  const [critDescInput, setCritDescInput] = useState<string>('');

  const [confirmDeleteTarget, setConfirmDeleteTarget] = useState<{ type: 'standard' | 'critical'; id: number } | null>(null);

  const [showOtpModal, setShowOtpModal] = useState<boolean>(false);
  const [otpCode, setOtpCode] = useState<string>('');
  const [isRequestingOtp, setIsRequestingOtp] = useState<boolean>(false);
  const [isVerifyingOtp, setIsVerifyingOtp] = useState<boolean>(false);
  const [otpError, setOtpError] = useState<string>('');
  const [otpMessage, setOtpMessage] = useState<string>('');

  const renumberStandard = (list: StandardCriterion[]): StandardCriterion[] =>
    list.map((item, idx) => ({ ...item, id: idx + 1 }));

  const renumberCritical = (list: CriticalCriterion[]): CriticalCriterion[] =>
    list.map((item, idx) => ({ ...item, id: idx + 1 }));

  const fetchCriteriaConfig = async () => {
    setLoading(true);
    setError('');
    try {
      const res = await fetch('/api/criteria/config', {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (data.success) {
        setSavedStandard(data.standardCriteria || []);
        setSavedCritical(data.criticalCriteria || []);
        setDraftStandard(JSON.parse(JSON.stringify(data.standardCriteria || [])));
        setDraftCritical(JSON.parse(JSON.stringify(data.criticalCriteria || [])));
      } else {
        setError(data.message || 'Ошибка загрузки конфигурации критериев');
      }
    } catch {
      setError('Ошибка соединения с сервером');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchCriteriaConfig();
  }, [authToken]);

  const hasChanges =
    JSON.stringify(savedStandard) !== JSON.stringify(draftStandard) ||
    JSON.stringify(savedCritical) !== JSON.stringify(draftCritical);

  const handleResetDraft = () => {
    setDraftStandard(JSON.parse(JSON.stringify(savedStandard)));
    setDraftCritical(JSON.parse(JSON.stringify(savedCritical)));
    setIsEditingStandard(false);
    setIsEditingCritical(false);
    setError('');
    setSuccessMsg('Черновик сброшен к последней сохраненной версии в БД.');
    setTimeout(() => setSuccessMsg(''), 4000);
  };

  const handleOpenAddStandard = () => {
    setEditingStandardId(null);
    setStdCategoryInput('Педагогика');
    setStdCustomCategoryInput('');
    setStdTextInput('');
    setIsEditingStandard(true);
  };

  const handleOpenEditStandard = (item: StandardCriterion) => {
    setEditingStandardId(item.id);
    if (CATEGORY_OPTIONS.includes(item.category)) {
      setStdCategoryInput(item.category);
      setStdCustomCategoryInput('');
    } else {
      setStdCategoryInput('Другое');
      setStdCustomCategoryInput(item.category);
    }
    setStdTextInput(item.text);
    setIsEditingStandard(true);
  };

  const handleSaveStandardItem = (e: React.FormEvent) => {
    e.preventDefault();
    const finalCategory =
      stdCategoryInput === 'Другое'
        ? stdCustomCategoryInput.trim() || 'Разное'
        : stdCategoryInput;
    const finalText = stdTextInput.trim();

    if (!finalText) {
      setError('Укажите текст критерия.');
      return;
    }

    if (editingStandardId !== null) {
      setDraftStandard((prev) =>
        renumberStandard(
          prev.map((c) =>
            c.id === editingStandardId
              ? { ...c, category: finalCategory, text: finalText }
              : c
          )
        )
      );
    } else {
      setDraftStandard((prev) =>
        renumberStandard([
          ...prev,
          {
            id: prev.length + 1,
            category: finalCategory,
            text: finalText,
          },
        ])
      );
    }

    setIsEditingStandard(false);
    setError('');
  };

  const handleDeleteStandard = (id: number) => {
    setConfirmDeleteTarget({ type: 'standard', id });
  };

  const handleOpenAddCritical = () => {
    setEditingCriticalId(null);
    setCritTitleInput('');
    setCritDescInput('');
    setIsEditingCritical(true);
  };

  const handleOpenEditCritical = (item: CriticalCriterion) => {
    setEditingCriticalId(item.id);
    setCritTitleInput(item.title);
    setCritDescInput(item.desc);
    setIsEditingCritical(true);
  };

  const handleSaveCriticalItem = (e: React.FormEvent) => {
    e.preventDefault();
    const title = critTitleInput.trim();
    const desc = critDescInput.trim();

    if (!title || !desc) {
      setError('Заполните название и описание критического критерия.');
      return;
    }

    if (editingCriticalId !== null) {
      setDraftCritical((prev) =>
        renumberCritical(
          prev.map((c) =>
            c.id === editingCriticalId ? { ...c, title, desc } : c
          )
        )
      );
    } else {
      setDraftCritical((prev) =>
        renumberCritical([
          ...prev,
          {
            id: prev.length + 1,
            title,
            desc,
          },
        ])
      );
    }

    setIsEditingCritical(false);
    setError('');
  };

  const handleDeleteCritical = (id: number) => {
    setConfirmDeleteTarget({ type: 'critical', id });
  };

  const handleConfirmDeleteTarget = () => {
    if (!confirmDeleteTarget) return;
    if (confirmDeleteTarget.type === 'standard') {
      setDraftStandard((prev) =>
        renumberStandard(prev.filter((item) => item.id !== confirmDeleteTarget.id))
      );
    } else {
      setDraftCritical((prev) =>
        renumberCritical(prev.filter((item) => item.id !== confirmDeleteTarget.id))
      );
    }
    setConfirmDeleteTarget(null);
  };

  const handleStartSaveProcess = async () => {
    if (draftStandard.length === 0) {
      setError('В списке должен быть хотя бы один стандартный критерий.');
      return;
    }

    setIsRequestingOtp(true);
    setOtpError('');
    setOtpMessage('');
    setShowOtpModal(true);

    try {
      const res = await fetch('/api/criteria/request-save-code', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          standardCount: draftStandard.length,
          criticalCount: draftCritical.length,
        }),
      });

      const data = await res.json();
      if (data.success) {
        setOtpMessage(
          data.message || `Код 2FA успешно отправлен на ${currentUserEmail}`
        );
      } else {
        setOtpError(data.message || 'Ошибка отправки 2FA-кода');
      }
    } catch {
      setOtpError('Ошибка связи с сервером при запросе 2FA-кода');
    } finally {
      setIsRequestingOtp(false);
    }
  };

  const handleConfirmSaveWithOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!otpCode || otpCode.trim().length !== 6) {
      setOtpError('Введите 6-значный цифровой код подтверждения.');
      return;
    }

    setIsVerifyingOtp(true);
    setOtpError('');

    const normalizedStd = renumberStandard(draftStandard);
    const normalizedCrit = renumberCritical(draftCritical);

    try {
      const res = await fetch('/api/criteria/confirm-save', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          code: otpCode.trim(),
          standardCriteria: normalizedStd,
          criticalCriteria: normalizedCrit,
        }),
      });

      const data = await res.json();
      if (data.success) {
        const finalStd = Array.isArray(data.standardCriteria) ? data.standardCriteria : normalizedStd;
        const finalCrit = Array.isArray(data.criticalCriteria) ? data.criticalCriteria : normalizedCrit;
        setSavedStandard(JSON.parse(JSON.stringify(finalStd)));
        setSavedCritical(JSON.parse(JSON.stringify(finalCrit)));
        setDraftStandard(JSON.parse(JSON.stringify(finalStd)));
        setDraftCritical(JSON.parse(JSON.stringify(finalCrit)));
        setShowOtpModal(false);
        setOtpCode('');
        setSuccessMsg(data.message || 'Критерии успешно сохранены в БД!');
        if (onConfigUpdated) onConfigUpdated();
      } else {
        setOtpError(data.message || 'Неверный код 2FA подтверждения');
      }
    } catch {
      setOtpError('Ошибка сохранения данных на сервере');
    } finally {
      setIsVerifyingOtp(false);
    }
  };

  const allCategories = Array.from(
    new Set(draftStandard.map((c) => c.category))
  );

  const filteredStandard = draftStandard.filter((item) => {
    const matchesCategory =
      selectedCategory === 'all' || item.category === selectedCategory;
    const matchesSearch =
      !searchQuery.trim() ||
      item.text.toLowerCase().includes(searchQuery.toLowerCase()) ||
      item.category.toLowerCase().includes(searchQuery.toLowerCase());
    return matchesCategory && matchesSearch;
  });

  const filteredCritical = draftCritical.filter((item) => {
    return (
      !searchQuery.trim() ||
      item.title.toLowerCase().includes(searchQuery.toLowerCase()) ||
      item.desc.toLowerCase().includes(searchQuery.toLowerCase())
    );
  });

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-10 h-10 text-amber-500 animate-spin" />
        <p className="text-sm font-medium text-[var(--text-secondary)]">
          Загрузка конфигурации критериев из базы данных...
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Шапка раздела */}
      <div className="bg-[var(--bg-surface)] border border-amber-300/70 dark:border-amber-500/30 rounded-3xl p-6 shadow-sm space-y-6">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30 px-2.5 py-0.5 rounded-lg text-[10px] font-extrabold uppercase tracking-wider inline-flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5" /> Только для старших кураторов
              </span>
            </div>
            <h1 className="text-2xl font-black text-[var(--text-primary)] tracking-tight flex items-center gap-3">
              <Sliders className="w-6 h-6 text-[#FF5252]" />
              Управление критериями методического аудита
            </h1>
            <p className="text-xs text-[var(--text-secondary)] mt-1 max-w-2xl leading-relaxed">
              Настраивайте состав и формулировки стандартных и критических критериев. Максимальный балл (N × 5) и правила проверки пересчитываются автоматически. Сохранение требует кода 2FA.
            </p>
          </div>

          <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3 shrink-0">
            {hasChanges && (
              <button
                type="button"
                onClick={handleResetDraft}
                className="px-4 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] border border-[var(--border-subtle)] rounded-xl text-xs font-bold transition flex items-center justify-center gap-2 cursor-pointer"
              >
                <RotateCcw className="w-4 h-4" />
                Сбросить
              </button>
            )}

            <button
              type="button"
              onClick={handleStartSaveProcess}
              disabled={!hasChanges}
              className={`px-5 py-2.5 rounded-xl font-bold text-xs transition-colors flex items-center justify-center gap-2 shadow-sm ${
                hasChanges
                  ? 'bg-[#FF5252] hover:bg-[#ff3b3b] text-white cursor-pointer'
                  : 'bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-muted)] cursor-not-allowed'
              }`}
            >
              <Save className="w-4 h-4" />
              {hasChanges ? 'Сохранить изменения (2FA)' : 'Сохранено в БД'}
            </button>
          </div>
        </div>

        {/* Информационные плашки счетчиков */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 pt-5 border-t border-[var(--border-subtle)]">
          <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3.5 flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-amber-100 dark:bg-amber-500/15 flex items-center justify-center text-amber-800 dark:text-amber-300 font-bold shrink-0 font-mono">
              {draftStandard.length}
            </div>
            <div>
              <div className="text-[11px] text-[var(--text-muted)] font-medium">
                Стандартных критериев
              </div>
              <div className="text-sm font-bold text-[var(--text-primary)]">
                {draftStandard.length} пунктов
              </div>
            </div>
          </div>

          <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3.5 flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-rose-100 dark:bg-rose-500/15 flex items-center justify-center text-rose-700 dark:text-rose-300 font-bold shrink-0 font-mono">
              {draftCritical.length}
            </div>
            <div>
              <div className="text-[11px] text-[var(--text-muted)] font-medium">
                Критический контроль
              </div>
              <div className="text-sm font-bold text-[var(--text-primary)]">
                {draftCritical.length} нарушений
              </div>
            </div>
          </div>

          <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3.5 flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-emerald-100 dark:bg-emerald-500/15 flex items-center justify-center text-emerald-700 dark:text-emerald-300 font-bold shrink-0 font-mono">
              {draftStandard.length * 5}
            </div>
            <div>
              <div className="text-[11px] text-[var(--text-muted)] font-medium">
                Максимальный балл
              </div>
              <div className="text-sm font-bold text-[var(--text-primary)]">
                {draftStandard.length * 5} очков (100%)
              </div>
            </div>
          </div>

          <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-3.5 flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-teal-100 dark:bg-teal-500/15 flex items-center justify-center text-teal-800 dark:text-teal-300 font-bold shrink-0 font-mono">
              {allCategories.length}
            </div>
            <div>
              <div className="text-[11px] text-[var(--text-muted)] font-medium">
                Активных категорий
              </div>
              <div className="text-sm font-bold text-[var(--text-primary)]">
                {allCategories.length} тем
              </div>
            </div>
          </div>
        </div>
      </div>

      {error && (
        <div className="bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-300 px-5 py-4 rounded-xl text-sm flex items-center gap-3">
          <AlertTriangle className="w-5 h-5 shrink-0" />
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError('')}
            className="ml-auto hover:opacity-75 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {successMsg && (
        <div className="bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-300 dark:border-emerald-500/30 text-emerald-700 dark:text-emerald-300 px-5 py-4 rounded-xl text-sm flex items-center gap-3">
          <CheckCircle2 className="w-5 h-5 shrink-0" />
          <span>{successMsg}</span>
          <button
            type="button"
            onClick={() => setSuccessMsg('')}
            className="ml-auto hover:opacity-75 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Вкладки подраздела и Поиск */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-4">
        <div className="flex items-center gap-2 p-1.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl">
          <button
            type="button"
            onClick={() => setActiveSubTab('standard')}
            className={`px-5 py-2 rounded-lg text-xs font-bold transition flex items-center gap-2 cursor-pointer ${
              activeSubTab === 'standard'
                ? 'bg-amber-600 text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-inset)]'
            }`}
          >
            <Layers className="w-4 h-4" />
            Стандартные критерии ({draftStandard.length})
          </button>

          <button
            type="button"
            onClick={() => setActiveSubTab('critical')}
            className={`px-5 py-2 rounded-lg text-xs font-bold transition flex items-center gap-2 cursor-pointer ${
              activeSubTab === 'critical'
                ? 'bg-rose-600 text-white shadow-sm'
                : 'text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-inset)]'
            }`}
          >
            <AlertTriangle className="w-4 h-4" />
            Критический контроль ({draftCritical.length})
          </button>
        </div>

        <div className="flex items-center gap-3">
          <div className="relative flex-1 sm:w-72">
            <Search className="w-4 h-4 absolute left-3.5 top-2.5 text-[var(--text-muted)]" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Поиск по названию или тексту..."
              className="w-full pl-10 pr-4 py-2 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
            />
          </div>

          {activeSubTab === 'standard' ? (
            <button
              type="button"
              onClick={handleOpenAddStandard}
              className="px-4 py-2 bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-bold rounded-xl transition flex items-center gap-2 shrink-0 shadow-sm cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              Добавить критерий
            </button>
          ) : (
            <button
              type="button"
              onClick={handleOpenAddCritical}
              className="px-4 py-2 bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold rounded-xl transition flex items-center gap-2 shrink-0 shadow-sm cursor-pointer"
            >
              <Plus className="w-4 h-4" />
              Добавить критическое нарушение
            </button>
          )}
        </div>
      </div>

      {/* СТАНДАРТНЫЕ КРИТЕРИИ */}
      {activeSubTab === 'standard' && (
        <div className="space-y-4">
          <div className="flex items-center gap-2 overflow-x-auto pb-2 scrollbar-none">
            <button
              type="button"
              onClick={() => setSelectedCategory('all')}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition cursor-pointer border ${
                selectedCategory === 'all'
                  ? 'bg-amber-600 border-amber-600 text-white'
                  : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
              }`}
            >
              Все категории ({draftStandard.length})
            </button>
            {allCategories.map((cat) => {
              const count = draftStandard.filter((c) => c.category === cat).length;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setSelectedCategory(cat)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition cursor-pointer border ${
                    selectedCategory === cat
                      ? 'bg-amber-600 border-amber-600 text-white'
                      : 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)] hover:text-[var(--text-primary)]'
                  }`}
                >
                  {cat} ({count})
                </button>
              );
            })}
          </div>

          {isEditingStandard && (
            <form
              onSubmit={handleSaveStandardItem}
              className="bg-[var(--bg-surface)] border-2 border-amber-500/60 rounded-2xl p-6 shadow-xl space-y-4 animate-fade-in"
            >
              <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
                <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                  <Edit3 className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                  {editingStandardId !== null
                    ? `Редактирование критерия №${editingStandardId}`
                    : 'Добавление нового стандартного критерия'}
                </h3>
                <button
                  type="button"
                  onClick={() => setIsEditingStandard(false)}
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1">
                    Категория методического контроля:
                  </label>
                  <select
                    value={stdCategoryInput}
                    onChange={(e) => setStdCategoryInput(e.target.value)}
                    className="w-full px-3 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-amber-500"
                  >
                    {CATEGORY_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {opt}
                      </option>
                    ))}
                  </select>
                </div>

                {stdCategoryInput === 'Другое' && (
                  <div>
                    <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1">
                      Укажите название новой категории:
                    </label>
                    <input
                      type="text"
                      value={stdCustomCategoryInput}
                      onChange={(e) => setStdCustomCategoryInput(e.target.value)}
                      placeholder="Например: Взаимодействие с ассистентом"
                      className="w-full px-3 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-amber-500"
                    />
                  </div>
                )}
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1">
                  Текст проверяемого критерия (формулировка требования):
                </label>
                <textarea
                  rows={3}
                  value={stdTextInput}
                  onChange={(e) => setStdTextInput(e.target.value)}
                  placeholder="Введите полное и точное описание требования к преподавателю..."
                  className="w-full px-3.5 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-amber-500"
                />
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsEditingStandard(false)}
                  className="px-4 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold rounded-xl hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 bg-emerald-600 text-white text-xs font-bold rounded-xl hover:bg-emerald-500 flex items-center gap-1.5 shadow-sm cursor-pointer"
                >
                  <Check className="w-4 h-4" />
                  Применить изменения в черновик
                </button>
              </div>
            </form>
          )}

          <div className="grid grid-cols-1 gap-3">
            {filteredStandard.length === 0 ? (
              <div className="p-8 text-center bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl text-[var(--text-muted)] text-xs">
                Критерии по заданным параметрам поиска не найдены.
              </div>
            ) : (
              filteredStandard.map((item) => (
                <div
                  key={item.id}
                  className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] hover:border-amber-400/70 rounded-xl p-4 transition flex items-start justify-between gap-4 group shadow-sm"
                >
                  <div className="flex items-start gap-3.5">
                    <span className="w-7 h-7 rounded-lg bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold font-mono flex items-center justify-center shrink-0 mt-0.5">
                      #{item.id}
                    </span>
                    <div className="space-y-1">
                      <div className="flex items-center gap-2">
                        <span className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-[10px] font-bold px-2.5 py-0.5 rounded-md">
                          {item.category}
                        </span>
                      </div>
                      <p className="text-xs text-[var(--text-primary)] leading-relaxed">
                        {item.text}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0 opacity-85 group-hover:opacity-100 transition">
                    <button
                      type="button"
                      onClick={() => handleOpenEditStandard(item)}
                      className="p-1.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] rounded-lg transition cursor-pointer"
                      title="Редактировать"
                    >
                      <Edit3 className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteStandard(item.id)}
                      className="p-1.5 bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-900/60 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-400 rounded-lg transition cursor-pointer"
                      title="Удалить"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* КРИТИЧЕСКИЙ КОНТРОЛЬ */}
      {activeSubTab === 'critical' && (
        <div className="space-y-4">
          {isEditingCritical && (
            <form
              onSubmit={handleSaveCriticalItem}
              className="bg-[var(--bg-surface)] border-2 border-rose-500/60 rounded-2xl p-6 shadow-xl space-y-4 animate-fade-in"
            >
              <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-3">
                <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400" />
                  {editingCriticalId !== null
                    ? `Редактирование критического нарушения №${editingCriticalId}`
                    : 'Добавление нового критического нарушения'}
                </h3>
                <button
                  type="button"
                  onClick={() => setIsEditingCritical(false)}
                  className="text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1">
                  Название критического инцидента:
                </label>
                <input
                  type="text"
                  value={critTitleInput}
                  onChange={(e) => setCritTitleInput(e.target.value)}
                  placeholder="Например: Использование ненормативной лексики"
                  className="w-full px-3.5 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-rose-500"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1">
                  Подробное описание и условия фиксации:
                </label>
                <textarea
                  rows={3}
                  value={critDescInput}
                  onChange={(e) => setCritDescInput(e.target.value)}
                  placeholder="Описание характера нарушения, при котором лекция признается не соответствующей стандартам..."
                  className="w-full px-3.5 py-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] focus:outline-none focus:border-rose-500"
                />
              </div>

              <div className="flex justify-end gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setIsEditingCritical(false)}
                  className="px-4 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold rounded-xl hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  className="px-5 py-2 bg-rose-600 text-white text-xs font-bold rounded-xl hover:bg-rose-500 flex items-center gap-1.5 shadow-sm cursor-pointer"
                >
                  <Check className="w-4 h-4" />
                  Применить в черновик
                </button>
              </div>
            </form>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {filteredCritical.length === 0 ? (
              <div className="col-span-full p-8 text-center bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-2xl text-[var(--text-muted)] text-xs">
                Список критических нарушений пуст или записи не найдены по поиску.
              </div>
            ) : (
              filteredCritical.map((item) => (
                <div
                  key={item.id}
                  className="bg-[var(--bg-surface)] border border-rose-300/60 dark:border-rose-500/25 hover:border-rose-400 rounded-xl p-5 transition flex flex-col justify-between gap-4 shadow-sm"
                >
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="bg-rose-100 dark:bg-rose-500/15 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-300 text-[11px] font-bold px-2.5 py-0.5 rounded-md inline-flex items-center gap-1.5">
                        <AlertTriangle className="w-3 h-3" /> Нарушение #{item.id}
                      </span>
                    </div>

                    <h4 className="text-sm font-bold text-[var(--text-primary)]">
                      {item.title}
                    </h4>

                    <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
                      {item.desc}
                    </p>
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--border-subtle)]">
                    <button
                      type="button"
                      onClick={() => handleOpenEditCritical(item)}
                      className="px-3 py-1.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-medium rounded-lg transition flex items-center gap-1 cursor-pointer"
                    >
                      <Edit3 className="w-3.5 h-3.5" /> Изменить
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteCritical(item.id)}
                      className="px-3 py-1.5 bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-900/60 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-400 text-xs font-medium rounded-lg transition flex items-center gap-1 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" /> Удалить
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}

      {/* 2FA OTP МОДАЛЬНОЕ ОКНО ПОДТВЕРЖДЕНИЯ */}
      {showOtpModal && (
        <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-[var(--border-strong)] rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-5 relative animate-fade-in">
            <button
              type="button"
              onClick={() => setShowOtpModal(false)}
              className="absolute right-4 top-4 text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              <X className="w-5 h-5" />
            </button>

            <div className="text-center space-y-2">
              <div className="w-12 h-12 rounded-full bg-amber-100 dark:bg-amber-500/20 border border-amber-300 dark:border-amber-500/40 text-amber-700 dark:text-amber-300 flex items-center justify-center mx-auto">
                <ShieldCheck className="w-6 h-6" />
              </div>

              <h3 className="text-lg font-black text-[var(--text-primary)]">
                Подтверждение 2FA сохранения
              </h3>

              <p className="text-xs text-[var(--text-secondary)]">
                Для фиксации новых критериев оценки в базе данных введите 6-значный код подтверждения, отправленный на вашу почту:
              </p>

              <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] px-3 py-1.5 rounded-lg text-xs font-mono font-bold text-[var(--text-primary)] inline-block">
                {currentUserEmail}
              </div>
            </div>

            {isRequestingOtp && (
              <div className="text-center text-xs text-[var(--text-muted)]">Запрос кода подтверждения...</div>
            )}

            {otpMessage && (
              <div className="bg-teal-50 dark:bg-teal-500/10 border border-teal-300 dark:border-teal-500/30 text-teal-800 dark:text-teal-300 px-3.5 py-2.5 rounded-xl text-xs flex items-center gap-2">
                <Info className="w-4 h-4 shrink-0" />
                <span>{otpMessage}</span>
              </div>
            )}

            {otpError && (
              <div className="bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-300 px-3.5 py-2.5 rounded-xl text-xs flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{otpError}</span>
              </div>
            )}

            <form onSubmit={handleConfirmSaveWithOtp} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-[var(--text-secondary)] mb-1.5 text-center uppercase tracking-wider">
                  Одноразовый 6-значный код 2FA:
                </label>
                <input
                  type="text"
                  maxLength={6}
                  value={otpCode}
                  onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  autoFocus
                  className="w-full text-center tracking-[0.4em] font-mono text-2xl py-3 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252]"
                />
              </div>

              <div className="flex gap-3 pt-2">
                <button
                  type="button"
                  onClick={() => setShowOtpModal(false)}
                  className="w-1/2 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold rounded-xl cursor-pointer"
                >
                  Отмена
                </button>

                <button
                  type="submit"
                  disabled={isVerifyingOtp || otpCode.length !== 6}
                  className={`w-1/2 py-2.5 rounded-xl text-xs font-bold flex items-center justify-center gap-2 transition ${
                    isVerifyingOtp || otpCode.length !== 6
                      ? 'bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-[var(--text-muted)] cursor-not-allowed'
                      : 'bg-[#FF5252] hover:bg-[#ff3b3b] text-white shadow-sm cursor-pointer'
                  }`}
                >
                  {isVerifyingOtp ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin" />
                      Проверка...
                    </>
                  ) : (
                    <>
                      <Check className="w-4 h-4" />
                      Зафиксировать
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ВНУТРИПРОГРАММНОЕ ПОДТВЕРЖДЕНИЕ УДАЛЕНИЯ КРИТЕРИЯ */}
      {confirmDeleteTarget && (
        <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-rose-400/60 dark:border-rose-500/40 rounded-2xl max-w-sm w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-rose-100 dark:bg-rose-500/15 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-400 flex items-center justify-center shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[var(--text-primary)]">Удаление критерия №{confirmDeleteTarget.id}</h3>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  Остальные критерии автоматически перенумеруются без пропусков (1..N).
                </p>
              </div>
            </div>
            <div className="flex gap-3 pt-2">
              <button
                type="button"
                onClick={() => setConfirmDeleteTarget(null)}
                className="flex-1 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold rounded-xl transition cursor-pointer"
              >
                Отмена
              </button>
              <button
                type="button"
                onClick={handleConfirmDeleteTarget}
                className="flex-1 py-2 bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold rounded-xl transition cursor-pointer"
              >
                Удалить
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
