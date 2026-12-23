// メモリ上の簡易ストア。本番では DB に置き換える。
const tickets = [
  { id: '1', title: 'プリンターが動かない', status: 'open', assignee: 'sato' },
  { id: '2', title: 'VPN に入れない', status: 'closed', assignee: 'sato' },
  { id: '3', title: 'パスワードの再発行', status: 'open', assignee: 'ito' },
];
const themes = new Map();

function list(filter) {
  return tickets.filter((t) => Object.keys(filter).every((key) => t[key] === filter[key]));
}

function find(id) {
  return tickets.find((t) => t.id === id);
}

function add(title, body) {
  const ticket = { id: String(tickets.length + 1), title, body, status: 'open', assignee: null };
  tickets.push(ticket);
  return ticket;
}

function remove(id) {
  const index = tickets.findIndex((t) => t.id === id);
  if (index >= 0) tickets.splice(index, 1);
}

function setTheme(user, theme) {
  themes.set(user, theme);
}

module.exports = { list, find, add, remove, setTheme };
