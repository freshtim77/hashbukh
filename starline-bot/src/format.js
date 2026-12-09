// превращает сырые данные устройства StarLine в человеческий текст

const on = (v) => v === true || v === 1 || v === '1' || v === 'true';

export const isArmed = (d) => on(d.car_state?.arm);
export const isEngineOn = (d) => on(d.car_state?.ign) || on(d.car_state?.run);

// какие датчики сейчас в тревоге
const ALARM_NAMES = {
  door: 'двери',
  hood: 'капот',
  trunk: 'багажник',
  hbrake: 'ручник',
  pbrake: 'тормоз',
  shock_l: 'удар (слабый)',
  shock_h: 'удар (сильный)',
  tilt: 'наклон',
  move: 'движение',
  add_l: 'доп. датчик (предупр.)',
  add_h: 'доп. датчик (тревога)',
  ign: 'зажигание',
  run: 'двигатель',
};

export function activeAlarms(d) {
  const alr = d.car_alr_state || {};
  return Object.entries(alr)
    .filter(([, v]) => on(v))
    .map(([k]) => ALARM_NAMES[k] || k);
}

export function openParts(d) {
  const s = d.car_state || {};
  const parts = [];
  if (on(s.door)) parts.push('двери');
  if (on(s.hood)) parts.push('капот');
  if (on(s.trunk)) parts.push('багажник');
  return parts;
}

export function escapeHtml(s) {
  return String(s).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
}

function ago(ts) {
  if (!ts) return null;
  const sec = Math.max(0, Math.round(Date.now() / 1000 - Number(ts)));
  if (sec < 60) return `${sec} с назад`;
  if (sec < 3600) return `${Math.round(sec / 60)} мин назад`;
  if (sec < 86400) return `${Math.round(sec / 3600)} ч назад`;
  return `${Math.round(sec / 86400)} дн назад`;
}

export function formatStatus(d) {
  const s = d.car_state || {};
  const lines = [];
  lines.push(`🚘 <b>${escapeHtml(d.alias || d.typename || `устройство ${d.device_id}`)}</b>`);

  const online = Number(d.status) === 1;
  lines.push(online ? '📶 на связи' : `📵 не на связи${d.ts_activity ? ` (был ${ago(d.ts_activity)})` : ''}`);

  const alarms = activeAlarms(d);
  if (alarms.length) lines.push(`🚨 <b>ТРЕВОГА:</b> ${alarms.join(', ')}`);

  lines.push(isArmed(d) ? '🔒 на охране' : '🔓 снята с охраны');
  lines.push(isEngineOn(d) ? '🟢 двигатель заведён' : '⚫ двигатель заглушен');

  const open = openParts(d);
  lines.push(open.length ? `🚪 открыто: ${open.join(', ')}` : '🚪 всё закрыто');

  if (on(s.webasto)) lines.push('🔥 подогреватель работает');
  if (on(s.valet)) lines.push('🛠 сервисный режим');
  if (on(s.hijack)) lines.push('🛑 антиограбление активно');

  const temps = [];
  if (d.ctemp != null) temps.push(`салон ${d.ctemp}°`);
  if (d.etemp != null) temps.push(`двигатель ${d.etemp}°`);
  if (temps.length) lines.push(`🌡 ${temps.join(', ')}`);

  if (d.battery != null) lines.push(`🔋 АКБ ${Number(d.battery).toFixed(1)} В`);
  if (d.gsm_lvl != null && online) lines.push(`📡 GSM ${d.gsm_lvl}/30`);

  const bal = d.balance?.active;
  if (bal?.value != null) lines.push(`💳 баланс симки ${bal.value} ${bal.currency || ''}`.trim());

  if (d.position?.ts) lines.push(`📍 координаты обновлены ${ago(d.position.ts)}`);

  return lines.join('\n');
}

// координаты: в ответе user_info (API v2) x — широта, y — долгота
// (проверено на живой сигналке: в API v3 наоборот, но мы ходим в v2)
export function getPosition(d) {
  const p = d.position;
  if (!p || p.x == null || p.y == null) return null;
  return { latitude: Number(p.x), longitude: Number(p.y), ts: p.ts, speed: p.s, sats: p.sat_qty };
}

// насколько свежие координаты: текст для пользователя
export function describePosition(pos) {
  const parts = [];
  if (pos.ts) {
    const when = new Date(pos.ts * 1000).toLocaleString('ru-RU');
    parts.push(`координаты от ${when} (${ago(pos.ts)})`);
  } else {
    parts.push('время координат неизвестно');
  }
  if (pos.speed) parts.push(`скорость ${pos.speed} км/ч`);
  if (pos.sats != null) parts.push(`спутников: ${pos.sats}`);
  let text = parts.join(', ');
  const ageMin = pos.ts ? (Date.now() / 1000 - pos.ts) / 60 : Infinity;
  if (ageMin > 15 || (pos.sats != null && pos.sats < 4)) {
    text += '\nℹ️ сигналка обновляет координаты сама: когда машина стоит или плохо ловит GPS (гараж, двор, крыша) — редко. на ходу обновляются часто';
  }
  return text;
}
