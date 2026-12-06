// src/utils/auditStyles.ts
// Семантическая цветовая разметка для событий аудита, ролей, статусов и моделей
// Обеспечивает высокую читаемость как в светлой, так и в тёмной теме

export type AuditActionCategory =
  | 'error'
  | 'success'
  | 'archive'
  | 'queue'
  | 'rule'
  | 'auth'
  | 'ai'
  | 'update'
  | 'skip';

export interface AuditActionStyle {
  category: AuditActionCategory;
  categoryLabel: string;
  label: string;
  badgeClass: string;
  dotClass: string;
}

const ACTION_MAP: Record<string, { label: string; category: AuditActionCategory }> = {
  // Ошибки и блокировки
  LESSON_ARCHIVE_FAILED: { label: 'Сбой выгрузки на Диск', category: 'error' },
  YANDEX_DISK_TRANSFER_FAILED: { label: 'Ошибка переноса файла', category: 'error' },
  KTALK_PIPELINE_FAILED: { label: 'Ошибка обработки лекции', category: 'error' },
  KTALK_PIPELINE_CRASHED: { label: 'Критический сбой пайплайна', category: 'error' },
  TASK_REJECTED_DUPLICATE: { label: 'Отклонен дубликат', category: 'error' },
  LOGIN_FAILED_BAD_CODE: { label: 'Неверный 2FA код', category: 'error' },
  LOGIN_REJECTED_NOT_WHITELISTED: { label: 'Отказ: нет в списке', category: 'error' },
  LOGIN_REJECTED_BLOCKED: { label: 'Отказ: заблокирован', category: 'error' },
  PROMPT_SAVE_FAILED_BAD_CODE: { label: 'Сбой 2FA инструкции', category: 'error' },
  CRITERIA_SAVE_FAILED_BAD_CODE: { label: 'Сбой 2FA критериев', category: 'error' },
  DATABASE_PURGED: { label: 'Очистка базы данных', category: 'error' },
  CURATOR_DELETED: { label: 'Куратор удален', category: 'error' },

  // Скрытие и пропуск в тесте
  LESSON_ARCHIVE_SKIPPED_TEST_MODE: { label: 'Пропущено (тест Диска)', category: 'skip' },
  LESSON_HIDDEN: { label: 'Занятие скрыто', category: 'skip' },
  KTALK_RECORDING_HIDDEN: { label: 'Встреча Толка скрыта', category: 'skip' },

  // Завершённая архивация и успех
  LESSON_ARCHIVED_TO_YANDEX_DISK: { label: 'Выгружено на Яндекс.Диск', category: 'archive' },
  YANDEX_DISK_TRANSFER_COMPLETED: { label: 'Перенос на Диск завершён', category: 'archive' },
  YANDEX_DISK_FOLDER_CREATED: { label: 'Создана папка на Диске', category: 'archive' },
  KTALK_TASK_COMPLETED: { label: 'Анализ завершён', category: 'success' },
  LOGIN_SUCCESS: { label: 'Успешный вход в систему', category: 'success' },

  // Очередь и настройки Яндекс.Диска
  YANDEX_DISK_SETTINGS_UPDATED: { label: 'Настройки Диска изменены', category: 'queue' },
  YANDEX_DISK_TRANSFER_QUEUED: { label: 'Поставлено в очередь Диска', category: 'queue' },
  YANDEX_DISK_TRANSFER_RETRIED: { label: 'Повтор переноса на Диск', category: 'queue' },
  LESSON_ARCHIVE_RETRIED: { label: 'Повтор выгрузки на Диск', category: 'queue' },
  YANDEX_DISK_ADMIN_QUEUE_TRIGGERED: { label: 'Запуск очереди Диска', category: 'queue' },

  // Правила, промпты, критерии и лимиты ИИ
  PROMPT_CALIBRATION_APPLIED: { label: 'Калибровка промпта', category: 'rule' },
  PROMPT_2FA_REQUESTED: { label: 'Запрошен 2FA инструкции', category: 'rule' },
  PROMPT_SAVE_ACTIVE: { label: 'Рабочая инструкция сохранена', category: 'rule' },
  PROMPT_SAVE_BASE: { label: 'Базовый эталон сохранён', category: 'rule' },
  PROMPT_RESET_BASE: { label: 'Сброс к базовому эталону', category: 'rule' },
  PROMPT_RESET_FACTORY: { label: 'Сброс правил по умолчанию', category: 'rule' },
  PROMPT_SAVE_REPORT_FORMAT: { label: 'Формат отчёта обновлён', category: 'rule' },
  CRITERIA_2FA_REQUESTED: { label: 'Запрошен 2FA критериев', category: 'rule' },
  CRITERIA_SAVED: { label: 'Критерии обновлены', category: 'rule' },
  CRITERIA_RESET_FACTORY: { label: 'Сброс критериев по умолчанию', category: 'rule' },
  AI_SETTINGS_UPDATED: { label: 'Лимиты токенов обновлены', category: 'rule' },

  // Авторизация
  LOGIN_CODE_REQUESTED: { label: 'Запрошен код входа', category: 'auth' },

  // ИИ-проверки и синхронизация
  LESSON_AI_CHECK_QUEUED: { label: 'ИИ-проверка запущена', category: 'ai' },
  KTALK_TASK_CREATED: { label: 'Задача Толка создана', category: 'ai' },
  KTALK_TASK_RETRIED: { label: 'Повторный анализ Толка', category: 'ai' },
  KTALK_MANUAL_SYNC: { label: 'Синхронизация с Толком', category: 'ai' },
  ANALYTICS_EXPORTED_EXCEL: { label: 'Экспорт в Excel', category: 'ai' },

  // Справочники, восстановление, кураторы
  TEACHER_CREATED: { label: 'Добавлен преподаватель', category: 'update' },
  GROUP_CREATED: { label: 'Добавлена учебная группа', category: 'update' },
  LESSON_EXTERNAL_ADDED: { label: 'Внешняя лекция добавлена', category: 'update' },
  LESSON_UPDATED: { label: 'Карточка обновлена', category: 'update' },
  LESSON_RESTORED: { label: 'Занятие восстановлено', category: 'update' },
  KTALK_RECORDING_RESTORED: { label: 'Встреча восстановлена', category: 'update' },
  CURATOR_ADDED: { label: 'Куратор добавлен', category: 'update' },
  CURATOR_ROLE_CHANGED: { label: 'Роль куратора изменена', category: 'update' },
  CURATOR_STATUS_CHANGED: { label: 'Статус куратора изменен', category: 'update' },
};

