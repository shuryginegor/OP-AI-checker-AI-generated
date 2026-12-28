import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Ban,
  Check,
  CheckCircle,
  CheckCircle2,
  Cpu,
  Crown,
  ExternalLink,
  Key,
  Loader2,
  Lock,
  LogOut,
  Mail,
  Monitor,
  Moon,
  Plus,
  RotateCcw,
  Search,
  ShieldCheck,
  Sun,
  Trash2,
  UserPlus,
  Users,
  Video,
  X,
} from 'lucide-react';
import { PromptEditor, ReportDisplaySettings } from './components/PromptEditor';
import { CriteriaManager } from './components/CriteriaManager';
import { AILimitsPanel } from './components/AILimitsPanel';
import { YandexDiskAdminPanel } from './components/YandexDiskAdminPanel';
import { LessonRegistryView } from './components/LessonRegistryView';
import { AnalyticsView } from './components/AnalyticsView';
import { DashboardView } from './components/DashboardView';
import { AddExternalLessonModal } from './components/AddExternalLessonModal';
import { CheckLessonModal } from './components/CheckLessonModal';
import {
  AnalyticsLineIcon,
  AuditLineIcon,
  CriteriaLineIcon,
  CriteriaManagerLineIcon,
  CuratorsLineIcon,
  DashboardLineIcon,
  DiskLineIcon,
  LimitsLineIcon,
  PromptLineIcon,
  RegistryLineIcon,
} from './components/TabLineIcons';
import {
  AnalyticsSummary,
  CuratorUser,
  KtalkSyncStatusInfo,
  LectureTask,
  LessonCardItem,
  TeacherGroupItem,
  TeacherItem,
} from './types';
import {
  AuditActionCategory,
  getAuditActionStyle,
  getCuratorStatusBadgeStyle,
  getRoleBadgeStyle,
} from './utils/auditStyles';

export type ThemePreference = 'system' | 'light' | 'dark';

function OlympLogo({ className = 'w-8 h-8' }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 100 100" fill="none" xmlns="http://www.w3.org/2000/svg">
      <defs>
        <pattern id="purple_stripes_app" width="10" height="10" patternTransform="rotate(45)" patternUnits="userSpaceOnUse">
          <line x1="0" y1="0" x2="0" y2="10" stroke="#6C5CE7" strokeWidth="4.8" />
          <line x1="5" y1="0" x2="5" y2="10" stroke="#1E293B" strokeWidth="5.2" />
        </pattern>
        <linearGradient id="olymp_grad_bg_app" x1="0" y1="0" x2="100" y2="100" gradientUnits="userSpaceOnUse">
          <stop stopColor="#1E293B" />
          <stop offset="1" stopColor="#0F172A" />
        </linearGradient>
      </defs>
      <rect width="100" height="100" rx="22" fill="url(#olymp_grad_bg_app)" stroke="#475569" strokeWidth="1.5" />
      <rect x="16" y="16" width="30" height="30" rx="3" fill="url(#purple_stripes_app)" />
      <path
        d="M 69,16.5 L 82,24 L 82,39 L 69,46.5 L 56,39 L 56,24 Z"
        stroke="#FF5549"
        strokeWidth="5.5"
        strokeLinejoin="round"
        fill="none"
      />
      <g fill="#1FB896">
        <path d="M 16,54 A 15,15 0 0,1 16,84 Z" />
        <path d="M 46,54 A 15,15 0 0,0 46,84 Z" />
      </g>
      <g fill="#38BDF8">
        <rect x="60" y="60" width="16" height="16" rx="1" />
        <rect x="54" y="54" width="6" height="6" rx="0.5" />
        <rect x="76" y="54" width="6" height="6" rx="0.5" />
        <rect x="54" y="76" width="6" height="6" rx="0.5" />
        <rect x="76" y="76" width="6" height="6" rx="0.5" />
      </g>
    </svg>
  );
}

function OlympHeaderLogo() {
  return (
    <div className="flex items-center gap-3">
      <OlympLogo className="w-9 h-9 shadow-md shadow-black/20 shrink-0" />
      <div className="flex flex-col">
        <span className="text-[13px] font-extrabold uppercase tracking-[0.1em] text-[var(--text-primary)] leading-none">
          Олимпиадные<span className="text-[#FF5252] ml-1">Практики</span>
        </span>
        <span className="text-[11px] text-[var(--text-muted)] font-medium mt-0.5">
          Реестр занятий · Яндекс.Диск · Контроль качества
        </span>
      </div>
    </div>
  );
}

