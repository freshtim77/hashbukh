// телеграм-бот: кнопки, команды, доступ только для своих

import { Bot, GrammyError, InlineKeyboard, InputFile } from 'grammy';
import { NeedCaptchaError, NeedSmsError, NetworkError } from './starline.js';
import { formatStatus, getPosition, isArmed } from './format.js';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// что делает каждая команда: [тип StarLine, значение, текст]
export const ACTIONS = {
  lock: ['arm', 1, '🔒 ставлю на охрану'],
  unlock: ['arm', 0, '🔓 снимаю с охраны (двери откроются)'],
  engine_on: ['ign', 1, '🚗 завожу двигатель'],
  engine_off: ['ign', 0, '⛔ глушу двигатель'],
  beep: ['poke', 1, '📯 бибикаю'],
  webasto_on: ['webasto', 1, '🔥 включаю подогреватель'],
  webasto_off: ['webasto', 0, '❄️ выключаю подогреватель'],
};

// эти действия по умолчанию просят подтверждение
const DANGEROUS = new Set(['unlock', 'engine_on']);

export function mainKeyboard({ webasto }) {
  const kb = new InlineKeyboard()
    .text('🔒 На охрану', 'a:lock')
    .text('🔓 Снять / открыть', 'a:unlock')
    .row()
    .text('🚗 Завести', 'a:engine_on')
    .text('⛔ Заглушить', 'a:engine_off')
    .row()
    .text('📯 Бибикнуть', 'a:beep')
    .text('📍 Где машина', 'where')
    .row();
  if (webasto) {
    kb.text('🔥 Подогрев вкл', 'a:webasto_on').text('❄️ Подогрев выкл', 'a:webasto_off').row();
  }
  return kb.text('🔄 Обновить', 'status');
}

const HELP = `<b>управление сигналкой StarLine</b>

/status — состояние машины + кнопки
/lock — поставить на охрану
/unlock — снять с охраны (открыть двери)
/engine_on — завести двигатель
/engine_off — заглушить
/beep — бибикнуть / поморгать
/where — где машина (геопозиция)
/cars — выбрать машину, если их несколько
/sms 123456 — ввести код из СМС, если StarLine попросит
/captcha КОД — ввести капчу, если StarLine попросит
/relogin — перелогиниться в StarLine
/id — показать свой Telegram ID`;