const CATEGORY_STYLES: Record<
  AuditActionCategory,
  { label: string; badgeClass: string; dotClass: string }
> = {
  error: {
    label: 'Ошибки и блокировки',
    badgeClass:
      'bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-200 border-rose-300 dark:border-rose-500/40',
    dotClass: 'bg-rose-500',
  },
  skip: {
    label: 'Скрытые / Пропущенные',
    badgeClass:
      'bg-orange-50 dark:bg-orange-950/40 text-orange-800 dark:text-orange-200 border-orange-300 dark:border-orange-500/40',
    dotClass: 'bg-orange-500',
  },
  archive: {
    label: 'Яндекс.Диск архив',
    badgeClass:
      'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-200 border-emerald-300 dark:border-emerald-500/40',
    dotClass: 'bg-emerald-500',
  },
  success: {
    label: 'Успешные действия',
    badgeClass:
      'bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-200 border-emerald-300 dark:border-emerald-500/40',
    dotClass: 'bg-emerald-500',
  },
  queue: {
    label: 'Очередь и настройки',
    badgeClass:
      'bg-sky-50 dark:bg-sky-950/40 text-sky-800 dark:text-sky-200 border-sky-300 dark:border-sky-500/40',
    dotClass: 'bg-sky-500',
  },
  rule: {
    label: 'Правила и критерии',
    badgeClass:
      'bg-purple-50 dark:bg-purple-950/40 text-purple-800 dark:text-purple-200 border-purple-300 dark:border-purple-500/40',
    dotClass: 'bg-purple-500',
  },
  auth: {
    label: 'Авторизация и доступ',
    badgeClass:
      'bg-teal-50 dark:bg-teal-500/15 text-teal-800 dark:text-teal-200 border-teal-300 dark:border-teal-500/40',
    dotClass: 'bg-teal-500',
  },
  ai: {
    label: 'ИИ и синхронизация',
    badgeClass:
      'bg-indigo-50 dark:bg-indigo-950/40 text-indigo-800 dark:text-indigo-200 border-indigo-300 dark:border-indigo-500/40',
    dotClass: 'bg-indigo-500',
  },
  update: {
    label: 'Справочники и карточки',
    badgeClass:
      'bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-200 border-amber-300 dark:border-amber-500/40',
    dotClass: 'bg-amber-500',
  },
};

