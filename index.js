const { buildSummary } = require('./tax-engine');
const { printSummary } = require('./print-summary');

// "Свои" адреса — например, кошелёк на бирже + холодный кошелёк одного и того же
// человека. Переводы между ними не должны считаться ни доходом, ни продажей.
const ownAddresses = new Set(['exchange_wallet_1', 'cold_wallet_1']);

const transactions = [
  // 2025 год — получили доход, купили немного, но продали в минус (рынок упал)
  {
    date: '2025-02-10',
    type: 'in',
    kind: 'transfer',
    asset: 'USDT',
    amount: 1000,
    counterpartyAddress: 'client_overseas_llc',
    marketPriceRub: 95, // курс USDT/RUB на дату получения
  },
  {
    date: '2025-03-01',
    type: 'in',
    kind: 'transfer',
    asset: 'USDT',
    amount: 300,
    counterpartyAddress: 'exchange_wallet_1', // перевод между своими — не доход
  },
  {
    date: '2025-11-15',
    type: 'out',
    kind: 'exchange',
    asset: 'USDT',
    amount: 1000,
    counterpartyAddress: 'binance_pool',
    proceedsRub: 82000,   // продали дешевле, чем купили/получили — рынок просел
    marketPriceRub: 88,   // рыночная цена USDT/RUB на дату продажи
  },

  // 2026 год — доход больше, продажа в плюс, должен зачесться убыток 2025-го
  {
    date: '2026-01-20',
    type: 'in',
    kind: 'transfer',
    asset: 'USDT',
    amount: 3000,
    counterpartyAddress: 'client_nordic_studio',
    marketPriceRub: 96,
  },
  {
    date: '2026-06-05',
    type: 'out',
    kind: 'exchange',
    asset: 'USDT',
    amount: 3000,
    counterpartyAddress: 'binance_pool',
    proceedsRub: 315000,
    marketPriceRub: 105,
  },
];

const summary = buildSummary(transactions, ownAddresses);
printSummary(summary);
