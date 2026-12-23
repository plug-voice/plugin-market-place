const express = require('express');

const tickets = require('./routes/tickets');
const attachments = require('./routes/attachments');
const preferences = require('./routes/preferences');

function createApp() {
  const app = express();
  app.use(express.json());
  app.use('/tickets', tickets);
  app.use('/attachments', attachments);
  app.use('/preferences', preferences);
  app.use((req, res) => {
    res.status(404).json({ error: 'not found' });
  });
  return app;
}

module.exports = { createApp };
