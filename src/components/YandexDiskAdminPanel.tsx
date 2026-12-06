import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  FileText,
  Folder,
  FolderCheck,
  FolderPlus,
  FolderTree,
  HardDrive,
  Info,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Shield,
} from 'lucide-react';
import { LessonRoutingStatus } from '../types';
import { getSourceTypeBadgeStyle } from '../utils/auditStyles';

export interface YandexDiskAdminSettingsData {
  diskFolder: string;
  testingModePolicy: 'env' | 'test' | 'production';
  autoArchiveEnabled: boolean;
  updatedAt?: string;
  updatedBy?: string;
}

interface ArchiveQueueSummary {
  counts: {
    total: number;
    ready: number;
    pending: number;
    archiving: number;
    failed: number;
    skippedTest: number;
    manual: number;
  };
  isArchiving: boolean;
  failedLessons: Array<{
    id: string;
    title: string;
    teacherName?: string;
    lessonDate?: string;
    archiveStatus: string;
    archiveError?: string;
  }>;
}

interface DiskDiagnosticItem {
  name: string;
  type: string;
  path: string;
  size: number | null;
  created: string;
  publicUrl?: string | null;
}

interface DiskConnectionDiagnostic {
  success: boolean;
  tokenConfigured: boolean;
  targetFolder: string;
  folderCreated?: boolean;
  folderExists?: boolean;
  folderMeta?: {
    name: string;
    path: string;
    type: string;
    publicUrl?: string | null;
    totalItems: number;
  } | null;
  folderItems?: DiskDiagnosticItem[];
  folderError?: string | null;
  httpStatus?: number | null;
  error?: string | null;
  disk?: {
    login?: string;
    displayName?: string;
    totalSpace: number;
    usedSpace: number;
    freeSpace: number;
    trashSize: number;
    isPaid: boolean;
  };
  checkedAt?: string;
}

interface TransferredLessonItem {
  id: string;
  title: string;
  parsedLessonTitle?: string;
  parsedGroup?: string | null;
  parsedSubgroup?: string | null;
  lessonDate: string;
  duration?: string;
  teacherName?: string;
  organizerName?: string;
  groupName?: string;
  subject?: string;
  sourceType: 'ktalk' | 'external';
  archiveStatus: string;
  routingStatus: LessonRoutingStatus | 'other';
  routingDetails?: string;
  matchedGroupFolder?: string | null;
  matchedSubgroupFolder?: string | null;
  yandexDiskFolderPath?: string;
  yandexFolderUrl?: string | null;
  yandexVideoFile?: string | null;
  yandexTranscriptFile?: string | null;
  hasVideo?: boolean;
  hasTranscript?: boolean;
  isHidden?: boolean;
  updatedAt?: string;
}

interface TransferredSummary {
  total: number;
  exact: number;
  fuzzy: number;
  unsorted: number;
  other: number;
}

interface DiskFolderTreeGroup {
  name: string;
  path: string;
  publicUrl?: string | null;
  subgroups: Array<{
    name: string;
    path: string;
    publicUrl?: string | null;
  }>;
}

interface TreeCacheStatus {
  hasCache: boolean;
  isFresh: boolean;
  intervalSeconds: number;
  rootFolder?: string | null;
  effectiveRoot?: string | null;
  unsortedPath?: string | null;
  unsortedExists?: boolean;
  totalGroups: number;
  totalSubgroups: number;
  syncedAt?: string | null;
  nextSyncAt?: string | null;
  lastError?: string | null;
}

interface DiskFolderTreeData {
  success: boolean;
  tokenConfigured?: boolean;
  rootFolder?: string;
  rootExists?: boolean;
  effectiveRoot?: string;
  unsortedPath?: string;
  unsortedExists?: boolean;
  totalGroups?: number;
  totalSubgroups?: number;
  groups?: DiskFolderTreeGroup[];
  error?: string;
  checkedAt?: string;
  syncedAt?: string;
  nextSyncAt?: string;
  treeCacheStatus?: TreeCacheStatus;
}

interface PreviewMatchData {
  success: boolean;
  error?: string;
  unsortedPath?: string;
  lectureSubfolderName?: string;
  lectureSubfolderPath?: string;
  lectureVideoFile?: string;
  lectureVideoPath?: string;
  match?: {
    routingStatus: LessonRoutingStatus;
    targetParentPath: string;
    matchedGroupFolder?: string | null;
    matchedSubgroupFolder?: string | null;
    parsedGroup?: string | null;
    parsedSubgroup?: string | null;
    parsedLessonTitle: string;
    confidence: number;
    reason: string;
  };
}

interface YandexDiskAdminPanelProps {
  token: string;
  isSeniorCurator: boolean;
  onSettingsSaved?: () => void;
}

