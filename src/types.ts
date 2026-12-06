export interface CuratorUser {
  id: string;
  email: string;
  fullName: string;
  role: 'curator' | 'senior_curator';
  status: 'active' | 'blocked';
  addedBy?: string;
  createdAt?: string;
}

export interface TeacherItem {
  id: number;
  fullName: string;
  subject?: string;
  email?: string;
  login?: string;
  createdAt?: string;
}

export interface TeacherGroupItem {
  id: number;
  teacherId: number;
  teacherName: string;
  groupName: string;
  subject?: string;
  createdAt?: string;
}

export interface TokenUsageInfo {
  promptTokens?: number;
  completionTokens?: number;
  totalTokens?: number;
  transcriptTrimmed?: boolean;
  transcriptSentChars?: number;
  transcriptOriginalChars?: number;
  configuredBudgetTokens?: number;
}

export interface ModelAttemptInfo {
  model: string;
  status: string;
}

export interface LectureTask {
  id: string;
  lessonId?: string | null;
  lectureUrl: string;
  teacherName: string;
  subject: string;
  groupName: string;
  date: string;
  totalScore: number | null;
  status: 'pending' | 'downloading' | 'extracting' | 'uploading' | 'analyzing' | 'completed' | 'failed';
  progressPct: number;
  queuePosition?: number;
  curatorEmail?: string;
  criticalViolations: string[];
  positiveHighlights: string[];
  recommendations: string[];
  criteria: any[];
  talkMetadata?: Record<string, any> | null;
  isCorrupted?: boolean;
  rawBrokenResponse?: string;
  errorMessage?: string | null;
  additionalInfo?: string;
  applicableCount?: number;
  earnedPoints?: number;
  maxPoints?: number;
  aiModel?: string | null;
  tokenUsage?: TokenUsageInfo | null;
  framesUploaded?: number | null;
  framesPlanned?: number | null;
  modelAttempts?: ModelAttemptInfo[] | null;
  createdAt?: string;
}

export type LessonSourceType = 'ktalk' | 'external';
export type LessonArchiveStatus = 'pending' | 'downloading' | 'uploading' | 'publishing' | 'ready' | 'failed' | 'manual' | 'skipped_test';
export type LessonCardStatus = 'ready_for_check' | 'archiving' | 'archive_failed' | 'ai_in_progress' | 'checked' | 'ai_failed';
export type LessonRoutingStatus = 'exact' | 'fuzzy' | 'unsorted';

export interface LessonCardItem {
  id: string;
  sourceType: LessonSourceType;
  recordingKey?: string | null;
  ktalkUrl?: string | null;
  title: string;
  description?: string;
  lessonDate: string;
  duration?: string;
  teacherId?: number | null;
  teacherName: string;
  groupId?: number | null;
  groupName: string;
  subject: string;
  organizerName?: string;
  organizerEmail?: string;
  organizerLogin?: string;
  roomName?: string;
  yandexDiskFolderPath?: string;
  yandexFolderUrl?: string | null;
  yandexPublicKey?: string | null;
  yandexResourceId?: string | null;
  yandexVideoFile?: string | null;
  yandexTranscriptFile?: string | null;
  hasVideo?: boolean;
  hasTranscript?: boolean;
  routingStatus?: LessonRoutingStatus | null;
  routingDetails?: string | null;
  matchedGroupFolder?: string | null;
  matchedSubgroupFolder?: string | null;
  parsedLessonTitle?: string | null;
  archiveStatus: LessonArchiveStatus;
  archiveProgressPct: number;
  archiveError?: string | null;
  latestTaskId?: string | null;
  isHidden: boolean;
  hiddenBy?: string | null;
  hiddenAt?: string | null;
  createdAt?: string;
  updatedAt?: string;
  cardStatus: LessonCardStatus;
  latestTask?: LectureTask | null;
  checkUrl?: string | null;
}

export interface KtalkSyncStatusInfo {
  configured: boolean;
  domain: string;
  isSyncing: boolean;
  lastSyncedAt: string | null;
  lastError: string | null;
  lastAddedCount: number;
  lastFetchedCount: number;
}

export interface TeacherAnalyticsRow {
  teacherName: string;
  subjects: string[];
  groupsCount: number;
  groups: string[];
  totalLessons: number;
  readyOnDiskCount: number;
  checkedCount: number;
  avgScore: number | null;
  minScore: number | null;
  maxScore: number | null;
  criticalCount: number;
}

export interface GroupAnalyticsRow {
  teacherName: string;
  groupName: string;
  subject: string;
  totalLessons: number;
  readyOnDiskCount: number;
  checkedCount: number;
  avgScore: number | null;
  criticalCount: number;
}

export interface AnalyticsSummary {
  teacherStats: TeacherAnalyticsRow[];
  groupStats: GroupAnalyticsRow[];
  totals: {
    totalLessons: number;
    readyOnDisk: number;
    checkedCount: number;
    teachersCount: number;
  };
}
