const path = require('path');
const { parseCsv } = require('./parse-csv');
const { buildSummary } = require('./tax-engine');
const { printSummary } = require('./print-summary');

const ownAddresses = new Set(['exchange_wallet_1', 'cold_wallet_1']);
const filePath = path.join(__dirname, 'sample-export.csv');

const { validTransactions, errors } = parseCsv(filePath, ownAddresses);

if (errors.length > 0) {
  console.log('=== Строки с ошибками (пропущены при расчёте) ===');
  errors.forEach((e) => console.log('  ⚠ ' + e));
  console.log(`\nРаспознано корректно: ${validTransactions.length} из ${validTransactions.length + errors.length} строк\n`);
}

const summary = buildSummary(validTransactions, ownAddresses);
printSummary(summary);
