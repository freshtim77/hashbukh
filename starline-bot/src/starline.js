// клиент StarLine Developer API
// схема авторизации:
//   1. appId + md5(secret)            -> app code   (id.starline.ru/apiV3/application/getCode)
//   2. appId + md5(secret + code)     -> app token  (id.starline.ru/apiV3/application/getToken)
//   3. app token + login + sha1(pass) -> user token (id.starline.ru/apiV3/user/login), бывает нужен смс-код
//   4. user token                     -> slnet cookie + user_id (developer.starline.ru/json/v2/auth.slid)
// дальше все запросы к developer.starline.ru идут с cookie slnet

import crypto from 'node:crypto';
import fs from 'node:fs/promises';
import path from 'node:path';
import { Agent, fetch as undiciFetch } from 'undici';

const md5 = (s) => crypto.createHash('md5').update(s, 'utf8').digest('hex');
const sha1 = (s) => crypto.createHash('sha1').update(s, 'utf8').digest('hex');

export class StarlineError extends Error {}

// логин требует код из смс
export class NeedSmsError extends StarlineError {
  constructor(phone) {
    super(`StarLine просит код из СМС${phone ? ` (отправлен на ${phone})` : ''}`);
    this.phone = phone;
  }
}

// логин требует капчу
export class NeedCaptchaError extends StarlineError {
  constructor(captchaImg) {
    super('StarLine просит ввести капчу');
    this.captchaImg = captchaImg;
  }
}

class AuthExpiredError extends StarlineError {}

// StarLine не ответил по сети (VPN, интернет, сервер лежит)
export class NetworkError extends StarlineError {
  constructor(cause) {
    super('StarLine не отвечает (проблемы с интернетом или VPN), попробуй ещё раз через минуту');
    this.cause = cause;
  }
}

// ошибки, при которых запрос точно не дошёл до сервера — его можно безопасно повторить
const CONNECT_CODES = new Set(['UND_ERR_CONNECT_TIMEOUT', 'ECONNREFUSED', 'ENOTFOUND', 'EAI_AGAIN', 'ENETUNREACH', 'EHOSTUNREACH']);
const errCode = (e) => e?.cause?.code || e?.code;

// команды, которые понимает /json/v1/device/{id}/set_param
export const COMMANDS = {
  arm: 'arm', // 1 - поставить на охрану, 0 - снять (двери откроются)
  ign: 'ign', // 1 - автозапуск, 0 - заглушить
  poke: 'poke', // 1 - бибикнуть / поморгать
  webasto: 'webasto', // 1/0 - предпусковой подогреватель
  out: 'out', // 1/0 - доп. канал
  valet: 'valet', // 1/0 - сервисный режим
  hijack: 'hijack', // 1/0 - антиограбление
};

export class StarlineClient {
  constructor({
    appId,
    appSecret,
    login,
    password,
    storePath,
    idUrl = 'https://id.starline.ru',
    apiUrl = 'https://developer.starline.ru',
    fetchImpl = undiciFetch,
    logger = console,
    retries = 3,
    retryDelayMs = 700,
    timeoutMs = 15000, // весь запрос целиком
    connectTimeoutMs = 5000, // подключение + TLS: если VPN подвис — быстро обрываем и пробуем снова
  }) {
    if (!appId || !appSecret || !login || !password) {
      throw new Error('нужны STARLINE_APP_ID, STARLINE_APP_SECRET, STARLINE_LOGIN, STARLINE_PASSWORD');
    }
    this.appId = String(appId);
    this.appSecret = appSecret;
    this.login = login;
    this.password = password;
    this.storePath = storePath;
    this.idUrl = idUrl.replace(/\/$/, '');
    this.apiUrl = apiUrl.replace(/\/$/, '');
    this.fetch = fetchImpl;
    this.log = logger;
    this.retries = retries;
    this.retryDelayMs = retryDelayMs;
    this.timeoutMs = timeoutMs;
    // своё подключение с коротким таймаутом на соединение
    this.dispatcher = new Agent({ connect: { timeout: connectTimeoutMs }, keepAliveTimeout: 10_000 });

    this.session = null; // { userToken, slnet, slnetExpires, userId }
    this.pending = null; // { appToken } пока ждём смс/капчу
    this.authPromise = null; // чтобы параллельные запросы не логинились по нескольку раз
  }

  // ---------- хранение сессии ----------

