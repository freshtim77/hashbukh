// Определяет тип операции по направлению и адресу контрагента.
//
// tx: {
//   type: 'in' | 'out',
//   kind: 'transfer' | 'exchange',   // exchange = сделка на бирже (крипта<->крипта или крипта<->рубль)
//   counterpartyAddress: string,
// }
// ownAddresses: Set<string> — все адреса/кошельки, принадлежащие самому пользователю
//   (если и отправитель, и получатель — вы сами, это не доход и не расход)

function classifyTransaction(tx, ownAddresses) {
  const isOwnCounterparty = ownAddresses.has(tx.counterpartyAddress);

  if (isOwnCounterparty) {
    return 'internal_transfer'; // просто переложили деньги между своими же кошельками
  }

  if (tx.kind === 'exchange') {
    // сделка на бирже: списание актива = продажа, зачисление = покупка
    return tx.type === 'out' ? 'sale' : 'purchase';
  }

  if (tx.type === 'in') {
    return 'client_income'; // пришло с внешнего адреса — считаем доходом от клиента
  }

  return 'unclassified'; // на всякий случай: не должно всплывать при нормальных данных
}

module.exports = { classifyTransaction };
