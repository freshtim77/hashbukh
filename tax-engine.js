const { classifyTransaction } = require('./classify');
const { FifoLedger } = require('./fifo-ledger');

const NOTIFICATION_THRESHOLD_RUB = 600000; // порог для уведомления ФНС о зарубежном кошельке
const LOSS_CARRYFORWARD_YEARS = 3;         // убыток можно зачесть в течение 3 лет после года получения
const NDFL_BRACKET_RUB = 2400000;          // граница, после которой ставка НДФЛ повышается

function yearOf(dateStr) {
  return new Date(dateStr).getFullYear();
}

// Правило 80%: если продали дешевле 80% рыночной котировки на дату сделки,
// для налога всё равно считается доход от 80% этой котировки — то есть
// искусственно занизить продажу ради налога не получится.
function applyEightyPercentRule(actualProceedsRub, marketPriceRubPerUnit, amount) {
  const marketValue = marketPriceRubPerUnit * amount;
  const floor = marketValue * 0.8;
  return Math.max(actualProceedsRub, floor);
}

// Основной проход по истории операций: классифицирует каждую, ведёт ФИФО-леджер,
// считает прибыль/убыток по годам и суммарный оборот (для порога уведомления).
function computeTaxSummary(transactions, ownAddresses) {
  const ledger = new FifoLedger();
  const yearlyGains = {};    // { year: суммарная прибыль/убыток от продаж, руб }
  const yearlyTurnover = {}; // { year: суммарный оборот, для проверки порога }
  const events = [];

  const sorted = [...transactions].sort((a, b) => new Date(a.date) - new Date(b.date));

  for (const tx of sorted) {
    const category = classifyTransaction(tx, ownAddresses);
    const year = yearOf(tx.date);
    const event = { ...tx, category };

    if (category === 'client_income') {
      // рыночная цена на дату поступления — это и есть доход, а заодно
      // "цена входа" для будущей продажи этой партии
      ledger.addLot(tx.date, tx.asset, tx.amount, tx.marketPriceRub);
      yearlyTurnover[year] = (yearlyTurnover[year] || 0) + tx.amount * tx.marketPriceRub;
      event.incomeRub = tx.amount * tx.marketPriceRub;
    }

    if (category === 'purchase') {
      ledger.addLot(tx.date, tx.asset, tx.amount, tx.priceRubPerUnit);
    }

    if (category === 'sale') {
      const costBasis = ledger.consume(tx.asset, tx.amount);
      const proceeds = applyEightyPercentRule(tx.proceedsRub, tx.marketPriceRub, tx.amount);
      const gain = proceeds - costBasis;

      yearlyGains[year] = (yearlyGains[year] || 0) + gain;
      yearlyTurnover[year] = (yearlyTurnover[year] || 0) + proceeds;

      event.costBasisRub = costBasis;
      event.proceedsRub = proceeds;
      event.gainRub = gain;
    }

    events.push(event);
  }

  return { events, yearlyGains, yearlyTurnover };
}

// Перенос убытков: убыточный год гасится будущей прибылью в течение
// 3 лет после года получения убытка (после — сгорает).
function applyLossCarryforward(yearlyGains) {
  const years = Object.keys(yearlyGains).map(Number).sort((a, b) => a - b);
  const taxableByYear = {};
  const lossBank = []; // { year, remaining }

  for (const year of years) {
    let gain = yearlyGains[year];

    if (gain < 0) {
      lossBank.push({ year, remaining: -gain });
      taxableByYear[year] = 0;
      continue;
    }

    // гасим сначала самые старые ещё не сгоревшие убытки
    for (const loss of lossBank) {
      if (gain <= 0) break;
      if (year - loss.year > LOSS_CARRYFORWARD_YEARS) continue; // просрочен
      const offset = Math.min(loss.remaining, gain);
      loss.remaining -= offset;
      gain -= offset;
    }

    taxableByYear[year] = gain;
  }

  return taxableByYear;
}

// НДФЛ по прогрессивной шкале для физлиц-резидентов: 13% до 2.4 млн, 15% сверху.
function ndflDue(taxableRub) {
  if (taxableRub <= 0) return 0;
  if (taxableRub <= NDFL_BRACKET_RUB) return taxableRub * 0.13;
  return NDFL_BRACKET_RUB * 0.13 + (taxableRub - NDFL_BRACKET_RUB) * 0.15;
}

// Проверка порога уведомления ФНС о зарубежном кошельке (600 000 ₽ оборота в год)
function checkNotificationThreshold(yearlyTurnover) {
  const flags = {};
  for (const [year, turnover] of Object.entries(yearlyTurnover)) {
    flags[year] = {
      turnoverRub: turnover,
      mustNotify: turnover > NOTIFICATION_THRESHOLD_RUB,
    };
  }
  return flags;
}

// Собирает всё в готовую сводку по годам — это то, что в итоге увидит пользователь
function buildSummary(transactions, ownAddresses) {
  const { events, yearlyGains, yearlyTurnover } = computeTaxSummary(transactions, ownAddresses);
  const taxableByYear = applyLossCarryforward(yearlyGains);
  const notificationFlags = checkNotificationThreshold(yearlyTurnover);

  const byYear = {};
  for (const year of Object.keys(taxableByYear)) {
    byYear[year] = {
      grossGainRub: Math.round(yearlyGains[year]),
      taxableAfterCarryforwardRub: Math.round(taxableByYear[year]),
      ndflDueRub: Math.round(ndflDue(taxableByYear[year])),
      turnoverRub: Math.round(yearlyTurnover[year] || 0),
      mustNotifyFns: notificationFlags[year]?.mustNotify || false,
    };
  }

  return { events, byYear };
}

module.exports = {
  computeTaxSummary,
  applyLossCarryforward,
  ndflDue,
  checkNotificationThreshold,
  buildSummary,
  NOTIFICATION_THRESHOLD_RUB,
  LOSS_CARRYFORWARD_YEARS,
};