function formatBytes(bytes?: number | null): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) return '—';
  if (bytes < 1024) return `${bytes} Б`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} КБ`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} МБ`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} ГБ`;
}

function getRoutingStyle(status: LessonRoutingStatus | 'other') {
  if (status === 'exact') {
    return {
      rowClass: 'border-emerald-300 dark:border-emerald-500/35 bg-emerald-50/70 dark:bg-emerald-950/20',
      badgeClass: 'bg-emerald-100 dark:bg-emerald-500/20 text-emerald-800 dark:text-emerald-300 border-emerald-300 dark:border-emerald-500/40',
      dotClass: 'bg-emerald-500',
      label: 'Точно по формату',
    };
  }
  if (status === 'fuzzy') {
    return {
      rowClass: 'border-amber-300 dark:border-amber-500/35 bg-amber-50/70 dark:bg-amber-950/20',
      badgeClass: 'bg-amber-100 dark:bg-amber-500/20 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-500/40',
      dotClass: 'bg-amber-500',
      label: 'Подобрано автоматически',
    };
  }
  if (status === 'unsorted') {
    return {
      rowClass: 'border-rose-300 dark:border-rose-500/40 bg-rose-50/70 dark:bg-rose-950/20',
      badgeClass: 'bg-rose-100 dark:bg-rose-500/20 text-rose-800 dark:text-rose-300 border-rose-300 dark:border-rose-500/40',
      dotClass: 'bg-rose-500',
      label: 'В 2026-2027/unsorted',
    };
  }
  return {
    rowClass: 'border-[var(--border-subtle)] bg-[var(--bg-inset)]',
    badgeClass: 'bg-[var(--bg-surface)] text-[var(--text-secondary)] border-[var(--border-subtle)]',
    dotClass: 'bg-slate-400',
    label: 'Архив / Внешняя папка',
  };
}

export const YandexDiskAdminPanel: React.FC<YandexDiskAdminPanelProps> = ({
  token,
  isSeniorCurator,
  onSettingsSaved,
}) => {
  const [settings, setSettings] = useState<YandexDiskAdminSettingsData>({
    diskFolder: 'disk:/Олимпиадные практики/2026-2027',
    testingModePolicy: 'env',
    autoArchiveEnabled: true,
  });
  const [draftFolder, setDraftFolder] = useState<string>('disk:/Олимпиадные практики/2026-2027');
  const [draftPolicy, setDraftPolicy] = useState<'env' | 'test' | 'production'>('env');
  const [draftAutoArchive, setDraftAutoArchive] = useState<boolean>(true);

  const [tokenConfigured, setTokenConfigured] = useState<boolean>(false);
  const [talkConfigured, setTalkConfigured] = useState<boolean>(false);
  const [envTestingMode, setEnvTestingMode] = useState<boolean>(false);
  const [effectiveTestingMode, setEffectiveTestingMode] = useState<boolean>(false);
  const [envDefaultFolder, setEnvDefaultFolder] = useState<string>('disk:/Олимпиадные практики/2026-2027');
  const [archiveQueue, setArchiveQueue] = useState<ArchiveQueueSummary | null>(null);

  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [testingConn, setTestingConn] = useState<boolean>(false);
  const [creatingFolder, setCreatingFolder] = useState<boolean>(false);
  const [runningQueue, setRunningQueue] = useState<boolean>(false);

  const [saveMessage, setSaveMessage] = useState<string>('');
  const [errorMessage, setErrorMessage] = useState<string>('');
  const [diagnostic, setDiagnostic] = useState<DiskConnectionDiagnostic | null>(null);

  const [transfers, setTransfers] = useState<TransferredLessonItem[]>([]);
  const [transferSummary, setTransferSummary] = useState<TransferredSummary>({
    total: 0,
    exact: 0,
    fuzzy: 0,
    unsorted: 0,
    other: 0,
  });
  const [routingFilter, setRoutingFilter] = useState<'all' | 'exact' | 'fuzzy' | 'unsorted'>('all');
  const [transferSearch, setTransferSearch] = useState<string>('');
  const [loadingTransfers, setLoadingTransfers] = useState<boolean>(false);

  const [folderTree, setFolderTree] = useState<DiskFolderTreeData | null>(null);
  const [treeCacheStatus, setTreeCacheStatus] = useState<TreeCacheStatus | null>(null);
  const [loadingTree, setLoadingTree] = useState<boolean>(false);
  const [previewTitle, setPreviewTitle] = useState<string>('');
  const [previewTeacher, setPreviewTeacher] = useState<string>('');
  const [previewLoading, setPreviewLoading] = useState<boolean>(false);
  const [previewResult, setPreviewResult] = useState<PreviewMatchData | null>(null);

  const loadTransferred = useCallback(async () => {
    if (!token || !isSeniorCurator) return;
    setLoadingTransfers(true);
    try {
      const res = await fetch('/api/yandex-disk/admin/transferred', {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setTransfers(Array.isArray(data.transfers) ? data.transfers : []);
        if (data.summary) {
          setTransferSummary(data.summary);
        }
      }
    } catch {
      // не блокируем вкладку при временном сбое
    } finally {
      setLoadingTransfers(false);
    }
  }, [token, isSeniorCurator]);

  const loadSettings = useCallback(async () => {
    if (!token || !isSeniorCurator) return;
    setLoading(true);
    setErrorMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/settings', {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        throw new Error(data.message || 'Не удалось загрузить настройки Яндекс.Диска.');
      }
      const loaded: YandexDiskAdminSettingsData = data.settings;
      setSettings(loaded);
      setDraftFolder(loaded.diskFolder || 'disk:/Олимпиадные практики/2026-2027');
      setDraftPolicy(loaded.testingModePolicy || 'env');
      setDraftAutoArchive(loaded.autoArchiveEnabled ?? true);
      setTokenConfigured(Boolean(data.tokenConfigured));
      setTalkConfigured(Boolean(data.talkConfigured));
      setEnvTestingMode(Boolean(data.envTestingMode));
      setEffectiveTestingMode(Boolean(data.effectiveTestingMode));
      setEnvDefaultFolder(data.envDefaultFolder || 'disk:/Олимпиадные практики/2026-2027');
      setArchiveQueue(data.archiveQueue || null);
      if (data.treeCacheStatus) {
        setTreeCacheStatus(data.treeCacheStatus);
      }
    } catch (e: any) {
      setErrorMessage(e?.message || 'Ошибка загрузки настроек Яндекс.Диска.');
    } finally {
      setLoading(false);
    }
  }, [token, isSeniorCurator]);

  useEffect(() => {
    void loadSettings();
    void loadTransferred();
  }, [loadSettings, loadTransferred]);

  const handleRefreshAll = () => {
    void loadSettings();
    void loadTransferred();
  };

  const handleSaveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaveMessage('');
    setErrorMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/settings', {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          diskFolder: draftFolder.trim(),
          testingModePolicy: draftPolicy,
          autoArchiveEnabled: draftAutoArchive,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        throw new Error(data.message || 'Не удалось сохранить настройки Яндекс.Диска.');
      }
      setSettings(data.settings);
      setDraftFolder(data.settings.diskFolder);
      setDraftPolicy(data.settings.testingModePolicy);
      setDraftAutoArchive(data.settings.autoArchiveEnabled);
      setEffectiveTestingMode(Boolean(data.effectiveTestingMode));
      setSaveMessage(data.message || 'Настройки Яндекс.Диска сохранены.');
      if (onSettingsSaved) onSettingsSaved();
    } catch (e: any) {
      setErrorMessage(e?.message || 'Ошибка сохранения настроек Яндекс.Диска.');
    } finally {
      setSaving(false);
    }
  };

  const handleTestConnection = async (createIfMissing = false) => {
    if (createIfMissing) setCreatingFolder(true);
    else setTestingConn(true);
    setErrorMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/test-connection', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          diskFolder: draftFolder.trim() || settings.diskFolder,
          createIfMissing,
        }),
      });
      const data = await res.json();
      if (!res.ok && data.message) {
        throw new Error(data.message);
      }
      setDiagnostic(data);
      if (createIfMissing && data.folderExists) {
        setSaveMessage(`Папка «${data.targetFolder}» готова на Яндекс.Диске.`);
      }
    } catch (e: any) {
      setErrorMessage(e?.message || 'Ошибка проверки подключения к Яндекс.Диску.');
    } finally {
      setTestingConn(false);
      setCreatingFolder(false);
    }
  };

  const handleLoadFolderTree = async (forceRefresh = true) => {
    setLoadingTree(true);
    setErrorMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/folder-tree', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          diskFolder: draftFolder.trim() || settings.diskFolder,
          forceRefresh,
        }),
      });
      const data = await res.json();
      if (!res.ok && data.message) {
        throw new Error(data.message);
      }
      setFolderTree(data);
      if (data.treeCacheStatus) {
        setTreeCacheStatus(data.treeCacheStatus);
      }
    } catch (e: any) {
      setErrorMessage(e?.message || 'Не удалось загрузить дерево папок Яндекс.Диска.');
    } finally {
      setLoadingTree(false);
    }
  };

  const handlePreviewMatch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!previewTitle.trim()) return;
    setPreviewLoading(true);
    setPreviewResult(null);
    setErrorMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/preview-match', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          title: previewTitle.trim(),
          teacherName: previewTeacher.trim() || 'Анна Фокина',
          diskFolder: draftFolder.trim() || settings.diskFolder,
        }),
      });
      const data = await res.json();
      if (!res.ok && data.message) {
        throw new Error(data.message);
      }
      setPreviewResult(data);
    } catch (e: any) {
      setErrorMessage(e?.message || 'Ошибка проверки подбора папки.');
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleRunQueue = async (includeSkippedTest = false) => {
    setRunningQueue(true);
    setErrorMessage('');
    setSaveMessage('');
    try {
      const res = await fetch('/api/yandex-disk/admin/run-queue', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          retryFailed: true,
          includeSkippedTest,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        throw new Error(data.message || 'Не удалось запустить очередь выгрузки.');
      }
      setSaveMessage(data.message || 'Очередь выгрузки запущена.');
      if (data.archiveQueue) {
        setArchiveQueue(data.archiveQueue);
      }
      void loadTransferred();
      if (onSettingsSaved) onSettingsSaved();
    } catch (e: any) {
      setErrorMessage(e?.message || 'Ошибка запуска очереди выгрузки.');
    } finally {
      setRunningQueue(false);
    }
  };

  const filteredTransfers = useMemo(() => {
    const q = transferSearch.trim().toLowerCase();
    return transfers.filter((item) => {
      if (routingFilter !== 'all' && item.routingStatus !== routingFilter) return false;
      if (!q) return true;
      const haystack = [
        item.title,
        item.parsedLessonTitle,
        item.teacherName,
        item.organizerName,
        item.matchedGroupFolder,
        item.matchedSubgroupFolder,
        item.yandexDiskFolderPath,
        item.routingDetails,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return haystack.includes(q);
    });
  }, [transfers, routingFilter, transferSearch]);

  if (!isSeniorCurator) {
    return (
      <div className="bg-[var(--bg-surface)] border border-rose-400/50 dark:border-rose-500/40 rounded-3xl p-8 text-center text-rose-700 dark:text-rose-200">
        Доступ к управлению Яндекс.Диском открыт только старшему куратору.
      </div>
    );
  }

  const cleanPreviewFolder = (() => {
    const raw = (draftFolder || 'disk:/Олимпиадные практики/2026-2027').trim();
    if (raw === '/' || raw === 'disk:') return 'disk:/';
    if (raw.startsWith('disk:/')) return raw.replace(/\/+$/, '') || 'disk:/';
    if (raw.startsWith('disk:')) return `disk:/${raw.slice(5).replace(/^\/+|\/+$/g, '')}`;
    return `disk:/${raw.replace(/^\/+|\/+$/g, '')}`;
  })();

  const previewUnsortedBase = (() => {
    const base = cleanPreviewFolder === 'disk:/' ? 'disk:' : cleanPreviewFolder;
    if (/(?:2026[-_\s]?2027|2026\/2027)$/i.test(base)) {
      return `${base}/unsorted`;
    }
    return `${base}/2026-2027/unsorted`;
  })();

  const usedPct =
    diagnostic?.disk && diagnostic.disk.totalSpace > 0
      ? Math.min(100, Math.round((diagnostic.disk.usedSpace / diagnostic.disk.totalSpace) * 100))
      : 0;

  return (
    <div className="space-y-6 animate-fade-in">
      {/* 1. Заголовок и статус серверной конфигурации */}
      <div className="bg-[var(--bg-surface)] border border-amber-300/70 dark:border-amber-500/30 rounded-3xl p-6 shadow-sm space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
          <div className="flex items-center gap-3">
            <div className="w-11 h-11 rounded-2xl bg-[var(--bg-inset)] border border-amber-400/50 dark:border-amber-500/40 flex items-center justify-center shrink-0">
              <HardDrive className="w-5 h-5 text-amber-600 dark:text-amber-400" />
            </div>
            <div>
              <h2 className="text-lg font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-2">
                <span>Управление Яндекс.Диском</span>
                <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-amber-100 dark:bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30">
                  Только старший куратор
                </span>
              </h2>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                Раскладка лекций по дереву папок (Группа → Подгруппа → Подпапка занятия), реестр переносов и настройки очереди
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefreshAll}
            disabled={loading || loadingTransfers}
            className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer self-start sm:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 text-amber-600 dark:text-amber-400 ${loading || loadingTransfers ? 'animate-spin' : ''}`} />
            <span>Обновить статус</span>
          </button>
        </div>

        {/* Статусы серверных ключей */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div className="p-3.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1">
            <div className="text-[11px] font-semibold text-[var(--text-muted)]">OAuth-токен Яндекс.Диска (сервер .env)</div>
            <div className="flex items-center gap-2 text-xs font-bold">
              {tokenConfigured ? (
                <>
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span className="text-emerald-700 dark:text-emerald-300">YANDEX_DISK_TOKEN подключён</span>
                </>
              ) : (
                <>
                  <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
                  <span className="text-amber-700 dark:text-amber-300">YANDEX_DISK_TOKEN не задан в .env</span>
                </>
              )}
            </div>
          </div>

          <div className="p-3.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1">
            <div className="text-[11px] font-semibold text-[var(--text-muted)]">Интеграция Контур.Толк (сервер .env)</div>
            <div className="flex items-center gap-2 text-xs font-bold">
              {talkConfigured ? (
                <>
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
                  <span className="text-emerald-700 dark:text-emerald-300">TALK_API_KEY подключён</span>
                </>
              ) : (
                <>
                  <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
                  <span className="text-rose-700 dark:text-rose-300">TALK_API_KEY не задан в .env</span>
                </>
              )}
            </div>
          </div>

          <div className="p-3.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-1">
            <div className="text-[11px] font-semibold text-[var(--text-muted)]">Активный режим очереди выгрузки</div>
            <div className="flex items-center gap-2 text-xs font-bold">
              {effectiveTestingMode ? (
                <>
                  <Shield className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
                  <span className="text-amber-700 dark:text-amber-300">Тестовый мод (без автовыгрузки)</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-4 h-4 text-teal-600 dark:text-teal-400 shrink-0" />
                  <span className="text-teal-700 dark:text-teal-300">Продакшен (все лекции в очередь)</span>
                </>
              )}
            </div>
          </div>
        </div>

        {!tokenConfigured && (
          <div className="p-4 rounded-2xl bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-500/40 text-xs text-amber-900 dark:text-amber-200 space-y-1.5">
            <div className="font-bold flex items-center gap-2 text-amber-800 dark:text-amber-300">
              <Info className="w-4 h-4 shrink-0" />
              <span>Токен Яндекс.Диска задаётся только в секретах сервера (.env)</span>
            </div>
            <p className="leading-relaxed">
              Из соображений безопасности OAuth-ключ не вводится в браузере. Добавьте переменную{' '}
              <code className="px-1.5 py-0.5 rounded bg-amber-100 dark:bg-black/40 font-mono text-amber-900 dark:text-amber-300">YANDEX_DISK_TOKEN</code> в
              секреты окружения или файл <code className="px-1.5 py-0.5 rounded bg-amber-100 dark:bg-black/40 font-mono">.env</code> на
              сервере и перезапустите контейнер.
            </p>
          </div>
        )}
      </div>

      {/* Справка по ожидаемому формату подписи встречи в Контур.Толке */}
      <div
        data-testid="yd-ktalk-format-guide"
        className="bg-[var(--bg-surface)] border border-teal-300/70 dark:border-teal-500/35 rounded-3xl p-6 shadow-sm space-y-4"
      >
        <div className="flex items-start gap-3">
          <div className="w-9 h-9 rounded-xl bg-teal-50 dark:bg-teal-500/15 border border-teal-300 dark:border-teal-500/30 flex items-center justify-center text-teal-700 dark:text-teal-300 shrink-0 mt-0.5">
            <Info className="w-4 h-4" />
          </div>
          <div className="space-y-1">
            <h3 className="text-sm font-bold text-[var(--text-primary)]">
              Ожидаемый формат подписи встречи в Контур.Толке
            </h3>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              Чтобы запись автоматически попадала в нужную папку школы и подгруппы на Яндекс.Диске, называйте встречу в Контур.Толке через двоеточие (<code className="font-mono font-bold text-teal-700 dark:text-teal-300">:</code>):
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
              Шаблон и пример названия в Толке
            </div>
            <div className="font-mono text-xs font-bold text-teal-700 dark:text-teal-300 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl px-3 py-2">
              Группа:Подгруппа:Название занятия
            </div>
            <div className="text-xs text-[var(--text-secondary)]">
              Пример:{' '}
              <code className="font-mono text-[var(--text-primary)] bg-[var(--bg-surface)] border border-[var(--border-subtle)] px-1.5 py-0.5 rounded">
                Золотое Сечение:Экономика - Основная группа:Выбор потребителя
              </code>
            </div>
            <div className="text-xs text-[var(--text-secondary)]">
              Допустимы тире (<code className="font-mono text-[var(--text-primary)]">-</code>, <code className="font-mono text-[var(--text-primary)]">—</code>) и точка с запятой (<code className="font-mono text-[var(--text-primary)]">;</code>) внутри названия группы, подгруппы и самой лекции.
            </div>
          </div>

          <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-[var(--text-muted)]">
              Как создаётся папка и файл на Яндекс.Диске
            </div>
            <div className="text-xs text-[var(--text-secondary)] leading-relaxed">
              Подпапка лекции и файлы внутри получают одинаковое имя в порядке:{' '}
              <code className="font-mono text-[var(--text-primary)]">
                &lt;Преподаватель&gt;_&lt;Название встречи&gt;_&lt;ГГГГ-ММ-ДД_ЧЧ-ММ&gt;_&lt;остальное&gt;
              </code>.
            </div>
            <div className="text-xs text-[var(--text-secondary)] leading-relaxed">
              При наличии двоеточий система сопоставляет <strong className="text-[var(--text-primary)]">Группу</strong> и <strong className="text-[var(--text-primary)]">Подгруппу</strong> с деревом папок (с учётом опечаток и раскладки). Если папку определить нельзя — запись попадает в{' '}
              <code className="font-mono text-rose-700 dark:text-rose-300">2026-2027/unsorted/</code>.
            </div>
          </div>
        </div>
      </div>

      {/* Уведомления */}
      {saveMessage && (
        <div className="p-4 rounded-2xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-300 dark:border-emerald-500/40 text-emerald-800 dark:text-emerald-200 text-xs font-medium flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0" />
          <span>{saveMessage}</span>
        </div>
      )}
      {errorMessage && (
        <div className="p-4 rounded-2xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-500/40 text-rose-800 dark:text-rose-200 text-xs font-medium flex items-start gap-2 whitespace-pre-wrap break-words">
          <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
          <span>{errorMessage}</span>
        </div>
      )}

      {/* 2. Основная форма настройки корневого каталога и режима работы */}
      <form
        onSubmit={handleSaveSettings}
        className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 shadow-sm space-y-6"
      >
        <div className="space-y-2">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <label htmlFor="yd-root-folder-input" className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              <Folder className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              <span>Корневой каталог на Яндекс.Диске (содержащий 2026-2027 или группы)</span>
            </label>
            <button
              type="button"
              onClick={() => setDraftFolder(envDefaultFolder)}
              className="text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)] inline-flex items-center gap-1 cursor-pointer self-start sm:self-auto"
            >
              <RotateCcw className="w-3 h-3" />
              <span>Сбросить к .env ({envDefaultFolder})</span>
            </button>
          </div>

          <input
            id="yd-root-folder-input"
            data-testid="yd-root-folder-input"
            type="text"
            value={draftFolder}
            onChange={(e) => setDraftFolder(e.target.value)}
            placeholder="disk:/Олимпиадные практики/2026-2027"
            className="w-full px-4 py-3 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-sm font-mono text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
          />

          <div className="p-3.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-xs text-[var(--text-secondary)] space-y-1.5">
            <div>
              <span className="text-[var(--text-muted)]">Путь сохранения по формату</span>{' '}
              <code className="font-mono text-emerald-700 dark:text-emerald-300">Группа:Подгруппа:Название занятия</code>:
            </div>
            <div className="text-[11px] font-mono text-teal-700 dark:text-teal-300 break-all">
              {cleanPreviewFolder === 'disk:/' ? 'disk:' : cleanPreviewFolder}/&lt;Группа&gt;/&lt;Подгруппа&gt;/&lt;Преподаватель_Название_Дата_остальное&gt;/
            </div>
            <div className="text-[11px] font-mono text-rose-700 dark:text-rose-300 break-all">
              Если папка не найдена → {previewUnsortedBase}/&lt;Преподаватель_Название_Дата_остальное&gt;/
            </div>
          </div>
        </div>

        {/* Режим выгрузки с Контур.Толка */}
        <div className="space-y-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="text-sm font-bold text-[var(--text-primary)]">Политика режима выгрузки (Тестовый мод / Продакшен)</div>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <label
              className={`p-3.5 rounded-2xl border cursor-pointer transition-all space-y-1 ${
                draftPolicy === 'env'
                  ? 'bg-teal-50/70 dark:bg-teal-500/10 border-teal-500'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
              }`}
            >
              <div className="flex items-center gap-2">
                <input
                  type="radio"
                  name="ydTestingPolicy"
                  value="env"
                  checked={draftPolicy === 'env'}
                  onChange={() => setDraftPolicy('env')}
                  className="accent-teal-600"
                />
                <span className="text-xs font-bold text-[var(--text-primary)]">Из окружения (.env)</span>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] pl-5">
                Следовать переменной <code className="font-mono">TESTING_MODE</code> на сервере (сейчас:{' '}
                <strong className="text-[var(--text-primary)]">{envTestingMode ? 'true — тест' : 'false — прод'}</strong>).
              </p>
            </label>

            <label
              className={`p-3.5 rounded-2xl border cursor-pointer transition-all space-y-1 ${
                draftPolicy === 'test'
                  ? 'bg-amber-50/80 dark:bg-amber-500/10 border-amber-500'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
              }`}
            >
              <div className="flex items-center gap-2">
                <input
                  type="radio"
                  name="ydTestingPolicy"
                  value="test"
                  checked={draftPolicy === 'test'}
                  onChange={() => setDraftPolicy('test')}
                  className="accent-amber-500"
                />
                <span className="text-xs font-bold text-amber-800 dark:text-amber-300">Тестовый мод (без автовыгрузки)</span>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] pl-5">
                При старте и автосинхронизации ни одна лекция не выгружается автоматически; перенос запускается только вручную с карточки.
              </p>
            </label>

            <label
              className={`p-3.5 rounded-2xl border cursor-pointer transition-all space-y-1 ${
                draftPolicy === 'production'
                  ? 'bg-emerald-50/80 dark:bg-emerald-500/10 border-emerald-500'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] hover:border-[var(--border-strong)]'
              }`}
            >
              <div className="flex items-center gap-2">
                <input
                  type="radio"
                  name="ydTestingPolicy"
                  value="production"
                  checked={draftPolicy === 'production'}
                  onChange={() => setDraftPolicy('production')}
                  className="accent-emerald-600"
                />
                <span className="text-xs font-bold text-emerald-800 dark:text-emerald-300">Продакшен (вся очередь)</span>
              </div>
              <p className="text-[11px] text-[var(--text-secondary)] pl-5">
                Автоматически ставит в очередь и последовательно (по одной) выгружает на Яндекс.Диск все новые записи Контур.Толка.
              </p>
            </label>
          </div>

          <label className="flex items-center gap-3 pt-2 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={draftAutoArchive}
              onChange={(e) => setDraftAutoArchive(e.target.checked)}
              className="w-4 h-4 accent-teal-600 rounded"
            />
            <span className="text-xs text-[var(--text-secondary)]">
              Автоматически запускать перенос на Яндекс.Диск после синхронизации новых записей (в режиме Продакшен)
            </span>
          </label>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-[var(--border-subtle)]">
          <div className="text-[11px] text-[var(--text-muted)]">
            {settings.updatedAt
              ? `Последнее изменение: ${settings.updatedAt.replace('T', ' ').slice(0, 19)} (${settings.updatedBy || 'система'})`
              : 'Используется конфигурация по умолчанию'}
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              onClick={() => void handleTestConnection(false)}
              disabled={testingConn || creatingFolder}
              className="px-4 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-teal-400/60 dark:border-teal-500/40 text-teal-700 dark:text-teal-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
            >
              {testingConn ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderCheck className="w-3.5 h-3.5" />}
              <span>Проверить доступ и место</span>
            </button>
            <button
              type="button"
              onClick={() => void handleTestConnection(true)}
              disabled={testingConn || creatingFolder}
              className="px-4 py-2.5 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-emerald-400/60 dark:border-emerald-500/40 text-emerald-700 dark:text-emerald-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
            >
              {creatingFolder ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderPlus className="w-3.5 h-3.5" />}
              <span>Создать папку на Диске</span>
            </button>
            <button
              type="submit"
              disabled={saving}
              data-testid="yd-save-settings-btn"
              className="px-5 py-2.5 bg-[#FF5252] hover:bg-[#ff3b3b] text-white rounded-xl text-xs font-bold inline-flex items-center gap-2 shadow-sm cursor-pointer disabled:opacity-50"
            >
              {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
              <span>Сохранить настройки Диска</span>
            </button>
          </div>
        </div>
      </form>

      {/* 3. Результаты диагностики подключения и квоты Яндекс.Диска */}
      {diagnostic && (
        <div
          data-testid="yd-diagnostic-card"
          className={`bg-[var(--bg-surface)] border rounded-3xl p-6 shadow-sm space-y-4 ${
            diagnostic.success ? 'border-emerald-400 dark:border-emerald-500/40' : 'border-rose-400 dark:border-rose-500/40'
          }`}
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-3">
            <h3 className="text-sm font-bold text-[var(--text-primary)] flex items-center gap-2">
              {diagnostic.success ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400" />
              )}
              <span>Результат диагностики Яндекс.Диска</span>
            </h3>
            {diagnostic.checkedAt && (
              <span className="text-[11px] font-mono text-[var(--text-muted)]">
                {diagnostic.checkedAt.replace('T', ' ').slice(0, 19)} UTC
              </span>
            )}
          </div>

          {!diagnostic.success ? (
            <div className="p-4 rounded-2xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-500/40 text-xs text-rose-800 dark:text-rose-200 whitespace-pre-wrap break-words font-mono">
              {diagnostic.error || 'Неизвестная ошибка подключения к Яндекс.Диску.'}
            </div>
          ) : (
            <>
              {diagnostic.disk && (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2">
                    <div className="text-[11px] text-[var(--text-muted)] uppercase font-bold tracking-wider">Аккаунт Диска</div>
                    <div className="text-sm font-bold text-[var(--text-primary)]">
                      {diagnostic.disk.displayName || diagnostic.disk.login || 'Подключённый аккаунт'}
                    </div>
                    {diagnostic.disk.login && (
                      <div className="text-xs font-mono text-[var(--text-muted)]">Логин: {diagnostic.disk.login}</div>
                    )}
                    <div className="text-xs text-[var(--text-secondary)]">
                      Тариф: {diagnostic.disk.isPaid ? 'Расширенный (Платный)' : 'Базовый'} · Корзина:{' '}
                      {formatBytes(diagnostic.disk.trashSize)}
                    </div>
                  </div>

                  <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-2">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-[var(--text-muted)] uppercase font-bold tracking-wider">Свободное место</span>
                      <span className="font-mono text-[var(--text-primary)]">
                        {formatBytes(diagnostic.disk.freeSpace)} свободно из {formatBytes(diagnostic.disk.totalSpace)}
                      </span>
                    </div>
                    <div className="w-full h-2.5 rounded-full bg-[var(--bg-hover)] overflow-hidden">
                      <div
                        className={`h-full transition-all ${
                          usedPct >= 90 ? 'bg-rose-500' : usedPct >= 75 ? 'bg-amber-400' : 'bg-teal-500'
                        }`}
                        style={{ width: `${usedPct}%` }}
                      />
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">
                      Занято: {formatBytes(diagnostic.disk.usedSpace)} ({usedPct}%)
                    </div>
                  </div>
                </div>
              )}

              <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="text-xs font-bold text-[var(--text-primary)] flex flex-wrap items-center gap-2">
                    <Folder className="w-4 h-4 text-amber-600 dark:text-amber-400" />
                    <span>Целевой каталог: {diagnostic.targetFolder}</span>
                    {diagnostic.folderExists ? (
                      <span className="px-2 py-0.5 rounded bg-emerald-100 dark:bg-emerald-500/15 text-emerald-800 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-500/30 text-[10px]">
                        Доступен ({diagnostic.folderMeta?.totalItems ?? 0} объектов)
                      </span>
                    ) : (
                      <span className="px-2 py-0.5 rounded bg-amber-100 dark:bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-500/30 text-[10px]">
                        Не найден
                      </span>
                    )}
                  </div>
                  {diagnostic.folderMeta?.publicUrl && (
                    <a
                      href={diagnostic.folderMeta.publicUrl}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs font-semibold text-teal-700 dark:text-teal-300 hover:underline inline-flex items-center gap-1"
                    >
                      <span>Открыть папку</span>
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  )}
                </div>

                {diagnostic.folderError && (
                  <div className="text-xs text-amber-800 dark:text-amber-200 whitespace-pre-wrap break-words bg-amber-50 dark:bg-amber-950/30 border border-amber-300 dark:border-amber-500/30 rounded-xl p-3">
                    {diagnostic.folderError}
                  </div>
                )}

                {diagnostic.folderItems && diagnostic.folderItems.length > 0 && (
                  <div className="max-h-56 overflow-y-auto divide-y divide-[var(--border-subtle)] border border-[var(--border-subtle)] rounded-xl">
                    {diagnostic.folderItems.map((it, idx) => (
                      <div key={`${it.path}_${idx}`} className="px-3 py-2 flex items-center justify-between gap-3 text-xs">
                        <div className="flex items-center gap-2 min-w-0">
                          {it.type === 'dir' ? (
                            <Folder className="w-3.5 h-3.5 text-amber-600 dark:text-amber-300 shrink-0" />
                          ) : (
                            <FileText className="w-3.5 h-3.5 text-[var(--text-muted)] shrink-0" />
                          )}
                          <span className="text-[var(--text-primary)] truncate">{it.name}</span>
                        </div>
                        <div className="flex items-center gap-3 shrink-0 text-[11px] text-[var(--text-muted)] font-mono">
                          {it.size !== null && it.type !== 'dir' && <span>{formatBytes(it.size)}</span>}
                          {it.publicUrl && (
                            <a
                              href={it.publicUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="text-teal-700 dark:text-teal-300 hover:underline"
                            >
                              Ссылка
                            </a>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* 4. Перенесённые на Яндекс.Диск лекции */}
      <div
        data-testid="yd-transferred-section"
        className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 shadow-sm space-y-4"
      >
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <h3 className="text-base font-bold text-[var(--text-primary)] flex items-center gap-2">
              <FolderCheck className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              <span>Все лекции, перенесённые на Яндекс.Диск</span>
              <span className="px-2 py-0.5 rounded-md bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-xs font-mono text-[var(--text-secondary)]">
                {transferSummary.total}
              </span>
            </h3>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              Зелёный — точно по формату · Жёлтый — папка подобрана по опечаткам/пробелам · Красный — направлено в 2026-2027/unsorted
            </p>
          </div>

          <button
            type="button"
            onClick={() => void loadTransferred()}
            disabled={loadingTransfers}
            className="px-3.5 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-[var(--text-primary)] rounded-xl text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer self-start md:self-auto"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loadingTransfers ? 'animate-spin' : ''}`} />
            <span>Обновить реестр</span>
          </button>
        </div>

        {/* Фильтры по статусу маршрутизации и поиск */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              data-testid="yd-routing-filter-all"
              onClick={() => setRoutingFilter('all')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border cursor-pointer transition-colors ${
                routingFilter === 'all'
                  ? 'bg-teal-50 dark:bg-teal-500/15 border-teal-500 text-teal-800 dark:text-teal-300'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-[var(--text-secondary)] hover:border-[var(--border-strong)]'
              }`}
            >
              Все ({transferSummary.total})
            </button>

            <button
              type="button"
              data-testid="yd-routing-filter-exact"
              onClick={() => setRoutingFilter('exact')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                routingFilter === 'exact'
                  ? 'bg-emerald-50 dark:bg-emerald-950/60 border-emerald-500 text-emerald-800 dark:text-emerald-300'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-emerald-700 dark:text-emerald-300 hover:border-emerald-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-emerald-500" />
              <span>Точно по формату ({transferSummary.exact})</span>
            </button>

            <button
              type="button"
              data-testid="yd-routing-filter-fuzzy"
              onClick={() => setRoutingFilter('fuzzy')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                routingFilter === 'fuzzy'
                  ? 'bg-amber-50 dark:bg-amber-950/60 border-amber-500 text-amber-800 dark:text-amber-300'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-amber-700 dark:text-amber-300 hover:border-amber-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-amber-500" />
              <span>Подобрано ({transferSummary.fuzzy})</span>
            </button>

            <button
              type="button"
              data-testid="yd-routing-filter-unsorted"
              onClick={() => setRoutingFilter('unsorted')}
              className={`px-3 py-1.5 rounded-xl text-xs font-bold border inline-flex items-center gap-1.5 cursor-pointer transition-colors ${
                routingFilter === 'unsorted'
                  ? 'bg-rose-50 dark:bg-rose-950/60 border-rose-500 text-rose-800 dark:text-rose-300'
                  : 'bg-[var(--bg-inset)] border-[var(--border-subtle)] text-rose-700 dark:text-rose-300 hover:border-rose-400'
              }`}
            >
              <span className="w-2 h-2 rounded-full bg-rose-500" />
              <span>В unsorted ({transferSummary.unsorted})</span>
            </button>
          </div>

          <div className="relative w-full lg:w-72">
            <Search className="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={transferSearch}
              onChange={(e) => setTransferSearch(e.target.value)}
              placeholder="Поиск по названию, папке, педагогу..."
              className="w-full pl-8 pr-3 py-2 bg-[var(--bg-inset)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
            />
          </div>
        </div>

        {/* Список перенесённых лекций */}
        {filteredTransfers.length === 0 ? (
          <div className="p-6 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] text-center text-xs text-[var(--text-muted)]">
            {transfers.length === 0
              ? 'Пока нет лекций, перенесённых на Яндекс.Диск.'
              : 'По выбранному фильтру или поисковому запросу лекции не найдены.'}
          </div>
        ) : (
          <div className="space-y-2.5 max-h-[520px] overflow-y-auto pr-1">
            {filteredTransfers.map((item) => {
              const style = getRoutingStyle(item.routingStatus);
              const teacherLabel = item.teacherName || item.organizerName || 'Преподаватель не указан';
              return (
                <div
                  key={item.id}
                  data-testid={`yd-transfer-row-${item.id}`}
                  data-routing-status={item.routingStatus}
                  className={`p-4 rounded-2xl border ${style.rowClass} space-y-2 transition-colors`}
                >
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-2">
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`px-2 py-0.5 rounded-md text-[10px] font-bold border inline-flex items-center gap-1.5 ${style.badgeClass}`}
                        >
                          <span className={`w-1.5 h-1.5 rounded-full ${style.dotClass}`} />
                          <span>{style.label}</span>
                        </span>
                        {(() => {
                          const srcB = getSourceTypeBadgeStyle(item.sourceType);
                          return (
                            <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${srcB.badgeClass}`}>
                              {srcB.label}
                            </span>
                          );
                        })()}
                        {item.matchedGroupFolder && (
                          <span className="text-[11px] font-semibold text-[var(--text-primary)]">
                            {item.matchedGroupFolder}
                            {item.matchedSubgroupFolder ? ` → ${item.matchedSubgroupFolder}` : ''}
                          </span>
                        )}
                        {item.isHidden && (
                          <span className="px-1.5 py-0.5 rounded bg-[var(--bg-surface)] border border-[var(--border-subtle)] text-[10px] text-[var(--text-muted)]">
                            Скрыта из реестра
                          </span>
                        )}
                      </div>

                      <div className="text-sm font-bold text-[var(--text-primary)] break-words">{item.title}</div>

                      <div className="text-xs text-[var(--text-secondary)] flex flex-wrap items-center gap-x-2 gap-y-0.5">
                        <span className="font-semibold text-[var(--text-primary)]">{teacherLabel}</span>
                        <span aria-hidden="true">·</span>
                        <span className="font-mono tabular-nums text-[var(--text-muted)]">
                          {item.lessonDate || 'Дата не указана'}
                        </span>
                        {item.hasTranscript && (
                          <>
                            <span aria-hidden="true">·</span>
                            <span className="text-emerald-700 dark:text-emerald-300">Транскрипт загружен</span>
                          </>
                        )}
                      </div>
                    </div>

                    {item.yandexFolderUrl && (
                      <a
                        href={item.yandexFolderUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="px-3 py-1.5 bg-[var(--bg-surface)] hover:bg-[var(--bg-hover)] border border-[var(--border-subtle)] text-teal-700 dark:text-teal-300 rounded-xl text-xs font-bold inline-flex items-center gap-1.5 shrink-0 self-start"
                      >
                        <span>Открыть папку</span>
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    )}
                  </div>

                  {item.yandexDiskFolderPath && (
                    <div className="text-[11px] font-mono text-[var(--text-secondary)] bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-lg px-2.5 py-1.5 break-all">
                      {item.yandexDiskFolderPath}
                    </div>
                  )}

                  {item.routingDetails && (
                    <div className="text-[11px] text-[var(--text-muted)] leading-relaxed">{item.routingDetails}</div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* 5. Дерево папок Яндекс.Диска и проверка Т9-подбора названия */}
      <div
        data-testid="yd-tree-section"
        className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 shadow-sm space-y-5"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
          <div>
            <h3 className="text-base font-bold text-[var(--text-primary)] flex items-center gap-2">
              <FolderTree className="w-4 h-4 text-amber-600 dark:text-amber-400" />
              <span>Дерево папок Яндекс.Диска (2026-2027) и Т9-подбор</span>
            </h3>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              Система запрашивает структуру существующих папок Диска раз в час и сохраняет лекции внутрь подходящих папок (или в unsorted)
            </p>
          </div>
          <button
            type="button"
            data-testid="yd-load-tree-btn"
            onClick={() => void handleLoadFolderTree(true)}
            disabled={loadingTree}
            className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-teal-400/60 dark:border-teal-500/40 text-teal-700 dark:text-teal-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50 self-start sm:self-auto"
          >
            {loadingTree ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <FolderTree className="w-3.5 h-3.5" />}
            <span>Обновить дерево папок сейчас</span>
          </button>
        </div>

        {/* Статус почасового кэша дерева папок */}
        {treeCacheStatus && (
          <div
            data-testid="yd-tree-cache-status"
            className="px-4 py-2.5 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] flex flex-wrap items-center justify-between gap-2 text-[11px]"
          >
            <div className="flex flex-wrap items-center gap-2 text-[var(--text-secondary)]">
              <span
                className={`w-2 h-2 rounded-full ${
                  treeCacheStatus.isFresh ? 'bg-emerald-500' : treeCacheStatus.hasCache ? 'bg-amber-500' : 'bg-slate-400'
                }`}
              />
              <span className="font-semibold text-[var(--text-primary)]">
                {treeCacheStatus.isFresh
                  ? 'Почасовой кэш дерева актуален'
                  : treeCacheStatus.hasCache
                  ? 'Кэш устарел (обновится автоматически)'
                  : 'Дерево папок ещё не кэшировано'}
              </span>
              {treeCacheStatus.hasCache && (
                <span className="text-[var(--text-muted)]">
                  · Групп: <strong className="text-[var(--text-primary)]">{treeCacheStatus.totalGroups}</strong> · Подгрупп:{' '}
                  <strong className="text-[var(--text-primary)]">{treeCacheStatus.totalSubgroups}</strong>
                </span>
              )}
            </div>
            <div className="text-[var(--text-muted)] font-mono flex flex-wrap items-center gap-3">
              {treeCacheStatus.syncedAt && (
                <span>Синхронизация: {treeCacheStatus.syncedAt.replace('T', ' ').slice(0, 19)} UTC</span>
              )}
              {treeCacheStatus.nextSyncAt && (
                <span>Следующая (1 ч): {treeCacheStatus.nextSyncAt.replace('T', ' ').slice(0, 19)} UTC</span>
              )}
            </div>
          </div>
        )}

        {/* Тестер Т9-подбора папки по названию */}
        <form onSubmit={handlePreviewMatch} className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-3">
          <div className="space-y-0.5">
            <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
              <Search className="w-3.5 h-3.5 text-amber-600 dark:text-amber-400" />
              <span>Проверить подбор папки по названию лекции</span>
            </div>
            <p className="text-[11px] text-[var(--text-muted)]">
              Учитывает опечатки, забытую раскладку клавиатуры (QWERTY→ЙЦУКЕН), сокращения («экон осн», «зс»), тире/точку с запятой внутри названия и отсутствие двоеточий
            </p>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-12 gap-2.5">
            <input
              type="text"
              data-testid="yd-preview-title-input"
              value={previewTitle}
              onChange={(e) => setPreviewTitle(e.target.value)}
              placeholder="Напр.: Золотое Сечение:Экономика - Основная группа:Выбор потребителя"
              className="md:col-span-7 px-3.5 py-2.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
            />
            <input
              type="text"
              value={previewTeacher}
              onChange={(e) => setPreviewTeacher(e.target.value)}
              placeholder="Преподаватель (напр., Анна Фокина)"
              className="md:col-span-3 px-3.5 py-2.5 bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-xl text-xs text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none focus:border-amber-500"
            />
            <button
              type="submit"
              data-testid="yd-preview-match-btn"
              disabled={previewLoading || !previewTitle.trim()}
              className="md:col-span-2 px-4 py-2.5 bg-teal-600 hover:bg-teal-500 text-white rounded-xl text-xs font-bold inline-flex items-center justify-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              {previewLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <span>Проверить</span>}
            </button>
          </div>

          {previewResult && (
            <div data-testid="yd-preview-result" className="pt-1">
              {!previewResult.success || !previewResult.match ? (
                <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-500/40 text-xs text-rose-800 dark:text-rose-200">
                  {previewResult.error || 'Не удалось выполнить подбор папки.'}
                </div>
              ) : (
                (() => {
                  const st = getRoutingStyle(previewResult.match.routingStatus);
                  return (
                    <div className={`p-3.5 rounded-xl border ${st.rowClass} space-y-1.5 text-xs`}>
                      <div className="flex flex-wrap items-center gap-2">
                        <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${st.badgeClass}`}>
                          {st.label}
                        </span>
                        {previewResult.match.matchedGroupFolder && (
                          <span className="font-semibold text-[var(--text-primary)]">
                            {previewResult.match.matchedGroupFolder}
                            {previewResult.match.matchedSubgroupFolder
                              ? ` → ${previewResult.match.matchedSubgroupFolder}`
                              : ''}
                          </span>
                        )}
                      </div>
                      <div className="text-[var(--text-secondary)]">{previewResult.match.reason}</div>
                      {previewResult.lectureSubfolderPath && (
                        <div className="font-mono text-[11px] text-teal-700 dark:text-teal-300 break-all">
                          Будет создана подпапка: {previewResult.lectureSubfolderPath}
                        </div>
                      )}
                      {previewResult.lectureVideoFile && (
                        <div className="font-mono text-[11px] text-[var(--text-secondary)] break-all">
                          Видеофайл: {previewResult.lectureVideoFile}
                        </div>
                      )}
                    </div>
                  );
                })()
              )}
            </div>
          )}
        </form>

        {/* Вывод загруженного дерева папок */}
        {folderTree && (
          <div data-testid="yd-folder-tree-box" className="space-y-3">
            {!folderTree.success ? (
              <div className="p-4 rounded-2xl bg-rose-50 dark:bg-rose-950/40 border border-rose-300 dark:border-rose-500/40 text-xs text-rose-800 dark:text-rose-200 whitespace-pre-wrap break-words">
                {folderTree.error || 'Не удалось прочитать структуру папок Яндекс.Диска.'}
              </div>
            ) : (
              <div className="p-4 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)] space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="text-[var(--text-secondary)]">
                    Каталог учебного года: <code className="font-mono text-teal-700 dark:text-teal-300">{folderTree.effectiveRoot}</code>
                    {' · '}Групп: <strong className="text-[var(--text-primary)]">{folderTree.totalGroups ?? 0}</strong>
                    {' · '}Подгрупп: <strong className="text-[var(--text-primary)]">{folderTree.totalSubgroups ?? 0}</strong>
                  </div>
                  <div className="text-[11px] font-mono text-rose-700 dark:text-rose-300">
                    unsorted: {folderTree.unsortedPath}{' '}
                    ({folderTree.unsortedExists ? 'существует' : 'будет создана при необходимости'})
                  </div>
                </div>

                {(!folderTree.groups || folderTree.groups.length === 0) ? (
                  <div className="text-xs text-[var(--text-muted)]">
                    В каталоге {folderTree.effectiveRoot} пока нет папок групп/школ. Новые лекции будут сохраняться в{' '}
                    <code className="font-mono text-rose-700 dark:text-rose-300">{folderTree.unsortedPath}</code>.
                  </div>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 max-h-72 overflow-y-auto pr-1">
                    {folderTree.groups.map((grp) => (
                      <div key={grp.path} className="p-3 rounded-xl bg-[var(--bg-surface)] border border-[var(--border-subtle)] space-y-1.5">
                        <div className="text-xs font-bold text-[var(--text-primary)] flex items-center gap-1.5">
                          <Folder className="w-3.5 h-3.5 text-amber-600 dark:text-amber-300 shrink-0" />
                          <span className="truncate">{grp.name}</span>
                        </div>
                        {grp.subgroups && grp.subgroups.length > 0 ? (
                          <div className="pl-5 space-y-1">
                            {grp.subgroups.map((sub) => (
                              <div key={sub.path} className="text-[11px] text-[var(--text-secondary)] flex items-center gap-1.5">
                                <span className="w-1.5 h-1.5 rounded-full bg-teal-500 shrink-0" />
                                <span className="truncate">{sub.name}</span>
                              </div>
                            ))}
                          </div>
                        ) : (
                          <div className="pl-5 text-[11px] text-[var(--text-muted)]">Подпапки отсутствуют</div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </div>

      {/* 6. Очередь выгрузки на Яндекс.Диск и работа с ошибками */}
      {archiveQueue && (
        <div className="bg-[var(--bg-surface)] border border-[var(--border-subtle)] rounded-3xl p-6 shadow-sm space-y-5">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[var(--border-subtle)] pb-4">
            <div>
              <h3 className="text-base font-bold text-[var(--text-primary)]">Состояние очереди выгрузки на Яндекс.Диск</h3>
              <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                {archiveQueue.isArchiving
                  ? 'Сейчас выполняется перенос видеозаписи и транскрипта на Яндекс.Диск...'
                  : 'Фоновая очередь в ожидании новых записей'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() => void handleRunQueue(false)}
                disabled={runningQueue}
                className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-teal-400/60 dark:border-teal-500/40 text-teal-700 dark:text-teal-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
              >
                {runningQueue ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Play className="w-3.5 h-3.5" />}
                <span>Повторить ошибки и запустить очередь</span>
              </button>
              {archiveQueue.counts.skippedTest > 0 && (
                <button
                  type="button"
                  onClick={() => void handleRunQueue(true)}
                  disabled={runningQueue}
                  className="px-4 py-2 bg-[var(--bg-inset)] hover:bg-[var(--bg-hover)] border border-amber-400/60 dark:border-amber-500/40 text-amber-800 dark:text-amber-300 rounded-xl text-xs font-bold inline-flex items-center gap-2 cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Вернуть пропущенные тестом ({archiveQueue.counts.skippedTest})</span>
                </button>
              )}
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">Готово на Диске</div>
              <div className="text-lg font-extrabold text-emerald-700 dark:text-emerald-400 font-mono">{archiveQueue.counts.ready}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">Внешние папки</div>
              <div className="text-lg font-extrabold text-teal-700 dark:text-teal-300 font-mono">{archiveQueue.counts.manual}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">В очереди</div>
              <div className="text-lg font-extrabold text-[var(--text-primary)] font-mono">{archiveQueue.counts.pending}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">Выгружаются</div>
              <div className="text-lg font-extrabold text-teal-700 dark:text-teal-300 font-mono">{archiveQueue.counts.archiving}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">Ошибки выгрузки</div>
              <div className="text-lg font-extrabold text-rose-700 dark:text-rose-400 font-mono">{archiveQueue.counts.failed}</div>
            </div>
            <div className="p-3 rounded-2xl bg-[var(--bg-inset)] border border-[var(--border-subtle)]">
              <div className="text-[11px] text-[var(--text-muted)]">Пропущено тестом</div>
              <div className="text-lg font-extrabold text-amber-700 dark:text-amber-300 font-mono">{archiveQueue.counts.skippedTest}</div>
            </div>
          </div>

          {archiveQueue.failedLessons.length > 0 && (
            <div className="space-y-2 pt-2">
              <div className="text-xs font-bold text-rose-700 dark:text-rose-300">Последние ошибки выгрузки на Яндекс.Диск:</div>
              <div className="space-y-2">
                {archiveQueue.failedLessons.map((item) => (
                  <div
                    key={item.id}
                    className="p-3.5 rounded-2xl bg-rose-50 dark:bg-rose-950/30 border border-rose-300 dark:border-rose-500/30 space-y-1 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 font-bold text-[var(--text-primary)]">
                      <span>{item.title}</span>
                      <span className="text-[11px] font-mono text-[var(--text-muted)]">
                        {item.teacherName ? `${item.teacherName} · ` : ''}
                        {item.lessonDate || item.id}
                      </span>
                    </div>
                    <div className="text-[11px] text-rose-800 dark:text-rose-200 font-mono whitespace-pre-wrap break-words">
                      {item.archiveError || 'Ошибка без детализации'}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
