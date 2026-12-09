// гоняем бота на фейковых апдейтах: вызовы к Telegram API перехватываются и записываются
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createBot } from '../src/bot.js';
import { StarlineClient } from '../src/starline.js';
import { makeFakeStarline } from './mock.js';

const quiet = { info() {}, warn() {}, error() {} };
const OWNER = 111;
const STRANGER = 222;

function setup(opts = {}) {
  const fake = makeFakeStarline(opts.fake);
  const starline = new StarlineClient({
    appId: '1', appSecret: 's3cret', login: 'me', password: 'pw',
    idUrl: 'http://id.test', apiUrl: 'http://api.test', fetchImpl: fake.fetchImpl, logger: quiet,
  });
  const { bot } = createBot({
    token: '1:fake', starline, allowedIds: [String(OWNER)], refreshDelayMs: 0, logger: quiet,
    botConfig: { botInfo: { id: 1, is_bot: true, first_name: 'bot', username: 'bot' } },
  });
  const sent = [];
  bot.api.config.use(async (_prev, method, payload) => {
    sent.push({ method, payload });
    if (method === 'sendMessage' || method === 'editMessageText') {
      return { ok: true, result: { message_id: 1, date: 0, chat: { id: payload.chat_id, type: 'private' }, text: payload.text } };
    }
    return { ok: true, result: true };
  });
  let uid = 0;
  const from = (id) => ({ id, is_bot: false, first_name: 'x' });
  const chat = (id) => ({ id, type: 'private', first_name: 'x' });
  const cmd = (text, id = OWNER) => bot.handleUpdate({
    update_id: ++uid,
    message: {
      message_id: uid, date: 0, chat: chat(id), from: from(id), text,
      entities: [{ type: 'bot_command', offset: 0, length: text.split(' ')[0].length }],
    },
  });
  const press = (data, id = OWNER) => bot.handleUpdate({
    update_id: ++uid,
    callback_query: {
      id: String(uid), chat_instance: '1', from: from(id), data,
      message: { message_id: 5, date: 0, chat: chat(id), from: from(1), text: 'old' },
    },
  });
  const texts = () => sent.filter((s) => s.payload.text).map((s) => s.payload.text);
  return { fake, sent, cmd, press, texts };
}

test('чужого не пускает, /id работает для всех', async () => {
  const t = setup();
  await t.cmd('/lock', STRANGER);
  await t.cmd('/id', STRANGER);
  assert.deepEqual(t.texts(), ['⛔ нет доступа', `твой Telegram ID: <code>${STRANGER}</code>`]);
  assert.equal(t.fake.calls.length, 0, 'к StarLine не ходили');
});

test('/status показывает статус с кнопками', async () => {
  const t = setup();
  await t.cmd('/status');
  const msg = t.sent.find((s) => s.method === 'sendMessage');
  assert.match(msg.payload.text, /Ласточка/);
  assert.ok(msg.payload.reply_markup.inline_keyboard.flat().some((b) => b.callback_data === 'a:engine_on'));
});

test('завести двигатель: сначала подтверждение, потом команда', async () => {
  const t = setup();
  await t.press('a:engine_on');
  assert.match(t.texts().at(-1), /точно\?/);
  assert.equal(t.fake.device.car_state.ign, false, 'без подтверждения не заводит');
  await t.press('y:engine_on');
  assert.equal(t.fake.device.car_state.ign, true);
  assert.match(t.texts().at(-1), /двигатель заведён/);
});

test('отмена не выполняет команду', async () => {
  const t = setup();
  await t.press('a:unlock');
  await t.press('cancel');
  assert.equal(t.fake.device.car_state.arm, true);
});

test('на охрану — сразу без подтверждения', async () => {
  const t = setup();
  t.fake.device.car_state.arm = false;
  await t.cmd('/lock');
  assert.equal(t.fake.device.car_state.arm, true);
  assert.match(t.texts().at(-1), /на охране/);
});

test('где машина — шлёт геопозицию', async () => {
  const t = setup();
  await t.press('where');
  const loc = t.sent.find((s) => s.method === 'sendLocation');
  assert.equal(loc.payload.latitude, 55.7558);
  assert.equal(loc.payload.longitude, 37.6173);
});

test('смс-код через бота', async () => {
  const t = setup({ fake: { requireSms: true } });
  await t.cmd('/status');
  assert.match(t.texts().at(-1), /\/sms КОД/);
  await t.cmd('/sms 1234');
  assert.ok(t.texts().some((x) => /залогинился/.test(x)));
  assert.match(t.texts().at(-1), /Ласточка/);
});

