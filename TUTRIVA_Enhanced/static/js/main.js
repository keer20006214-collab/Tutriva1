/* TUTRIVA shared JavaScript: API helper, formatting, toasts and the tutor card.
   Every page loads this first. */

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const DAYS_FULL = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

/** Call the Flask API. Returns parsed JSON; throws Error(message) when the server says ok:false. */
async function api(url, { method = 'GET', body = null, form = null } = {}) {
  const opts = { method, headers: { 'X-Requested-With': 'TUTRIVA' }, credentials: 'same-origin' };
  if (form) opts.body = form;                       // FormData (file upload)
  else if (body) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
  let res;
  try { res = await fetch(url, opts); } catch (e) { throw new Error('Cannot reach the server. Is Flask running?'); }
  let data = {};
  try { data = await res.json(); } catch (e) { /* non-JSON */ }
  if (res.status === 401 && !url.includes('/login') && !url.includes('/otp')) {
    if (location.pathname.includes('dashboard')) { location.href = '/?login=1'; }
  }
  if (!res.ok || data.ok === false) { const err = new Error(data.error || 'Something went wrong.'); err.status = res.status; throw err; }
  return data;
}

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const money = v => '₹' + Number(v || 0).toLocaleString('en-IN', { maximumFractionDigits: 2 });
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
function fmtDate(d) {                                   // '2026-12-10' -> '10 Dec 2026'
  if (!d) return '—';
  const [y, m, day] = String(d).slice(0, 10).split('-');
  return `${parseInt(day)} ${MONTHS[parseInt(m) - 1]} ${y}`;
}
function fmtDateTime(d) { return d ? `${fmtDate(d)}, ${t12(String(d).slice(11, 16))}` : '—'; }
function t12(t) {                                       // '18:00' -> '6:00 PM'
  if (!t) return '';
  let [h, m] = String(t).slice(0, 5).split(':').map(Number);
  const ap = h >= 12 ? 'PM' : 'AM'; h = h % 12 || 12;
  return `${h}:${String(m).padStart(2, '0')} ${ap}`;
}
const timeRange = (a, b) => `${t12(a)} – ${t12(b)}`;
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : '';
const badge = s => `<span class="st st-${esc(s)}">${esc(String(s).replace('_', ' '))}</span>`;
const payBadge = s => badge(s || 'unpaid');
const methodName = m => ({ demo_upi: 'Demo UPI', demo_online: 'Demo online', cash: 'Cash', admin_grant: 'Admin grant' }[m] || m || '—');

function toast(msg, type = 'success') {
  let box = document.getElementById('toasts');
  if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.className = 'toast-container position-fixed top-0 end-0 p-3'; document.body.appendChild(box); }
  const el = document.createElement('div');
  const color = type === 'error' ? 'danger' : type === 'info' ? 'primary' : 'success';
  el.className = `toast align-items-center text-bg-${color} border-0`;
  el.innerHTML = `<div class="d-flex"><div class="toast-body">${esc(msg)}</div><button class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button></div>`;
  box.appendChild(el);
  const t = new bootstrap.Toast(el, { delay: type === 'error' ? 6000 : 4000 }); t.show();
  el.addEventListener('hidden.bs.toast', () => el.remove());
}

/** Run an async action from a button: disables it, shows errors as toasts. */
async function act(btn, fn) {
  if (btn) btn.disabled = true;
  try { return await fn(); } catch (e) { toast(e.message, 'error'); }
  finally { if (btn) btn.disabled = false; }
}

const AVATAR_COLORS = ['#4338ca', '#0d9488', '#b45309', '#be185d', '#0369a1', '#7c3aed', '#15803d', '#c2410c'];
function avatar(photo, name, size = 56) {
  if (photo) return `<img class="avatar" src="/static/uploads/${esc(photo)}" alt="${esc(name)}" width="${size}" height="${size}" style="width:${size}px;height:${size}px">`;
  const ini = String(name || '?').replace(/^(Dr\.?|Mr\.?|Ms\.?|Mrs\.?)\s+/i, '').split(/\s+/).slice(0, 2).map(w => w[0]).join('').toUpperCase();
  const c = AVATAR_COLORS[(String(name || '').length) % AVATAR_COLORS.length];
  return `<span class="avatar" style="width:${size}px;height:${size}px;background:${c};font-size:${Math.round(size / 2.8)}px">${esc(ini)}</span>`;
}
const stars = r => r == null ? '<span class="text-muted small">No reviews yet</span>' :
  `<span class="stars"><i class="bi bi-star-fill"></i> ${r.toFixed(1)}</span>`;

