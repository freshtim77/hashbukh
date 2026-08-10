// FIFO-леджер: хранит партии полученной/купленной крипты в порядке поступления
// и списывает их методом "первым пришёл — первым ушёл" при продаже.
//
// Зачем это вообще нужно: если вы получили 0.5 BTC в марте по одной цене
// и ещё 0.5 BTC в июне по другой, а в сентябре продали 0.6 BTC — надо точно
// знать, какая часть из мартовской партии, а какая из июньской, чтобы верно
// посчитать себестоимость и, соответственно, налогооблагаемую прибыль.

class FifoLedger {
  constructor() {
    this.lots = []; // { date, asset, amount, costBasisRubPerUnit }
  }

  // Добавить партию. И покупка, и доход от клиента формируют базу для будущей
  // продажи — просто себестоимость единицы в первом случае это цена покупки,
  // а во втором — рыночная цена на дату получения (это и есть доход, который
  // облагается НДФЛ отдельно, но одновременно становится "ценой входа" в актив).
  addLot(date, asset, amount, costBasisRubPerUnit) {
    this.lots.push({ date, asset, amount, costBasisRubPerUnit });
  }

  // Списать amount единиц актива по ФИФО, вернуть суммарную себестоимость
  // списанной части в рублях.
  consume(asset, amount) {
    let remaining = amount;
    let totalCostBasis = 0;

    for (const lot of this.lots) {
      if (lot.asset !== asset || lot.amount <= 0) continue;
      if (remaining <= 0) break;

      const take = Math.min(lot.amount, remaining);
      totalCostBasis += take * lot.costBasisRubPerUnit;
      lot.amount -= take;
      remaining -= take;
    }

    if (remaining > 1e-8) {
      throw new Error(
        `Недостаточно партий ${asset} для списания ${amount} (не хватает ${remaining.toFixed(8)}) — проверьте полноту истории операций`
      );
    }

    this.lots = this.lots.filter((l) => l.amount > 1e-8); // подчищаем пустые партии

    return totalCostBasis;
  }

  // Остаток по активу на текущий момент — полезно для сверки с балансом на бирже
  balanceOf(asset) {
    return this.lots
      .filter((l) => l.asset === asset)
      .reduce((sum, l) => sum + l.amount, 0);
  }
}

module.exports = { FifoLedger };
