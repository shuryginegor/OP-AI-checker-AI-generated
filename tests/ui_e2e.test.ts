import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { spawn, ChildProcess } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import { chromium, Browser } from 'playwright-core';
// @ts-ignore
import { DatabaseSync } from 'node:sqlite';

const ROOT_DIR = path.resolve(import.meta.dirname, '..');
const SENIOR_EMAIL = 'shurygin.egor2009@gmail.com';
const CURATOR_EMAIL = 'ui.curator@olympiadpractices.ru';

function getFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.listen(0, '127.0.0.1', () => {
      const addr = srv.address();
      if (!addr || typeof addr === 'string') {
        srv.close();
        reject(new Error('Не удалось получить свободный порт'));
        return;
      }
      const p = addr.port;
      srv.close(() => resolve(p));
    });
    srv.on('error', reject);
  });
}

function resolveBrowserExecutable(): string | undefined {
  if (process.env.PLAYWRIGHT_EXECUTABLE_PATH && fs.existsSync(process.env.PLAYWRIGHT_EXECUTABLE_PATH)) {
    return process.env.PLAYWRIGHT_EXECUTABLE_PATH;
  }
  const containerBin = '/ms-playwright/chrome-headless-shell-linux64/chrome-headless-shell';
  if (fs.existsSync(containerBin)) {
    return containerBin;
  }
  return undefined;
}

