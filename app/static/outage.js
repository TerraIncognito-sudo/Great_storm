// Outage mode: a countdown to the moments that matter, kept in localStorage so it
// survives reloads and works offline (the service worker caches this page).
(() => {
  const P = JSON.parse(document.getElementById('profile').textContent);
  const KEY = 'gf-outage';
  const $ = id => document.getElementById(id);
  const state = Object.assign({ start: null, checks: {}, inputs: {} }, JSON.parse(localStorage.getItem(KEY) || '{}'));
  const save = () => localStorage.setItem(KEY, JSON.stringify(state));

  const people = Math.max(1, P.people + P.pets * 0.5);
  const genKw = (P.generator_w || 0) / 1000;
  if (!P.battery_wh) document.querySelectorAll('[data-show="battery"]').forEach(el => el.hidden = true);
  if (!P.generator_w) document.querySelectorAll('[data-show="generator"]').forEach(el => el.hidden = true);
  $('lph').value = Math.max(0.3, Math.round(genKw * 0.5 * 10) / 10 || 1);
  if (!P.assessed) { P.water_litres = 0; P.food_days = 3; }

  // Restore inputs the user changed earlier.
  ['outdoor', 'indoor', 'insulation', 'freezer', 'load', 'fuel', 'lph', 'utility', 'notes'].forEach(id => {
    const el = $(id);
    if (state.inputs[id] !== undefined) el.value = state.inputs[id];
    el.addEventListener('input', () => { state.inputs[id] = el.value; save(); render(); });
  });

  const num = id => parseFloat($(id).value);
  const coolHours = target => {
    // Newton's law of cooling: T(t) = Tout + (T0 - Tout) e^(-t/τ)
    const tout = num('outdoor'), t0 = num('indoor'), tau = num('insulation');
    if (!(t0 > target) || !(target > tout)) return null;
    return -tau * Math.log((target - tout) / (t0 - tout));
  };
  const tempAt = h => {
    const tout = num('outdoor'), t0 = num('indoor'), tau = num('insulation');
    return tout + (t0 - tout) * Math.exp(-h / tau);
  };

  function events() {
    const ev = [];
    const heatNote = P.heat_independent ? ' (if you can\'t use your wood or gas heat)' : '';
    const add = (h, title, advice, kind = '') => { if (h !== null && isFinite(h) && h >= 0) ev.push({ h, title, advice, kind }); };

    add(4, 'Fridge food no longer safe', 'If the door stayed shut it kept food cold about 4 hours. Throw out meat, dairy and leftovers that got warmer than 4 °C for 2+ hours. A cooler with snow or ice helps.');
    add(num('freezer'), 'Freezer starts to thaw', 'Food with ice crystals can be refrozen; anything fully thawed and warm should go.');

    if (!P.heat_independent && P.heat_powered && P.generator_w >= 1000) {
      ev.push({ h: 0, title: 'Run your heat from the generator', advice: 'Your generator can power your heat source. Keep the generator outdoors.', kind: 'info' });
    }
    add(coolHours(15), 'House down to about 15 °C' + heatNote, 'Gather in one room, close off the rest, layer up and get blankets out.');
    add(coolHours(10), 'House down to about 10 °C' + heatNote, 'Too cold for babies, older adults and anyone unwell. Go to a warming centre (call 211) or somewhere with heat.', 'danger');
    add(coolHours(4), 'Pipes at risk of freezing' + heatNote, 'If you are leaving, shut off the main water valve and open the taps to drain the lines.', 'danger');

    if (P.well && !P.well_backup) ev.push({ h: 0, title: 'Well pump stopped', advice: 'No power means no running water — only your stored water from here. Don\'t flush unless you have water to spare.', kind: 'danger' });
    if (!(P.well && P.well_backup)) {
      const waterH = P.water_litres / (4 * people) * 24;
      add(waterH, 'Stored water runs out', `${P.water_litres} L at about ${Math.round(4 * people)} L a day. Ration drinking water before washing.`, 'danger');
    }
    add(P.food_days * 24, 'Stored food runs out', 'Plan a supply run, or head to a friend, family member or reception centre.');

    if (P.battery_wh) {
      const load = Math.max(1, num('load'));
      add(P.battery_wh * 0.85 / load, 'Battery power station empty', `At ${load} W. Lower the load (LED lights, phone charging) to stretch it.`);
    }
    if (P.generator_w) {
      const lph = Math.max(0.1, num('lph'));
      add(num('fuel') / lph, 'Generator out of fuel', 'Turn it off and let it cool before refuelling. Store fuel away from the house.');
    }
    if (P.medical_device && P.generator_w < 500) {
      const h = (P.battery_wh || 0) * 0.85 / 60;
      add(h, 'Medical device loses power', h ? 'Move to a place with power before this if the device is essential.' : 'There is no backup for the device. If it is essential, go somewhere with power now.', 'danger');
    }
    return ev.sort((a, b) => a.h - b.h);
  }

  const fmtSpan = h => {
    const m = Math.round(Math.abs(h) * 60);
    if (m < 60) return `${m} min`;
    const hh = Math.floor(m / 60), mm = m % 60;
    if (hh >= 48) return `${Math.round(hh / 24 * 2) / 2} days`;
    return mm ? `${hh} h ${mm} m` : `${hh} h`;
  };
  const fmtClock = d => d.toLocaleString(undefined, { weekday: 'short', hour: 'numeric', minute: '2-digit' });

  function render() {
    const running = !!state.start;
    const start = running ? new Date(state.start) : new Date();
    const elapsed = running ? (Date.now() - start) / 36e5 : 0;
    $('clock-idle').hidden = running;
    $('clock-running').hidden = !running;
    $('outage-title').innerHTML = running ? 'Power out. <span>Here\'s your clock.</span>' : 'Power\'s out? <span>Start the clock.</span>';
    $('timeline-heading').textContent = running ? 'Your outage timeline' : 'If the power went out now';

    const list = events();
    const tl = $('timeline');
    tl.innerHTML = '';
    let next = null;
    for (const e of list) {
      const remaining = e.h - elapsed;
      const past = running && remaining <= 0;
      if (!past && !next) next = e;
      const li = document.createElement('li');
      li.className = `tl-item ${e.kind} ${past ? 'past' : ''}`;
      const when = running
        ? (past ? `${fmtSpan(remaining)} ago` : `in ${fmtSpan(remaining)}`)
        : (e.h === 0 ? 'right away' : `after ${fmtSpan(e.h)}`);
      const at = running && e.h > 0 ? `<small>${fmtClock(new Date(start.getTime() + e.h * 36e5))}</small>` : '';
      li.innerHTML = `<div class="tl-when"><b>${when}</b>${at}</div><div class="tl-what"><h3></h3><p></p></div>`;
      li.querySelector('h3').textContent = (past ? '✓ ' : '') + e.title;
      li.querySelector('p').textContent = e.advice;
      tl.appendChild(li);
    }

    if (running) {
      $('elapsed').textContent = fmtSpan(elapsed).replace(' m', ' min');
      $('since').textContent = 'since ' + fmtClock(start);
      const t = tempAt(elapsed);
      $('indoor-now').textContent = P.heat_independent ? 'heated' : `${Math.round(t)} °C`;
      $('next-up').textContent = next ? `${next.title} · in ${fmtSpan(next.h - elapsed)}` : 'Nothing else on the clock';
    }
  }

  const start = when => { state.start = when.toISOString(); save(); render(); window.scrollTo({ top: 0, behavior: 'smooth' }); };
  $('start-now').addEventListener('click', () => start(new Date()));
  $('start-earlier').addEventListener('click', () => {
    const v = $('start-at').value;
    if (!v) { $('start-at').focus(); return; }
    const d = new Date(v);
    if (d > new Date()) { alert('That time is in the future.'); return; }
    start(d);
  });
  $('stop').addEventListener('click', () => {
    if (!confirm('Stop the outage clock?')) return;
    state.start = null; save(); render();
  });

  document.querySelectorAll('[data-check]').forEach(cb => {
    cb.checked = !!state.checks[cb.dataset.check];
    cb.addEventListener('change', () => { state.checks[cb.dataset.check] = cb.checked; save(); });
  });
  $('reset-checks').addEventListener('click', () => {
    state.checks = {}; save();
    document.querySelectorAll('[data-check]').forEach(cb => cb.checked = false);
  });

  const local = new Date(Date.now() - new Date().getTimezoneOffset() * 6e4);
  $('start-at').max = local.toISOString().slice(0, 16);
  render();
  setInterval(render, 30000);
  if (!('serviceWorker' in navigator)) $('offline-note').hidden = true;
})();
