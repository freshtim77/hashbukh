import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NeedSmsError, NetworkError, StarlineClient } from '../src/starline.js';
import { formatStatus, getPosition } from '../src/format.js';
import { diffEvents } from '../src/watcher.js';
import { makeFakeStarline } from './mock.js';

const quiet = { info() {}, warn() {}, error() {} };
const client = (fake, extra = {}) => new StarlineClient({
  appId: '1', appSecret: 's3cret', login: 'me', password: 'pw',
  idUrl: 'http://id.test', apiUrl: 'http://api.test', fetchImpl: fake.fetchImpl, logger: quiet, ...extra,
});

test('логинится и получает устройство', async () => {
  const fake = makeFakeStarline();
  const sl = client(fake);
  const dev = await sl.getDevice();
  assert.equal(dev.alias, 'Ласточка');
  assert.equal(sl.session.userId, '777');
  assert.equal(sl.session.slnet, 'slnet-1');
});

test('команды меняют состояние', async () => {
  const fake = makeFakeStarline();
  const sl = client(fake);
  const dev = await sl.getDevice();
  await sl.setParam(dev.device_id, 'arm', 0);
  await sl.setParam(dev.device_id, 'ign', 1);
  const fresh = await sl.getDevice();
  assert.equal(fresh.car_state.arm, false);
  assert.equal(fresh.car_state.ign, true);
  await assert.rejects(sl.setParam(dev.device_id, 'rm -rf', 1), /неизвестная команда/);
});

test('протухший slnet обновляется сам', async () => {
  const fake = makeFakeStarline();
  const sl = client(fake);
  await sl.getDevice();
  fake.expireSlnet();
  const dev = await sl.getDevice();
  assert.equal(dev.alias, 'Ласточка');
  assert.ok(fake.calls.filter((c) => c.endsWith('auth.slid')).length >= 2);
});

test('смс-подтверждение', async () => {
  const fake = makeFakeStarline({ requireSms: true });
  const sl = client(fake);
  await assert.rejects(sl.getDevice(), (e) => e instanceof NeedSmsError && e.phone === '+7***1234');
  await assert.rejects(sl.getDevice(), NeedSmsError); // пока код не введён
  await assert.rejects(sl.submitSmsCode('0000'), /не подошёл/);
  await sl.submitSmsCode('1234');
  assert.equal((await sl.getDevice()).alias, 'Ласточка');
});

test('неверный пароль — понятная ошибка', async () => {
  const fake = makeFakeStarline();
  const sl = client(fake, { password: 'wrong' });
  await assert.rejects(sl.getDevice(), /Неверный логин или пароль/);
});

test('форматирование статуса и координат', () => {
  const fake = makeFakeStarline();
  const text = formatStatus(fake.device);
  assert.match(text, /на охране/);
  assert.match(text, /АКБ 12\.6 В/);
  assert.deepEqual(
    { lat: getPosition(fake.device).latitude, lon: getPosition(fake.device).longitude },
    { lat: 55.7558, lon: 37.6173 },
  );
});

test('уведомления: тревога, охрана, двигатель', () => {
  const prev = { status: 1, battery: 12.5, car_state: { arm: true, ign: false }, car_alr_state: {} };
  const cur = { status: 1, battery: 11.5, car_state: { arm: true, ign: true, door: true }, car_alr_state: { door: true } };
  const ev = diffEvents(prev, cur, { lowBattery: 11.8 });
  assert.equal(ev.length, 4);
  assert.match(ev[0], /ТРЕВОГА.*двери/);
  assert.match(ev.join('\n'), /двигатель заведён/);
  assert.match(ev.join('\n'), /открыли: двери \(машина на охране!\)/);
  assert.match(ev.join('\n'), /АКБ просел/);
  assert.deepEqual(diffEvents(null, cur, {}), []);
});

test('сетевой сбой: повторяет и дотягивает, а если сеть лежит — понятная ошибка', async () => {
  const fake = makeFakeStarline();
  let failNext = 2;
  const flaky = async (url, opts) => {
    if (failNext > 0) {
      failNext--;
      throw Object.assign(new TypeError('fetch failed'), { cause: { code: 'UND_ERR_CONNECT_TIMEOUT' } });
    }
    return fake.fetchImpl(url, opts);
  };
  const sl = client({ fetchImpl: flaky }, { retryDelayMs: 1 });
  assert.equal((await sl.getDevice()).alias, 'Ласточка'); // 2 сбоя подряд пережил

  const dead = client({ fetchImpl: async () => { throw Object.assign(new TypeError('fetch failed'), { cause: { code: 'ECONNREFUSED' } }); } }, { retryDelayMs: 1 });
  await assert.rejects(dead.getDevice(), (e) => e instanceof NetworkError && /не отвечает/.test(e.message));
});

test('POST команду не повторяет, если запрос мог дойти до машины', async () => {
  const fake = makeFakeStarline();
  let posts = 0;
  const f = async (url, opts) => {
    if (opts?.method === 'POST' && url.includes('set_param')) {
      posts++;
      throw Object.assign(new TypeError('fetch failed'), { cause: { code: 'ECONNRESET' } });
    }
    return fake.fetchImpl(url, opts);
  };
  const sl = client({ fetchImpl: f }, { retryDelayMs: 1 });
  const dev = await sl.getDevice();
  await assert.rejects(sl.setParam(dev.device_id, 'ign', 1), NetworkError);
  assert.equal(posts, 1);
});
