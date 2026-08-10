// Печатает сводку движка в консоль — вынесено отдельно, чтобы не дублировать
// один и тот же код форматирования в каждой демке.

function printSummary({ events, byYear }) {
  console.log('=== Классификация операций ===');
  for (const e of events) {
    const line = [`${e.date}`, `${e.category.padEnd(18)}`, `${e.amount} ${e.asset}`];
    if (e.incomeRub) line.push(`доход: ${Math.round(e.incomeRub)} ₽`);
    if (e.gainRub !== undefined) line.push(`прибыль/убыток: ${Math.round(e.gainRub)} ₽`);
    console.log(line.join('  |  '));
  }

  console.log('\n=== Сводка по годам ===');
  for (const [year, s] of Object.entries(byYear)) {
    console.log(`\n${year}:`);
    console.log(`  Прибыль/убыток от продаж (до переноса): ${s.grossGainRub} ₽`);
    console.log(`  Налоговая база (после переноса убытков): ${s.taxableAfterCarryforwardRub} ₽`);
    console.log(`  НДФЛ к уплате: ${s.ndflDueRub} ₽`);
    console.log(`  Оборот за год: ${s.turnoverRub} ₽`);
    console.log(`  Нужно уведомлять ФНС о зарубежном кошельке: ${s.mustNotifyFns ? 'ДА' : 'нет'}`);
  }
}

module.exports = { printSummary };