/** One tutor card (used on homepage and the search page). */
function tutorCard(t) {
  const subs = [...new Set(t.subjects.map(s => s.subject_name))];
  const modeIcon = { online: 'bi-laptop', offline: 'bi-geo-alt', both: 'bi-arrows-angle-expand' }[t.teaching_mode];
  const days = DAYS.map((d, i) => `<span class="day-pill ${t.available_days.includes(i) ? 'on' : ''}">${d[0]}</span>`).join('');
  const areas = t.locations.map(l => l.area).join(', ');
  return `<div class="tutor-card ${t.is_featured ? 'featured' : ''}">
    ${t.is_featured ? '<span class="featured-ribbon"><i class="bi bi-stars"></i> FEATURED</span>' : ''}
    <div class="d-flex gap-3 align-items-center mb-2">
      ${avatar(t.photo, t.full_name, 60)}
      <div class="min-w-0">
        <h5 class="mb-0 fs-6">${esc(t.full_name)} ${t.is_verified ? '<i class="bi bi-patch-check-fill verified" title="Verified by TUTRIVA"></i>' : ''}</h5>
        <div class="small text-muted">${esc(t.highest_qualification)}${t.specialization ? ', ' + esc(t.specialization) : ''}</div>
        <div class="small">${stars(t.rating)} ${t.review_count ? `<span class="text-muted">(${t.review_count})</span>` : ''}</div>
      </div>
    </div>
    <div class="mb-2">${subs.slice(0, 4).map(s => `<span class="chip">${esc(s)}</span>`).join('')}</div>
    <div class="small text-muted mb-1"><i class="bi bi-mortarboard"></i> ${t.total_experience_years} yrs experience</div>
    <div class="small text-muted mb-1"><i class="bi ${modeIcon}"></i> ${cap(t.teaching_mode === 'both' ? 'Online & offline' : t.teaching_mode)}</div>
    <div class="small text-muted mb-2"><i class="bi bi-geo-alt"></i> ${esc(t.locality ? t.locality + ', ' : '')}${esc(t.city)}${t.teaching_mode !== 'online' && areas ? `<br><span class="ms-3">Teaches at: ${esc(areas)}</span>` : ''}</div>
    <div class="mb-3">${days}</div>
    <div class="mt-auto d-flex justify-content-between align-items-end">
      <div><div class="fee-big">${money(t.individual_fee)}<small class="text-muted fw-normal fs-6">/session</small></div>
        ${t.group_enabled ? `<div class="small text-muted">Group: ${money(t.group_fee)} each · up to ${t.max_group_capacity}</div>` : '<div class="small text-muted">One-on-one only</div>'}</div>
      <div class="d-flex gap-2"><button class="btn btn-light btn-sm" title="Save tutor" onclick="toggleFavorite(${t.id},${!!t.is_favorite},this)"><i class="bi ${t.is_favorite ? 'bi-heart-fill text-danger' : 'bi-heart'}"></i></button>
      <a class="btn btn-brand btn-sm" href="/tutors/${t.id}">View Profile</a></div>
    </div></div>`;
}

async function toggleFavorite(tutorId, isSaved, btn) {
  try {
    const method = isSaved ? 'DELETE' : 'POST';
    const result = await api(`/api/student/favorites/${tutorId}`, { method });
    btn.innerHTML = `<i class="bi ${isSaved ? 'bi-heart' : 'bi-heart-fill text-danger'}"></i>`;
    btn.setAttribute('onclick', `toggleFavorite(${tutorId},${!isSaved},this)`);
    toast(result.message);
  } catch (e) { toast(e.message || 'Log in as a student to save tutors.', 'error'); }
}

async function logout() { try { await api('/api/logout', { method: 'POST' }); } catch (e) { } location.href = '/'; }

/** Fill the navbar with the right buttons depending on who is logged in. */
async function initNav() {
  const slot = document.getElementById('navAuth');
  if (!slot) return;
  try {
    const { user } = await api('/api/me');
    if (user) {
      const dash = { student: '/student/dashboard', tutor: '/tutor/dashboard', admin: '/admin/dashboard' }[user.role];
      slot.innerHTML = `<a class="btn btn-outline-brand btn-sm me-2" href="${dash}"><i class="bi bi-speedometer2"></i> Dashboard</a>
        <button class="btn btn-sm btn-light" onclick="logout()">Logout</button>`;
      return;
    }
  } catch (e) { }
  slot.innerHTML = `<button class="btn btn-outline-brand btn-sm me-2" data-bs-toggle="modal" data-bs-target="#roleModal">Login</button>
    <button class="btn btn-brand btn-sm" data-bs-toggle="modal" data-bs-target="#roleModal">Get Started</button>`;
}
document.addEventListener('DOMContentLoaded', () => {
  initNav();
  if (new URLSearchParams(location.search).get('login') && document.getElementById('roleModal'))
    new bootstrap.Modal('#roleModal').show();
});

/** Reverse-geocode-free helper: search a place name with OpenStreetMap Nominatim. */
async function geocode(q) {
  const r = await fetch('https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=in&q=' + encodeURIComponent(q));
  const j = await r.json();
  return j[0] ? { lat: parseFloat(j[0].lat), lng: parseFloat(j[0].lon), name: j[0].display_name } : null;
}
