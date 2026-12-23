const express = require('express');

const router = express.Router();
const ATTACH_ROOT = process.env.ATTACH_ROOT || '/var/lib/ticketdesk/attachments';

// GET /attachments/2024/05/photo.png のように、階層つきのパスで添付ファイルを返す。
router.get('/*', (req, res) => {
  res.sendFile(req.params[0], { root: ATTACH_ROOT });
});

module.exports = router;
