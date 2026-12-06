import React, { useState, useEffect } from 'react';
import {
  Shield,
  Lock,
  Save,
  RotateCcw,
  History,
  FileCode,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Copy,
  Check,
  Sliders,
} from 'lucide-react';
import { getAuditActionStyle } from '../utils/auditStyles';

interface AuditLog {
  id: number;
  timestamp: string;
  actorEmail: string;
  actorRole?: string;
  action: string;
  target?: string;
  ipAddress?: string | null;
  details?: string | null;
}

export interface ReportDisplaySettings {
  displayMode: 'five_point' | 'penalty' | 'status_only';
  naBadgeText: string;
  naDescription: string;
}

interface PromptData {
  active: string;
  base: string;
  factory: string;
  audit_logs: AuditLog[];
  reportSettings?: ReportDisplaySettings;
}

interface PromptEditorProps {
  token?: string;
  userEmail?: string;
  isSeniorCurator?: boolean;
  onConfigUpdated?: () => void;
}

export const PromptEditor: React.FC<PromptEditorProps> = ({
  token: propToken,
  userEmail: propEmail,
  isSeniorCurator = false,
  onConfigUpdated,
}) => {
  const sessionToken = propToken || sessionStorage.getItem('prompt_session_token') || '';
  const sessionUser = propEmail || sessionStorage.getItem('prompt_session_user') || '';

  const [promptData, setPromptData] = useState<PromptData | null>(null);
  const [activePromptText, setActivePromptText] = useState<string>('');
  const [basePromptText, setBasePromptText] = useState<string>('');
  const [reportSettings, setReportSettings] = useState<ReportDisplaySettings>({
    displayMode: 'five_point',
    naBadgeText: 'Н/П',
    naDescription: 'Критерий не применим к формату данного занятия — исключён из максимального и набранного балла.',
  });
  const [isLoadingData, setIsLoadingData] = useState<boolean>(false);
  const [loadError, setLoadError] = useState<string>('');
  const [activeSubTab, setActiveSubTab] = useState<'editor' | 'report_format' | 'base' | 'factory' | 'audit'>('editor');

  const [modalAction, setModalAction] = useState<string | null>(null);
  const [modalCode, setModalCode] = useState<string>('');
  const [isRequestingSaveCode, setIsRequestingSaveCode] = useState<boolean>(false);
  const [isConfirmingSave, setIsConfirmingSave] = useState<boolean>(false);
  const [modalError, setModalError] = useState<string>('');
  const [toastMessage, setToastMessage] = useState<string>('');
  const [copiedKey, setCopiedKey] = useState<string>('');

  const showToast = (msg: string) => {
    setToastMessage(msg);
    setTimeout(() => setToastMessage(''), 4500);
  };

  const handleCopy = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(''), 2000);
  };

  const loadPromptData = async () => {
    if (!sessionToken || !isSeniorCurator) return;
    setIsLoadingData(true);
    setLoadError('');

    try {
      const res = await fetch('/api/prompt/data', {
        headers: {
          Authorization: `Bearer ${sessionToken}`,
        },
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setLoadError(data.message || 'Ошибка загрузки системного промпта.');
        return;
      }
      setPromptData(data);
      setActivePromptText(data.active || '');
      setBasePromptText(data.base || '');
      if (data.reportSettings) {
        setReportSettings(data.reportSettings);
      }
    } catch (err: any) {
      setLoadError(err.message || 'Сбой подключения к серверу.');
    } finally {
      setIsLoadingData(false);
    }
  };

  useEffect(() => {
    if (sessionToken && isSeniorCurator) {
      loadPromptData();
    }
  }, [sessionToken, isSeniorCurator]);

  const handleOpenActionModal = async (action: string) => {
    setModalAction(action);
    setModalCode('');
    setModalError('');
    setIsRequestingSaveCode(true);

    try {
      const res = await fetch('/api/prompt/request-save-code', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${sessionToken}`,
        },
        body: JSON.stringify({
          action,
          prompt_text: action === 'save_active' ? activePromptText : action === 'save_base' ? basePromptText : undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setModalError(data.message || 'Не удалось отправить код подтверждения на ваш email.');
        return;
      }
    } catch (err: any) {
      setModalError(err.message || 'Ошибка связи с сервером.');
    } finally {
      setIsRequestingSaveCode(false);
    }
  };

  const handleConfirmSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!modalCode.trim()) {
      setModalError('Введите 6-значный код подтверждения.');
      return;
    }

    setIsConfirmingSave(true);
    setModalError('');

    try {
      const promptToSave =
        modalAction === 'save_active'
          ? activePromptText
          : modalAction === 'save_base'
          ? basePromptText
          : undefined;

      const res = await fetch('/api/prompt/confirm-save', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${sessionToken}`,
        },
        body: JSON.stringify({
          code: modalCode.trim(),
          action: modalAction,
          prompt_text: promptToSave,
          reportSettings:
            modalAction === 'save_report_settings' || modalAction === 'save_active'
              ? reportSettings
              : undefined,
        }),
      });

      const data = await res.json();
      if (!res.ok || !data.success) {
        setModalError(data.message || 'Ошибка подтверждения сохранения.');
        return;
      }

      showToast(data.message || 'Изменения успешно зафиксированы в БД!');
      setModalAction(null);
      setModalCode('');
      await loadPromptData();
      if (onConfigUpdated) onConfigUpdated();
    } catch (err: any) {
      setModalError(err.message || 'Сбой подключения к серверу.');
    } finally {
      setIsConfirmingSave(false);
    }
  };

  if (!isSeniorCurator) {
    return (
      <div className="bg-[var(--bg-surface)] border border-amber-400/50 dark:border-amber-500/30 rounded-3xl p-8 text-center space-y-4 max-w-2xl mx-auto shadow-lg">
        <div className="w-16 h-16 rounded-2xl bg-amber-100 dark:bg-amber-500/15 border border-amber-300 dark:border-amber-500/30 flex items-center justify-center mx-auto text-amber-700 dark:text-amber-300">
          <Shield className="w-8 h-8" />
        </div>
        <h2 className="text-xl font-bold text-[var(--text-primary)]">Доступ ограничен: только для старших кураторов</h2>
        <p className="text-sm text-[var(--text-secondary)] leading-relaxed">
          Настройка правил проверки и критериев доступна только старшим кураторам и руководителям.
        </p>
        <div className="pt-2">
          <span className="text-xs text-amber-800 dark:text-amber-300 font-mono bg-amber-50 dark:bg-amber-500/10 px-3 py-1.5 rounded-xl border border-amber-300 dark:border-amber-500/20">
            Текущая роль: Обычный куратор
          </span>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {toastMessage && (
        <div className="fixed bottom-6 right-6 z-50 bg-emerald-600 text-white px-5 py-3 rounded-2xl shadow-2xl flex items-center gap-3 border border-emerald-400/30 animate-fade-in text-sm font-semibold">
          <CheckCircle2 className="w-5 h-5 text-white" />
          <span>{toastMessage}</span>
        </div>
      )}

      {/* Верхний баннер */}
      <div className="bg-[var(--bg-surface)] border border-amber-300/70 dark:border-amber-500/30 rounded-3xl p-6 shadow-sm flex flex-col md:flex-row items-center justify-between gap-6">
        <div className="space-y-1.5 text-center md:text-left">
          <div className="flex items-center gap-2 justify-center md:justify-start">
            <span className="bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30 text-[10px] font-extrabold uppercase px-2.5 py-0.5 rounded-lg tracking-wider inline-flex items-center gap-1.5">
              <Shield className="w-3 h-3" />
              Только для старших кураторов
            </span>
          </div>
          <h2 className="text-xl font-black text-[var(--text-primary)]">
            Правила и инструкция проверки занятий
          </h2>
          <p className="text-xs text-[var(--text-secondary)] max-w-2xl">
            Изменения применяются ко всем новым проверкам записей КТалк. Для сохранения нужен код подтверждения на почту.
          </p>
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <button
            type="button"
            onClick={loadPromptData}
            disabled={isLoadingData}
            className="p-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] hover:border-amber-400 text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs transition-colors cursor-pointer"
            title="Обновить данные с сервера"
          >
            <RefreshCw className={`w-4 h-4 ${isLoadingData ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {loadError && (
        <div className="p-4 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-2xl text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{loadError}</span>
        </div>
      )}

      {/* Вкладки редактора */}
      <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 space-y-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveSubTab('editor')}
              title="Текущая инструкция, по которой проверяются все новые лекции"
              className={`px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer border ${
                activeSubTab === 'editor'
                  ? 'bg-[#FF5252] border-[#FF5252] text-white shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <FileCode className="w-3.5 h-3.5" />
              Рабочая инструкция
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('report_format')}
              title="Переключение отображения баллов в карточке (5-балльная, штрафная или статус) и настройка метки Н/П"
              className={`px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer border ${
                activeSubTab === 'report_format'
                  ? 'bg-teal-600 border-teal-600 text-white shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <Sliders className="w-3.5 h-3.5" />
              Формат отчёта и Н/П
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('base')}
              title="Ваш сохранённый эталон (точка возврата) для быстрого отката"
              className={`px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer border ${
                activeSubTab === 'base'
                  ? 'bg-slate-700 border-slate-700 text-white shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <Shield className="w-3.5 h-3.5" />
              Базовый вариант
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('factory')}
              title="Исходный шаблон правил по умолчанию (только просмотр)"
              className={`px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer border ${
                activeSubTab === 'factory'
                  ? 'bg-slate-700 border-slate-700 text-white shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <RotateCcw className="w-3.5 h-3.5" />
              По умолчанию
            </button>
            <button
              type="button"
              onClick={() => setActiveSubTab('audit')}
              title="Журнал всех сохранений и сбросов правил"
              className={`px-4 py-2 rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer border ${
                activeSubTab === 'audit'
                  ? 'bg-amber-500 border-amber-500 text-slate-950 shadow-sm'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]'
              }`}
            >
              <History className="w-3.5 h-3.5" />
              История изменений
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeSubTab === 'editor' && (
              <>
                <button
                  type="button"
                  onClick={() => handleOpenActionModal('reset_to_base')}
                  title="Заменить рабочую инструкцию на ваш сохранённый «Базовый вариант»"
                  className="px-3 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Сбросить к базовой</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleOpenActionModal('reset_to_factory')}
                  title="Вернуть рабочую инструкцию к исходному шаблону «По умолчанию»"
                  className="px-3 py-2 bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-900/50 border border-rose-300 dark:border-rose-500/30 text-rose-700 dark:text-rose-200 rounded-xl text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Сброс по умолчанию</span>
                </button>
                <button
                  type="button"
                  onClick={() => handleOpenActionModal('save_active')}
                  title="Сохранить текст и применять его для всех новых проверок (нужен код на почту)"
                  className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold transition-all flex items-center gap-2 shadow-sm cursor-pointer"
                >
                  <Save className="w-3.5 h-3.5" />
                  <span>Сохранить инструкцию (2FA)</span>
                </button>
              </>
            )}
            {activeSubTab === 'report_format' && (
              <button
                type="button"
                onClick={() => handleOpenActionModal('save_report_settings')}
                title="Применить выбранный формат отображения баллов и подпись Н/П ко всем карточкам"
                className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold transition-all flex items-center gap-2 shadow-sm cursor-pointer"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Сохранить формат отчёта (2FA)</span>
              </button>
            )}
            {activeSubTab === 'base' && (
              <button
                type="button"
                onClick={() => handleOpenActionModal('save_base')}
                title="Зафиксировать этот текст как резервный «Базовый вариант» без изменения текущей рабочей инструкции"
                className="px-4 py-2 bg-amber-600 hover:bg-amber-500 text-white rounded-xl text-xs font-bold transition-all flex items-center gap-2 cursor-pointer"
              >
                <Save className="w-3.5 h-3.5" />
                <span>Сохранить как базовую (2FA)</span>
              </button>
            )}
          </div>
        </div>

        {/* Подробная текстовая расшифровка кнопок и вкладок для старшего куратора */}
        <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl p-4 space-y-2.5">
          <div className="text-xs font-bold text-[var(--text-primary)]">
            Что означает каждая вкладка и кнопка:
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-x-6 gap-y-2 text-[11px] text-[var(--text-secondary)] leading-relaxed">
            <div>
              <strong className="text-[var(--text-primary)]">Рабочая инструкция</strong> — активный текст правил, по которому прямо сейчас проверяются все новые лекции.
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Сохранить инструкцию (2FA)</strong> — сохраняет отредактированный текст рабочей инструкции (требует код подтверждения на почту).
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Формат отчёта и Н/П</strong> — переключает отображение баллов в карточке (5-балльная, штрафы или статус) и текст метки для неприменимых пунктов без изменения итогового % урока.
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Сохранить формат отчёта (2FA)</strong> — применяет выбранный вид карточек и подпись Н/П ко всем отчётам (с подтверждением по коду).
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Базовый вариант / Сохранить как базовую (2FA)</strong> — ваша собственная резервная версия инструкции («точка отката»), на рабочие проверки не влияет до нажатия сброса.
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">Сбросить к базовой</strong> — заменяет текущую рабочую инструкцию на ваш сохранённый «Базовый вариант» (с подтверждением по 2FA).
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">По умолчанию / Сброс по умолчанию</strong> — исходный стандартный шаблон системы; кнопка сброса возвращает рабочую инструкцию к нему.
            </div>
            <div>
              <strong className="text-[var(--text-primary)]">История изменений</strong> — журнал того, кто и когда сохранял или сбрасывал правила и критерии проверки.
            </div>
          </div>
        </div>

        {/* Рабочий редактор */}
        {activeSubTab === 'editor' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>Инструкция, по которой оценивается каждое занятие:</span>
              <button
                type="button"
                onClick={() => handleCopy(activePromptText, 'active')}
                className="hover:text-[var(--text-primary)] flex items-center gap-1 font-mono cursor-pointer"
              >
                {copiedKey === 'active' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                <span>Скопировать весь текст</span>
              </button>
            </div>
            <textarea
              value={activePromptText}
              onChange={(e) => setActivePromptText(e.target.value)}
              rows={22}
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl p-4 text-xs font-mono text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252] transition-colors resize-y leading-relaxed"
              placeholder="Загрузка инструкции проверки..."
            />
          </div>
        )}

        {/* Формат отчётов и неприменимых критериев (Н/П) */}
        {activeSubTab === 'report_format' && (
          <div className="space-y-5">
            <div className="p-4 bg-[var(--bg-inset)] border border-teal-400/50 dark:border-teal-500/30 rounded-2xl text-xs text-[var(--text-secondary)] leading-relaxed">
              Настройте способ отображения баллов по каждому критерию в карточке проверки и обозначение неприменимых критериев (<code className="text-teal-700 dark:text-teal-300 font-mono">null</code>). Критерии со статусом <strong className="text-[var(--text-primary)]">{reportSettings.naBadgeText || 'Н/П'}</strong> автоматически исключаются из набранного и максимального балла при расчёте итога.
            </div>

            <div className="space-y-2">
              <label className="block text-xs font-bold text-[var(--text-primary)]">
                Формат отображения оценки критерия в карточке:
              </label>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                {[
                  {
                    id: 'five_point' as const,
                    title: '5-балльная шкала (X / 5)',
                    desc: 'Стандартный формат: 5 / 5 без нарушений, 3 / 5 частичное, 1 / 5 грубое.',
                  },
                  {
                    id: 'penalty' as const,
                    title: 'Штрафная шкала (-0 / -1 / -2)',
                    desc: 'Показывает снятые штрафные баллы (-0 / -1 / -2).',
                  },
                  {
                    id: 'status_only' as const,
                    title: 'Текстовый статус',
                    desc: 'Выполнено / Частично / Нарушение без числовой дроби.',
                  },
                ].map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setReportSettings((prev) => ({ ...prev, displayMode: opt.id }))}
                    className={`text-left p-4 rounded-2xl border transition-all cursor-pointer ${
                      reportSettings.displayMode === opt.id
                        ? 'bg-teal-50 dark:bg-teal-500/15 border-teal-500 text-[var(--text-primary)]'
                        : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-teal-400'
                    }`}
                  >
                    <div className="text-xs font-bold text-[var(--text-primary)]">{opt.title}</div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-relaxed">{opt.desc}</div>
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-bold text-[var(--text-primary)] mb-1.5">
                  Метка неприменимого критерия:
                </label>
                <input
                  type="text"
                  maxLength={24}
                  value={reportSettings.naBadgeText}
                  onChange={(e) => setReportSettings((prev) => ({ ...prev, naBadgeText: e.target.value }))}
                  placeholder="Н/П"
                  className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs font-mono text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              </div>

              <div className="md:col-span-2">
                <label className="block text-xs font-bold text-[var(--text-primary)] mb-1.5">
                  Пояснение для неприменимых критериев в карточке:
                </label>
                <input
                  type="text"
                  maxLength={250}
                  value={reportSettings.naDescription}
                  onChange={(e) => setReportSettings((prev) => ({ ...prev, naDescription: e.target.value }))}
                  placeholder="Критерий не применим к формату данного занятия — исключён из суммы баллов."
                  className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3.5 py-2.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                />
              </div>
            </div>
          </div>
        )}

        {/* Базовый эталон */}
        {activeSubTab === 'base' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>Зафиксированный методический эталон для быстрого восстановления:</span>
              <button
                type="button"
                onClick={() => handleCopy(basePromptText, 'base')}
                className="hover:text-[var(--text-primary)] flex items-center gap-1 font-mono cursor-pointer"
              >
                {copiedKey === 'base' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                <span>Скопировать</span>
              </button>
            </div>
            <textarea
              value={basePromptText}
              onChange={(e) => setBasePromptText(e.target.value)}
              rows={22}
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl p-4 text-xs font-mono text-[var(--text-primary)] focus:outline-none focus:border-amber-500 transition-colors resize-y leading-relaxed"
            />
          </div>
        )}

        {/* По умолчанию */}
        {activeSubTab === 'factory' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between text-xs text-[var(--text-secondary)]">
              <span>Исходный шаблон инструкции проверки по умолчанию:</span>
              <button
                type="button"
                onClick={() => handleCopy(promptData?.factory || '', 'factory')}
                className="hover:text-[var(--text-primary)] flex items-center gap-1 font-mono cursor-pointer"
              >
                {copiedKey === 'factory' ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                <span>Скопировать</span>
              </button>
            </div>
            <textarea
              value={promptData?.factory || 'Исходный шаблон инструкции загружается автоматически'}
              readOnly
              rows={22}
              className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl p-4 text-xs font-mono text-[var(--text-muted)] focus:outline-none resize-y leading-relaxed"
            />
          </div>
        )}

        {/* История изменений правил */}
        {activeSubTab === 'audit' && (
          <div className="space-y-3">
            <div className="text-xs text-[var(--text-secondary)]">
              Последние изменения правил проверки и списка критериев:
            </div>
            <div className="overflow-x-auto border border-[var(--border-subtle)] rounded-2xl">
              <table className="w-full text-left text-xs">
                <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] uppercase text-[10px]">
                  <tr>
                    <th className="px-4 py-2.5">Время</th>
                    <th className="px-4 py-2.5">Инициатор</th>
                    <th className="px-4 py-2.5">Действие</th>
                    <th className="px-4 py-2.5">Детали</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {(promptData?.audit_logs || []).map((log) => {
                    const aStyle = getAuditActionStyle(log.action);
                    return (
                      <tr key={log.id} className="hover:bg-[var(--bg-inset)]">
                        <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                          {log.timestamp ? log.timestamp.replace('T', ' ').slice(0, 19) : '—'}
                        </td>
                        <td className="px-4 py-2.5 text-[var(--text-primary)] font-medium">{log.actorEmail}</td>
                        <td className="px-4 py-2.5 whitespace-nowrap">
                          <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-md text-[10px] font-bold border ${aStyle.badgeClass}`}>
                            <span className={`w-1.5 h-1.5 rounded-full ${aStyle.dotClass}`} />
                            <span>{aStyle.label}</span>
                          </span>
                        </td>
                        <td className="px-4 py-2.5 text-[var(--text-secondary)]">{log.details || '—'}</td>
                      </tr>
                    );
                  })}
                  {(!promptData?.audit_logs || promptData.audit_logs.length === 0) && (
                    <tr>
                      <td colSpan={4} className="px-4 py-8 text-center text-[var(--text-muted)]">
                        Записи аудита пока отсутствуют.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* Модальное окно 2FA подтверждения сохранения */}
      {modalAction && (
        <div className="fixed inset-0 z-50 bg-black/65 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-[var(--border-strong)] rounded-3xl p-6 max-w-md w-full space-y-4 shadow-2xl animate-fade-in">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-amber-100 dark:bg-amber-500/15 border border-amber-300 dark:border-amber-500/30 flex items-center justify-center text-amber-700 dark:text-amber-300 shrink-0">
                <Lock className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[var(--text-primary)]">2FA-подтверждение сохранения</h3>
                <p className="text-[11px] text-[var(--text-secondary)]">
                  Одноразовый код отправлен на вашу почту: <strong className="text-[var(--text-primary)]">{sessionUser}</strong>
                </p>
              </div>
            </div>

            {isRequestingSaveCode && (
              <div className="text-xs text-[var(--text-muted)]">Отправка кода подтверждения...</div>
            )}

            {modalError && (
              <div className="p-3 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-xl text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>{modalError}</span>
              </div>
            )}

            <form onSubmit={handleConfirmSave} className="space-y-4">
              <div>
                <label className="block text-xs text-[var(--text-secondary)] mb-1 font-medium">
                  Введите 6-значный код подтверждения:
                </label>
                <input
                  type="text"
                  maxLength={6}
                  value={modalCode}
                  onChange={(e) => setModalCode(e.target.value.replace(/\D/g, ''))}
                  placeholder="000000"
                  className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-4 py-3 text-center text-xl font-mono tracking-[0.3em] text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252]"
                  autoFocus
                />
              </div>

              <div className="flex items-center gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setModalAction(null)}
                  className="flex-1 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] rounded-xl text-xs font-semibold transition-colors cursor-pointer"
                >
                  Отмена
                </button>
                <button
                  type="submit"
                  disabled={isConfirmingSave || modalCode.length !== 6}
                  className="flex-1 py-2.5 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold transition-all shadow-sm flex items-center justify-center gap-2 cursor-pointer"
                >
                  {isConfirmingSave ? (
                    <RefreshCw className="w-4 h-4 animate-spin" />
                  ) : (
                    <Check className="w-4 h-4" />
                  )}
                  <span>Подтвердить</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
