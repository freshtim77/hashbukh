// фейковый StarLine для тестов: реализует ровно те эндпоинты, которые дергает клиент
import crypto from 'node:crypto';

const md5 = (s) => crypto.createHash('md5').update(s).digest('hex');
const sha1 = (s) => crypto.createHash('sha1').update(s).digest('hex');

export function makeFakeStarline({ appId = '1', secret = 's3cret', login = 'me', password = 'pw', requireSms = false } = {}) {
  const calls = [];
  const device = {
    device_id: 864000000000001,
    alias: 'Ласточка',
    status: 1,
    battery: 12.6,
    ctemp: -3,
    etemp: -1,
    gsm_lvl: 25,
    car_state: { arm: true, ign: false, run: false, door: false, hood: false, trunk: false },
    car_alr_state: {},
    position: { x: 55.7558, y: 37.6173, sat_qty: 9, ts: Math.floor(Date.now() / 1000) - 60 },
    balance: { active: { value: 150, currency: 'RUB' } },
  };
  let slnetValid = 'slnet-1';

  const json = (obj, status = 200, headers = {}) => new Response(JSON.stringify(obj), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });

  async function fetchImpl(url, opts = {}) {
    const u = new URL(url);
    calls.push(`${opts.method || 'GET'} ${u.pathname}`);
    if (u.pathname === '/apiV3/application/getCode/') {
      if (u.searchParams.get('appId') !== appId || u.searchParams.get('secret') !== md5(secret)) {
        return json({ state: 0, desc: { message: 'bad secret' } });
      }
      return json({ state: 1, desc: { code: 'CODE42' } });
    }
    if (u.pathname === '/apiV3/application/getToken/') {
      if (u.searchParams.get('secret') !== md5(secret + 'CODE42')) return json({ state: 0, desc: {} });
      return json({ state: 1, desc: { token: 'APPTOKEN' } });
    }
    if (u.pathname === '/apiV3/user/login/') {
      const form = new URLSearchParams(opts.body.toString());
      if (u.searchParams.get('token') !== 'APPTOKEN') return json({ state: 0, desc: { message: 'bad token' } });
      if (form.get('login') !== login || form.get('pass') !== sha1(password)) {
        return json({ state: 0, desc: { message: 'Неверный логин или пароль' } });
      }
      if (requireSms && form.get('smsCode') !== '1234') {
        return json({ state: 2, desc: { phone: '+7***1234' } });
      }
      return json({ state: 1, desc: { user_token: 'USERTOKEN' } });
    }
    if (u.pathname === '/json/v2/auth.slid') {
      const body = JSON.parse(opts.body);
      if (body.slid_token !== 'USERTOKEN') return json({ code: 400, codestring: 'bad slid' });
      return json({ code: 200, user_id: 777 }, 200, {
        'Set-Cookie': `slnet=${slnetValid}; expires=${new Date(Date.now() + 3600e3).toUTCString()}; path=/`,
      });
    }
    const cookie = opts.headers?.Cookie;
    if (cookie !== `slnet=${slnetValid}`) return json({ code: 401, codestring: 'unauthorized' });
    if (u.pathname === '/json/v2/user/777/user_info') {
      return json({ code: 200, devices: [structuredClone(device)], shared_devices: [] });
    }
    const m = /^\/json\/v1\/device\/(\d+)\/set_param$/.exec(u.pathname);
    if (m) {
      const body = JSON.parse(opts.body);
      const v = body[body.type] === 1;
      if (body.type === 'arm') device.car_state.arm = v;
      if (body.type === 'ign') {
        device.car_state.ign = v;
        device.car_state.run = v;
      }
      return json({ code: 200, [body.type]: String(body[body.type]) });
    }
    return json({ code: 404 }, 404);
  }

  return {
    fetchImpl,
    calls,
    device,
    expireSlnet() {
      slnetValid = `slnet-${Math.random()}`;
    },
  };
}
