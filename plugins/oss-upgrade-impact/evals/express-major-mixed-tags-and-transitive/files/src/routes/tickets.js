const express = require('express');
const store = require('../store');

const router = express.Router();

// GET /tickets?filter[status]=open&filter[assignee]=sato
router.get('/', (req, res) => {
  const filter = req.query.filter || {};
  res.json(store.list(filter));
});

// POST /tickets   {"title": "...", "body": "..."}
router.post('/', (req, res) => {
  const { title, body } = req.body;
  if (!title) {
    return res.status(400).json({ error: 'title is required' });
  }
  res.status(201).json(store.add(title, body));
});

router.get('/:id', (req, res) => {
  const ticket = store.find(req.params.id);
  if (!ticket) {
    return res.status(404).json({ error: 'no such ticket' });
  }
  res.json(ticket);
});

router.delete('/:id', (req, res) => {
  store.remove(req.params.id);
  res.sendStatus(204);
});

module.exports = router;
