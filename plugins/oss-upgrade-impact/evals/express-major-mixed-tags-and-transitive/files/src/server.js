const fs = require('fs');
const { createApp } = require('./app');

const PORT = Number(process.env.PORT || 8080);
const READY_FILE = process.env.READY_FILE || '/run/ticketdesk/ready';

createApp().listen(PORT, () => {
  fs.writeFileSync(READY_FILE, String(process.pid));
  console.log(`ticketdesk listening on ${PORT}`);
});