export function createBot({
  token,
  starline,
  allowedIds,
  webasto = false,
  confirmDangerous = true,
  refreshDelayMs = 7000,
  initialDeviceId = null,
  logger = console,
  botConfig,
  pairing = null, // { code, onPaired(from) } — привязка хозяина по коду из консоли
  images = null, // { open: путь, closed: путь } — картинки машины для статуса
}) {
  const bot = new Bot(token, botConfig);
  const allowed = new Set(allowedIds.map(String));
  const state = { deviceId: initialDeviceId };
  const kb = () => mainKeyboard({ webasto });

  // картинка в статусе: снята с охраны — open, на охране — closed
  const photoIds = {}; // кэш file_id, чтобы не заливать картинку каждый раз
  const imageFor = (dev) => (images ? (isArmed(dev) ? 'closed' : 'open') : null);
  const photo = (name) => photoIds[name] || new InputFile(images[name]);
  const remember = (name, msg) => {
    if (msg?.photo?.length) photoIds[name] = msg.photo.at(-1).file_id;
  };
  const notModified = (e) => e instanceof GrammyError && /not modified/.test(e.description);

  // /id отвечает всем — чтобы можно было узнать свой ID и вписать в ALLOWED_USER_IDS
  bot.command('id', (ctx) => ctx.reply(`твой Telegram ID: <code>${ctx.from.id}</code>`, { parse_mode: 'HTML' }));

  // привязка: «/start 123456» или «/pair 123456» с кодом, который бот показал в консоли
  let wrongTries = 0;
  bot.use(async (ctx, next) => {
    const text = ctx.message?.text?.trim();
    const m = text && /^\/(?:start|pair)(?:@\w+)?\s+(\d{6})$/.exec(text);
    if (!m || !pairing?.code) return next();
    if (m[1] === pairing.code) {
      allowed.add(String(ctx.from.id));
      pairing.code = null;
      logger.info?.(`✅ привязан хозяин: ${ctx.from.id} @${ctx.from.username || '-'}`);
      await pairing.onPaired?.(ctx.from);
      await ctx.reply('✅ готово, теперь бот слушается только тебя. жми /status');
      return;
    }
    // защита от перебора: после 5 неверных кодов привязка выключается до перезапуска
    if (++wrongTries >= 5) {
      pairing.code = null;
      logger.warn?.('слишком много неверных кодов привязки — привязка выключена, перезапусти бота');
    }
    await ctx.reply('⛔ неверный код');
  });

  // всё остальное — только для своих
  bot.use(async (ctx, next) => {
    const id = ctx.from?.id;
    if (id != null && allowed.has(String(id))) return next();
    logger.warn?.(`чужой пытается рулить машиной: ${id} @${ctx.from?.username || '-'}`);
    if (ctx.callbackQuery) await ctx.answerCallbackQuery({ text: 'нет доступа' }).catch(() => {});
    else if (ctx.chat?.type === 'private') await ctx.reply('⛔ нет доступа').catch(() => {});
  });

  // единая обработка ошибок StarLine с подсказками
  async function explainError(ctx, e) {
    if (e instanceof NeedSmsError) {
      return ctx.reply(`📩 ${e.message}.\nотправь сюда: <code>/sms КОД</code>`, { parse_mode: 'HTML' });
    }
    if (e instanceof NeedCaptchaError) {
      const text = 'StarLine просит капчу. отправь: <code>/captcha КОД</code>';
      if (e.captchaImg) {
        return ctx.replyWithPhoto(e.captchaImg, { caption: text, parse_mode: 'HTML' })
          .catch(() => ctx.reply(`${text}\nкартинка: ${e.captchaImg}`, { parse_mode: 'HTML' }));
      }
      return ctx.reply(`${text}\n(если картинки нет — сделай /relogin)`, { parse_mode: 'HTML' });
    }
    if (e instanceof NetworkError) {
      logger.warn?.(`сеть: ${e.cause?.cause?.code || e.cause?.message || e.message}`);
      return ctx.reply(`📡 ${e.message}`);
    }
    logger.error?.(e);
    return ctx.reply(`❌ ошибка: ${e.message}`); // без parse_mode, экранировать не надо
  }

  // новое сообщение со статусом (с картинкой, если есть)
  async function replyStatus(ctx, dev) {
    const img = imageFor(dev);
    if (!img) return ctx.reply(formatStatus(dev), { parse_mode: 'HTML', reply_markup: kb() });
    const msg = await ctx.replyWithPhoto(photo(img), { caption: formatStatus(dev), parse_mode: 'HTML', reply_markup: kb() });
    remember(img, msg);
  }

  // обновить статус в том же сообщении, где нажали кнопку (картинка меняется на лету)
  async function showStatus(ctx, dev) {
    const msg = ctx.callbackQuery?.message;
    const img = imageFor(dev);
    if (msg?.photo && img) {
      try {
        const res = await ctx.editMessageMedia(
          { type: 'photo', media: photo(img), caption: formatStatus(dev), parse_mode: 'HTML' },
          { reply_markup: kb() },
        );
        remember(img, res);
        return;
      } catch (e) {
        if (notModified(e)) return;
        logger.warn?.(`не смог обновить картинку: ${e.message}`);
      }
    } else if (msg && !msg.photo && !img) {
      return editOrReply(ctx, formatStatus(dev), { parse_mode: 'HTML', reply_markup: kb() });
    } else if (msg && !msg.photo) {
      // старое текстовое сообщение — заменяем на новое с картинкой
      await ctx.deleteMessage().catch(() => {});
    }
    return replyStatus(ctx, dev);
  }

  async function sendStatus(ctx) {
    try {
      await replyStatus(ctx, await starline.getDevice(state.deviceId));
    } catch (e) {
      await explainError(ctx, e);
    }
  }

  // промежуточный текст: у фото меняем подпись, у текста — сам текст
  async function editOrReply(ctx, text, extra) {
    const msg = ctx.callbackQuery?.message;
    if (msg) {
      try {
        if (msg.photo) return await ctx.editMessageCaption({ caption: text, ...extra });
        return await ctx.editMessageText(text, extra);
      } catch (e) {
        // "message is not modified" — не страшно
        if (notModified(e)) return;
      }
    }
    return ctx.reply(text, extra);
  }

  async function runAction(ctx, name) {
    const [type, value, label] = ACTIONS[name];
    try {
      const dev = await starline.getDevice(state.deviceId);
      await editOrReply(ctx, `${label}…`);
      await starline.setParam(dev.device_id, type, value);
      await editOrReply(ctx, `${label}… ✅ команда принята, жду ответ от машины`);
      await sleep(refreshDelayMs);
      await showStatus(ctx, await starline.getDevice(dev.device_id));
    } catch (e) {
      await explainError(ctx, e);
    }
  }

  async function askOrRun(ctx, name) {
    if (confirmDangerous && DANGEROUS.has(name)) {
      const [, , label] = ACTIONS[name];
      const confirmKb = new InlineKeyboard().text('✅ да', `y:${name}`).text('✖️ отмена', 'cancel');
      return editOrReply(ctx, `точно? ${label}`, { reply_markup: confirmKb });
    }
    return runAction(ctx, name);
  }

  async function sendLocation(ctx) {
    try {
      const dev = await starline.getDevice(state.deviceId);
      const pos = getPosition(dev);
      if (!pos) return ctx.reply('🤷 сигналка не отдаёт координаты (нет GPS/ГЛОНАСС модуля или нет данных)');
      await ctx.replyWithLocation(pos.latitude, pos.longitude);
      const when = pos.ts ? new Date(pos.ts * 1000).toLocaleString('ru-RU') : 'неизвестно когда';
      const speed = pos.speed ? `, скорость ${pos.speed} км/ч` : '';
      await ctx.reply(`📍 ${dev.alias || 'машина'} — данные от ${when}${speed}`);
    } catch (e) {
      await explainError(ctx, e);
    }
  }

  // ---------- команды ----------

  bot.command(['start', 'help'], async (ctx) => {
    await ctx.reply(HELP, { parse_mode: 'HTML' });
    await sendStatus(ctx);
  });
  bot.command('status', sendStatus);
  bot.command('where', sendLocation);
  for (const name of Object.keys(ACTIONS)) {
    bot.command(name, (ctx) => askOrRun(ctx, name));
  }

  bot.command('cars', async (ctx) => {
    try {
      const devices = await starline.getDevices();
      if (!devices.length) return ctx.reply('к аккаунту не привязано ни одного устройства');
      const list = new InlineKeyboard();
      for (const d of devices) {
        const cur = String(d.device_id) === String(state.deviceId) || (!state.deviceId && d === devices[0]);
        list.text(`${cur ? '✅ ' : ''}${d.alias || d.device_id}`, `car:${d.device_id}`).row();
      }
      await ctx.reply('выбери машину:', { reply_markup: list });
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  bot.command('sms', async (ctx) => {
    const code = ctx.match?.trim();
    if (!code) return ctx.reply('формат: /sms 123456');
    try {
      await starline.submitSmsCode(code);
      await ctx.reply('✅ залогинился в StarLine');
      await sendStatus(ctx);
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  bot.command('captcha', async (ctx) => {
    const code = ctx.match?.trim();
    if (!code) return ctx.reply('формат: /captcha КОД');
    try {
      await starline.submitCaptcha(code);
      await ctx.reply('✅ залогинился в StarLine');
      await sendStatus(ctx);
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  bot.command('relogin', async (ctx) => {
    starline.resetPending();
    starline.session = null;
    try {
      await starline.ensureAuth({ force: true });
      await ctx.reply('✅ перелогинился в StarLine');
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  // ---------- кнопки ----------

  bot.callbackQuery(/^a:(\w+)$/, async (ctx) => {
    const name = ctx.match[1];
    await ctx.answerCallbackQuery();
    if (ACTIONS[name]) await askOrRun(ctx, name);
  });

  bot.callbackQuery(/^y:(\w+)$/, async (ctx) => {
    const name = ctx.match[1];
    await ctx.answerCallbackQuery();
    if (ACTIONS[name]) await runAction(ctx, name);
  });

  bot.callbackQuery('cancel', async (ctx) => {
    await ctx.answerCallbackQuery({ text: 'отменил' });
    try {
      await showStatus(ctx, await starline.getDevice(state.deviceId));
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  bot.callbackQuery('status', async (ctx) => {
    await ctx.answerCallbackQuery({ text: 'обновляю…' });
    try {
      await showStatus(ctx, await starline.getDevice(state.deviceId));
    } catch (e) {
      await explainError(ctx, e);
    }
  });

  bot.callbackQuery('where', async (ctx) => {
    await ctx.answerCallbackQuery();
    await sendLocation(ctx);
  });

  bot.callbackQuery(/^car:(\d+)$/, async (ctx) => {
    state.deviceId = ctx.match[1];
    await ctx.answerCallbackQuery({ text: 'выбрал' });
    await sendStatus(ctx);
  });

  bot.catch((err) => logger.error?.('ошибка в боте:', err.error));

  // рассылка уведомлений всем своим
  async function notifyAll(text) {
    for (const id of allowed) {
      await bot.api.sendMessage(id, text, { parse_mode: 'HTML' }).catch((e) => logger.warn?.(`не смог написать ${id}: ${e.message}`));
    }
  }

  return { bot, state, notifyAll };
}

export const BOT_COMMANDS = [
  { command: 'status', description: 'состояние машины' },
  { command: 'lock', description: 'поставить на охрану' },
  { command: 'unlock', description: 'снять с охраны / открыть' },
  { command: 'engine_on', description: 'завести двигатель' },
  { command: 'engine_off', description: 'заглушить двигатель' },
  { command: 'beep', description: 'бибикнуть' },
  { command: 'where', description: 'где машина' },
  { command: 'cars', description: 'выбрать машину' },
  { command: 'help', description: 'помощь' },
];