export function getAuditActionStyle(action: string): AuditActionStyle {
  const norm = (action || '').trim().toUpperCase();
  const known = ACTION_MAP[norm];

  if (known) {
    const cat = CATEGORY_STYLES[known.category];
    return {
      category: known.category,
      categoryLabel: cat.label,
      label: known.label,
      badgeClass: cat.badgeClass,
      dotClass: cat.dotClass,
    };
  }

  // Динамическое определение категории по префиксу/суффиксу
  let dynamicCategory: AuditActionCategory = 'update';
  if (
    norm.includes('FAILED') ||
    norm.includes('ERROR') ||
    norm.includes('REJECTED') ||
    norm.includes('CRASHED') ||
    norm.includes('DELETED')
  ) {
    dynamicCategory = 'error';
  } else if (norm.includes('SKIPPED') || norm.includes('HIDDEN')) {
    dynamicCategory = 'skip';
  } else if (norm.includes('ARCHIVED') || norm.includes('COMPLETED')) {
    dynamicCategory = 'archive';
  } else if (norm.startsWith('PROMPT') || norm.startsWith('CRITERIA') || norm.includes('SETTINGS')) {
    dynamicCategory = 'rule';
  } else if (norm.startsWith('LOGIN') || norm.startsWith('AUTH')) {
    dynamicCategory = 'auth';
  } else if (norm.includes('QUEUE') || norm.includes('RETRY')) {
    dynamicCategory = 'queue';
  } else if (norm.includes('AI') || norm.includes('KTALK') || norm.includes('SYNC')) {
    dynamicCategory = 'ai';
  }

  const cat = CATEGORY_STYLES[dynamicCategory];
  return {
    category: dynamicCategory,
    categoryLabel: cat.label,
    label: norm.replace(/_/g, ' '),
    badgeClass: cat.badgeClass,
    dotClass: cat.dotClass,
  };
}

export function getRoleBadgeStyle(role: string): { label: string; badgeClass: string; dotClass: string } {
  const norm = (role || '').trim().toLowerCase();
  if (norm === 'senior_curator' || norm === 'senior') {
    return {
      label: 'Старший куратор',
      badgeClass:
        'bg-amber-100 dark:bg-amber-500/15 text-amber-900 dark:text-amber-200 border-amber-300 dark:border-amber-500/40',
      dotClass: 'bg-amber-500',
    };
  }
  if (norm === 'system') {
    return {
      label: 'Системный воркер',
      badgeClass:
        'bg-sky-100 dark:bg-sky-500/15 text-sky-900 dark:text-sky-200 border-sky-300 dark:border-sky-500/40',
      dotClass: 'bg-sky-500',
    };
  }
  return {
    label: 'Куратор',
    badgeClass:
      'bg-teal-100 dark:bg-teal-500/15 text-teal-900 dark:text-teal-200 border-teal-300 dark:border-teal-500/40',
    dotClass: 'bg-teal-500',
  };
}

export function getCuratorStatusBadgeStyle(status: string): { label: string; badgeClass: string; dotClass: string } {
  const norm = (status || '').trim().toLowerCase();
  if (norm === 'active') {
    return {
      label: 'Активен',
      badgeClass:
        'bg-emerald-100 dark:bg-emerald-500/15 text-emerald-800 dark:text-emerald-200 border-emerald-300 dark:border-emerald-500/40',
      dotClass: 'bg-emerald-500',
    };
  }
  return {
    label: 'Заблокирован',
    badgeClass:
      'bg-rose-100 dark:bg-rose-500/15 text-rose-800 dark:text-rose-200 border-rose-300 dark:border-rose-500/40',
    dotClass: 'bg-rose-500',
  };
}

export function getModelBadgeStyle(modelName: string): { badgeClass: string; dotClass: string } {
  const norm = (modelName || '').toLowerCase();
  if (norm.includes('ultra')) {
    return {
      badgeClass:
        'bg-purple-100 dark:bg-purple-500/15 text-purple-900 dark:text-purple-200 border-purple-300 dark:border-purple-500/40',
      dotClass: 'bg-purple-500',
    };
  }
  if (norm.includes('max')) {
    return {
      badgeClass:
        'bg-sky-100 dark:bg-sky-500/15 text-sky-900 dark:text-sky-200 border-sky-300 dark:border-sky-500/40',
      dotClass: 'bg-sky-500',
    };
  }
  if (norm.includes('pro')) {
    return {
      badgeClass:
        'bg-emerald-100 dark:bg-emerald-500/15 text-emerald-900 dark:text-emerald-200 border-emerald-300 dark:border-emerald-500/40',
      dotClass: 'bg-emerald-500',
    };
  }
  // Base fallback
  return {
    badgeClass:
      'bg-amber-100 dark:bg-amber-500/15 text-amber-900 dark:text-amber-200 border-amber-300 dark:border-amber-500/40',
    dotClass: 'bg-amber-500',
  };
}

export function getSourceTypeBadgeStyle(sourceType: string): { label: string; badgeClass: string } {
  const norm = (sourceType || '').trim().toLowerCase();
  if (norm === 'ktalk') {
    return {
      label: 'Контур.Толк',
      badgeClass:
        'bg-teal-100 dark:bg-teal-500/15 text-teal-800 dark:text-teal-200 border-teal-300 dark:border-teal-500/35',
    };
  }
  return {
    label: 'Внешняя ссылка',
    badgeClass:
      'bg-sky-100 dark:bg-sky-500/15 text-sky-800 dark:text-sky-200 border-sky-300 dark:border-sky-500/35',
  };
}
