// точка входа: читаем настройки из окружения и запускаем бота

import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NeedSmsError, StarlineClient } from './starline.js';
import { escapeHtml } from './format.js';
import { BOT_COMMANDS, createBot } from './bot.js';
import { startWatcher } from './watcher.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const env = process.env;

function need(name) {
  const v = env[name]?.trim();
  if (!v) {
    console.error(`❌ не задана переменная ${name} (смотри .env.example)`);
    process.exit(1);
  }
  return v;
}

const allowedIds = (env.ALLOWED_USER_IDS || '').split(/[,\s]+/).filter(Boolean);
if (!allowedIds.length) {
  console.error('❌ ALLOWED_USER_IDS пустой — без него бот никого не пустит. запусти бота, напиши ему /id и впиши свой ID');
}

const starline = new StarlineClient({
  appId: need('STARLINE_APP_ID'),
  appSecret: need('STARLINE_APP_SECRET'),
  login: need('STARLINE_LOGIN'),
  password: need('STARLINE_PASSWORD'),
  storePath: path.resolve(root, env.DATA_DIR || 'data', 'session.json'),
});
await starline.loadSession();

const { bot, state, notifyAll } = createBot({
  token: need('TELEGRAM_BOT_TOKEN'),
  starline,
  allowedIds,
  webasto: env.ENABLE_WEBASTO === 'true',
  confirmDangerous: env.CONFIRM_DANGEROUS !== 'false',
  refreshDelayMs: Number(env.REFRESH_DELAY_SEC || 7) * 1000,
  initialDeviceId: env.STARLINE_DEVICE_ID || null,
});

const stopWatcher = startWatcher({
  starline,
  getDeviceId: () => state.deviceId,
  notify: notifyAll,
  intervalSec: Number(env.POLL_INTERVAL_SEC ?? 120),
  lowBattery: Number(env.LOW_BATTERY_VOLTS || 11.8),
});

// пробуем залогиниться сразу, чтобы если нужна смс — бот сам об этом написал
starline.ensureAuth().then(
  () => console.log('StarLine: ок'),
  (e) => {
    console.warn(`StarLine: ${e.message}`);
    notifyAll(`⚠️ ${escapeHtml(e.message)}${e instanceof NeedSmsError ? '\nотправь: /sms КОД' : ''}`);
  },
);

await bot.api.setMyCommands(BOT_COMMANDS).catch(() => {});

const shutdown = () => {
  stopWatcher();
  bot.stop();
};
process.once('SIGINT', shutdown);
process.once('SIGTERM', shutdown);

console.log('бот запущен');
await bot.start({ drop_pending_updates: true });