async function waitForServerReady(baseUrl: string, timeoutMs = 25_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${baseUrl}/api/config`);
      if (res.ok) return;
    } catch {}
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error(`UI-сервер ${baseUrl} не ответил за ${timeoutMs} мс`);
}

function readLatestOtpFromDb(dataDir: string, email: string): string {
  const db = new DatabaseSync(path.join(dataDir, 'app_database.sqlite'));
  try {
    const row = db.prepare(
      `SELECT code FROM otp_codes WHERE LOWER(email) = LOWER(?) AND purpose = 'login' AND used = 0 ORDER BY id DESC LIMIT 1`
    ).get(email) as { code?: string } | undefined;
    assert.ok(row?.code, `OTP код для ${email} не найден в SQLite`);
    return row.code;
  } finally {
    db.close();
  }
}

function seedCompletedLecture(
  dataDir: string,
  taskId: string,
  teacherName: string,
  groupName = '10 класс',
  subject = 'Олимпиадная химия'
): void {
  const db = new DatabaseSync(path.join(dataDir, 'app_database.sqlite'));
  try {
    const lessonId = `les_${taskId}`;
    const ydUrl = `https://disk.yandex.ru/d/${taskId}`;
    const now = new Date().toISOString();

    db.prepare(`INSERT OR IGNORE INTO teachers (name, full_name, subject) VALUES (?, ?, ?)`).run(
      teacherName,
      teacherName,
      subject
    );
    const tRow = db.prepare(`SELECT id FROM teachers WHERE name = ?`).get(teacherName) as { id?: number } | undefined;
    const teacherId = tRow?.id ?? null;

    if (teacherId !== null) {
      db.prepare(`INSERT OR IGNORE INTO teacher_groups (teacher_id, group_name, subject) VALUES (?, ?, ?)`).run(
        teacherId,
        groupName,
        subject
      );
    }
    const gRow =
      teacherId !== null
        ? (db.prepare(`SELECT id FROM teacher_groups WHERE teacher_id = ? AND group_name = ?`).get(teacherId, groupName) as
            | { id?: number }
            | undefined)
        : undefined;
    const groupId = gRow?.id ?? null;

    db.prepare(`
      INSERT OR REPLACE INTO lessons (
        id, source_type, recording_key, ktalk_url, title, description, lesson_date, duration,
        teacher_id, teacher_name, group_id, group_name, subject, organizer_name,
        yandex_disk_folder_path, yandex_folder_url, has_video, has_transcript,
        archive_status, archive_progress_pct, is_hidden, latest_task_id, created_at, updated_at
      ) VALUES (?, 'external', NULL, ?, ?, ?, '2026-11-15 17:30', '1 ч 15 мин', ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, 'ready', 100, 0, ?, ?, ?)
    `).run(
      lessonId,
      `https://olymp.ktalk.ru/recordings/${taskId}`,
      `${subject} · ${teacherName}`,
      'Разбор олимпиадных задач',
      teacherId,
      teacherName,
      groupId,
      groupName,
      subject,
      teacherName,
      `disk:/Олимпиадные Практики/${taskId}`,
      ydUrl,
      taskId,
      now,
      now
    );

    db.prepare(`
      INSERT OR REPLACE INTO lecture_tasks (
        id, lesson_id, lecture_url, teacher_name, subject, group_name, date, total_score,
        status, progress_pct, curator_email, critical_violations, positive_highlights,
        recommendations, criteria_data, talk_metadata, is_corrupted, applicable_count,
        earned_points, max_points, ai_model, token_usage_json, frames_uploaded,
        frames_planned, model_attempts_json, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      taskId,
      lessonId,
      ydUrl,
      teacherName,
      subject,
      groupName,
      '2026-11-15 17:30',
      95,
      'completed',
      100,
      SENIOR_EMAIL,
      JSON.stringify([]),
      JSON.stringify(['Глубокий разбор задач']),
      JSON.stringify(['Продолжать в том же темпе']),
      JSON.stringify([
        {
          id: 1,
          text: 'Преподаватель уверенно ведёт разбор',
          category: 'Педагогика',
          passed: true,
          notApplicable: false,
          score: 5,
          penaltyScore: 0,
          timecodes: [],
          comment: 'Выполнено полностью',
          quote: '«Рассмотрим реакцию окисления»'
        }
      ]),
      JSON.stringify({
        title: subject,
        recordingKey: taskId,
        aiModel: 'GigaChat-2-Max',
        framesUploaded: 18,
        framesPlanned: 20
      }),
      0,
      1,
      5,
      5,
      'GigaChat-2-Max',
      JSON.stringify({
        promptTokens: 41200,
        completionTokens: 1300,
        totalTokens: 42500,
        configuredBudgetTokens: 128000,
        transcriptTrimmed: false
      }),
      18,
      20,
      JSON.stringify([
        { model: 'GigaChat-2-Pro', status: 'failed', reason: '429 Too Many Requests' },
        { model: 'GigaChat-2-Max', status: 'completed', totalTokens: 42500 }
      ]),
      now
    );
  } finally {
    db.close();
  }
}

function seedActiveQueueLessons(dataDir: string): void {
  const dbSeed = new DatabaseSync(path.join(dataDir, 'app_database.sqlite'));
  try {
    const tRun = new Date(Date.now() - 2000).toISOString();
    const tQueue = new Date(Date.now() - 1000).toISOString();

    dbSeed.prepare(`
      INSERT OR REPLACE INTO lessons (
        id, source_type, title, lesson_date, teacher_name, group_name, subject,
        yandex_folder_url, has_video, archive_status, archive_progress_pct,
        is_hidden, latest_task_id, created_at, updated_at
      ) VALUES (?, 'ktalk', ?, '2026-11-15 18:00', ?, ?, ?, ?, 1, 'ready', 100, 0, ?, ?, ?)
    `).run(
      'les_ui_running_1',
      'Разбор геометрии (в процессе)',
      'Идёт Проверка',
      '10 класс',
      'Математика',
      'https://disk.yandex.ru/d/ui_running_1',
      'lec_ui_running_1',
      tRun,
      tRun
    );
    dbSeed.prepare(`
      INSERT OR REPLACE INTO lecture_tasks (
        id, lesson_id, lecture_url, teacher_name, subject, group_name, date, status, progress_pct, curator_email, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      'lec_ui_running_1',
      'les_ui_running_1',
      'https://disk.yandex.ru/d/ui_running_1',
      'Идёт Проверка',
      'Математика',
      '10 класс',
      '2026-11-15 18:00',
      'analyzing',
      85,
      'other.curator@olympiadpractices.ru',
      tRun
    );

    dbSeed.prepare(`
      INSERT OR REPLACE INTO lessons (
        id, source_type, title, lesson_date, teacher_name, group_name, subject,
        yandex_folder_url, has_video, archive_status, archive_progress_pct,
        is_hidden, latest_task_id, created_at, updated_at
      ) VALUES (?, 'ktalk', ?, '2026-11-15 18:05', ?, ?, ?, ?, 1, 'ready', 100, 0, ?, ?, ?)
    `).run(
      'les_ui_queued_2',
      'Термодинамика (в очереди)',
      'Вторая В Очереди',
      '11 класс',
      'Физика',
      'https://disk.yandex.ru/d/ui_queued_2',
      'lec_ui_queued_2',
      tQueue,
      tQueue
    );
    dbSeed.prepare(`
      INSERT OR REPLACE INTO lecture_tasks (
        id, lesson_id, lecture_url, teacher_name, subject, group_name, date, status, progress_pct, curator_email, created_at
      ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    `).run(
      'lec_ui_queued_2',
      'les_ui_queued_2',
      'https://disk.yandex.ru/d/ui_queued_2',
      'Вторая В Очереди',
      'Физика',
      '11 класс',
      '2026-11-15 18:05',
      'pending',
      0,
      'other.curator@olympiadpractices.ru',
      tQueue
    );
  } finally {
    dbSeed.close();
  }
}

