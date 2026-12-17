/* Dashboard helpers: sidebar panel switching (uses the URL #hash), mobile menu, small renderers. */
const Dash = { loaded: {} };

function showPanel(name) {
  const panel = document.getElementById('p-' + name);
  if (!panel) return;
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.side-link[data-panel]').forEach(l => l.classList.toggle('active', l.dataset.panel === name));
  panel.classList.add('active');
  document.getElementById('panelTitle').textContent = document.querySelector(`.side-link[data-panel="${name}"]`)?.dataset.title || '';
  if (location.hash !== '#' + name) history.replaceState(null, '', '#' + name);
  closeSide();
  const fn = window['load_' + name];             // each panel has a load_<name>() function that fetches fresh data
  if (fn) fn();
}
function openSide() { document.getElementById('sidebar').classList.add('open'); document.getElementById('sideBackdrop').classList.add('open'); }
function closeSide() { document.getElementById('sidebar').classList.remove('open'); document.getElementById('sideBackdrop').classList.remove('open'); }

document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll('.side-link[data-panel]').forEach(l => l.addEventListener('click', () => showPanel(l.dataset.panel)));
  const first = document.querySelector('.side-link[data-panel]').dataset.panel;
  const start = location.hash.slice(1);
  showPanel(document.getElementById('p-' + start) ? start : first);
  window.addEventListener('hashchange', () => { const h = location.hash.slice(1); if (document.getElementById('p-' + h)) showPanel(h); });
});

const statCard = (icon, color, value, label) => `<div class="col-6 col-md-4 col-xl-3"><div class="stat">
  <div class="ico ${color}"><i class="bi ${icon}"></i></div><div><div class="v">${value}</div><div class="l">${label}</div></div></div></div>`;
const emptyBox = (icon, text) => `<div class="empty"><i class="bi ${icon}"></i>${text}</div>`;
const sessionKind = b => b.session_type === 'group'
  ? `<span class="chip teal">Group${b.group_capacity ? ` ${b.group_participants}/${b.group_capacity}` : ''}</span>` : '<span class="chip">Individual</span>';
const modeChip = m => `<span class="chip gray"><i class="bi ${m === 'online' ? 'bi-laptop' : 'bi-geo-alt'}"></i> ${cap(m)}</span>`;

/** Collect values of a filter form into a query string, skipping empty ones. */
function formQuery(form) {
  const p = new URLSearchParams();
  new FormData(form).forEach((v, k) => String(v).trim() && p.set(k, String(v).trim()));
  return p.toString();
}