test('привязка хозяина по коду', async () => {
  const fake = makeFakeStarline();
  const starline = new StarlineClient({
    appId: '1', appSecret: 's3cret', login: 'me', password: 'pw',
    idUrl: 'http://id.test', apiUrl: 'http://api.test', fetchImpl: fake.fetchImpl, logger: quiet,
  });
  const paired = [];
  const { bot } = createBot({
    token: '1:fake', starline, allowedIds: [], refreshDelayMs: 0, logger: quiet,
    pairing: { code: '123456', onPaired: (f) => paired.push(f.id) },
    botConfig: { botInfo: { id: 1, is_bot: true, first_name: 'bot', username: 'bot' } },
  });
  const sent = [];
  bot.api.config.use(async (_p, method, payload) => {
    sent.push(payload.text);
    return { ok: true, result: { message_id: 1, date: 0, chat: { id: 1, type: 'private' }, text: payload.text } };
  });
  let n = 0;
  const say = (text, id) => bot.handleUpdate({
    update_id: ++n,
    message: { message_id: n, date: 0, chat: { id, type: 'private' }, from: { id, is_bot: false, first_name: 'x' }, text,
      entities: [{ type: 'bot_command', offset: 0, length: text.split(' ')[0].length }] },
  });
  await say('/status', 555);
  await say('/start 000000', 555);
  await say('/start 123456', 555);
  await say('/status', 555);
  await say('/start 123456', 666); // второй раз код уже не работает
  assert.deepEqual(paired, [555]);
  assert.equal(sent[0], '⛔ нет доступа');
  assert.equal(sent[1], '⛔ неверный код');
  assert.match(sent[2], /готово/);
  assert.match(sent[3], /Ласточка/);
  assert.equal(sent.at(-1), '⛔ нет доступа');
});

test('статус с картинкой: открыта / закрыта и смена на лету', async () => {
  const fake = makeFakeStarline();
  const starline = new StarlineClient({
    appId: '1', appSecret: 's3cret', login: 'me', password: 'pw',
    idUrl: 'http://id.test', apiUrl: 'http://api.test', fetchImpl: fake.fetchImpl, logger: quiet,
  });
  const { bot } = createBot({
    token: '1:fake', starline, allowedIds: [String(OWNER)], refreshDelayMs: 0, logger: quiet,
    images: { open: '/x/open.jpg', closed: '/x/closed.jpg' },
    botConfig: { botInfo: { id: 1, is_bot: true, first_name: 'bot', username: 'bot' } },
  });
  const sent = [];
  let n = 0;
  bot.api.config.use(async (_p, method, payload) => {
    sent.push({ method, payload });
    const media = payload.photo || payload.media?.media;
    const fileId = typeof media === 'string' ? media : `id-${media?.fileData ?? ''}`;
    return { ok: true, result: { message_id: ++n, date: 0, chat: { id: OWNER, type: 'private' }, photo: [{ file_id: fileId, file_unique_id: 'u', width: 1, height: 1 }] } };
  });
  const from = { id: OWNER, is_bot: false, first_name: 'x' };
  const chat = { id: OWNER, type: 'private', first_name: 'x' };
  let uid = 0;
  const photoMsg = { message_id: 5, date: 0, chat, from: { id: 1, is_bot: true, first_name: 'b' }, photo: [{ file_id: 'p', file_unique_id: 'u', width: 1, height: 1 }], caption: 'old' };
  const press = (data) => bot.handleUpdate({ update_id: ++uid, callback_query: { id: String(uid), chat_instance: '1', from, data, message: photoMsg } });

  // на охране -> closed
  await bot.handleUpdate({ update_id: ++uid, message: { message_id: 1, date: 0, chat, from, text: '/status', entities: [{ type: 'bot_command', offset: 0, length: 7 }] } });
  const first = sent.find((s) => s.method === 'sendPhoto');
  assert.equal(first.payload.photo.fileData, '/x/closed.jpg');
  assert.match(first.payload.caption, /на охране/);

  // сняли с охраны -> картинка в том же сообщении меняется на open
  await press('a:unlock');
  assert.equal(sent.at(-1).method, 'editMessageCaption');
  assert.match(sent.at(-1).payload.caption, /точно\?/);
  await press('y:unlock');
  const edit = sent.filter((s) => s.method === 'editMessageMedia').at(-1);
  assert.equal(edit.payload.media.media.fileData, '/x/open.jpg');
  assert.match(edit.payload.media.caption, /снята с охраны/);

  // поставили обратно -> closed, уже по кэшу file_id (без повторной заливки)
  await press('a:lock');
  const edit2 = sent.filter((s) => s.method === 'editMessageMedia').at(-1);
  assert.equal(edit2.payload.media.media, 'id-/x/closed.jpg');
});
