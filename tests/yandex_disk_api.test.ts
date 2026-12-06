import { describe, it, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawn, ChildProcess } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import net from 'node:net';
import zlib from 'zlib';
// @ts-ignore
import { DatabaseSync } from 'node:sqlite';

const ROOT_DIR = path.resolve(import.meta.dirname, '..');
const SENIOR_EMAIL = 'shurygin.egor2009@gmail.com';
const CURATOR_EMAIL = 'yd.curator@olympiadpractices.ru';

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

async function waitForServerReady(baseUrl: string, timeoutMs = 20_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${baseUrl}/api/config`);
      if (res.ok) return;
    } catch {}
    await new Promise(r => setTimeout(r, 150));
  }
  throw new Error(`Сервер ${baseUrl} не ответил за ${timeoutMs} мс`);
}

async function waitForYandexDiskPythonReady(baseUrl: string, token: string, timeoutMs = 20_000): Promise<void> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const res = await fetch(`${baseUrl}/api/yandex-disk/status`, {
        headers: { Authorization: `Bearer ${token}` }
      });
      if (res.ok) return;
    } catch {}
    await new Promise(r => setTimeout(r, 200));
  }
  throw new Error(`Python-сервис Яндекс.Диска через ${baseUrl} не стал готов за ${timeoutMs} мс`);
}

function readLatestOtpFromDb(dataDir: string, email: string): string {
  const db = new DatabaseSync(path.join(dataDir, 'app_database.sqlite'));
  try {
    const row = db.prepare(
      `SELECT code FROM otp_codes WHERE LOWER(email) = LOWER(?) AND purpose = 'login' AND used = 0 ORDER BY id DESC LIMIT 1`
    ).get(email) as { code?: string } | undefined;
    assert.ok(row?.code, `OTP код для ${email} не найден в БД`);
    return row.code;
  } finally {
    db.close();
  }
}

async function loginViaOtp(baseUrl: string, dataDir: string, email: string): Promise<string> {
  const reqRes = await fetch(`${baseUrl}/api/auth/request-code`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email })
  });
  assert.equal(reqRes.status, 200);

  const code = readLatestOtpFromDb(dataDir, email);
  const verRes = await fetch(`${baseUrl}/api/auth/verify-code`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, code })
  });
  const verJson: any = await verRes.json();
  assert.equal(verRes.status, 200);
  assert.ok(verJson.token);
  return verJson.token;
}

async function stopServer(proc: ChildProcess | null): Promise<void> {
  if (!proc || proc.killed) return;
  proc.kill('SIGTERM');
  await new Promise<void>(resolve => {
    const t = setTimeout(() => {
      try { proc.kill('SIGKILL'); } catch {}
      resolve();
    }, 3500);
    proc.once('exit', () => {
      clearTimeout(t);
      resolve();
    });
  });
}

describe('API Яндекс.Диска, синхронизация «Не лекция», ИИ-проверка по ссылке Диска и бэкап БД', () => {
  let tempDataDir: string;
  let port: number;
  let baseUrl: string;
  let serverProc: ChildProcess | null = null;
  let seniorToken: string;
  let curatorToken: string;

  const spawnTestServer = async (dataDir: string, listenPort: number): Promise<ChildProcess> => {
    const venvPy = path.join(ROOT_DIR, '.venv', 'bin', 'python3');
    const pyBin = fs.existsSync(venvPy) ? venvPy : 'python3';
    const proc = spawn(pyBin, ['app_server.py'], {
      cwd: ROOT_DIR,
      env: {
        ...process.env,
        PORT: String(listenPort),
        NODE_ENV: 'production',
        APP_DEV_MODE: '0',
        DB_TYPE: 'sqlite',
        APP_DATA_DIR: dataDir,
        TESTING_MODE: 'false',
        TALK_API_KEY: '',
        TALK_DOMAIN: '',
        KTALK_DOMAIN: '',
        GIGACHAT_CREDENTIALS: '',
        YANDEX_DISK_TOKEN: '',
        YANDEX_DISK_FOLDER: 'disk:/Лекции КТалк Тест',
        SMTP_HOST: '',
        SMTP_USER: '',
        SMTP_PASS: '',
        BOT_TOKEN: ''
      },
      stdio: ['ignore', 'pipe', 'pipe']
    });
    await waitForServerReady(`http://127.0.0.1:${listenPort}`);
    return proc;
  };

  before(async () => {
    tempDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'olymp_yd_api_test_'));
    port = await getFreePort();
    baseUrl = `http://127.0.0.1:${port}`;
    serverProc = await spawnTestServer(tempDataDir, port);

    seniorToken = await loginViaOtp(baseUrl, tempDataDir, SENIOR_EMAIL);
    await waitForYandexDiskPythonReady(baseUrl, seniorToken);

    const addCurator = await fetch(`${baseUrl}/api/curators`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${seniorToken}`
      },
      body: JSON.stringify({
        email: CURATOR_EMAIL,
        fullName: 'Куратор Яндекс.Диска',
        role: 'curator'
      })
    });
    assert.equal(addCurator.status, 200);
    curatorToken = await loginViaOtp(baseUrl, tempDataDir, CURATOR_EMAIL);
  });

  after(async () => {
    await stopServer(serverProc);
    fs.rmSync(tempDataDir, { recursive: true, force: true });
  });

  it('1. Требует авторизацию на /api/yandex-disk/* (401 без токена) и разрешает доступ кураторам', async () => {
    const unauthStatus = await fetch(`${baseUrl}/api/yandex-disk/status`);
    assert.equal(unauthStatus.status, 401);
    const unauthRecs = await fetch(`${baseUrl}/api/yandex-disk/recordings`);
    assert.equal(unauthRecs.status, 401);
    const unauthTransfers = await fetch(`${baseUrl}/api/yandex-disk/transfers`);
    assert.equal(unauthTransfers.status, 401);

    for (const tok of [curatorToken, seniorToken]) {
      const stRes = await fetch(`${baseUrl}/api/yandex-disk/status`, {
        headers: { Authorization: `Bearer ${tok}` }
      });
      assert.equal(stRes.status, 200);
      const stJson: any = await stRes.json();
      assert.equal(stJson.success, true);
      assert.equal(stJson.folder, 'disk:/Лекции КТалк Тест');
      assert.equal(stJson.configured, false);
    }
  });

  it('2. Синхронизация «Не лекция» скрывает встречу в обеих вкладках, а submitted остаётся на Диск', async () => {
    const db = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
    try {
      const rawMeta = JSON.stringify({
        title: 'Комбинаторика 10 класс',
        description: 'Разбор метода раскрасок',
        createdBy: { firstname: 'Анна', surname: 'Фокина', login: 'afokina', email: 'fokina@olympiadpractices.ru' },
        room: { name: 'Зал 3' }
      });
      db.prepare(`
        INSERT INTO ktalk_recordings (
          recording_key, lecture_url, title, created_date, duration, author_name,
          author_login, author_email, room_name, resolutions_json, status, synced_at, raw_metadata_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        'rec_sync_new',
        'https://olymp.ktalk.ru/recordings/rec_sync_new',
        'Комбинаторика 10 класс',
        '2026-11-22T15:00:00Z',
        '1 ч 10 мин',
        'Анна Фокина',
        'afokina',
        'fokina@olympiadpractices.ru',
        'Зал 3',
        JSON.stringify(['900p']),
        'new',
        new Date().toISOString(),
        rawMeta
      );

      db.prepare(`
        INSERT INTO ktalk_recordings (
          recording_key, lecture_url, title, created_date, duration, author_name,
          status, synced_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
      `).run(
        'rec_sync_submitted',
        'https://olymp.ktalk.ru/recordings/rec_sync_submitted',
        'Уже отправлена на ИИ-проверку',
        '2026-11-22T13:00:00Z',
        '45 мин',
        'Иван Петров',
        'submitted',
        new Date().toISOString()
      );
    } finally {
      db.close();
    }

    // До скрытия: на вкладке ИИ-проверки видна только new; на вкладке Диска видны обе (new + submitted)
    const aiBefore: any = await (await fetch(`${baseUrl}/api/ktalk/recordings`, {
      headers: { Authorization: `Bearer ${curatorToken}` }
    })).json();
    assert.deepEqual(aiBefore.recordings.map((r: any) => r.recordingKey), ['rec_sync_new']);

    const ydBefore: any = await (await fetch(`${baseUrl}/api/yandex-disk/recordings`, {
      headers: { Authorization: `Bearer ${curatorToken}` }
    })).json();
    const ydKeysBefore = new Set(ydBefore.recordings.map((r: any) => r.recordingKey));
    assert.ok(ydKeysBefore.has('rec_sync_new'));
    assert.ok(ydKeysBefore.has('rec_sync_submitted'));

    const recCard = ydBefore.recordings.find((r: any) => r.recordingKey === 'rec_sync_new');
    assert.equal(recCard.onYandexDisk, false);
    assert.ok(recCard.defaultFileName.includes('Анна_Фокина'));
    assert.ok(recCard.defaultFileName.includes('Разбор_метода_раскрасок'));

    // Помечаем «Не лекция» -> запись должна мгновенно исчезнуть в ОБЕИХ вкладках
    const hideRes = await fetch(`${baseUrl}/api/ktalk/recordings/rec_sync_new/hide`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${curatorToken}` }
    });
    assert.equal(hideRes.status, 200);

    const aiAfterHide: any = await (await fetch(`${baseUrl}/api/ktalk/recordings`, {
      headers: { Authorization: `Bearer ${curatorToken}` }
    })).json();
    assert.equal(aiAfterHide.recordings.length, 0);

    const ydAfterHide: any = await (await fetch(`${baseUrl}/api/yandex-disk/recordings`, {
      headers: { Authorization: `Bearer ${curatorToken}` }
    })).json();
    assert.equal(ydAfterHide.recordings.some((r: any) => r.recordingKey === 'rec_sync_new'), false);
    assert.equal(ydAfterHide.recordings.some((r: any) => r.recordingKey === 'rec_sync_submitted'), true);

    // Восстанавливаем -> возвращается в ОБЕ вкладки
    const restoreRes = await fetch(`${baseUrl}/api/ktalk/recordings/rec_sync_new/restore`, {
      method: 'POST',
      headers: { Authorization: `Bearer ${curatorToken}` }
    });
    assert.equal(restoreRes.status, 200);

    const ydAfterRestore: any = await (await fetch(`${baseUrl}/api/yandex-disk/recordings`, {
      headers: { Authorization: `Bearer ${curatorToken}` }
    })).json();
    assert.equal(ydAfterRestore.recordings.some((r: any) => r.recordingKey === 'rec_sync_new'), true);
  });

  it('3. Предпросмотр метаданных, постановка выгрузки в таблицу yandex_disk_transfers и ИИ-задача по ссылке Диска', async () => {
    const prevRes = await fetch(`${baseUrl}/api/yandex-disk/preview-metadata`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${curatorToken}`
      },
      body: JSON.stringify({
        sourceUrl: 'https://olymp.ktalk.ru/recordings/rec_sync_new',
        recordingKey: 'rec_sync_new'
      })
    });
    assert.equal(prevRes.status, 200);
    const prevJson: any = await prevRes.json();
    assert.equal(prevJson.success, true);
    assert.equal(prevJson.diskFolder, 'disk:/Лекции КТалк Тест');
    assert.ok(prevJson.metadata.defaultFileName.endsWith('.mp4'));

    // Некорректная ссылка должна отклоняться 400
    const badTr = await fetch(`${baseUrl}/api/yandex-disk/transfers`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${curatorToken}`
      },
      body: JSON.stringify({
        sourceUrl: 'http://127.0.0.1:9999/bad',
        fileName: 'bad.mp4'
      })
    });
    assert.equal(badTr.status, 400);

    // Валидная постановка выгрузки в очередь -> сохраняется в таблицу yandex_disk_transfers
    const createTr = await fetch(`${baseUrl}/api/yandex-disk/transfers`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${curatorToken}`
      },
      body: JSON.stringify({
        sourceUrl: 'https://olymp.ktalk.ru/recordings/rec_sync_new',
        recordingKey: 'rec_sync_new',
        fileName: 'Кастомное_имя_лекции_Фокина.mp4'
      })
    });
    assert.equal(createTr.status, 200);
    const createJson: any = await createTr.json();
    assert.equal(createJson.success, true);
    assert.equal(createJson.transfer.fileName, 'Кастомное_имя_лекции_Фокина.mp4');
    assert.equal(createJson.transfer.onYandexDisk, false);

    // Ждём пока Python-воркер переведёт задачу в failed (т.к. YANDEX_DISK_TOKEN пуст) — без ложной отметки на Диске
    let trStatus = '';
    const deadline = Date.now() + 8000;
    while (Date.now() < deadline) {
      const listJson: any = await (await fetch(`${baseUrl}/api/yandex-disk/transfers`, {
        headers: { Authorization: `Bearer ${curatorToken}` }
      })).json();
      const found = listJson.transfers.find((t: any) => t.id === createJson.transfer.id);
      if (found && (found.status === 'failed' || found.status === 'completed')) {
        trStatus = found.status;
        assert.equal(found.onYandexDisk, false);
        assert.equal(found.publicUrl, null);
        break;
      }
      await new Promise(r => setTimeout(r, 150));
    }
    assert.equal(trStatus, 'failed');

    // Проверка POST /api/tasks: принимает https://disk.yandex.ru/i/... и отклоняет http:// и левые домены
    const badHttpYd = await fetch(`${baseUrl}/api/tasks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${curatorToken}` },
      body: JSON.stringify({
        lectureUrl: 'http://disk.yandex.ru/i/insecure_link',
        teacherName: 'Анна Фокина',
        subject: 'Математика',
        groupName: '10 класс'
      })
    });
    assert.equal(badHttpYd.status, 400);

    const okYdTask = await fetch(`${baseUrl}/api/tasks`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${curatorToken}` },
      body: JSON.stringify({
        lectureUrl: 'https://disk.yandex.ru/i/valid_public_lesson_99',
        teacherName: 'Анна Фокина',
        subject: 'Математика',
        groupName: '10 класс'
      })
    });
    assert.equal(okYdTask.status, 200);
    const okYdJson: any = await okYdTask.json();
    assert.equal(okYdJson.success, true);
    assert.equal(okYdJson.task.lectureUrl, 'https://disk.yandex.ru/i/valid_public_lesson_99');

    // Ждём завершения Python AI воркера с пустыми ключами перед следующим тестом
    const aiDeadline = Date.now() + 10_000;
    while (Date.now() < aiDeadline) {
      const tRes: any = await (await fetch(`${baseUrl}/api/tasks/${encodeURIComponent(okYdJson.task.id)}`, {
        headers: { Authorization: `Bearer ${curatorToken}` }
      })).json();
      if (tRes.task?.status === 'failed' || tRes.task?.status === 'completed') break;
      await new Promise(r => setTimeout(r, 150));
    }
  });

  it('4. Таблица yandex_disk_transfers попадает в ежедневный бэкап и восстанавливается при рестарте контейнера', async () => {
    // Останавливаем основной сервер, записываем подтверждённый бэкап и чистим таблицу yandex_disk_transfers
    await stopServer(serverProc);
    serverProc = null;

    const confirmedItem = {
      id: 'yd_confirmed_backup_1',
      recordingKey: 'rec_sync_submitted',
      sourceUrl: 'https://olymp.ktalk.ru/recordings/rec_sync_submitted',
      meetingTitle: 'Уже отправлена на ИИ-проверку',
      meetingDescription: 'Разбор задач геометрии',
      meetingDate: '2026-11-22T13:00:00Z',
      duration: '45 мин',
      authorName: 'Иван Петров',
      authorLogin: 'ipetrov',
      authorEmail: 'petrov@olympiadpractices.ru',
      roomName: 'Зал 1',
      fileName: '2026-11-22_Геометрия_Петров.mp4',
      diskFolder: 'disk:/Лекции КТалк Тест',
      diskPath: 'disk:/Лекции КТалк Тест/2026-11-22_Геометрия_Петров.mp4',
      publicUrl: 'https://disk.yandex.ru/i/restored_public_url_777',
      publicKey: 'pk_777',
      resourceId: 'res_777',
      status: 'completed',
      onYandexDisk: true,
      progressPct: 100,
      fileSizeBytes: 52428800,
      errorMessage: null,
      initiatorEmail: SENIOR_EMAIL,
      createdAt: '2026-11-22T14:00:00Z',
      updatedAt: '2026-11-22T14:05:00Z',
      completedAt: '2026-11-22T14:05:00Z'
    };

    const dbClean = new DatabaseSync(path.join(tempDataDir, 'app_database.sqlite'));
    try {
      dbClean.exec('DELETE FROM yandex_disk_transfers;');
    } finally {
      dbClean.close();
    }
    fs.writeFileSync(
      path.join(tempDataDir, 'yandex_disk_transfers_backup.json'),
      JSON.stringify([confirmedItem], null, 2),
      'utf-8'
    );
    fs.writeFileSync(
      path.join(tempDataDir, 'yandex_disk_transfers.json'),
      JSON.stringify([confirmedItem], null, 2),
      'utf-8'
    );

    // Запускаем сервер заново -> должен восстановить yandex_disk_transfers из бэкапа!
    serverProc = await spawnTestServer(tempDataDir, port);
    await waitForYandexDiskPythonReady(baseUrl, seniorToken);

    const cardsRes: any = await (await fetch(`${baseUrl}/api/yandex-disk/recordings`, {
      headers: { Authorization: `Bearer ${seniorToken}` }
    })).json();
    const card = cardsRes.recordings.find((r: any) => r.recordingKey === 'rec_sync_submitted');
    assert.ok(card);
    assert.equal(card.onYandexDisk, true);
    assert.equal(card.yandexPublicUrl, 'https://disk.yandex.ru/i/restored_public_url_777');

    // Проверяем также включение yandexDiskTransfers в createDailyFullBackup
    const venvPy = path.join(ROOT_DIR, '.venv', 'bin', 'python3');
    const pyBin = fs.existsSync(venvPy) ? venvPy : 'python3';
    const pyBackupScript = `
import asyncio, json, sys
from py_db import db
async def main():
    await db.init()
    res = await db.create_daily_full_backup(sys.argv[1], 14)
    await db.close()
    print(json.dumps(res, ensure_ascii=False))
asyncio.run(main())
`;
    const backupStdout = execFileSync(pyBin, ['-c', pyBackupScript, path.join(tempDataDir, 'backups')], {
      cwd: ROOT_DIR,
      env: { ...process.env, APP_DATA_DIR: tempDataDir, DB_TYPE: 'sqlite' },
      encoding: 'utf-8'
    });
    const backupLines = backupStdout.trim().split(/\r?\n/);
    const backupRes = JSON.parse(backupLines[backupLines.length - 1]);
    assert.equal(backupRes.verified, true);
    const snapshot = JSON.parse(zlib.gunzipSync(fs.readFileSync(backupRes.snapshotPath!)).toString('utf-8'));
    assert.ok(Array.isArray(snapshot.yandexDiskTransfers));
    assert.ok(
      snapshot.yandexDiskTransfers.some(
        (t: any) => t.id === 'yd_confirmed_backup_1' && t.publicUrl === 'https://disk.yandex.ru/i/restored_public_url_777'
      ),
      'Ежедневный архив должен содержать перенесённые лекции и публичные ссылки Яндекс.Диска'
    );
  });
});