  async loadSession() {
    if (!this.storePath) return;
    try {
      this.session = JSON.parse(await fs.readFile(this.storePath, 'utf8'));
    } catch {
      this.session = null;
    }
  }

  async saveSession() {
    if (!this.storePath) return;
    await fs.mkdir(path.dirname(this.storePath), { recursive: true });
    await fs.writeFile(this.storePath, JSON.stringify(this.session, null, 2), { mode: 0o600 });
  }

  // ---------- низкоуровневые запросы ----------

  // fetch с таймаутом и повторами при сетевых сбоях.
  // GET повторяем при любой сетевой ошибке, POST — только если не смогли даже подключиться
  // (чтобы случайно не отправить команду машине дважды)
  async #fetch(url, opts = {}) {
    const method = opts.method || 'GET';
    for (let attempt = 1; ; attempt++) {
      try {
        return await this.fetch(url, { ...opts, dispatcher: this.dispatcher, signal: AbortSignal.timeout(this.timeoutMs) });
      } catch (e) {
        const canRetry = method === 'GET' || CONNECT_CODES.has(errCode(e));
        if (!canRetry || attempt >= this.retries + 1) throw new NetworkError(e);
        this.log.warn?.(`StarLine: сетевой сбой (${errCode(e) || e.name}), повтор ${attempt}/${this.retries}`);
        await new Promise((r) => setTimeout(r, this.retryDelayMs * attempt));
      }
    }
  }

  async #json(res, what) {
    const text = await res.text();
    try {
      return JSON.parse(text);
    } catch {
      throw new StarlineError(`${what}: сервер вернул не JSON (HTTP ${res.status})`);
    }
  }

  async #idGet(pathname, params) {
    const url = `${this.idUrl}${pathname}?${new URLSearchParams(params)}`;
    const res = await this.#fetch(url);
    return this.#json(res, pathname);
  }

  // ---------- авторизация ----------

  async #getAppToken() {
    const codeRes = await this.#idGet('/apiV3/application/getCode/', {
      appId: this.appId,
      secret: md5(this.appSecret),
    });
    if (Number(codeRes.state) !== 1) {
      throw new StarlineError(`не удалось получить app code (проверь APP_ID/SECRET): ${JSON.stringify(codeRes.desc ?? codeRes)}`);
    }
    const code = codeRes.desc.code;
    const tokenRes = await this.#idGet('/apiV3/application/getToken/', {
      appId: this.appId,
      secret: md5(this.appSecret + code),
    });
    if (Number(tokenRes.state) !== 1) {
      throw new StarlineError(`не удалось получить app token: ${JSON.stringify(tokenRes.desc ?? tokenRes)}`);
    }
    return tokenRes.desc.token;
  }

  async #userLogin(appToken, { smsCode, captchaSid, captchaCode } = {}) {
    const form = new URLSearchParams({ login: this.login, pass: sha1(this.password) });
    if (smsCode) form.set('smsCode', smsCode);
    if (captchaSid && captchaCode) {
      form.set('captchaSid', captchaSid);
      form.set('captchaCode', captchaCode);
    }
    const res = await this.#fetch(`${this.idUrl}/apiV3/user/login/?${new URLSearchParams({ token: appToken })}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: form,
    });
    const data = await this.#json(res, 'user/login');
    const state = Number(data.state);
    const desc = data.desc || {};

    if (state === 1 && desc.user_token) return desc.user_token;

    if (desc.captchaSid) {
      this.pending = { appToken, captchaSid: desc.captchaSid };
      throw new NeedCaptchaError(desc.captchaImg);
    }
    if (desc.phone || state === 2) {
      this.pending = { appToken };
      if (smsCode) throw new StarlineError('код из СМС не подошёл, попробуй ещё раз');
      throw new NeedSmsError(desc.phone);
    }
    throw new StarlineError(`логин не прошёл: ${desc.message || JSON.stringify(desc)}`);
  }

  async #slidToSlnet(userToken) {
    const res = await this.#fetch(`${this.apiUrl}/json/v2/auth.slid`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ slid_token: userToken }),
    });
    const data = await this.#json(res, 'auth.slid');
    if (Number(data.code) !== 200) {
      throw new AuthExpiredError(`auth.slid: ${data.codestring || data.code}`);
    }
    const cookies = typeof res.headers.getSetCookie === 'function'
      ? res.headers.getSetCookie()
      : [res.headers.get('set-cookie') || ''];
    let slnet = null;
    let expires = Date.now() + 4 * 60 * 60 * 1000;
    for (const c of cookies) {
      const m = /(?:^|;\s*)slnet=([^;]+)/.exec(c);
      if (m) {
        slnet = m[1];
        const exp = /expires=([^;]+)/i.exec(c);
        if (exp && !Number.isNaN(Date.parse(exp[1]))) expires = Date.parse(exp[1]);
      }
    }
    if (!slnet) throw new StarlineError('StarLine не вернул slnet cookie');
    return { slnet, slnetExpires: expires, userId: String(data.user_id) };
  }

  async #finishLogin(userToken) {
    const sl = await this.#slidToSlnet(userToken);
    this.session = { userToken, ...sl };
    this.pending = null;
    await this.saveSession();
    this.log.info?.(`StarLine: авторизовался, user_id=${sl.userId}`);
  }

  async #fullLogin(extra) {
    const appToken = extra?.appToken || (await this.#getAppToken());
    const userToken = await this.#userLogin(appToken, extra);
    await this.#finishLogin(userToken);
  }

  async #authorize() {
    // сначала пробуем освежить slnet по сохранённому user token
    if (this.session?.userToken) {
      try {
        const sl = await this.#slidToSlnet(this.session.userToken);
        this.session = { ...this.session, ...sl };
        await this.saveSession();
        return;
      } catch (e) {
        if (!(e instanceof AuthExpiredError)) throw e;
        this.log.info?.('StarLine: user token протух, логинюсь заново');
      }
    }
    await this.#fullLogin();
  }

  async ensureAuth({ force = false } = {}) {
    const fresh = this.session?.slnet && this.session.slnetExpires - Date.now() > 5 * 60 * 1000;
    if (fresh && !force) return this.session;
    if (this.pending) {
      throw this.pending.captchaSid
        ? new NeedCaptchaError()
        : new NeedSmsError();
    }
    if (!this.authPromise) {
      this.authPromise = this.#authorize().finally(() => {
        this.authPromise = null;
      });
    }
    await this.authPromise;
    return this.session;
  }

  // ввод кода из смс, когда StarLine его попросил
  async submitSmsCode(code) {
    if (!this.pending) throw new StarlineError('сейчас код из СМС не нужен');
    await this.#fullLogin({ appToken: this.pending.appToken, smsCode: String(code).trim() });
  }

  async submitCaptcha(code) {
    if (!this.pending?.captchaSid) throw new StarlineError('сейчас капча не нужна');
    await this.#fullLogin({
      appToken: this.pending.appToken,
      captchaSid: this.pending.captchaSid,
      captchaCode: String(code).trim(),
    });
  }

  // начать логин заново (например если смс не пришла)
  resetPending() {
    this.pending = null;
  }

  // ---------- запросы к данным ----------

  async #api(method, pathname, body, retried = false) {
    const { slnet } = await this.ensureAuth();
    const res = await this.#fetch(`${this.apiUrl}${pathname}`, {
      method,
      headers: {
        Cookie: `slnet=${slnet}`,
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    const authFail = res.status === 401 || res.status === 403;
    const data = authFail ? null : await this.#json(res, pathname);
    const code = data ? Number(data.code) : res.status;
    if (authFail || code === 401 || code === 403) {
      if (retried) throw new StarlineError(`StarLine отказал в доступе (${code})`);
      this.session = { ...this.session, slnet: null, slnetExpires: 0 };
      return this.#api(method, pathname, body, true);
    }
    if (code !== 200) {
      throw new StarlineError(`StarLine ${pathname}: ${data.codestring || code}`);
    }
    return data;
  }

  async getDevices() {
    const { userId } = await this.ensureAuth();
    const data = await this.#api('GET', `/json/v2/user/${userId}/user_info`);
    return [...(data.devices || []), ...(data.shared_devices || [])];
  }

  async getDevice(deviceId) {
    const devices = await this.getDevices();
    const dev = deviceId ? devices.find((d) => String(d.device_id) === String(deviceId)) : devices[0];
    if (!dev) throw new StarlineError(deviceId ? `устройство ${deviceId} не найдено` : 'к аккаунту не привязано ни одного устройства');
    return dev;
  }

  async setParam(deviceId, type, value) {
    if (!Object.values(COMMANDS).includes(type)) throw new StarlineError(`неизвестная команда ${type}`);
    return this.#api('POST', `/json/v1/device/${deviceId}/set_param`, { type, [type]: value ? 1 : 0 });
  }
}
