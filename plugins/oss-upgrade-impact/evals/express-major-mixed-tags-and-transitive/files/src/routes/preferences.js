const express = require('express');
const store = require('../store');

const router = express.Router();

// どの画面にもある「テーマ切り替え」のフォームから呼ばれる。切り替えたら、元の画面に戻す。
router.post('/theme', (req, res) => {
  store.setTheme(req.get('X-User'), req.query.theme);
  res.redirect('back');
});

router.post('/reset', (req, res) => {
  store.setTheme(req.get('X-User'), 'light');
  res.redirect(303, '/tickets');
});

module.exports = router;
