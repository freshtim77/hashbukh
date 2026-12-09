// периодически опрашивает машину и шлёт уведомления, когда что-то поменялось

import { activeAlarms, escapeHtml, isArmed, isEngineOn, openParts } from './format.js';

export function diffEvents(prev, cur, { lowBattery }) {
  const events = [];
  if (!prev) return events;

  const prevAlarms = new Set(activeAlarms(prev));
  const newAlarms = activeAlarms(cur).filter((a) => !prevAlarms.has(a));
  if (newAlarms.length) events.push(`🚨🚨 <b>ТРЕВОГА!</b> сработало: ${newAlarms.join(', ')}`);

  if (isArmed(prev) !== isArmed(cur)) {
    events.push(isArmed(cur) ? '🔒 машина поставлена на охрану' : '🔓 машина снята с охраны');
  }
  if (isEngineOn(prev) !== isEngineOn(cur)) {
    events.push(isEngineOn(cur) ? '🟢 двигатель заведён' : '⚫ двигатель заглушен');
  }

  const prevOpen = new Set(openParts(prev));
  const opened = openParts(cur).filter((p) => !prevOpen.has(p));
  if (opened.length) events.push(`🚪 открыли: ${opened.join(', ')}${isArmed(cur) ? ' (машина на охране!)' : ''}`);

  const wasOnline = Number(prev.status) === 1;
  const isOnline = Number(cur.status) === 1;
  if (wasOnline && !isOnline) events.push('📵 сигналка пропала со связи');
  if (!wasOnline && isOnline) events.push('📶 сигналка снова на связи');

  if (lowBattery && cur.battery != null && prev.battery != null) {
    const b = Number(cur.battery);
    if (b > 0 && b < lowBattery && Number(prev.battery) >= lowBattery) {
      events.push(`🪫 АКБ просел до ${b.toFixed(1)} В`);
    }
  }
  return events;
}

export function startWatcher({ starline, getDeviceId, notify, intervalSec, lowBattery, logger = console }) {
  if (!intervalSec || intervalSec <= 0) return () => {};
  let prev = null;
  let failures = 0;
  let stopped = false;
  let timer = null;

  const tick = async () => {
    try {
      const cur = await starline.getDevice(getDeviceId());
      if (prev && String(prev.device_id) !== String(cur.device_id)) prev = null; // сменили машину
      for (const ev of diffEvents(prev, cur, { lowBattery })) await notify(ev);
      prev = cur;
      failures = 0;
    } catch (e) {
      failures++;
      logger.warn?.(`watcher: ${e.message}`);
      // не спамим: сообщаем только когда ошибка повторилась 3 раза подряд
      if (failures === 3) await notify(`⚠️ не могу достучаться до StarLine: ${escapeHtml(e.message)}`).catch(() => {});
    } finally {
      if (!stopped) timer = setTimeout(tick, intervalSec * 1000);
    }
  };
  timer = setTimeout(tick, 2000);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