describe('E2E UI тесты в Headless Chromium (Playwright)', () => {
  let tempDataDir: string;
  let port: number;
  let baseUrl: string;
  let serverProc: ChildProcess;
  let browser: Browser;

  before(async () => {
    tempDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'olymp_ui_test_'));
    port = await getFreePort();
    baseUrl = `http://127.0.0.1:${port}`;

    const hasDist = fs.existsSync(path.join(ROOT_DIR, 'dist', 'index.html'));
    const venvPy = path.join(ROOT_DIR, '.venv', 'bin', 'python3');
    const pyBin = fs.existsSync(venvPy) ? venvPy : 'python3';
    serverProc = spawn(pyBin, ['app_server.py'], {
      cwd: ROOT_DIR,
      env: {
        ...process.env,
        PORT: String(port),
        NODE_ENV: hasDist ? 'production' : 'development',
        APP_DEV_MODE: hasDist ? '0' : '1',
        DISABLE_HMR: 'true',
        DB_TYPE: 'sqlite',
        APP_DATA_DIR: tempDataDir,
        TESTING_MODE: 'false',
        TALK_API_KEY: '',
        TALK_DOMAIN: '',
        KTALK_DOMAIN: '',
        GIGACHAT_CREDENTIALS: '',
        YANDEX_DISK_TOKEN: '',
        SMTP_HOST: '',
        SMTP_USER: '',
        SMTP_PASS: '',
        BOT_TOKEN: ''
      },
      stdio: ['ignore', 'pipe', 'pipe']
    });

    await waitForServerReady(baseUrl);

    // Добавляем обычного куратора и завершённую лекцию Анны Фокиной в изолированную БД
    const db = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
    try {
      db.prepare(`
        INSERT OR IGNORE INTO curators (id, email, full_name, role, status, added_by, created_at)
        VALUES (?, ?, ?, 'curator', 'active', 'test', ?)
      `).run('cur_ui_1', CURATOR_EMAIL, 'Куратор Интерфейса', new Date().toISOString());
    } finally {
      db.close();
    }
    seedCompletedLecture(tempDataDir, 'lec_ui_fokina', 'Анна Фокина', '10 класс ХимБио', 'Олимпиадная химия');

    const executablePath = resolveBrowserExecutable();
    browser = await chromium.launch({
      headless: true,
      executablePath,
      args: [
        '--no-sandbox',
        '--disable-dev-shm-usage',
        '--use-gl=angle',
        '--use-angle=swiftshader',
        '--enable-unsafe-swiftshader'
      ]
    });
  });

  after(async () => {
    if (browser) {
      await browser.close().catch(() => {});
    }
    if (serverProc && !serverProc.killed) {
      serverProc.kill('SIGTERM');
      await new Promise<void>(resolve => {
        const t = setTimeout(() => {
          try { serverProc.kill('SIGKILL'); } catch {}
          resolve();
        }, 3000);
        serverProc.once('exit', () => {
          clearTimeout(t);
          resolve();
        });
      });
    }
    fs.rmSync(tempDataDir, { recursive: true, force: true });
  });

  it('Старший куратор: единый реестр карточек, фильтрация, аналитика, лимиты моделей и перепроверка; обычный куратор: RBAC-скрытие', async () => {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: 'light' });
    const page = await context.newPage();

    const pageErrors: string[] = [];
    const server500s: string[] = [];
    page.on('pageerror', err => pageErrors.push(err.message));
    page.on('response', res => {
      if (res.status() >= 500 && !res.url().includes('/api/ai/status')) {
        server500s.push(`${res.status()} ${res.url()}`);
      }
    });

    // 1. Вход старшего куратора по Email OTP
    await page.goto(baseUrl, { waitUntil: 'networkidle' });
    await page.getByPlaceholder('curator@olympiadpractices.ru').fill(SENIOR_EMAIL);
    await page.getByRole('button', { name: /Получить код подтверждения/i }).click();
    await page.getByPlaceholder('000000').waitFor({ state: 'visible' });

    const seniorOtp = readLatestOtpFromDb(tempDataDir, SENIOR_EMAIL);
    await page.getByPlaceholder('000000').fill(seniorOtp);
    await page.getByRole('button', { name: /Войти в личный кабинет/i }).click();

    // 2. Проверяем видимость всех вкладок новой единой платформы и отсутствие Брендбука
    await page.getByTestId('tab-dashboard').waitFor({ state: 'visible' });
    await page.getByTestId('tab-registry').waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Аналитика/i }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Правила проверки/i }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Управление кураторами/i }).waitFor({ state: 'visible' });
    const aiTabBtn = page.getByRole('button', { name: /Лимиты и модели/i });
    await aiTabBtn.waitFor({ state: 'visible' });
    await page.getByTestId('tab-yandex-disk').waitFor({ state: 'visible' });
    assert.equal(await page.getByRole('button', { name: /Брендбук/i }).count(), 0);

    // 1b. Проверяем системную светлую тему по умолчанию и работу переключателя тем
    await page.getByTestId('theme-switcher').waitFor({ state: 'visible' });
    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('dark')), false);
    await page.getByTestId('theme-btn-dark').click();
    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('dark')), true);
    await page.getByTestId('theme-btn-light').click();
    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('dark')), false);
    await page.getByTestId('theme-btn-system').click();
    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('dark')), false);

    const seniorNavButtons = page.locator('header nav button');
    const seniorTabOrder = await seniorNavButtons.allInnerTexts();
    const seniorNormalized = seniorTabOrder.map((t) => t.replace(/\s+/g, ' ').trim());
    assert.equal(seniorNormalized.length, 10);
    assert.match(seniorNormalized[0], /^Дашборд проверок/);
    assert.match(seniorNormalized[1], /^Реестр занятий/);
    assert.match(seniorNormalized[2], /^Аналитика/);
    assert.match(seniorNormalized[3], /^Лимиты и модели/);
    assert.match(seniorNormalized[4], /^Яндекс\.Диск/);
    assert.match(seniorNormalized[5], /^Критерии оценки/);
    assert.match(seniorNormalized[6], /^Правила проверки/);
    assert.match(seniorNormalized[7], /^Управление критериями/);
    assert.match(seniorNormalized[8], /^Управление кураторами/);
    assert.match(seniorNormalized[9], /^История действий/);

    // Проверяем иконки перед названием и цветовую дифференциацию (shared=teal, senior=amber)
    assert.equal(await page.locator('header nav button svg').count(), 10);
    for (const idx of [0, 1, 2, 5]) {
      assert.equal(await seniorNavButtons.nth(idx).getAttribute('data-access-scope'), 'shared');
      const cls = (await seniorNavButtons.nth(idx).getAttribute('class')) || '';
      assert.match(cls, /teal-/);
    }
    for (const idx of [3, 4, 6, 7, 8, 9]) {
      assert.equal(await seniorNavButtons.nth(idx).getAttribute('data-access-scope'), 'senior');
      const cls = (await seniorNavButtons.nth(idx).getAttribute('class')) || '';
      assert.match(cls, /amber-/);
    }

    // 2b. Проверяем дашборд проверок (KPI, карточка Анны Фокиной, модалка отчёта)
    await page.getByTestId('dashboard-kpi-grid').waitFor({ state: 'visible' });
    await page.getByTestId('dashboard-card-lec_ui_fokina').waitFor({ state: 'visible' });
    await page.getByTestId('dashboard-card-lec_ui_fokina').getByText('95 / 100').waitFor({ state: 'visible' });
    await page.getByTestId('dashboard-card-lec_ui_fokina').getByText('GigaChat-2-Max').waitFor({ state: 'visible' });
    await page.getByTestId('open-report-btn-lec_ui_fokina').click();
    await page.getByTestId('detail-report-modal').waitFor({ state: 'visible' });
    await page.getByTestId('detail-report-modal').getByText('Оценка урока').waitFor({ state: 'visible' });
    await page.getByTestId('close-detail-report-btn').click();

    // 3. Добавляем активную и ожидающую карточки -> переходим в Реестр занятий
    seedActiveQueueLessons(tempDataDir);
    await page.reload({ waitUntil: 'networkidle' });
    await page.getByTestId('tab-registry').click();

    const queuedCard = page.getByTestId('lesson-card-les_ui_queued_2');
    await queuedCard.waitFor({ state: 'visible' });
    await queuedCard.getByText('Очередь #1').waitFor({ state: 'visible' });
    assert.equal(await page.getByText(/\bFIFO\b/i).count(), 0);

    // 4. Проверяем карточку Анны Фокиной (оценка, ссылка Яндекс.Диска, модель и токены для Senior)
    const fokinaCard = page.getByTestId('lesson-card-lec_ui_fokina'.replace('lec_', 'les_lec_'));
    await fokinaCard.waitFor({ state: 'visible' });
    await fokinaCard.getByText('95 / 100').waitFor({ state: 'visible' });
    await fokinaCard.getByText('GigaChat-2-Max').waitFor({ state: 'visible' });
    await fokinaCard.getByText(/42\s*500\s*ток\./).waitFor({ state: 'visible' });
    await fokinaCard.getByRole('link', { name: /Открыть папку/i }).waitFor({ state: 'visible' });
    await fokinaCard.getByRole('button', { name: /Перепроверить/i }).waitFor({ state: 'visible' });

    // 5. Проверка фильтрации по преподавателю в реестре и модалки добавления внешнего занятия
    await page.getByLabel('Фильтр по преподавателю').selectOption('Анна Фокина');
    await fokinaCard.waitFor({ state: 'visible' });
    assert.equal(await queuedCard.count(), 0);
    await page.getByTitle('Сбросить фильтры').click();
    await queuedCard.waitFor({ state: 'visible' });

    await page.getByTestId('add-external-lesson-btn').click();
    await page.getByPlaceholder(/https:\/\/disk\.yandex\.ru\/d\//i).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: 'Отмена', exact: true }).click();

    // 6. Проверяем вкладку «Аналитика» (сводка по преподавателям и группам + Excel + drill-down в реестр)
    await page.getByRole('button', { name: /Аналитика/i }).click();
    await page.getByText(/Аналитика по преподавателям и группам/i).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Выгрузить в Excel/i }).waitFor({ state: 'visible' });
    const fokinaAnalyticsRow = page.locator('tbody tr', { hasText: 'Анна Фокина' }).first();
    await fokinaAnalyticsRow.waitFor({ state: 'visible' });
    await fokinaAnalyticsRow.click();
    // Drill-down переводит в Реестр с фильтром по Анне Фокиной
    await fokinaCard.waitFor({ state: 'visible' });
    await page.getByTitle('Сбросить фильтры').click();

    // 7. Открываем детальный отчёт с карточки Фокиной
    await fokinaCard.getByRole('button', { name: /Открыть отчёт/i }).click();
    await page.getByText(/Критический контроль пройден: критических нарушений не выявлено/i).waitFor({ state: 'visible' });
    await page.getByText(/Расход ресурсов на проверку/i).waitFor({ state: 'visible' });
    await page.getByText(/Модель:\s*GigaChat-2-Max/i).first().waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Отправить на перепроверку/i }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Закрыть отчет/i }).click();

    // 8. Вкладки «Правила проверки» и «Лимиты и модели» (изменение лимита на 192k + сохранение после reload)
    await page.getByRole('button', { name: /Правила проверки/i }).click();
    await page.getByText(/Что означает каждая вкладка и кнопка:/i).waitFor({ state: 'visible' });

    await aiTabBtn.click();
    await page.getByText(/Расчётный лимит токенов на одно занятие/i).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: '192k', exact: true }).click();
    await page.getByRole('button', { name: /Сохранить лимит/i }).click();
    await page.getByText(/192\s*000 токенов.*сохранены/i).waitFor({ state: 'visible' });

    await page.reload({ waitUntil: 'networkidle' });
    await page.getByRole('button', { name: /Лимиты и модели/i }).click();
    const limitNumberInput = page.locator('input[type="number"]').first();
    await limitNumberInput.waitFor({ state: 'visible' });
    assert.equal(await limitNumberInput.inputValue(), '192000');

    // 8b. Вкладка «Яндекс.Диск» (старший куратор задаёт корневую папку, режим теста и видит перенесённые лекции с цветами)
    const dbRouteSeed = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
    try {
      const nowIso = new Date().toISOString();
      dbRouteSeed.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, title, parsed_lesson_title, lesson_date, teacher_name, group_name, subject,
          yandex_disk_folder_path, yandex_folder_url, has_video, has_transcript,
          routing_status, routing_details, matched_group_folder, matched_subgroup_folder,
          archive_status, archive_progress_pct, is_hidden, created_at, updated_at
        ) VALUES (?, 'ktalk', ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, 'ready', 100, 0, ?, ?)
      `).run(
        'les_yd_exact_1',
        'Золотое Сечение:Экономика - Основная группа:Выбор потребителя',
        'Выбор потребителя',
        '2026-12-05 14:30',
        'Анна Фокина',
        'Экономика - Основная группа',
        'Экономика',
        'disk:/2026-2027/Золотое Сечение/Экономика - Основная группа/Выбор_потребителя_2026-12-05_14-30_Анна_Фокина',
        'https://disk.yandex.ru/d/yd_exact_1',
        'exact',
        'Точное совпадение по формату: «Золотое Сечение» -> «Экономика - Основная группа».',
        'Золотое Сечение',
        'Экономика - Основная группа',
        nowIso,
        nowIso
      );
      dbRouteSeed.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, title, parsed_lesson_title, lesson_date, teacher_name, group_name, subject,
          yandex_disk_folder_path, yandex_folder_url, has_video, has_transcript,
          routing_status, routing_details, matched_group_folder, matched_subgroup_folder,
          archive_status, archive_progress_pct, is_hidden, created_at, updated_at
        ) VALUES (?, 'ktalk', ?, ?, ?, ?, ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, 'ready', 100, 0, ?, ?)
      `).run(
        'les_yd_fuzzy_2',
        'Золотое Сечние : Эканомика Асновная : Теория фирмы',
        'Теория фирмы',
        '2026-12-05 16:00',
        'Иван Петров',
        'Экономика - Основная группа',
        'Экономика',
        'disk:/2026-2027/Золотое Сечение/Экономика - Основная группа/Теория_фирмы_2026-12-05_16-00_Иван_Петров',
        'https://disk.yandex.ru/d/yd_fuzzy_2',
        'fuzzy',
        'Подобрана папка «Золотое Сечение» -> «Экономика - Основная группа» (уверенность 89%).',
        'Золотое Сечение',
        'Экономика - Основная группа',
        nowIso,
        nowIso
      );
      dbRouteSeed.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, title, parsed_lesson_title, lesson_date, teacher_name, group_name, subject,
          yandex_disk_folder_path, yandex_folder_url, has_video, has_transcript,
          routing_status, routing_details, matched_group_folder, matched_subgroup_folder,
          archive_status, archive_progress_pct, is_hidden, created_at, updated_at
        ) VALUES (?, 'ktalk', ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?, NULL, NULL, 'ready', 100, 0, ?, ?)
      `).run(
        'les_yd_unsorted_3',
        'Созвон методистов без школы',
        'Созвон методистов без школы',
        '2026-12-05 18:00',
        'Мария Сидорова',
        'Общее',
        'Общее',
        'disk:/2026-2027/unsorted/Созвон_методистов_2026-12-05_18-00_Мария_Сидорова',
        'https://disk.yandex.ru/d/yd_unsorted_3',
        'unsorted',
        'Не удалось подобрать папку на Яндекс.Диске — направлено в disk:/2026-2027/unsorted.',
        nowIso,
        nowIso
      );
    } finally {
      dbRouteSeed.close();
    }

    await page.getByTestId('tab-yandex-disk').click();
    const formatGuide = page.getByTestId('yd-ktalk-format-guide');
    await formatGuide.waitFor({ state: 'visible' });
    await formatGuide.getByText(/Группа:Подгруппа:Название занятия/).waitFor({ state: 'visible' });
    const ydFolderInput = page.getByTestId('yd-root-folder-input');
    await ydFolderInput.waitFor({ state: 'visible' });
    assert.equal(await ydFolderInput.getAttribute('placeholder'), 'disk:/Олимпиадные практики/2026-2027');
    await ydFolderInput.fill('disk:/Архив_Олимпиад_2026');
    await page.locator('input[name="ydTestingPolicy"][value="test"]').check();
    await page.getByTestId('yd-save-settings-btn').click();
    await page.getByText(/Настройки Яндекс\.Диска сохранены/i).waitFor({ state: 'visible' });

    // Проверяем блок перенесённых лекций и цветовую разметку (exact / fuzzy / unsorted)
    const transferredSec = page.getByTestId('yd-transferred-section');
    await transferredSec.waitFor({ state: 'visible' });
    await transferredSec.getByTestId('yd-transfer-row-les_yd_exact_1').waitFor({ state: 'visible' });
    await transferredSec.getByTestId('yd-transfer-row-les_yd_fuzzy_2').waitFor({ state: 'visible' });
    await transferredSec.getByTestId('yd-transfer-row-les_yd_unsorted_3').waitFor({ state: 'visible' });

    await transferredSec.getByTestId('yd-routing-filter-fuzzy').click();
    await transferredSec.getByTestId('yd-transfer-row-les_yd_fuzzy_2').waitFor({ state: 'visible' });
    assert.equal(await transferredSec.getByTestId('yd-transfer-row-les_yd_exact_1').count(), 0);
    assert.equal(await transferredSec.getByTestId('yd-transfer-row-les_yd_unsorted_3').count(), 0);

    await transferredSec.getByTestId('yd-routing-filter-unsorted').click();
    await transferredSec.getByTestId('yd-transfer-row-les_yd_unsorted_3').waitFor({ state: 'visible' });
    assert.equal(await transferredSec.getByTestId('yd-transfer-row-les_yd_fuzzy_2').count(), 0);
    await transferredSec.getByTestId('yd-routing-filter-all').click();

    await page.getByTestId('yd-tree-section').waitFor({ state: 'visible' });

    await page.reload({ waitUntil: 'networkidle' });
    await page.getByTestId('tab-yandex-disk').click();
    await page.getByTestId('yd-root-folder-input').waitFor({ state: 'visible' });
    assert.equal(await page.getByTestId('yd-root-folder-input').inputValue(), 'disk:/Архив_Олимпиад_2026');

    // 8c. Проверяем вкладку «История действий» и цветовую разметку событий
    await page.getByRole('button', { name: /История действий/i }).click();
    await page.getByText(/История действий кураторов и проверок/i).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: 'Все события' }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: 'Ошибки и сбои' }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: 'События Диска' }).waitFor({ state: 'visible' });
    const auditBadges = page.locator('[data-testid^="audit-badge-"]');
    assert.ok((await auditBadges.count()) > 0);

    // 9. Возврат в реестр и запуск перепроверки из отчёта Анны Фокиной
    await page.getByTestId('tab-registry').click();
    await page.getByTestId('lesson-card-les_lec_ui_fokina').getByRole('button', { name: /Открыть отчёт/i }).click();
    await page.getByRole('button', { name: /Отправить на перепроверку/i }).click();
    await page.getByText(/Лекция возвращена в очередь/i).waitFor({ state: 'visible' });

    const queueDrainDeadline = Date.now() + 15_000;
    while (Date.now() < queueDrainDeadline) {
      const dbPoll = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
      let stillQueuedOrRunning = 0;
      try {
        const row = dbPoll.prepare(
          `SELECT COUNT(*) AS cnt FROM lecture_tasks WHERE id IN ('lec_ui_fokina', 'lec_ui_queued_2') AND status IN ('pending', 'downloading', 'extracting', 'uploading', 'analyzing')`
        ).get() as { cnt: number };
        stillQueuedOrRunning = row.cnt;
      } finally {
        dbPoll.close();
      }
      if (stillQueuedOrRunning === 0) break;
      await page.waitForTimeout(250);
    }
    await page.waitForTimeout(250);

    // 10. Добавляем завершённую карточку Ивана Петрова и свежую ожидающую карточку, проверяем кабинет обычного куратора
    seedCompletedLecture(tempDataDir, 'lec_ui_curator_view', 'Иван Петров', '11 класс Всеросс', 'Олимпиадная математика');
    seedActiveQueueLessons(tempDataDir);

    await page.getByTitle('Выйти из аккаунта').click();
    await page.getByPlaceholder('curator@olympiadpractices.ru').fill(CURATOR_EMAIL);
    await page.getByRole('button', { name: /Получить код подтверждения/i }).click();
    await page.getByPlaceholder('000000').waitFor({ state: 'visible' });
    const curatorOtp = readLatestOtpFromDb(tempDataDir, CURATOR_EMAIL);
    await page.getByPlaceholder('000000').fill(curatorOtp);
    await page.getByRole('button', { name: /Войти в личный кабинет/i }).click();

    await page.getByTestId('tab-dashboard').waitFor({ state: 'visible' });
    await page.getByTestId('tab-registry').waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Аналитика/i }).waitFor({ state: 'visible' });
    await page.getByRole('button', { name: /Критерии оценки/i }).waitFor({ state: 'visible' });
    assert.equal(await page.getByRole('button', { name: /Лимиты и модели/i }).count(), 0);
    assert.equal(await page.getByTestId('tab-yandex-disk').count(), 0);
    assert.equal(await page.getByRole('button', { name: /Управление кураторами/i }).count(), 0);
    assert.equal(await page.getByRole('button', { name: /Правила проверки/i }).count(), 0);
    assert.equal(await page.getByRole('button', { name: /История действий/i }).count(), 0);
    assert.equal(await page.getByRole('button', { name: /Брендбук/i }).count(), 0);

    // Переходим в Реестр занятий для проверки карточек
    await page.getByTestId('tab-registry').click();

    await page.getByTestId('lesson-card-les_ui_queued_2').getByText('Очередь #1').waitFor({ state: 'visible' });

    const petrovCard = page.getByTestId('lesson-card-les_lec_ui_curator_view');
    await petrovCard.waitFor({ state: 'visible' });
    // Модель видна, но счётчик токенов скрыт для обычного куратора
    await petrovCard.getByText('GigaChat-2-Max').waitFor({ state: 'visible' });
    assert.equal(await petrovCard.getByText(/ток\./).count(), 0);

    await petrovCard.getByRole('button', { name: /Открыть отчёт/i }).click();
    await page.getByText(/Модель:\s*GigaChat-2-Max/i).first().waitFor({ state: 'visible' });
    assert.equal(await page.getByText(/Расход ресурсов на проверку/i).count(), 0);

    assert.deepEqual(pageErrors, [], `Обнаружены JS-ошибки на странице: ${pageErrors.join('; ')}`);
    assert.deepEqual(server500s, [], `Обнаружены 5xx ответы сервера: ${server500s.join('; ')}`);

    await context.close();
  });

  it('Отображает полный текст ошибок Яндекс.Диска и ИИ, баннер отсутствия токена и статус тестового режима', async () => {
    const dbErr = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
    const longYdError =
      'Яндекс.Диск отклонил запрос загрузки (HTTP 507 Insufficient Storage): ' +
      'Недостаточно свободного места на диске. ' +
      'Подробный код диагностики: YD_QUOTA_EXCEEDED_END_MARKER_9911.';
    const longAiError =
      'Ошибка ИИ-проверки: Превышен лимит запросов GigaChat (HTTP 429) на этапе analyzing — END_AI_ERR_MARKER_7722.';
    try {
      const now = new Date().toISOString();
      dbErr.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, ktalk_url, title, lesson_date, teacher_name, group_name, subject,
          archive_status, archive_progress_pct, archive_error, is_hidden, created_at, updated_at
        ) VALUES (?, 'ktalk', ?, ?, '2026-12-05 14:00', ?, ?, ?, 'failed', 100, ?, 0, ?, ?)
      `).run(
        'les_ui_yd_full_err',
        'https://olymp.ktalk.ru/recordings/rec_ui_err',
        'Лекция с длинной ошибкой Диска',
        'Ошибка Диска',
        '10 класс',
        'Математика',
        longYdError,
        now,
        now
      );

      dbErr.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, ktalk_url, title, lesson_date, teacher_name, group_name, subject,
          archive_status, archive_progress_pct, archive_error, is_hidden, created_at, updated_at
        ) VALUES (?, 'ktalk', ?, ?, '2026-11-01 10:00', ?, ?, ?, 'skipped_test', 0, ?, 0, ?, ?)
      `).run(
        'les_ui_skipped_test',
        'https://olymp.ktalk.ru/recordings/rec_ui_skip',
        'Старая лекция в режиме теста',
        'Пропущенный Урок',
        '9 класс',
        'Физика',
        'Пропущено в тестовом режиме (TESTING_MODE=true): автоматически переносится только самая последняя лекция.',
        now,
        now
      );

      dbErr.prepare(`
        INSERT OR REPLACE INTO lessons (
          id, source_type, title, lesson_date, teacher_name, group_name, subject,
          yandex_folder_url, has_video, archive_status, archive_progress_pct, is_hidden, latest_task_id, created_at, updated_at
        ) VALUES (?, 'external', ?, '2026-12-04 12:00', ?, ?, ?, ?, 1, 'ready', 100, 0, ?, ?, ?)
      `).run(
        'les_ui_ai_err',
        'Лекция с ошибкой ИИ',
        'Ошибка ИИ',
        '11 класс',
        'Информатика',
        'https://disk.yandex.ru/d/ui_ai_err',
        'lec_ui_ai_err',
        now,
        now
      );
      dbErr.prepare(`
        INSERT OR REPLACE INTO lecture_tasks (
          id, lesson_id, lecture_url, teacher_name, subject, group_name, date, status, progress_pct,
          error_message, curator_email, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, '2026-12-04 12:00', 'failed', 100, ?, ?, ?)
      `).run(
        'lec_ui_ai_err',
        'les_ui_ai_err',
        'https://disk.yandex.ru/d/ui_ai_err',
        'Ошибка ИИ',
        'Информатика',
        '11 класс',
        longAiError,
        SENIOR_EMAIL,
        now
      );

      dbErr.prepare(`
        INSERT OR REPLACE INTO lecture_tasks (
          id, lesson_id, lecture_url, teacher_name, subject, group_name, date, total_score, status, progress_pct,
          is_corrupted, curator_email, created_at
        ) VALUES (?, NULL, ?, ?, ?, ?, '2026-12-03 16:00', NULL, 'completed', 100, 0, ?, ?)
      `).run(
        'lec_ui_legacy_null',
        'https://olymp.ktalk.ru/recordings/rec_legacy_null',
        'Старая Запись',
        'Экономика',
        '7-8 класс',
        SENIOR_EMAIL,
        now
      );
    } finally {
      dbErr.close();
    }

    const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: 'dark' });
    const page = await context.newPage();
    await page.goto(baseUrl, { waitUntil: 'networkidle' });

    // Проверяем логотип Олимпиадных Практик во вкладке браузера (favicon)
    const iconHref = await page.locator('link[rel="icon"]').first().getAttribute('href');
    assert.equal(iconHref, '/favicon.svg');
    const favRes = await fetch(`${baseUrl}/favicon.svg`);
    assert.equal(favRes.status, 200);
    const favText = await favRes.text();
    assert.match(favText, /<svg[\s\S]*olymp_grad_bg_favicon/);

    assert.equal(await page.evaluate(() => document.documentElement.classList.contains('dark')), true);
    await page.getByPlaceholder('curator@olympiadpractices.ru').fill(SENIOR_EMAIL);
    await page.getByRole('button', { name: /Получить код подтверждения/i }).click();
    await page.getByPlaceholder('000000').waitFor({ state: 'visible' });
    await page.getByPlaceholder('000000').fill(readLatestOtpFromDb(tempDataDir, SENIOR_EMAIL));
    await page.getByRole('button', { name: /Войти в личный кабинет/i }).click();

    // На дашборде старая запись без оценки НЕ помечается как «Требует внимания» или «Критический контроль пройден»
    const legacyCard = page.getByTestId('dashboard-card-lec_ui_legacy_null');
    await legacyCard.waitFor({ state: 'visible' });
    await legacyCard.getByText('Нет оценки', { exact: true }).waitFor({ state: 'visible' });
    await legacyCard.getByText('Отчёт не сохранён', { exact: true }).waitFor({ state: 'visible' });
    assert.equal(await legacyCard.getByText(/Требует внимания/i).count(), 0);
    assert.equal(await legacyCard.getByText(/Критический контроль пройден/i).count(), 0);

    // Фильтр ошибок на дашборде отображает задачу со сбоем ИИ и её полный текст
    await page.getByTestId('dashboard-filter-failed').click();
    const dashFailedCard = page.getByTestId('dashboard-card-lec_ui_ai_err');
    await dashFailedCard.waitFor({ state: 'visible' });
    await dashFailedCard.getByText(/END_AI_ERR_MARKER_7722/).waitFor({ state: 'visible' });

    // Переходим в Реестр занятий, где отображаются карточки уроков и баннер токена Диска
    await page.getByTestId('tab-registry').click();

    // Баннер об отсутствии YANDEX_DISK_TOKEN виден
    await page.getByTestId('yandex-token-missing-banner').waitFor({ state: 'visible' });

    // Полный текст ошибки Яндекс.Диска виден целиком на карточке и в модалке
    const ydErrCard = page.getByTestId('lesson-card-les_ui_yd_full_err');
    await ydErrCard.waitFor({ state: 'visible' });
    await ydErrCard.getByText(/YD_QUOTA_EXCEEDED_END_MARKER_9911/).waitFor({ state: 'visible' });
    await ydErrCard.getByRole('button', { name: /Весь текст/i }).click();
    const errModal = page.getByTestId('archive-error-modal');
    await errModal.waitFor({ state: 'visible' });
    await errModal.getByText(/YD_QUOTA_EXCEEDED_END_MARKER_9911/).waitFor({ state: 'visible' });
    await errModal.getByRole('button', { name: 'Закрыть', exact: true }).click();

    // Пропущенная в режиме теста карточка показывает статус и кнопку ручной выгрузки
    const skippedCard = page.getByTestId('lesson-card-les_ui_skipped_test');
    await skippedCard.waitFor({ state: 'visible' });
    await skippedCard.getByText('Пропущено в тестовом режиме', { exact: true }).waitFor({ state: 'visible' });
    await skippedCard.getByRole('button', { name: /Выгрузить/i }).waitFor({ state: 'visible' });

    // Полный текст ошибки ИИ виден целиком на карточке
    const aiErrCard = page.getByTestId('lesson-card-les_ui_ai_err');
    await aiErrCard.waitFor({ state: 'visible' });
    await aiErrCard.getByText(/END_AI_ERR_MARKER_7722/).waitFor({ state: 'visible' });

    await context.close();
  });
});
