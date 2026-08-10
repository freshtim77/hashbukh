const express = require('express');
const path = require('path');
const cors = require('cors');
const { parseCsvString } = require('./parse-csv');
const { buildSummary } = require('./tax-engine');

const app = express();
app.use(cors()); // локальный прототип: разрешаем запросы с любого источника
app.use(express.json({ limit: '2mb' })); // выписки могут быть довольно длинными
app.use(express.static(path.join(__dirname, 'public'))); // лендинг лежит в public/ и раздаётся как статика

// Проверка живости — полезно и для мониторинга, и просто чтобы убедиться,
// что сервер вообще поднялся.
app.get('/api/health', (req, res) => {
  res.json({ status: 'ok' });
});

// Основной эндпоинт: принимает сырой CSV и список "своих" адресов,
// возвращает классификацию операций и налоговую сводку по годам.
//
// Тело запроса:
//   {
//     "csv": "date,direction,kind,...\n2025-02-10,in,transfer,...",
//     "ownAddresses": ["exchange_wallet_1", "cold_wallet_1"]
//   }
app.post('/api/summary', (req, res) => {
  const { csv, ownAddresses } = req.body;

  if (typeof csv !== 'string' || csv.trim().length === 0) {
    return res.status(400).json({ error: 'поле "csv" обязательно и должно быть непустой строкой' });
  }

  const ownAddressSet = new Set(Array.isArray(ownAddresses) ? ownAddresses : []);

  let parsed;
  try {
    parsed = parseCsvString(csv, ownAddressSet);
  } catch (err) {
    return res.status(400).json({ error: `не удалось разобрать CSV: ${err.message}` });
  }

  const { validTransactions, errors: parseErrors } = parsed;

  let summary;
  try {
    summary = buildSummary(validTransactions, ownAddressSet);
  } catch (err) {
    // например, FifoLedger.consume() ругается, если продают больше, чем когда-либо получали —
    // это тоже ошибка в данных пользователя, а не сбой сервера
    return res.status(400).json({
      error: `ошибка расчёта: ${err.message}`,
      parseErrors,
    });
  }

  res.json({
    parseErrors,          // строки, которые не прошли валидацию и были пропущены
    rowsProcessed: validTransactions.length,
    events: summary.events,
    byYear: summary.byYear,
  });
});

const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`Хэшбух API слушает на порту ${PORT}`);
});
