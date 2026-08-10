const fs = require('fs');

// Разбирает CSV-выписку в формат, который понимает движок из tax-engine.js.
//
// Ожидаемые колонки (первая строка — заголовок, разделитель — запятая):
//   date          — дата операции, YYYY-MM-DD
//   direction     — in | out
//   kind          — transfer | exchange
//   asset         — тикер актива, например USDT
//   amount        — количество
//   counterparty  — адрес/идентификатор второй стороны
//   price_rub     — рыночная цена актива в рублях на дату операции
//   proceeds_rub  — фактически полученная сумма в рублях (только для продаж)
//
// Реальные выгрузки с бирж почти никогда не идеальны — где-то не хватает
// цены, где-то битая дата. Поэтому парсер не падает на первой плохой строке:
// он собирает все ошибки, а валидные строки возвращает отдельно, чтобы
// пользователь мог обработать то, что распозналось, и точечно поправить остальное.

function parseRow(line, headers) {
  const cells = line.split(',').map((c) => c.trim());
  const row = {};
  headers.forEach((h, i) => { row[h] = cells[i]; });

  return {
    date: row.date,
    type: row.direction,
    kind: row.kind,
    asset: row.asset,
    amount: Number(row.amount),
    counterpartyAddress: row.counterparty,
    marketPriceRub: row.price_rub ? Number(row.price_rub) : undefined,
    proceedsRub: row.proceeds_rub ? Number(row.proceeds_rub) : undefined,
  };
}

function validateRow(tx, rowIndex, ownAddresses) {
  const errors = [];

  if (!tx.date || isNaN(new Date(tx.date).getTime())) errors.push('некорректная дата');
  if (!['in', 'out'].includes(tx.type)) errors.push('direction должен быть in или out');
  if (!['transfer', 'exchange'].includes(tx.kind)) errors.push('kind должен быть transfer или exchange');
  if (!tx.asset) errors.push('не указан asset');
  if (!(tx.amount > 0)) errors.push('amount должен быть положительным числом');

  // для перевода между своими же кошельками рыночная цена не нужна —
  // движок такую операцию всё равно не превращает ни в доход, ни в продажу
  const isInternal = ownAddresses.has(tx.counterpartyAddress);
  if (!isInternal && (tx.marketPriceRub === undefined || isNaN(tx.marketPriceRub))) {
    errors.push('не указана price_rub');
  }

  if (tx.kind === 'exchange' && tx.type === 'out' && (tx.proceedsRub === undefined || isNaN(tx.proceedsRub))) {
    errors.push('для продажи (exchange + out) обязательна proceeds_rub');
  }

  // +2: строка 1 — заголовок, плюс нумерация строк с 1, а не с 0
  return errors.map((e) => `строка ${rowIndex + 2}: ${e}`);
}

// Разбирает CSV, переданный прямо строкой (например, из тела HTTP-запроса) —
// без обращения к диску. parseCsv(filePath) ниже — просто обёртка поверх неё
// для случаев, когда файл всё же лежит локально.
function parseCsvString(raw, ownAddresses) {
  const trimmed = raw.trim();
  const [headerLine, ...lines] = trimmed.split('\n');
  const headers = headerLine.split(',').map((h) => h.trim());

  const validTransactions = [];
  const errors = [];

  lines
    .filter((line) => line.trim().length > 0)
    .forEach((line, i) => {
      const tx = parseRow(line, headers);
      const rowErrors = validateRow(tx, i, ownAddresses);

      if (rowErrors.length > 0) {
        errors.push(...rowErrors);
      } else {
        validTransactions.push(tx);
      }
    });

  return { validTransactions, errors };
}

function parseCsv(filePath, ownAddresses) {
  const raw = fs.readFileSync(filePath, 'utf-8');
  return parseCsvString(raw, ownAddresses);
}

module.exports = { parseCsv, parseCsvString };
