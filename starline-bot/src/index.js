// точка входа: читаем настройки из окружения и запускаем бота

import crypto from 'node:crypto';
import { existsSync } from 'node:fs';
import fs from 'node:fs/promises';
import path from 'node:path';
import readline from 'node:readline';
import { fileURLToPath } from 'node:url';
import { NeedSmsError, StarlineClient } from './starline.js';
import { escapeHtml } from './format.js';
import { BOT_COMMANDS, createBot } from './bot.js';
import { startWatcher } from './watcher.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const env = process.env;
const dataDir = path.resolve(root, env.DATA_DIR || 'data');
const envFile = path.join(root, '.env');
const ownersFile = path.join(dataDir, 'owners.json');

function need(name) {
  const v = env[name]?.trim();
  if (!v) {
    console.error(`❌ не задана переменная ${name} (смотри .env.example)`);
    process.exit(1);
  }
  return v;
}

// спросить в консоли (пароль — без отображения символов)
function ask(question, { hidden = false } = {}) {
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: true });
  if (hidden) {
    rl._writeToOutput = (s) => {
      if (s.includes(question)) process.stdout.write(s);
      else if (s.includes('\n') || s.includes('\r')) process.stdout.write('\n');
      else process.stdout.write('*'.repeat(s.length));
    };
  }
  return new Promise((resolve) => rl.question(question, (a) => {
    rl.close();
    resolve(a.trim());
  }));
}

// записать/заменить переменную в .env
async function saveToEnv(name, value) {
  let text = '';
  try {
    text = await fs.readFile(envFile, 'utf8');
  } catch {}
  const line = `${name}=${value}`;
  const re = new RegExp(`^${name}=.*$`, 'm');
  text = re.test(text) ? text.replace(re, line) : `${text.replace(/\n?$/, '\n')}${line}\n`;
  await fs.writeFile(envFile, text, { mode: 0o600 });
}

// первый запуск: если логин/пароль StarLine не заданы — спрашиваем и сохраняем
for (const [name, q, hidden] of [
  ['STARLINE_LOGIN', 'логин от StarLine (как в приложении StarLine 2): ', false],
  ['STARLINE_PASSWORD', 'пароль от StarLine (символы не видно): ', true],
]) {
  if (env[name]?.trim()) continue;
  if (!process.stdin.isTTY) need(name); // в докере без консоли — просто ругаемся
  let v = '';
  while (!v) v = await ask(q, { hidden });
  env[name] = v;
  await saveToEnv(name, v);
}

// хозяева: из .env + те, кто привязался по коду
let owners = [];
try {
  owners = JSON.parse(await fs.readFile(ownersFile, 'utf8')).map(String);
} catch {}
const allowedIds = [...new Set([...(env.ALLOWED_USER_IDS || '').split(/[,\s]+/).filter(Boolean), ...owners])];

let pairing = null;
if (!allowedIds.length) {
  const code = String(crypto.randomInt(100000, 1000000));
  pairing = {
    code,
    async onPaired(from) {
      owners.push(String(from.id));
      await fs.mkdir(dataDir, { recursive: true });
      await fs.writeFile(ownersFile, JSON.stringify(owners), { mode: 0o600 });
    },
  };
}

// картинки для статуса: assets/open.jpg (снята с охраны) и assets/closed.jpg (на охране)
function statusImages() {
  if (env.STATUS_IMAGES === 'false') return null;
  const imgs = { open: path.join(root, 'assets', 'open.jpg'), closed: path.join(root, 'assets', 'closed.jpg') };
  return existsSync(imgs.open) && existsSync(imgs.closed) ? imgs : null;
}

const starline = new StarlineClient({
  appId: need('STARLINE_APP_ID'),
  appSecret: need('STARLINE_APP_SECRET'),
  login: need('STARLINE_LOGIN'),
  password: need('STARLINE_PASSWORD'),
  storePath: path.join(dataDir, 'session.json'),
});
await starline.loadSession();

const { bot, state, notifyAll } = createBot({
  token: need('TELEGRAM_BOT_TOKEN'),
  starline,
  allowedIds,
  pairing,
  webasto: env.ENABLE_WEBASTO === 'true',
  confirmDangerous: env.CONFIRM_DANGEROUS !== 'false',
  refreshDelayMs: Number(env.REFRESH_DELAY_SEC || 7) * 1000,
  initialDeviceId: env.STARLINE_DEVICE_ID || null,
  images: statusImages(),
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
  () => console.log('StarLine: вошёл в аккаунт ✅'),
  (e) => {
    console.warn(`StarLine: ${e.message}${e instanceof NeedSmsError ? ' — отправь боту: /sms КОД' : ''}`);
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

bot.init().then(() => {
  console.log(`бот @${bot.botInfo.username} запущен`);
  if (pairing) {
    console.log('\n==============================================');
    console.log('  ПРИВЯЖИ СЕБЯ К БОТУ — отправь ему в телеге:');
    console.log(`        /start ${pairing.code}`);
    console.log(`  (бот: https://t.me/${bot.botInfo.username})`);
    console.log('==============================================\n');
  }
}).catch(() => {});
try {
  await bot.start({ drop_pending_updates: true });
} catch (e) {
  stopWatcher();
  if (e?.error_code === 401) console.error('❌ телеграм не принял TELEGRAM_BOT_TOKEN — проверь токен в .env');
  else if (e?.error_code === 409) console.error('❌ этот бот уже запущен в другом месте — останови второй экземпляр');
  else console.error('❌ бот упал:', e?.message || e);
  process.exit(1);
}
