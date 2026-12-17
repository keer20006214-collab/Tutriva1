/* Tutor profile form: dynamic subject rows, Leaflet location picker, availability slots.
   tutorFormInit({ mode: 'register' | 'edit', profile: {...} }) */
const TF = { map: null, markers: [], mode: 'register', slots: [], pickedDays: new Set() };

function tfSubjectRow(s = {}) {
  const d = document.createElement('div');
  d.className = 'row-box subject-row';
  d.innerHTML = `<button type="button" class="btn btn-sm btn-light rm" title="Remove"><i class="bi bi-x-lg"></i></button>
    <div class="row g-2 pe-4">
      <div class="col-md-4"><label class="form-label">Subject *</label><input class="form-control s-name" list="subjList" value="${esc(s.subject_name || '')}" placeholder="e.g. Mathematics"></div>
      <div class="col-md-4"><label class="form-label">Class / level *</label><input class="form-control s-level" value="${esc(s.level || '')}" placeholder="e.g. Class 8-10"></div>
      <div class="col-md-4"><label class="form-label">Experience (years)</label><input class="form-control s-exp" type="number" min="0" step="0.5" value="${s.experience_years ?? ''}"></div>
      <div class="col-12"><label class="form-label">Expertise</label><input class="form-control s-desc" maxlength="400" value="${esc(s.description || '')}" placeholder="Topics you are strong in"></div>
    </div>`;
  d.querySelector('.rm').onclick = () => { if (document.querySelectorAll('.subject-row').length > 1) d.remove(); else toast('Keep at least one subject.', 'error'); };
  document.getElementById('subjectRows').appendChild(d);
}

function tfLocationRow(l) {
  const d = document.createElement('div');
  d.className = 'row-box loc-row';
  d.dataset.lat = l.latitude; d.dataset.lng = l.longitude;
  d.innerHTML = `<button type="button" class="btn btn-sm btn-light rm" title="Remove"><i class="bi bi-x-lg"></i></button>
    <div class="row g-2 pe-4">
      <div class="col-md-3"><label class="form-label">City</label><input class="form-control l-city" value="${esc(l.city || '')}"></div>
      <div class="col-md-3"><label class="form-label">Area / locality *</label><input class="form-control l-area" value="${esc(l.area || '')}"></div>
      <div class="col-md-4"><label class="form-label">Public meeting place</label><input class="form-control l-label" value="${esc(l.label || '')}" placeholder="e.g. Central Library"></div>
      <div class="col-md-2"><label class="form-label">Travel (km)</label><input class="form-control l-rad" type="number" min="0" max="50" step="0.5" value="${l.travel_radius_km ?? 3}"></div>
    </div>
    <div class="small text-muted mt-1"><i class="bi bi-pin-map"></i> ${Number(l.latitude).toFixed(4)}, ${Number(l.longitude).toFixed(4)}</div>`;
  const marker = L.marker([l.latitude, l.longitude]).addTo(TF.map);
  d._marker = marker;
  d.querySelector('.rm').onclick = () => { TF.map.removeLayer(marker); d.remove(); };
  document.getElementById('locationRows').appendChild(d);
}