function ThemeSwitcher({
  value,
  onChange,
}: {
  value: ThemePreference;
  onChange: (next: ThemePreference) => void;
}) {
  const options: Array<{ id: ThemePreference; label: string; title: string; icon: React.ReactNode }> = [
    { id: 'system', label: 'Авто', title: 'Тема как в операционной системе', icon: <Monitor className="w-3.5 h-3.5" /> },
    { id: 'light', label: 'Светлая', title: 'Включить светлую тему', icon: <Sun className="w-3.5 h-3.5" /> },
    { id: 'dark', label: 'Тёмная', title: 'Включить тёмную тему', icon: <Moon className="w-3.5 h-3.5" /> },
  ];

  return (
    <div
      data-testid="theme-switcher"
      role="group"
      aria-label="Переключатель темы оформления"
      className="inline-flex items-center bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl p-0.5 gap-0.5"
    >
      {options.map((opt) => {
        const active = value === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            data-testid={`theme-btn-${opt.id}`}
            aria-pressed={active}
            title={opt.title}
            onClick={() => onChange(opt.id)}
            className={`px-2.5 py-1.5 rounded-lg text-[11px] font-semibold inline-flex items-center gap-1 transition-colors cursor-pointer whitespace-nowrap ${
              active
                ? 'bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-sm border border-[var(--border-subtle)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-primary)] border border-transparent'
            }`}
          >
            {opt.icon}
            <span className="hidden sm:inline">{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}

const STANDARD_CRITERIA = [
  { id: 1, text: 'Преподаватель уверенно ведёт разбор, не решает задания впервые и не путается в обозначениях.', category: 'Педагогика' },
  { id: 2, text: 'Презентация, доска, задачи, ссылки и дополнительные материалы подготовлены и быстро доступны.', category: 'Подготовка' },
  { id: 3, text: 'В начале ученикам понятно, чему посвящено занятие.', category: 'Структура' },
  { id: 4, text: 'Смена тем и заданий мотивирована; занятие не выглядит набором несвязанных эпизодов.', category: 'Структура' },
  { id: 5, text: 'Нет чрезмерно длинного вступления, затянутого разбора одной задачи или спешки в конце.', category: 'Тайм-менеджмент' },
  { id: 6, text: 'Ученики отвечают, предлагают идеи, решают или комментируют ход рассуждения.', category: 'Вовлеченность' },
  { id: 7, text: 'Преподаватель не работает исключительно с одним-двумя наиболее активными учениками.', category: 'Вовлеченность' },
  { id: 8, text: 'Преподаватель замечает, когда часть группы не успевает или не понимает.', category: 'Эмпатия' },
  { id: 9, text: 'Ошибочные версии не высмеиваются и используются для содержательного разбора.', category: 'Психологический климат' },
  { id: 10, text: 'Нет грубости, раздражения, излишнего давления или неуместной фамильярности.', category: 'Психологический климат' },
  { id: 11, text: 'Слабые ученики не выпадают из работы, а сильные получают содержательную нагрузку.', category: 'Дифференциация' },
  { id: 12, text: 'Нет длительной лекции без применения и бесконечного решения без обобщения.', category: 'Методика' },
  { id: 13, text: 'Материал не сводится к поверхностному перечислению правил.', category: 'Глубина' },
  { id: 14, text: 'Занятие начинается без необоснованной задержки.', category: 'Тайм-менеджмент' },
  { id: 15, text: 'Преподаватель не завершает существенно раньше и не превышает время без необходимости.', category: 'Тайм-менеджмент' },
  { id: 16, text: 'Речь разборчива, постоянные помехи и эхо отсутствуют.', category: 'Техническое качество' },
  { id: 17, text: 'Показывается нужное окно; нет длительного поиска файлов и вкладок.', category: 'Техническое качество' },
  { id: 18, text: 'Текст достаточно крупный, обозначения видны, оформление не перегружено.', category: 'Визуал' },
  { id: 19, text: 'Сбои решаются спокойно и не занимают значительную часть занятия.', category: 'Техническое качество' },
  { id: 20, text: 'Уведомления, личная переписка и лишние вкладки не демонстрируются.', category: 'Безопасность' },
  { id: 21, text: 'Не раскрываются персональные данные и не обсуждаются неуместные темы.', category: 'Безопасность' },
];

const CRITICAL_CRITERIA = [
  { id: 1, title: 'Фактическая или методическая ошибка', desc: 'Серьезная ошибка в теории или решении, оставшаяся без исправления.' },
  { id: 2, title: 'Некорректное общение', desc: 'Грубое, унизительное или дискриминирующее общение с учеником.' },
  { id: 3, title: 'Некомпетентность в задаче', desc: 'Преподаватель не владеет решением рассматриваемой задачи и не может закончить разбор.' },
  { id: 4, title: 'Игнорирование учеников', desc: 'Систематическое игнорирование вопросов и явных признаков непонимания группы.' },
  { id: 5, title: 'Срыв тайминга из-за неподготовленности', desc: 'Значительная часть занятия потрачена на организационные или технические действия.' },
  { id: 6, title: 'Утечка конфиденциальных данных', desc: 'Демонстрация персональных данных, личной переписки или приватной информации.' },
  { id: 7, title: 'Заведомо ложный материал', desc: 'Выдача заведомо неверного ответа, правила или алгоритма без исправления.' },
  { id: 8, title: 'Длительное отсутствие', desc: 'Отсутствие преподавателя или учебной работы в течение значительной части занятия.' },
];

type AppTab =
  | 'dashboard'
  | 'registry'
  | 'analytics'
  | 'ai_limits'
  | 'yandex_disk'
  | 'criteria'
  | 'prompt_editor'
  | 'criteria_manager'
  | 'curators'
  | 'audit';

export default function App() {
  // Тема оформления (по умолчанию как в системе + переключатель)
  const [themePref, setThemePref] = useState<ThemePreference>(() => {
    const stored = localStorage.getItem('olymp_theme');
    return stored === 'light' || stored === 'dark' || stored === 'system' ? stored : 'system';
  });

  useEffect(() => {
    try {
      localStorage.setItem('olymp_theme', themePref);
    } catch {}

    const mql = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
    const applyTheme = () => {
      const isDark = themePref === 'dark' || (themePref === 'system' && Boolean(mql?.matches));
      document.documentElement.classList.toggle('dark', isDark);
      document.documentElement.style.colorScheme = isDark ? 'dark' : 'light';
    };

    applyTheme();

    if (themePref === 'system' && mql) {
      const handler = () => applyTheme();
      if (typeof mql.addEventListener === 'function') {
        mql.addEventListener('change', handler);
        return () => mql.removeEventListener('change', handler);
      }
      mql.addListener(handler);
      return () => mql.removeListener(handler);
    }
  }, [themePref]);

  // Аутентификация
  const [authToken, setAuthToken] = useState<string>(() => localStorage.getItem('curator_token') || '');
  const [currentUser, setCurrentUser] = useState<CuratorUser | null>(() => {
    const raw = localStorage.getItem('curator_profile');
    if (!raw) return null;
    try {
      return JSON.parse(raw);
    } catch {
      localStorage.removeItem('curator_profile');
      return null;
    }
  });

  // Форма входа OTP
  const [loginEmail, setLoginEmail] = useState<string>('');
  const [otpCode, setOtpCode] = useState<string>('');
  const [isOtpSent, setIsOtpSent] = useState<boolean>(false);
  const [loginLoading, setLoginLoading] = useState<boolean>(false);
  const [loginError, setLoginError] = useState<string>('');
  const [loginMessage, setLoginMessage] = useState<string>('');

  // Навигация
  const [activeTab, setActiveTab] = useState<AppTab>('dashboard');

  // Реестр занятий и аналитика
  const [lessons, setLessons] = useState<LessonCardItem[]>([]);
  const [tasks, setTasks] = useState<LectureTask[]>([]);
  const [teachersDirectory, setTeachersDirectory] = useState<TeacherItem[]>([]);
  const [groupsDirectory, setGroupsDirectory] = useState<TeacherGroupItem[]>([]);
  const [subjectsList, setSubjectsList] = useState<string[]>([]);
  const [ktalkSyncStatus, setKtalkSyncStatus] = useState<KtalkSyncStatusInfo | null>(null);
  const [yandexDiskConfigured, setYandexDiskConfigured] = useState<boolean>(true);
  const [testingMode, setTestingMode] = useState<boolean>(false);
  const [queueStats, setQueueStats] = useState<{ isProcessing?: boolean; queuedCount?: number } | null>(null);
  const [analytics, setAnalytics] = useState<AnalyticsSummary | null>(null);
  const [isLoadingLessons, setIsLoadingLessons] = useState<boolean>(false);
  const [isSyncingKtalk, setIsSyncingKtalk] = useState<boolean>(false);
  const [busyLessonId, setBusyLessonId] = useState<string | null>(null);
  const [registryNotice, setRegistryNotice] = useState<string>('');

  // Фильтры реестра
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [selectedTeacherFilter, setSelectedTeacherFilter] = useState<string>('all');
  const [selectedGroupFilter, setSelectedGroupFilter] = useState<string>('all');
  const [selectedSubjectFilter, setSelectedSubjectFilter] = useState<string>('all');
  const [selectedStatusFilter, setSelectedStatusFilter] = useState<string>('all');
  const [selectedSourceFilter, setSelectedSourceFilter] = useState<string>('all');
  const [showHiddenLessons, setShowHiddenLessons] = useState<boolean>(false);

  // Модальные окна реестра и отчётов
  const [isAddExternalOpen, setIsAddExternalOpen] = useState<boolean>(false);
  const [checkModalLesson, setCheckModalLesson] = useState<LessonCardItem | null>(null);
  const [activeDetailTask, setActiveDetailTask] = useState<any | null>(null);
  const [rawJsonModalTask, setRawJsonModalTask] = useState<any | null>(null);
  const [archiveErrorModalLesson, setArchiveErrorModalLesson] = useState<LessonCardItem | null>(null);
  const [copiedErrorText, setCopiedErrorText] = useState<boolean>(false);
  const [copiedRawJson, setCopiedRawJson] = useState<boolean>(false);
  const [retryingTaskId, setRetryingTaskId] = useState<string | null>(null);

  // Управление кураторами (Senior)
  const [curatorsList, setCuratorsList] = useState<CuratorUser[]>([]);
  const [newCuratorEmail, setNewCuratorEmail] = useState<string>('');
  const [newCuratorName, setNewCuratorName] = useState<string>('');
  const [newCuratorRole, setNewCuratorRole] = useState<'curator' | 'senior_curator'>('curator');
  const [curatorActionMessage, setCuratorActionMessage] = useState<string>('');
  const [curatorActionError, setCuratorActionError] = useState<string>('');
  const [confirmDeleteCuratorEmail, setConfirmDeleteCuratorEmail] = useState<string | null>(null);

  // Аудит (Senior)
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [isLoadingAudit, setIsLoadingAudit] = useState<boolean>(false);
  const [auditSearch, setAuditSearch] = useState<string>('');
  const [auditCategoryFilter, setAuditCategoryFilter] = useState<'all' | AuditActionCategory>('all');

  // Критерии и настройки отчёта
  const [dynamicStandardCriteria, setDynamicStandardCriteria] = useState<any[]>(STANDARD_CRITERIA);
  const [dynamicCriticalCriteria, setDynamicCriticalCriteria] = useState<any[]>(CRITICAL_CRITERIA);
  const [reportSettings, setReportSettings] = useState<ReportDisplaySettings>({
    displayMode: 'five_point',
    naBadgeText: 'Н/П',
    naDescription: 'Критерий не применим к формату данного занятия — исключён из максимального и набранного балла.',
  });
  const [criteriaSearch, setCriteriaSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState<string>('all');

  const isSenior =
    currentUser?.role === 'senior_curator' ||
    currentUser?.email?.toLowerCase() === 'shurygin.egor2009@gmail.com';

  const handleLogout = useCallback(() => {
    setAuthToken('');
    setCurrentUser(null);
    localStorage.removeItem('curator_token');
    localStorage.removeItem('curator_profile');
    setIsOtpSent(false);
    setOtpCode('');
    setActiveTab('dashboard');
  }, []);

  // Проверка сессии при старте
  useEffect(() => {
    if (!authToken) return;
    fetch('/api/auth/me', { headers: { Authorization: `Bearer ${authToken}` } })
      .then((res) => res.json())
      .then((data) => {
        if (data.success && data.curator) {
          setCurrentUser(data.curator);
          localStorage.setItem('curator_profile', JSON.stringify(data.curator));
        } else {
          handleLogout();
        }
      })
      .catch(() => handleLogout());
  }, [authToken, handleLogout]);

  const fetchCriteriaConfig = useCallback(async () => {
    if (!authToken) return;
    try {
      const res = await fetch('/api/criteria/config', {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (data.success) {
        if (Array.isArray(data.standardCriteria) && data.standardCriteria.length > 0) {
          setDynamicStandardCriteria(data.standardCriteria);
        }
        if (Array.isArray(data.criticalCriteria) && data.criticalCriteria.length > 0) {
          setDynamicCriticalCriteria(data.criticalCriteria);
        }
        if (data.reportSettings) {
          setReportSettings(data.reportSettings);
        }
      }
    } catch (e) {
      console.warn('Не удалось загрузить критерии:', e);
    }
  }, [authToken]);

  const fetchRegistryAndAnalytics = useCallback(async () => {
    if (!authToken) return;
    setIsLoadingLessons(true);
    try {
      const [resLessons, resTasks, resAnalytics] = await Promise.all([
        fetch(`/api/lessons?includeHidden=${showHiddenLessons ? 'true' : 'false'}`, {
          headers: { Authorization: `Bearer ${authToken}` },
        }),
        fetch('/api/tasks', { headers: { Authorization: `Bearer ${authToken}` } }),
        fetch('/api/analytics/summary', { headers: { Authorization: `Bearer ${authToken}` } }),
      ]);
      const dataLessons = await resLessons.json();
      const dataTasks = await resTasks.json();
      const dataAnalytics = await resAnalytics.json();

      if (dataLessons.success) {
        const rawList: LessonCardItem[] = Array.isArray(dataLessons.lessons) ? dataLessons.lessons : [];
        setLessons(showHiddenLessons ? rawList.filter((l) => l.isHidden) : rawList);
        if (Array.isArray(dataLessons.teachers)) setTeachersDirectory(dataLessons.teachers);
        if (Array.isArray(dataLessons.groups)) setGroupsDirectory(dataLessons.groups);
        if (Array.isArray(dataLessons.subjects)) setSubjectsList(dataLessons.subjects);
        if (dataLessons.ktalkSyncStatus) setKtalkSyncStatus(dataLessons.ktalkSyncStatus);
        if (typeof dataLessons.yandexDiskConfigured === 'boolean') {
          setYandexDiskConfigured(dataLessons.yandexDiskConfigured);
        }
        if (typeof dataLessons.testingMode === 'boolean') {
          setTestingMode(dataLessons.testingMode);
        }
        if (dataLessons.queueStats) setQueueStats(dataLessons.queueStats);
      }
      if (dataTasks.success && Array.isArray(dataTasks.tasks)) {
        setTasks(dataTasks.tasks);
      }
      if (dataAnalytics.success) {
        setAnalytics(dataAnalytics);
      }
    } catch (e) {
      console.error('Ошибка загрузки реестра занятий:', e);
    } finally {
      setIsLoadingLessons(false);
    }
  }, [authToken, showHiddenLessons]);

  const fetchCurators = useCallback(async () => {
    if (!authToken || !isSenior) return;
    try {
      const res = await fetch('/api/curators', {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (data.success) setCuratorsList(data.curators || []);
    } catch (e) {
      console.error('Ошибка загрузки кураторов:', e);
    }
  }, [authToken, isSenior]);

  const fetchAuditLogs = useCallback(async () => {
    if (!authToken || !isSenior) return;
    setIsLoadingAudit(true);
    try {
      const res = await fetch('/api/audit-logs?limit=150', {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (data.success) setAuditLogs(data.logs || []);
    } catch (e) {
      console.error('Ошибка загрузки audit-logs:', e);
    } finally {
      setIsLoadingAudit(false);
    }
  }, [authToken, isSenior]);

  useEffect(() => {
    if (!authToken) return;
    void fetchCriteriaConfig();
    void fetchRegistryAndAnalytics();
    if (isSenior) {
      void fetchCurators();
      void fetchAuditLogs();
    }
  }, [authToken, isSenior, fetchCriteriaConfig, fetchRegistryAndAnalytics, fetchCurators, fetchAuditLogs]);

  useEffect(() => {
    if (!authToken) return;
    if (isSenior && activeTab === 'curators') void fetchCurators();
    if (isSenior && activeTab === 'audit') void fetchAuditLogs();
  }, [activeTab, authToken, isSenior, fetchCurators, fetchAuditLogs]);

  // Автообновление прогресса архивации и ИИ-проверок
  useEffect(() => {
    if (!authToken) return;
    const hasActiveWork =
      lessons.some((l) => l.cardStatus === 'ai_in_progress' || l.cardStatus === 'archiving') ||
      tasks.some((t) => ['pending', 'downloading', 'extracting', 'uploading', 'analyzing'].includes(t.status));
    const delayMs = hasActiveWork ? 4000 : 15000;
    const timer = setInterval(() => {
      void fetchRegistryAndAnalytics();
    }, delayMs);
    return () => clearInterval(timer);
  }, [authToken, lessons, tasks, fetchRegistryAndAnalytics]);

  // Авторизация
  const handleRequestCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError('');
    setLoginMessage('');
    if (!loginEmail.trim()) {
      setLoginError('Введите адрес вашей корпоративной электронной почты.');
      return;
    }
    setLoginLoading(true);
    try {
      const res = await fetch('/api/auth/request-code', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: loginEmail.trim() }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setLoginError(data.message || 'Ошибка запроса кода.');
        return;
      }
      setIsOtpSent(true);
      setOtpCode('');
      setLoginMessage(data.message || 'Код подтверждения отправлен на вашу почту.');
    } catch (err: any) {
      setLoginError(err?.message || 'Ошибка связи с сервером.');
    } finally {
      setLoginLoading(false);
    }
  };

  const handleVerifyCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginError('');
    if (!otpCode.trim()) {
      setLoginError('Введите 6-значный код из письма.');
      return;
    }
    setLoginLoading(true);
    try {
      const res = await fetch('/api/auth/verify-code', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: loginEmail.trim(), code: otpCode.trim() }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setLoginError(data.message || 'Неверный код.');
        return;
      }
      setAuthToken(data.token);
      setCurrentUser(data.curator);
      localStorage.setItem('curator_token', data.token);
      localStorage.setItem('curator_profile', JSON.stringify(data.curator));
      setIsOtpSent(false);
      setOtpCode('');
    } catch (err: any) {
      setLoginError(err?.message || 'Ошибка проверки кода.');
    } finally {
      setLoginLoading(false);
    }
  };

  // Действия над карточками реестра
  const handleManualKtalkSync = async () => {
    if (!authToken || isSyncingKtalk) return;
    setIsSyncingKtalk(true);
    setRegistryNotice('');
    try {
      const res = await fetch('/api/ktalk/sync', {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (data.syncStatus) setKtalkSyncStatus(data.syncStatus);
      if (data.success) {
        setRegistryNotice(`Синхронизировано записей: ${data.fetchedCount ?? 0}, новых: ${data.addedCount ?? 0}`);
        await fetchRegistryAndAnalytics();
      } else {
        setRegistryNotice(data.error || data.message || 'Не удалось обновить список встреч.');
      }
    } catch (e: any) {
      setRegistryNotice(e?.message || 'Ошибка соединения при синхронизации.');
    } finally {
      setIsSyncingKtalk(false);
    }
  };

  const handleRetryArchive = async (lessonId: string) => {
    if (!authToken || busyLessonId) return;
    setBusyLessonId(lessonId);
    try {
      const res = await fetch(`/api/lessons/${encodeURIComponent(lessonId)}/archive-retry`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      setRegistryNotice(data.message || 'Выгрузка на Яндекс.Диск поставлена в очередь.');
      await fetchRegistryAndAnalytics();
    } catch (e: any) {
      setRegistryNotice(e?.message || 'Ошибка при повторной выгрузке на Диск.');
    } finally {
      setBusyLessonId(null);
    }
  };

  const handleToggleHiddenLesson = async (lesson: LessonCardItem) => {
    if (!authToken || busyLessonId) return;
    setBusyLessonId(lesson.id);
    const endpoint = lesson.isHidden
      ? `/api/lessons/${encodeURIComponent(lesson.id)}/restore`
      : `/api/lessons/${encodeURIComponent(lesson.id)}/hide`;
    try {
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setRegistryNotice(data.message || (lesson.isHidden ? 'Занятие возвращено в реестр.' : 'Занятие скрыто.'));
        await fetchRegistryAndAnalytics();
      }
    } catch (e: any) {
      setRegistryNotice(e?.message || 'Не удалось изменить видимость занятия.');
    } finally {
      setBusyLessonId(null);
    }
  };

  const handleRetryTask = async (e: React.MouseEvent, taskId: string) => {
    e.stopPropagation();
    if (!authToken || retryingTaskId) return;
    setRetryingTaskId(taskId);
    setRegistryNotice('');
    try {
      const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/retry`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setRegistryNotice(data.message || 'Лекция возвращена в очередь на повторную проверку.');
        if (rawJsonModalTask?.id === taskId) setRawJsonModalTask(null);
        if (activeDetailTask?.id === taskId) setActiveDetailTask(null);
        await fetchRegistryAndAnalytics();
      } else {
        setRegistryNotice(data.message || 'Не удалось перезапустить проверку.');
      }
    } catch (err: any) {
      setRegistryNotice(err?.message || 'Ошибка соединения при перезапуске.');
    } finally {
      setRetryingTaskId(null);
    }
  };

  const handleServerExportExcel = async () => {
    try {
      const res = await fetch('/api/analytics/export-excel', {
        headers: { Authorization: `Bearer ${authToken}` },
      });
      if (!res.ok) {
        setRegistryNotice('Не удалось выгрузить Excel-отчет с сервера.');
        return;
      }
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'Olympiad_Practices_Analytics_2026.xlsx';
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Ошибка выгрузки Excel:', err);
      setRegistryNotice('Ошибка соединения при выгрузке отчета.');
    }
  };

  // Управление кураторами
  const handleAddCurator = async (e: React.FormEvent) => {
    e.preventDefault();
    setCuratorActionError('');
    setCuratorActionMessage('');
    if (!newCuratorEmail.trim()) {
      setCuratorActionError('Укажите email куратора.');
      return;
    }
    try {
      const res = await fetch('/api/curators', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({
          email: newCuratorEmail.trim(),
          fullName: newCuratorName.trim(),
          role: newCuratorRole,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setCuratorActionError(data.message || 'Ошибка добавления куратора.');
        return;
      }
      setCuratorActionMessage(data.message);
      setNewCuratorEmail('');
      setNewCuratorName('');
      await fetchCurators();
    } catch (err: any) {
      setCuratorActionError(err?.message || 'Ошибка сервера.');
    }
  };

  const handleUpdateRole = async (email: string, newRole: 'curator' | 'senior_curator') => {
    setCuratorActionError('');
    setCuratorActionMessage('');
    try {
      const res = await fetch(`/api/curators/${encodeURIComponent(email)}/role`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({ role: newRole }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setCuratorActionError(data.message || 'Ошибка изменения роли.');
        return;
      }
      setCuratorActionMessage(data.message);
      await fetchCurators();
    } catch (err: any) {
      setCuratorActionError(err?.message || 'Ошибка сети.');
    }
  };

  const handleToggleStatus = async (email: string, status: 'active' | 'blocked') => {
    setCuratorActionError('');
    setCuratorActionMessage('');
    try {
      const res = await fetch(`/api/curators/${encodeURIComponent(email)}/status`, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${authToken}`,
        },
        body: JSON.stringify({ status }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setCuratorActionError(data.message || 'Ошибка обновления статуса.');
        return;
      }
      setCuratorActionMessage(data.message);
      await fetchCurators();
    } catch (err: any) {
      setCuratorActionError(err?.message || 'Ошибка сети.');
    }
  };

  const confirmAndDeleteCurator = async () => {
    const email = confirmDeleteCuratorEmail;
    if (!email) return;
    setConfirmDeleteCuratorEmail(null);
    setCuratorActionError('');
    setCuratorActionMessage('');
    try {
      const res = await fetch(`/api/curators/${encodeURIComponent(email)}`, {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${authToken}` },
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        setCuratorActionError(data.message || 'Ошибка удаления куратора.');
        return;
      }
      setCuratorActionMessage(data.message);
      await fetchCurators();
    } catch (err: any) {
      setCuratorActionError(err?.message || 'Ошибка сети.');
    }
  };

  const categories = ['all', ...Array.from(new Set(dynamicStandardCriteria.map((c) => c.category)))];
  const filteredCriteria = dynamicStandardCriteria.filter((c) => {
    const matchesSearch =
      c.text.toLowerCase().includes(criteriaSearch.toLowerCase()) || c.id.toString().includes(criteriaSearch);
    const matchesCat = selectedCategory === 'all' || c.category === selectedCategory;
    return matchesSearch && matchesCat;
  });

  // Стили вкладок: бирюзовый (общий доступ) и янтарный (старший куратор)
  const tabButtonClass = (tabId: AppTab, scope: 'shared' | 'senior') => {
    const isActive = activeTab === tabId;
    if (scope === 'shared') {
      return isActive
        ? 'px-3.5 py-2 text-xs font-bold rounded-t-xl transition-all flex items-center gap-2 border-b-2 whitespace-nowrap shrink-0 cursor-pointer border-teal-600 dark:border-teal-400 text-teal-800 dark:text-teal-200 bg-teal-50/90 dark:bg-teal-950/35'
        : 'px-3.5 py-2 text-xs font-semibold rounded-t-xl transition-all flex items-center gap-2 border-b-2 whitespace-nowrap shrink-0 cursor-pointer border-transparent text-teal-700/85 dark:text-teal-300/85 hover:text-teal-950 dark:hover:text-teal-100 hover:bg-teal-50/60 dark:hover:bg-teal-950/20';
    }
    return isActive
      ? 'px-3.5 py-2 text-xs font-bold rounded-t-xl transition-all flex items-center gap-2 border-b-2 whitespace-nowrap shrink-0 cursor-pointer border-amber-600 dark:border-amber-400 text-amber-900 dark:text-amber-200 bg-amber-50/90 dark:bg-amber-950/35'
      : 'px-3.5 py-2 text-xs font-semibold rounded-t-xl transition-all flex items-center gap-2 border-b-2 whitespace-nowrap shrink-0 cursor-pointer border-transparent text-amber-700/85 dark:text-amber-300/85 hover:text-amber-950 dark:hover:text-amber-100 hover:bg-amber-50/60 dark:hover:bg-amber-950/20';
  };

  // ЭКРАН АВТОРИЗАЦИИ
  if (!authToken || !currentUser) {
    return (
      <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col items-center justify-center p-4 selection:bg-[#FF5252]/25 selection:text-[var(--text-primary)] relative">
        <div className="absolute top-4 right-4">
          <ThemeSwitcher value={themePref} onChange={setThemePref} />
        </div>

        <div className="w-full max-w-md bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-8 shadow-xl space-y-6">
          <div className="text-center space-y-2">
            <OlympLogo className="w-14 h-14 mx-auto shadow-lg shadow-black/20" />
            <h1 className="text-lg font-extrabold tracking-wider uppercase text-[var(--text-primary)] mt-2">
              Олимпиадные<span className="text-[#FF5252] ml-1">Практики</span>
            </h1>
            <p className="text-xs text-[var(--text-muted)]">Вход в единый портал контроля качества</p>
          </div>

          <div className="p-3 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl text-[11px] text-[var(--text-secondary)] leading-relaxed">
            <div className="flex items-center gap-1.5 font-bold text-[var(--text-primary)] mb-1">
              <Lock className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
              <span>Закрытый корпоративный доступ</span>
            </div>
            Вход осуществляется по электронной почте куратора из разрешенного белого списка через одноразовый пароль (OTP).
          </div>

          {loginError && (
            <div className="p-3.5 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-2xl text-xs text-rose-700 dark:text-rose-300 flex items-start gap-2.5">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-rose-600 dark:text-rose-400" />
              <span>{loginError}</span>
            </div>
          )}

          {loginMessage && (
            <div className="p-3.5 bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-300 dark:border-emerald-500/30 rounded-2xl text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
              <span>{loginMessage}</span>
            </div>
          )}

          {!isOtpSent ? (
            <form onSubmit={handleRequestCode} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-[var(--text-secondary)] mb-1.5">
                  Рабочий Email куратора:
                </label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-[var(--text-muted)] absolute left-3.5 top-3" />
                  <input
                    type="email"
                    value={loginEmail}
                    onChange={(e) => setLoginEmail(e.target.value)}
                    placeholder="curator@olympiadpractices.ru"
                    required
                    className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl pl-10 pr-4 py-2.5 text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-[#FF5252] transition-colors"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={loginLoading}
                className="w-full py-3 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold transition-all shadow-md shadow-[#FF5252]/25 flex items-center justify-center gap-2 cursor-pointer"
              >
                {loginLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <ArrowRight className="w-4 h-4" />}
                <span>Получить код подтверждения</span>
              </button>
            </form>
          ) : (
            <form onSubmit={handleVerifyCode} className="space-y-4">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="block text-xs font-semibold text-[var(--text-secondary)]">
                    6-значный код подтверждения:
                  </label>
                  <button
                    type="button"
                    onClick={() => setIsOtpSent(false)}
                    className="text-[10px] text-teal-700 dark:text-teal-300 hover:underline cursor-pointer font-semibold"
                  >
                    Изменить email
                  </button>
                </div>
                <div className="relative">
                  <Key className="w-4 h-4 text-[var(--text-muted)] absolute left-3.5 top-3.5" />
                  <input
                    type="text"
                    maxLength={6}
                    value={otpCode}
                    onChange={(e) => setOtpCode(e.target.value.replace(/\D/g, ''))}
                    placeholder="000000"
                    autoFocus
                    required
                    className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl pl-10 pr-4 py-2.5 text-center font-mono text-lg tracking-[0.25em] text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-[#FF5252] transition-colors"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={loginLoading || otpCode.length !== 6}
                className="w-full py-3 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold transition-all shadow-md shadow-[#FF5252]/25 flex items-center justify-center gap-2 cursor-pointer"
              >
                {loginLoading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Check className="w-4 h-4" />}
                <span>Войти в личный кабинет</span>
              </button>
            </form>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[var(--bg-canvas)] text-[var(--text-primary)] flex flex-col font-sans antialiased selection:bg-teal-500/25 selection:text-[var(--text-primary)]">
      {/* Шапка портала */}
      <header className="border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/95 backdrop-blur-md sticky top-0 z-40">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-3 flex flex-wrap items-center justify-between gap-4">
          <OlympHeaderLogo />

          <div className="flex items-center gap-2.5 flex-wrap justify-end">
            <ThemeSwitcher value={themePref} onChange={setThemePref} />

            <div className="flex items-center gap-2.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] px-3 py-1.5 rounded-xl">
              <div className="w-7 h-7 rounded-lg bg-[var(--bg-hover)] flex items-center justify-center font-bold text-xs text-[var(--text-primary)] uppercase">
                {currentUser.fullName ? currentUser.fullName[0] : currentUser.email[0]}
              </div>
              <div className="text-left hidden sm:block">
                <div className="text-xs font-bold text-[var(--text-primary)] truncate max-w-[170px]">
                  {currentUser.fullName || currentUser.email}
                </div>
                <div className="flex items-center gap-1.5">
                  {isSenior ? (
                    <span className="text-[10px] text-amber-700 dark:text-amber-300 font-extrabold flex items-center gap-1">
                      <Crown className="w-3 h-3 text-amber-600 dark:text-amber-400" />
                      Старший куратор
                    </span>
                  ) : (
                    <span className="text-[10px] text-teal-700 dark:text-teal-300 font-semibold">Куратор</span>
                  )}
                </div>
              </div>
            </div>

            <button
              onClick={handleLogout}
              className="p-2 bg-[var(--bg-inset)] hover:bg-rose-50 dark:hover:bg-rose-950/30 border border-[var(--border-subtle)] hover:border-rose-400/60 text-[var(--text-secondary)] hover:text-rose-700 dark:hover:text-rose-300 rounded-xl transition-colors cursor-pointer"
              title="Выйти из аккаунта"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Навигационная панель:
            Общие вкладки — бирюзовый (teal), Старший куратор — янтарный (amber) */}
        <nav className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex space-x-1 border-t border-[var(--border-subtle)] pt-1.5 overflow-x-auto scrollbar-none">
          <button
            onClick={() => setActiveTab('dashboard')}
            data-testid="tab-dashboard"
            data-access-scope="shared"
            title="Общий доступ: дашборд проверок"
            className={tabButtonClass('dashboard', 'shared')}
          >
            <DashboardLineIcon className="w-4 h-4 shrink-0" />
            <span>Дашборд проверок</span>
            {tasks.filter((t) => t.status === 'completed' && !t.isCorrupted).length > 0 && (
              <span className="font-mono tabular-nums text-[11px] opacity-80">
                ({tasks.filter((t) => t.status === 'completed' && !t.isCorrupted).length})
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveTab('registry')}
            data-testid="tab-registry"
            data-access-scope="shared"
            title="Общий доступ: реестр занятий"
            className={tabButtonClass('registry', 'shared')}
          >
            <RegistryLineIcon className="w-4 h-4 shrink-0" />
            <span>Реестр занятий</span>
            <span className="font-mono tabular-nums text-[11px] opacity-80">({lessons.length})</span>
          </button>

          <button
            onClick={() => setActiveTab('analytics')}
            data-access-scope="shared"
            title="Общий доступ: аналитика"
            className={tabButtonClass('analytics', 'shared')}
          >
            <AnalyticsLineIcon className="w-4 h-4 shrink-0" />
            <span>Аналитика</span>
          </button>

          {isSenior && (
            <button
              onClick={() => setActiveTab('ai_limits')}
              data-access-scope="senior"
              title="Только старший куратор: лимиты и модели"
              className={tabButtonClass('ai_limits', 'senior')}
            >
              <LimitsLineIcon className="w-4 h-4 shrink-0" />
              <span>Лимиты и модели</span>
            </button>
          )}

          {isSenior && (
            <button
              onClick={() => setActiveTab('yandex_disk')}
              data-testid="tab-yandex-disk"
              data-access-scope="senior"
              title="Только старший куратор: Яндекс.Диск"
              className={tabButtonClass('yandex_disk', 'senior')}
            >
              <DiskLineIcon className="w-4 h-4 shrink-0" />
              <span>Яндекс.Диск</span>
            </button>
          )}

          <button
            onClick={() => {
              setActiveTab('criteria');
              void fetchCriteriaConfig();
            }}
            data-access-scope="shared"
            title="Общий доступ: критерии оценки"
            className={tabButtonClass('criteria', 'shared')}
          >
            <CriteriaLineIcon className="w-4 h-4 shrink-0" />
            <span>
              Критерии оценки ({dynamicStandardCriteria.length} + {dynamicCriticalCriteria.length})
            </span>
          </button>

          {isSenior && (
            <button
              onClick={() => setActiveTab('prompt_editor')}
              data-access-scope="senior"
              title="Только старший куратор: правила проверки"
              className={tabButtonClass('prompt_editor', 'senior')}
            >
              <PromptLineIcon className="w-4 h-4 shrink-0" />
              <span>Правила проверки</span>
            </button>
          )}

          {isSenior && (
            <button
              onClick={() => {
                setActiveTab('criteria_manager');
                void fetchCriteriaConfig();
              }}
              data-access-scope="senior"
              title="Только старший куратор: управление критериями"
              className={tabButtonClass('criteria_manager', 'senior')}
            >
              <CriteriaManagerLineIcon className="w-4 h-4 shrink-0" />
              <span>Управление критериями</span>
            </button>
          )}

          {isSenior && (
            <button
              onClick={() => {
                setActiveTab('curators');
                void fetchCurators();
              }}
              data-access-scope="senior"
              title="Только старший куратор: управление кураторами"
              className={tabButtonClass('curators', 'senior')}
            >
              <CuratorsLineIcon className="w-4 h-4 shrink-0" />
              <span>Управление кураторами</span>
            </button>
          )}

          {isSenior && (
            <button
              onClick={() => {
                setActiveTab('audit');
                void fetchAuditLogs();
              }}
              data-access-scope="senior"
              title="Только старший куратор: история действий"
              className={tabButtonClass('audit', 'senior')}
            >
              <AuditLineIcon className="w-4 h-4 shrink-0" />
              <span>История действий</span>
            </button>
          )}
        </nav>
      </header>

      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {/* ВКЛАДКА 1: ДАШБОРД ПРОВЕРОК */}
        {activeTab === 'dashboard' && (
          <DashboardView
            tasks={tasks}
            lessons={lessons}
            isSenior={isSenior}
            retryingTaskId={retryingTaskId}
            onOpenReportModal={(task) => setActiveDetailTask(task)}
            onRetryTask={handleRetryTask}
            onNavigateToRegistry={(teacher) => {
              if (teacher) {
                setSelectedTeacherFilter(teacher);
              }
              setActiveTab('registry');
            }}
          />
        )}

        {/* ВКЛАДКА 2: РЕЕСТР ЗАНЯТИЙ */}
        {activeTab === 'registry' && (
          <LessonRegistryView
            lessons={lessons}
            teachers={teachersDirectory}
            groups={groupsDirectory}
            subjects={subjectsList}
            ktalkSyncStatus={ktalkSyncStatus}
            yandexDiskConfigured={yandexDiskConfigured}
            testingMode={testingMode}
            queueStats={queueStats}
            isSenior={isSenior}
            isLoading={isLoadingLessons}
            isSyncingKtalk={isSyncingKtalk}
            busyLessonId={busyLessonId}
            notice={registryNotice}
            onDismissNotice={() => setRegistryNotice('')}
            searchQuery={searchQuery}
            onSearchQueryChange={setSearchQuery}
            selectedTeacher={selectedTeacherFilter}
            onSelectedTeacherChange={setSelectedTeacherFilter}
            selectedGroup={selectedGroupFilter}
            onSelectedGroupChange={setSelectedGroupFilter}
            selectedSubject={selectedSubjectFilter}
            onSelectedSubjectChange={setSelectedSubjectFilter}
            selectedStatus={selectedStatusFilter}
            onSelectedStatusChange={setSelectedStatusFilter}
            selectedSource={selectedSourceFilter}
            onSelectedSourceChange={setSelectedSourceFilter}
            showHidden={showHiddenLessons}
            onToggleShowHidden={() => setShowHiddenLessons((prev) => !prev)}
            onResetFilters={() => {
              setSearchQuery('');
              setSelectedTeacherFilter('all');
              setSelectedGroupFilter('all');
              setSelectedSubjectFilter('all');
              setSelectedStatusFilter('all');
              setSelectedSourceFilter('all');
            }}
            onSyncKtalk={handleManualKtalkSync}
            onOpenAddExternalModal={() => setIsAddExternalOpen(true)}
            onOpenCheckModal={(les) => setCheckModalLesson(les)}
            onOpenReportModal={(t) => setActiveDetailTask(t)}
            onOpenErrorModal={(t) => setRawJsonModalTask(t)}
            onOpenArchiveErrorModal={(les) => setArchiveErrorModalLesson(les)}
            onRetryArchive={handleRetryArchive}
            onToggleHiddenLesson={handleToggleHiddenLesson}
          />
        )}

        {/* ВКЛАДКА 2: АНАЛИТИКА И ЭКСПОРТ В EXCEL */}
        {activeTab === 'analytics' && (
          <AnalyticsView
            analytics={analytics}
            onExportExcel={handleServerExportExcel}
            onDrillDownTeacher={(teacherName) => {
              setSelectedTeacherFilter(teacherName);
              setSelectedGroupFilter('all');
              setShowHiddenLessons(false);
              setActiveTab('registry');
            }}
            onDrillDownGroup={(teacherName, groupName) => {
              setSelectedTeacherFilter(teacherName);
              setSelectedGroupFilter(groupName === 'Без группы' ? 'all' : groupName);
              setShowHiddenLessons(false);
              setActiveTab('registry');
            }}
          />
        )}

        {/* ВКЛАДКА 3: ЛИМИТЫ И МОДЕЛИ (SENIOR) */}
        {activeTab === 'ai_limits' && isSenior && (
          <AILimitsPanel
            token={authToken}
            isSeniorCurator={isSenior}
            tasks={tasks}
            onSettingsSaved={fetchRegistryAndAnalytics}
          />
        )}

        {/* ВКЛАДКА 4: ЯНДЕКС.ДИСК (SENIOR) */}
        {activeTab === 'yandex_disk' && isSenior && (
          <YandexDiskAdminPanel
            token={authToken}
            isSeniorCurator={isSenior}
            onSettingsSaved={fetchRegistryAndAnalytics}
          />
        )}

        {/* ВКЛАДКА 5: КРИТЕРИИ ОЦЕНКИ (ОБЩИЙ ДОСТУП) */}
        {activeTab === 'criteria' && (
          <div className="space-y-6 animate-fade-in">
            <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 space-y-4 shadow-sm">
              <div className="flex flex-col sm:flex-row items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
                <div>
                  <h2 className="text-lg font-bold text-[var(--text-primary)] flex items-center gap-2">
                    <CriteriaLineIcon className="w-5 h-5 text-teal-600 dark:text-teal-400" />
                    <span>{dynamicStandardCriteria.length} стандартных педагогических критериев</span>
                  </h2>
                  <p className="text-xs text-[var(--text-muted)] mt-0.5">
                    Стандарт школы «Олимпиадные Практики» (Макс. балл: {dynamicStandardCriteria.length * 5})
                  </p>
                </div>

                <div className="flex items-center gap-2 w-full sm:w-auto">
                  <div className="relative flex-1 sm:flex-initial">
                    <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-2.5" />
                    <input
                      type="text"
                      value={criteriaSearch}
                      onChange={(e) => setCriteriaSearch(e.target.value)}
                      placeholder="Поиск критерия..."
                      className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl pl-9 pr-3 py-1.5 text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-teal-500"
                    />
                  </div>
                  <select
                    value={selectedCategory}
                    onChange={(e) => setSelectedCategory(e.target.value)}
                    className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-2.5 py-1.5 text-xs text-[var(--text-primary)] focus:outline-none focus:border-teal-500"
                  >
                    {categories.map((c) => (
                      <option key={c} value={c}>
                        {c === 'all' ? 'Все категории' : c}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {filteredCriteria.map((c) => (
                  <div
                    key={c.id}
                    className="p-3.5 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl flex items-start gap-3"
                  >
                    <div className="w-6 h-6 rounded-lg bg-teal-500/15 text-teal-700 dark:text-teal-300 border border-teal-500/30 flex items-center justify-center font-mono font-bold text-xs shrink-0 mt-0.5">
                      {c.id}
                    </div>
                    <div className="space-y-1">
                      <div className="text-[10px] text-[var(--text-muted)] uppercase font-bold tracking-wider">
                        {c.category}
                      </div>
                      <p className="text-xs text-[var(--text-secondary)] leading-relaxed">{c.text}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="bg-[var(--bg-surface)] border border-rose-500/35 rounded-3xl p-6 space-y-4 shadow-sm">
              <div className="border-b border-rose-500/20 pb-3">
                <h3 className="text-base font-bold text-[var(--text-primary)] flex items-center gap-2">
                  <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400" />
                  <span>{dynamicCriticalCriteria.length} критических нарушений методического контроля</span>
                </h3>
                <p className="text-xs text-rose-700 dark:text-rose-200/85 mt-0.5">
                  При выявлении хотя бы одного из этих пунктов фиксируется критический флаг в карточке проверки и отчётах с таймкодами (реальный процентный балл сохраняется без искажения)
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {dynamicCriticalCriteria.map((crit) => (
                  <div
                    key={crit.id}
                    className="p-3.5 bg-[var(--bg-inset)] border border-rose-500/30 rounded-2xl space-y-1"
                  >
                    <div className="text-xs font-bold text-rose-700 dark:text-rose-300 flex items-center gap-2">
                      <span className="w-4 h-4 rounded-full bg-rose-500/20 flex items-center justify-center font-mono text-[10px]">
                        {crit.id}
                      </span>
                      <span>{crit.title}</span>
                    </div>
                    <p className="text-[11px] text-[var(--text-secondary)] leading-relaxed pl-6">{crit.desc}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* ВКЛАДКА 6: ПРАВИЛА ПРОВЕРКИ (SENIOR) */}
        {activeTab === 'prompt_editor' && isSenior && (
          <PromptEditor
            token={authToken}
            userEmail={currentUser.email}
            isSeniorCurator={isSenior}
            onConfigUpdated={fetchCriteriaConfig}
          />
        )}

        {/* ВКЛАДКА 7: УПРАВЛЕНИЕ КРИТЕРИЯМИ (SENIOR) */}
        {activeTab === 'criteria_manager' && isSenior && (
          <CriteriaManager
            authToken={authToken}
            currentUserEmail={currentUser.email}
            onConfigUpdated={fetchCriteriaConfig}
          />
        )}

        {/* ВКЛАДКА 8: УПРАВЛЕНИЕ КУРАТОРАМИ (SENIOR) */}
        {activeTab === 'curators' && isSenior && (
          <div className="space-y-6 animate-fade-in">
            <div className="bg-[var(--bg-surface)] border border-amber-500/35 rounded-3xl p-6 shadow-sm space-y-2">
              <div className="flex items-center gap-2">
                <span className="bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/30 text-[10px] font-extrabold uppercase px-2.5 py-0.5 rounded-md tracking-wider flex items-center gap-1.5">
                  <Crown className="w-3 h-3 text-amber-600 dark:text-amber-400" />
                  Старший куратор
                </span>
                <span className="text-xs text-[var(--text-muted)]">Белый список и распределение ролей</span>
              </div>
              <h2 className="text-xl font-bold text-[var(--text-primary)] flex items-center gap-2.5">
                <CuratorsLineIcon className="w-5 h-5 text-amber-600 dark:text-amber-400" />
                <span>Управление командой кураторов и доступом к системе</span>
              </h2>
            </div>

            {curatorActionMessage && (
              <div className="p-4 bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-300 dark:border-emerald-500/30 rounded-2xl text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                <span>{curatorActionMessage}</span>
              </div>
            )}

            {curatorActionError && (
              <div className="p-4 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-2xl text-xs text-rose-700 dark:text-rose-300 flex items-center gap-2.5">
                <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400" />
                <span>{curatorActionError}</span>
              </div>
            )}

            <form
              onSubmit={handleAddCurator}
              className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 space-y-4 shadow-sm"
            >
              <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                <UserPlus className="w-4 h-4 text-[#FF5252]" />
                <span>Добавить email куратора в белый список</span>
              </h3>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block text-xs text-[var(--text-secondary)] mb-1">Email куратора:</label>
                  <input
                    type="email"
                    value={newCuratorEmail}
                    onChange={(e) => setNewCuratorEmail(e.target.value)}
                    placeholder="curator@olympiadpractices.ru"
                    required
                    className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252]"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[var(--text-secondary)] mb-1">ФИО:</label>
                  <input
                    type="text"
                    value={newCuratorName}
                    onChange={(e) => setNewCuratorName(e.target.value)}
                    placeholder="Анна Смирнова"
                    className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252]"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[var(--text-secondary)] mb-1">Начальная роль:</label>
                  <select
                    value={newCuratorRole}
                    onChange={(e) => setNewCuratorRole(e.target.value as any)}
                    className="w-full bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl px-3 py-2 text-xs text-[var(--text-primary)] focus:outline-none focus:border-[#FF5252]"
                  >
                    <option value="curator">Обычный куратор</option>
                    <option value="senior_curator">Старший куратор (полный доступ)</option>
                  </select>
                </div>
              </div>

              <div className="pt-2 flex justify-end">
                <button
                  type="submit"
                  className="px-5 py-2.5 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold transition-all shadow-md shadow-[#FF5252]/25 flex items-center gap-2 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Добавить в белый список</span>
                </button>
              </div>
            </form>

            <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl overflow-hidden shadow-sm">
              <div className="px-6 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between">
                <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
                  <Users className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                  <span>Разрешенные кураторы ({curatorsList.length})</span>
                </h3>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] uppercase text-[10px] tracking-wider border-b border-[var(--border-subtle)]">
                    <tr>
                      <th className="px-6 py-3">Email & Имя</th>
                      <th className="px-6 py-3">Текущая роль</th>
                      <th className="px-6 py-3">Статус</th>
                      <th className="px-6 py-3">Кем добавлен</th>
                      <th className="px-6 py-3 text-right">Управление</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {curatorsList.map((c) => (
                      <tr key={c.email} className="hover:bg-[var(--bg-hover)]/40 transition-colors">
                        <td className="px-6 py-4 font-mono">
                          <div className="font-bold text-[var(--text-primary)]">{c.email}</div>
                          <div className="text-[11px] text-[var(--text-muted)] font-sans">{c.fullName}</div>
                        </td>
                        <td className="px-6 py-4">
                          {c.role === 'senior_curator' ? (
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-extrabold bg-amber-100 dark:bg-amber-500/15 text-amber-900 dark:text-amber-200 border border-amber-300 dark:border-amber-500/40">
                              <Crown className="w-3 h-3 text-amber-600 dark:text-amber-400" />
                              Старший куратор
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-semibold bg-teal-100 dark:bg-teal-500/15 text-teal-900 dark:text-teal-200 border border-teal-300 dark:border-teal-500/40">
                              <span className="w-1.5 h-1.5 rounded-full bg-teal-500" />
                              Куратор
                            </span>
                          )}
                        </td>
                        <td className="px-6 py-4">
                          {(() => {
                            const stB = getCuratorStatusBadgeStyle(c.status);
                            return (
                              <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-bold border ${stB.badgeClass}`}>
                                <span className={`w-1.5 h-1.5 rounded-full ${stB.dotClass}`} />
                                <span>{stB.label}</span>
                              </span>
                            );
                          })()}
                        </td>
                        <td className="px-6 py-4 text-[var(--text-muted)] text-[11px]">{c.addedBy || 'Система'}</td>
                        <td className="px-6 py-4 text-right space-x-2 whitespace-nowrap">
                          {c.role === 'curator' ? (
                            <button
                              onClick={() => handleUpdateRole(c.email, 'senior_curator')}
                              className="px-3 py-1.5 bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-800 dark:text-amber-300 rounded-lg text-xs font-bold inline-flex items-center gap-1 cursor-pointer"
                            >
                              <Crown className="w-3 h-3" />
                              <span>Назначить старшим</span>
                            </button>
                          ) : (
                            <button
                              onClick={() => handleUpdateRole(c.email, 'curator')}
                              disabled={c.email === currentUser.email}
                              className="px-3 py-1.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] disabled:opacity-40 rounded-lg text-xs cursor-pointer"
                            >
                              Снять права старшего
                            </button>
                          )}

                          {c.email !== currentUser.email && c.email !== 'shurygin.egor2009@gmail.com' && (
                            <>
                              <button
                                onClick={() =>
                                  handleToggleStatus(c.email, c.status === 'active' ? 'blocked' : 'active')
                                }
                                className={`px-2.5 py-1.5 rounded-lg text-xs border inline-flex items-center gap-1 cursor-pointer ${
                                  c.status === 'active'
                                    ? 'bg-amber-50 dark:bg-amber-950/40 border-amber-500/35 text-amber-800 dark:text-amber-300'
                                    : 'bg-emerald-50 dark:bg-emerald-950/40 border-emerald-500/35 text-emerald-800 dark:text-emerald-300'
                                }`}
                              >
                                {c.status === 'active' ? (
                                  <>
                                    <Ban className="w-3.5 h-3.5" />
                                    <span>Блок</span>
                                  </>
                                ) : (
                                  <>
                                    <CheckCircle className="w-3.5 h-3.5" />
                                    <span>Разблок</span>
                                  </>
                                )}
                              </button>
                              <button
                                onClick={() => setConfirmDeleteCuratorEmail(c.email)}
                                className="px-2.5 py-1.5 bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-900/60 border border-rose-400/40 text-rose-700 dark:text-rose-300 rounded-lg text-xs inline-flex items-center gap-1 cursor-pointer"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                                <span>Удалить</span>
                              </button>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* ВКЛАДКА 9: ИСТОРИЯ ДЕЙСТВИЙ (SENIOR) */}
        {activeTab === 'audit' && isSenior && (
          <div className="space-y-6 animate-fade-in">
            <div className="bg-[var(--bg-surface)] border border-amber-500/35 rounded-3xl p-6 shadow-sm flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="w-11 h-11 rounded-2xl bg-[var(--bg-inset)] border border-amber-500/40 flex items-center justify-center text-amber-600 dark:text-amber-400">
                  <AuditLineIcon className="w-5 h-5" />
                </div>
                <div>
                  <h2 className="text-lg font-bold text-[var(--text-primary)]">История действий кураторов и проверок</h2>
                  <p className="text-xs text-[var(--text-muted)]">Всего событий в выборке: {auditLogs.length}</p>
                </div>
              </div>
              <button
                onClick={fetchAuditLogs}
                disabled={isLoadingAudit}
                className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-amber-700 dark:text-amber-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer"
              >
                <RotateCcw className={`w-3.5 h-3.5 ${isLoadingAudit ? 'animate-spin' : ''}`} />
                <span>Обновить</span>
              </button>
            </div>

            {/* Категории фильтрации действий */}
            <div className="flex flex-wrap items-center gap-2">
              {[
                { id: 'all' as const, label: 'Все события' },
                { id: 'error' as const, label: 'Ошибки и сбои' },
                { id: 'archive' as const, label: 'События Диска' },
                { id: 'queue' as const, label: 'Очередь' },
                { id: 'rule' as const, label: 'Правила и критерии' },
                { id: 'auth' as const, label: 'Авторизация' },
                { id: 'ai' as const, label: 'ИИ-проверки' },
                { id: 'update' as const, label: 'Справочники' },
                { id: 'skip' as const, label: 'Пропущенные' },
              ].map((chip) => {
                const active = auditCategoryFilter === chip.id;
                return (
                  <button
                    key={chip.id}
                    type="button"
                    onClick={() => setAuditCategoryFilter(chip.id)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition-colors cursor-pointer ${
                      active
                        ? 'bg-amber-100 dark:bg-amber-500/20 border-amber-400 dark:border-amber-500/50 text-amber-900 dark:text-amber-200 shadow-sm'
                        : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:border-amber-400'
                    }`}
                  >
                    {chip.label}
                  </button>
                );
              })}
            </div>

            <div className="relative">
              <Search className="w-4 h-4 absolute left-3.5 top-3 text-[var(--text-muted)]" />
              <input
                type="text"
                placeholder="Поиск по сотруднику, событию, занятию или IP..."
                value={auditSearch}
                onChange={(e) => setAuditSearch(e.target.value)}
                className="w-full pl-10 pr-4 py-2 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
              />
            </div>

            <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl overflow-hidden shadow-sm">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-[var(--text-secondary)]">
                  <thead className="bg-[var(--bg-inset)] text-[var(--text-muted)] uppercase text-[10px] font-bold tracking-wider border-b border-[var(--border-subtle)]">
                    <tr>
                      <th className="px-5 py-3">Дата и время</th>
                      <th className="px-5 py-3">Сотрудник</th>
                      <th className="px-5 py-3">Событие</th>
                      <th className="px-5 py-3">Объект</th>
                      <th className="px-5 py-3">Подробности</th>
                      <th className="px-5 py-3 text-right">IP-адрес</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {auditLogs
                      .filter((l) => {
                        const style = getAuditActionStyle(l.action);
                        if (auditCategoryFilter !== 'all' && style.category !== auditCategoryFilter) return false;
                        if (!auditSearch) return true;
                        const q = auditSearch.toLowerCase();
                        return (
                          l.actorEmail?.toLowerCase().includes(q) ||
                          l.action?.toLowerCase().includes(q) ||
                          style.label.toLowerCase().includes(q) ||
                          style.categoryLabel.toLowerCase().includes(q) ||
                          l.target?.toLowerCase().includes(q) ||
                          l.details?.toLowerCase().includes(q) ||
                          l.ipAddress?.toLowerCase().includes(q)
                        );
                      })
                      .map((log) => {
                        const actionStyle = getAuditActionStyle(log.action);
                        const roleStyle = getRoleBadgeStyle(log.actorRole);
                        return (
                          <tr key={log.id} className="hover:bg-[var(--bg-hover)]/40 transition-colors">
                            <td className="px-5 py-3 font-mono text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                              {log.timestamp ? log.timestamp.replace('T', ' ').slice(0, 19) : '—'}
                            </td>
                            <td className="px-5 py-3">
                              <div className="font-semibold text-[var(--text-primary)]">{log.actorEmail}</div>
                              <div className="mt-1">
                                <span
                                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-semibold border ${roleStyle.badgeClass}`}
                                >
                                  <span className={`w-1 h-1 rounded-full ${roleStyle.dotClass}`} />
                                  <span>{roleStyle.label}</span>
                                </span>
                              </div>
                            </td>
                            <td className="px-5 py-3 whitespace-nowrap">
                              <div className="flex flex-col gap-1 items-start">
                                <span
                                  data-testid={`audit-badge-${log.id}`}
                                  className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[10px] font-bold border ${actionStyle.badgeClass}`}
                                  title={log.action}
                                >
                                  <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${actionStyle.dotClass}`} />
                                  <span>{actionStyle.label}</span>
                                </span>
                                <span className="text-[10px] font-mono text-[var(--text-muted)] pl-2">
                                  {log.action}
                                </span>
                              </div>
                            </td>
                            <td className="px-5 py-3 whitespace-nowrap">
                              <span className="px-2 py-0.5 rounded bg-[var(--bg-inset)] border border-[var(--border-subtle)] font-mono text-xs text-[var(--text-primary)]">
                                {log.target || '—'}
                              </span>
                            </td>
                            <td className="px-5 py-3 text-xs text-[var(--text-secondary)] max-w-md leading-relaxed break-words">
                              {log.details || '—'}
                            </td>
                            <td className="px-5 py-3 text-right font-mono text-[11px] text-[var(--text-muted)] whitespace-nowrap">
                              {log.ipAddress || '127.0.0.1'}
                            </td>
                          </tr>
                        );
                      })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </main>

      {/* МОДАЛКА ДОБАВЛЕНИЯ ВНЕШНЕГО ЗАНЯТИЯ (ВНЕ КОНТУР.ТОЛКА) */}
      <AddExternalLessonModal
        isOpen={isAddExternalOpen}
        authToken={authToken}
        teachers={teachersDirectory}
        groups={groupsDirectory}
        onClose={() => setIsAddExternalOpen(false)}
        onCreated={fetchRegistryAndAnalytics}
      />

      {/* МОДАЛКА ЗАПУСКА ИИ-ПРОВЕРКИ */}
      <CheckLessonModal
        lesson={checkModalLesson}
        authToken={authToken}
        teachers={teachersDirectory}
        groups={groupsDirectory}
        onClose={() => setCheckModalLesson(null)}
        onSubmitted={async (msg) => {
          setRegistryNotice(msg);
          await fetchRegistryAndAnalytics();
        }}
      />

      {/* МОДАЛКА ДЕТАЛЬНОГО ОТЧЕТА ИИ */}
      {activeDetailTask && (
        <div data-testid="detail-report-modal" className="fixed inset-0 z-50 bg-black/65 dark:bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl max-w-3xl w-full max-h-[90vh] flex flex-col shadow-2xl animate-fade-in overflow-hidden">
            <div className="p-6 border-b border-[var(--border-subtle)] flex items-center justify-between bg-[var(--bg-inset)]">
              <div>
                <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono tabular-nums text-[var(--text-muted)]">
                  <span className="text-[#FF5252] font-bold">#{activeDetailTask.id}</span>
                  <span aria-hidden="true">·</span>
                  <span>{activeDetailTask.date}</span>
                  {(activeDetailTask.aiModel || activeDetailTask.talkMetadata?.aiModel) && (
                    <>
                      <span aria-hidden="true">·</span>
                      <span className="text-teal-700 dark:text-teal-300 font-semibold">
                        Модель: {activeDetailTask.aiModel || activeDetailTask.talkMetadata?.aiModel}
                      </span>
                    </>
                  )}
                </div>
                <h3 className="text-lg font-bold text-[var(--text-primary)] mt-1">{activeDetailTask.teacherName}</h3>
                <div className="text-xs text-[var(--text-secondary)]">
                  {activeDetailTask.subject} • {activeDetailTask.groupName}
                </div>
              </div>

              <div className="flex items-center gap-4">
                <div className="text-right">
                  <div className="text-[10px] text-[var(--text-muted)] font-medium">Оценка урока</div>
                  <div className="text-2xl font-black font-mono text-emerald-600 dark:text-emerald-400 tabular-nums">
                    {typeof activeDetailTask.totalScore === 'number' ? (
                      <>
                        {activeDetailTask.totalScore} <span className="text-xs text-[var(--text-muted)]">/ 100</span>
                      </>
                    ) : (
                      <span className="text-[var(--text-muted)]">—</span>
                    )}
                  </div>
                  {typeof activeDetailTask.earnedPoints === 'number' &&
                    typeof activeDetailTask.maxPoints === 'number' &&
                    typeof activeDetailTask.applicableCount === 'number' && (
                      <div className="text-[10px] font-mono text-[var(--text-muted)] mt-0.5 tabular-nums">
                        {activeDetailTask.earnedPoints}/{activeDetailTask.maxPoints} балл. · учтено{' '}
                        {activeDetailTask.applicableCount} из{' '}
                        {activeDetailTask.criteria?.length || activeDetailTask.applicableCount}
                      </div>
                    )}
                </div>
                <button
                  onClick={() => setActiveDetailTask(null)}
                  className="p-2 hover:bg-[var(--bg-hover)] rounded-xl text-[var(--text-muted)] hover:text-[var(--text-primary)] transition-colors cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            <div className="p-6 space-y-6 overflow-y-auto flex-1">
              {Array.isArray(activeDetailTask.criticalViolations) && activeDetailTask.criticalViolations.length > 0 ? (
                <div className="p-4 bg-rose-50 dark:bg-rose-500/15 border border-rose-300 dark:border-rose-500/50 rounded-2xl space-y-2.5">
                  <div className="flex items-center justify-between gap-2 text-rose-800 dark:text-rose-300 font-bold text-xs uppercase tracking-wider">
                    <div className="flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
                      <span>Зафиксированы критические нарушения ({activeDetailTask.criticalViolations.length})</span>
                    </div>
                  </div>
                  <ul className="space-y-2 text-xs text-rose-900 dark:text-rose-100">
                    {activeDetailTask.criticalViolations.map((cv: string, idx: number) => {
                      const cvText = typeof cv === 'string' ? cv : JSON.stringify(cv);
                      const cvTimecodes = Array.from(new Set(cvText.match(/\b(?:\d{1,2}:)?\d{2}:\d{2}\b/g) || []));
                      return (
                        <li
                          key={idx}
                          className="p-3 bg-[var(--bg-surface)] rounded-xl border border-rose-300 dark:border-rose-500/35 space-y-1.5"
                        >
                          {cvTimecodes.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              {cvTimecodes.map((tc, tcIdx) => (
                                <span
                                  key={tcIdx}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-bold bg-rose-500/15 text-rose-700 dark:text-rose-200 border border-rose-500/40"
                                >
                                  {tc}
                                </span>
                              ))}
                            </div>
                          )}
                          <div className="leading-relaxed">{cvText}</div>
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ) : typeof activeDetailTask.totalScore !== 'number' && (!activeDetailTask.criteria || activeDetailTask.criteria.length === 0) ? (
                <div className="p-3.5 bg-amber-50 dark:bg-amber-500/10 border border-amber-300 dark:border-amber-500/35 rounded-2xl flex items-start gap-2.5 text-xs text-amber-900 dark:text-amber-200">
                  <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <div className="font-bold">Подробный отчёт не сохранён</div>
                    <p className="text-[11px] leading-relaxed opacity-90">
                      Для этой записи отсутствуют оценка и разбор по критериям (она была сохранена прежней версией сервера или проверка завершилась с ошибкой). Нажмите «Отправить на перепроверку», чтобы получить полный отчёт.
                    </p>
                  </div>
                </div>
              ) : (
                <div className="p-3.5 bg-emerald-50 dark:bg-emerald-500/10 border border-emerald-300 dark:border-emerald-500/30 rounded-2xl flex items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-2.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                    <span className="font-bold text-emerald-800 dark:text-emerald-300">
                      Критический контроль пройден: критических нарушений не выявлено
                    </span>
                  </div>
                  <span className="text-[10px] font-mono font-bold bg-emerald-500/15 text-emerald-800 dark:text-emerald-300 border border-emerald-500/30 px-2.5 py-1 rounded-lg">
                    0 крит. нарушений
                  </span>
                </div>
              )}

              {isSenior &&
                (activeDetailTask.tokenUsage ||
                  typeof activeDetailTask.framesUploaded === 'number' ||
                  activeDetailTask.aiModel) && (
                  <div className="bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-2xl p-4 space-y-2.5">
                    <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2">
                      <span className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-2">
                        <Cpu className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                        <span>Расход ресурсов на проверку (видно только старшему куратору)</span>
                      </span>
                      <span className="text-[11px] font-mono text-[var(--text-secondary)]">
                        Модель: <strong className="text-[var(--text-primary)]">{activeDetailTask.aiModel || '—'}</strong>
                      </span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      <div>
                        <span className="text-[var(--text-muted)] block text-[10px]">Потрачено токенов</span>
                        <span className="font-mono tabular-nums font-bold text-teal-700 dark:text-teal-300">
                          {activeDetailTask.tokenUsage?.totalTokens
                            ? `${Number(activeDetailTask.tokenUsage.totalTokens).toLocaleString('ru-RU')} ток.`
                            : 'Без учёта токенов'}
                        </span>
                      </div>
                      <div>
                        <span className="text-[var(--text-muted)] block text-[10px]">Кадры экрана</span>
                        <span className="font-mono tabular-nums font-bold text-[var(--text-primary)]">
                          {typeof activeDetailTask.framesUploaded === 'number'
                            ? `${activeDetailTask.framesUploaded}${
                                typeof activeDetailTask.framesPlanned === 'number'
                                  ? ` из ${activeDetailTask.framesPlanned}`
                                  : ''
                              } кадр.`
                            : '—'}
                        </span>
                      </div>
                      <div>
                        <span className="text-[var(--text-muted)] block text-[10px]">Речь / транскрипт</span>
                        <span className="font-mono text-[var(--text-primary)] font-semibold">
                          {activeDetailTask.tokenUsage?.transcriptTrimmed ? 'Сокращён' : 'Передан полностью'}
                        </span>
                      </div>
                    </div>
                  </div>
                )}

              {activeDetailTask.lectureUrl && (
                <div className="p-3 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl flex items-center justify-between text-xs">
                  <span className="text-[var(--text-secondary)] font-medium">Источник материалов проверки:</span>
                  <a
                    href={activeDetailTask.lectureUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-teal-700 dark:text-teal-300 hover:underline flex items-center gap-1 font-mono font-semibold"
                  >
                    <Video className="w-3.5 h-3.5" />
                    <span>
                      {/(disk\.yandex\.|yadi\.sk)/i.test(activeDetailTask.lectureUrl || '')
                        ? 'Открыть папку Яндекс.Диска'
                        : 'Открыть запись КТалк'}
                    </span>
                    <ExternalLink className="w-3 h-3" />
                  </a>
                </div>
              )}

              {activeDetailTask.positiveHighlights && activeDetailTask.positiveHighlights.length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-emerald-700 dark:text-emerald-400 flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4" />
                    Положительные моменты:
                  </h4>
                  <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                    {activeDetailTask.positiveHighlights.map((pos: string, idx: number) => (
                      <li key={idx} className="p-2.5 bg-[var(--bg-inset)] rounded-xl border border-emerald-500/30">
                        {pos}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {activeDetailTask.recommendations && activeDetailTask.recommendations.length > 0 && (
                <div className="space-y-2">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-amber-700 dark:text-amber-400 flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4" />
                    Рекомендации методиста:
                  </h4>
                  <ul className="space-y-1.5 text-xs text-[var(--text-secondary)]">
                    {activeDetailTask.recommendations.map((rec: string, idx: number) => (
                      <li key={idx} className="p-2.5 bg-[var(--bg-inset)] rounded-xl border border-amber-500/30">
                        {rec}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {activeDetailTask.criteria && activeDetailTask.criteria.length > 0 && (
                <div className="space-y-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-[var(--text-secondary)] flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-teal-600 dark:text-teal-400" />
                    Оценки по критериям качества:
                  </h4>
                  <div className="space-y-2">
                    {activeDetailTask.criteria.map((c: any) => {
                      const isNA = Boolean(c.notApplicable) || c.score === null || c.score === undefined;
                      const penaltyVal =
                        typeof c.penaltyScore === 'number'
                          ? c.penaltyScore
                          : c.score === 5
                          ? 0
                          : c.score === 3
                          ? 1
                          : 2;

                      let badgeLabel = '';
                      if (isNA) {
                        badgeLabel = reportSettings.naBadgeText || 'Н/П';
                      } else if (reportSettings.displayMode === 'penalty') {
                        badgeLabel = penaltyVal === 0 ? 'Штраф: 0' : `Штраф: -${penaltyVal}`;
                      } else if (reportSettings.displayMode === 'status_only') {
                        badgeLabel =
                          penaltyVal === 0
                            ? 'Выполнено'
                            : penaltyVal === 1
                            ? 'Частичное нарушение'
                            : 'Грубое нарушение';
                      } else {
                        badgeLabel = `${c.score} / 5`;
                      }

                      return (
                        <div
                          key={c.id}
                          className={`p-3.5 rounded-xl border text-xs space-y-2 ${
                            isNA
                              ? 'bg-[var(--bg-inset)] border-[var(--border-subtle)] opacity-90'
                              : c.passed
                              ? 'bg-[var(--bg-inset)] border-[var(--border-subtle)]'
                              : 'bg-amber-50 dark:bg-amber-950/20 border-amber-400/50'
                          }`}
                        >
                          <div className="flex items-center justify-between gap-3">
                            <span className="font-bold text-[var(--text-primary)] flex items-center gap-2">
                              <span className="text-[10px] font-mono bg-[var(--bg-hover)] text-[var(--text-secondary)] px-1.5 py-0.5 rounded shrink-0">
                                #{c.id}
                              </span>
                              <span>{c.text}</span>
                            </span>
                            <span
                              className={`font-mono font-bold px-2 py-0.5 rounded shrink-0 ${
                                isNA
                                  ? 'text-[var(--text-secondary)] bg-[var(--bg-hover)] border border-[var(--border-subtle)]'
                                  : c.passed
                                  ? 'text-emerald-800 dark:text-emerald-300 bg-emerald-500/15'
                                  : 'text-amber-800 dark:text-amber-300 bg-amber-500/15'
                              }`}
                            >
                              {badgeLabel}
                            </span>
                          </div>

                          {isNA && (
                            <div className="text-[11px] text-[var(--text-muted)] italic">
                              {c.comment || reportSettings.naDescription}
                            </div>
                          )}

                          {c.timecodes && c.timecodes.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1.5 pt-1">
                              {c.timecodes.map((tc: string, tcIdx: number) => (
                                <span
                                  key={tcIdx}
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-mono font-bold border bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/40"
                                >
                                  {tc}
                                </span>
                              ))}
                            </div>
                          )}

                          {c.quote && (
                            <div className="text-[11px] italic text-[var(--text-secondary)] px-3 py-1.5 border border-[var(--border-subtle)] bg-[var(--bg-surface)] rounded-lg">
                              {c.quote}
                            </div>
                          )}

                          {!isNA && c.comment && (
                            <div className="text-[11px] text-[var(--text-secondary)] leading-relaxed pt-0.5">
                              {c.comment}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>

            <div className="p-4 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)] flex flex-wrap items-center justify-between gap-3">
              {!['pending', 'downloading', 'extracting', 'uploading', 'analyzing'].includes(activeDetailTask.status) ? (
                <button
                  type="button"
                  onClick={(e) => handleRetryTask(e, activeDetailTask.id)}
                  disabled={retryingTaskId === activeDetailTask.id}
                  className="px-4 py-2 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer"
                >
                  <RotateCcw
                    className={`w-3.5 h-3.5 text-teal-600 dark:text-teal-400 ${retryingTaskId === activeDetailTask.id ? 'animate-spin' : ''}`}
                  />
                  <span>Отправить на перепроверку</span>
                </button>
              ) : (
                <div />
              )}
              <button
                type="button"
                data-testid="close-detail-report-btn"
                onClick={() => setActiveDetailTask(null)}
                className="px-5 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold cursor-pointer"
              >
                Закрыть отчет
              </button>
            </div>
          </div>
        </div>
      )}

      {/* МОДАЛКА ОШИБКИ / СЫРОГО ОТВЕТА */}
      {rawJsonModalTask && (
        <div className="fixed inset-0 z-50 bg-black/65 dark:bg-black/85 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-amber-500/50 rounded-3xl max-w-3xl w-full max-h-[90vh] flex flex-col shadow-2xl animate-fade-in overflow-hidden">
            <div className="p-5 border-b border-[var(--border-subtle)] flex items-center justify-between bg-[var(--bg-inset)]">
              <div className="flex items-center gap-3">
                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400" />
                <div>
                  <span className="text-[10px] font-mono font-bold text-amber-700 dark:text-amber-300">
                    #{rawJsonModalTask.id}
                  </span>
                  <h3 className="text-base font-bold text-[var(--text-primary)]">
                    {rawJsonModalTask.teacherName} • {rawJsonModalTask.subject}
                  </h3>
                </div>
              </div>
              <button
                onClick={() => setRawJsonModalTask(null)}
                className="p-2 hover:bg-[var(--bg-hover)] rounded-xl text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4 overflow-y-auto flex-1 text-xs">
              {rawJsonModalTask.errorMessage && (
                <div className="p-4 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-2xl text-rose-900 dark:text-rose-200 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-bold text-rose-800 dark:text-rose-300">Причина остановки проверки:</span>
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(rawJsonModalTask.errorMessage || '');
                        setCopiedErrorText(true);
                        setTimeout(() => setCopiedErrorText(false), 2000);
                      }}
                      className="px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-teal-700 dark:text-teal-300 rounded-lg text-[11px] cursor-pointer"
                    >
                      {copiedErrorText ? 'Скопировано!' : 'Скопировать ошибку'}
                    </button>
                  </div>
                  <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed max-h-[40vh] overflow-y-auto">
                    {rawJsonModalTask.errorMessage}
                  </pre>
                </div>
              )}

              {rawJsonModalTask.rawBrokenResponse && (
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-mono text-[var(--text-muted)]">Технический текст ответа:</span>
                    <button
                      onClick={() => {
                        navigator.clipboard.writeText(rawJsonModalTask.rawBrokenResponse || '');
                        setCopiedRawJson(true);
                        setTimeout(() => setCopiedRawJson(false), 2000);
                      }}
                      className="px-3 py-1 bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-teal-700 dark:text-teal-300 rounded-lg text-xs cursor-pointer"
                    >
                      {copiedRawJson ? 'Скопировано!' : 'Скопировать текст'}
                    </button>
                  </div>
                  <pre className="bg-[var(--bg-inset)] text-emerald-800 dark:text-emerald-300 border border-[var(--border-subtle)] p-4 rounded-2xl font-mono text-xs overflow-x-auto max-h-[50vh] whitespace-pre-wrap break-words">
                    {rawJsonModalTask.rawBrokenResponse}
                  </pre>
                </div>
              )}
            </div>

            <div className="p-4 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={(e) => handleRetryTask(e, rawJsonModalTask.id)}
                disabled={retryingTaskId === rawJsonModalTask.id}
                className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] disabled:opacity-50 text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RotateCcw className={`w-3.5 h-3.5 ${retryingTaskId === rawJsonModalTask.id ? 'animate-spin' : ''}`} />
                <span>Повторить проверку</span>
              </button>
              <button
                onClick={() => setRawJsonModalTask(null)}
                className="px-5 py-2 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold cursor-pointer"
              >
                Закрыть
              </button>
            </div>
          </div>
        </div>
      )}

      {/* МОДАЛКА ПОЛНОГО ТЕКСТА ОШИБКИ ЯНДЕКС.ДИСКА */}
      {archiveErrorModalLesson && (
        <div
          data-testid="archive-error-modal"
          className="fixed inset-0 z-50 bg-black/65 dark:bg-black/85 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <div className="bg-[var(--bg-surface)] border border-amber-500/50 rounded-3xl max-w-2xl w-full max-h-[90vh] flex flex-col shadow-2xl animate-fade-in overflow-hidden">
            <div className="p-5 border-b border-[var(--border-subtle)] flex items-center justify-between bg-[var(--bg-inset)]">
              <div className="flex items-center gap-3 min-w-0">
                <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0" />
                <div className="min-w-0">
                  <span className="text-[10px] font-mono font-bold text-amber-700 dark:text-amber-300">
                    {archiveErrorModalLesson.id}
                  </span>
                  <h3 className="text-base font-bold text-[var(--text-primary)] truncate">
                    {archiveErrorModalLesson.title}
                  </h3>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setArchiveErrorModalLesson(null)}
                className="p-2 hover:bg-[var(--bg-hover)] rounded-xl text-[var(--text-muted)] hover:text-[var(--text-primary)] cursor-pointer shrink-0"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 space-y-4 overflow-y-auto flex-1 text-xs">
              <div className="p-4 bg-rose-50 dark:bg-rose-500/10 border border-rose-300 dark:border-rose-500/30 rounded-2xl text-rose-900 dark:text-rose-200 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-rose-800 dark:text-rose-300">
                    Полный текст ошибки Яндекс.Диска / архивации:
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      navigator.clipboard.writeText(archiveErrorModalLesson.archiveError || '');
                      setCopiedErrorText(true);
                      setTimeout(() => setCopiedErrorText(false), 2000);
                    }}
                    className="px-2.5 py-1 bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-teal-700 dark:text-teal-300 rounded-lg text-[11px] cursor-pointer"
                  >
                    {copiedErrorText ? 'Скопировано!' : 'Скопировать ошибку'}
                  </button>
                </div>
                <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed max-h-[55vh] overflow-y-auto">
                  {archiveErrorModalLesson.archiveError || 'Детали ошибки отсутствуют.'}
                </pre>
              </div>
            </div>

            <div className="p-4 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)] flex items-center justify-end gap-2">
              {archiveErrorModalLesson.sourceType === 'ktalk' && (
                <button
                  type="button"
                  onClick={() => {
                    const lid = archiveErrorModalLesson.id;
                    setArchiveErrorModalLesson(null);
                    void handleRetryArchive(lid);
                  }}
                  className="px-4 py-2 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>Повторить выгрузку</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => setArchiveErrorModalLesson(null)}
                className="px-5 py-2 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold cursor-pointer"
              >
                Закрыть
              </button>
            </div>
          </div>
        </div>
      )}

      {/* МОДАЛКА ПОДТВЕРЖДЕНИЯ УДАЛЕНИЯ КУРАТОРА */}
      {confirmDeleteCuratorEmail && (
        <div className="fixed inset-0 z-50 bg-black/65 dark:bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-[var(--bg-surface)] border border-rose-500/40 rounded-2xl max-w-sm w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0">
                <Trash2 className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-sm font-bold text-[var(--text-primary)]">Удаление куратора</h3>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5 break-all">
                  Удалить <strong className="text-[var(--text-primary)]">{confirmDeleteCuratorEmail}</strong> из белого списка системы?
                </p>
              </div>
            </div>
            <div className="flex gap-3 pt-2">
              <button
                type="button"
                onClick={() => setConfirmDeleteCuratorEmail(null)}
                className="flex-1 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-secondary)] text-xs font-bold rounded-xl cursor-pointer"
              >
                Отмена
              </button>
              <button
                type="button"
                onClick={confirmAndDeleteCurator}
                className="flex-1 py-2 bg-rose-600 hover:bg-rose-500 text-white text-xs font-bold rounded-xl cursor-pointer"
              >
                Удалить
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