async function tfAddLocationAt(lat, lng, prefill = {}) {
  const l = { latitude: lat, longitude: lng, city: prefill.city || document.querySelector('[name=city]').value, area: prefill.area || '', label: prefill.label || '', travel_radius_km: 3 };
  if (!l.area) {                                   // try to name the clicked place (OpenStreetMap reverse geocoding)
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&zoom=16&lat=${lat}&lon=${lng}`);
      const j = await r.json(); const a = j.address || {};
      l.area = a.suburb || a.neighbourhood || a.city_district || a.village || a.town || '';
      l.city = a.city || a.town || l.city;
    } catch (e) { }
  }
  tfLocationRow(l);
}

function tfRenderSlots() {
  const box = document.getElementById('slotList');
  TF.slots.sort((a, b) => a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time));
  box.innerHTML = TF.slots.length ? TF.slots.map((s, i) => `<span class="chip teal" style="font-size:.85rem">${DAYS[s.day_of_week]} ${t12(s.start_time)}–${t12(s.end_time)} <a href="#" class="text-danger ms-1 slot-rm" data-i="${i}" onclick="return false"><i class="bi bi-x-circle-fill"></i></a></span>`).join('')
    : '<span class="text-muted small">No slots yet.</span>';
  box.querySelectorAll('.slot-rm').forEach(a => a.onclick = () => { TF.slots.splice(+a.dataset.i, 1); tfRenderSlots(); });
}
function addMinutes(t, m) { const [h, mi] = t.split(':').map(Number); const x = h * 60 + mi + m; return `${String(Math.floor(x / 60) % 24).padStart(2, '0')}:${String(x % 60).padStart(2, '0')}`; }

function tfToggleMode() {
  const mode = document.querySelector('[name=teaching_mode]:checked').value;
  document.getElementById('locationBox').classList.toggle('d-none', mode === 'online');
  if (mode !== 'online') setTimeout(() => TF.map.invalidateSize(), 150);
}

function tutorFormInit({ mode = 'register', profile = null } = {}) {
  TF.mode = mode;
  const f = document.getElementById('tutorForm');
  // map
  TF.map = L.map('regMap').setView([12.9716, 77.5946], 11);
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap contributors' }).addTo(TF.map);
  TF.map.on('click', e => tfAddLocationAt(e.latlng.lat, e.latlng.lng));
  document.getElementById('placeSearchBtn').onclick = async () => {
    const q = document.getElementById('placeSearch').value.trim(); if (!q) return;
    const r = await geocode(q); if (!r) return toast('Place not found. Try a different name.', 'error');
    TF.map.setView([r.lat, r.lng], 15);
  };
  document.getElementById('placeSearch').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); placeSearchBtn.click(); } });

  // subjects
  const subjList = document.createElement('datalist'); subjList.id = 'subjList';
  ['Mathematics', 'Physics', 'Chemistry', 'Biology', 'English', 'Hindi', 'Science', 'Computer Science', 'Python', 'Accountancy', 'Economics', 'Social Studies'].forEach(s => subjList.innerHTML += `<option value="${s}">`);
  document.body.appendChild(subjList);
  document.getElementById('addSubject').onclick = () => tfSubjectRow();

  // days + slots
  document.getElementById('dayPick').innerHTML = DAYS.map((d, i) => `<input type="checkbox" class="btn-check day-cb" id="day${i}" value="${i}"><label class="btn btn-outline-brand btn-sm" for="day${i}">${d}</label>`).join('');
  document.getElementById('addSlots').onclick = () => {
    const days = [...document.querySelectorAll('.day-cb:checked')].map(c => +c.value);
    const start = document.getElementById('slotStart').value;
    if (!days.length || !start) return toast('Select at least one day and a start time.', 'error');
    const dur = +f.session_duration_minutes.value;
    days.forEach(d => { if (!TF.slots.some(s => s.day_of_week === d && s.start_time === start)) TF.slots.push({ day_of_week: d, start_time: start, end_time: addMinutes(start, dur) }); });
    tfRenderSlots();
  };
  f.session_duration_minutes.addEventListener('change', () => {    // keep slot lengths consistent with the new duration
    const dur = +f.session_duration_minutes.value; TF.slots.forEach(s => s.end_time = addMinutes(s.start_time, dur)); tfRenderSlots();
  });
  document.getElementById('groupOn').onchange = e => document.getElementById('groupFields').classList.toggle('d-none', !e.target.checked);
  document.querySelectorAll('[name=teaching_mode]').forEach(r => r.onchange = tfToggleMode);

  // prefill (edit mode)
  if (profile) {
    ['full_name', 'city', 'locality', 'highest_qualification', 'college', 'specialization', 'certifications', 'total_experience_years',
      'previous_experience', 'intro', 'teaching_approach', 'individual_fee', 'group_fee', 'max_group_capacity'].forEach(k => { if (f[k] && profile[k] != null) f[k].value = profile[k]; });
    f.email_ro.value = profile.email; f.mobile_ro.value = profile.mobile;
    f.session_duration_minutes.value = profile.session_duration_minutes;
    document.querySelector(`[name=teaching_mode][value=${profile.teaching_mode}]`).checked = true;
    if (profile.group_enabled) { groupOn.checked = true; groupFields.classList.remove('d-none'); }
    profile.subjects.forEach(tfSubjectRow);
    profile.locations.forEach(l => tfLocationRow({ ...l, latitude: +l.latitude, longitude: +l.longitude, travel_radius_km: +l.travel_radius_km }));
    TF.slots = profile.availability.map(a => ({ day_of_week: a.day_of_week, start_time: String(a.start_time).slice(0, 5), end_time: String(a.end_time).slice(0, 5) }));
    if (profile.locations.length) TF.map.setView([+profile.locations[0].latitude, +profile.locations[0].longitude], 12);
  } else tfSubjectRow();
  tfRenderSlots(); tfToggleMode();

  f.addEventListener('submit', async e => {
    e.preventDefault();
    const btn = document.getElementById('tutorSubmit');
    await act(btn, async () => {
      if (TF.mode === 'register' && f.password.value !== f.confirm_password.value) throw new Error('Passwords do not match.');
      const fd = new FormData(f);
      if (!groupOn.checked) fd.delete('group_enabled');
      fd.delete('email_ro'); fd.delete('mobile_ro');
      const subjects = [...document.querySelectorAll('.subject-row')].map(r => ({
        subject_name: r.querySelector('.s-name').value, level: r.querySelector('.s-level').value,
        experience_years: r.querySelector('.s-exp').value, description: r.querySelector('.s-desc').value }));
      const locations = (document.querySelector('[name=teaching_mode]:checked').value === 'online') ? [] :
        [...document.querySelectorAll('.loc-row')].map(r => ({ city: r.querySelector('.l-city').value, area: r.querySelector('.l-area').value,
          label: r.querySelector('.l-label').value, travel_radius_km: r.querySelector('.l-rad').value, latitude: r.dataset.lat, longitude: r.dataset.lng }));
      fd.set('profile_json', JSON.stringify({ subjects, locations, availability: TF.slots }));
      const r = await api(TF.mode === 'register' ? '/api/tutor/register' : '/api/tutor/profile', { method: 'POST', form: fd });
      if (TF.mode === 'register') location.href = r.redirect;
      else { toast(r.message); if (window.onProfileSaved) window.onProfileSaved(); }
    });
  });
}
