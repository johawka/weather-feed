const zipField = document.querySelector('#zip');
const locateButton = document.querySelector('#locate');
const status = document.querySelector('#status');
const frame = document.querySelector('#dashboard');
const placeholder = document.querySelector('#placeholder');
const screenPicker = document.querySelector('#screen');
const layoutPicker = document.querySelector('#layout');
const zipPattern = /^[0-9]{5}$/;
let selection = {};
let revision = 0;
let busy = false;
let request;

function startUpdate(message) {
  request?.abort();
  busy = true;
  status.textContent = message;
  return ++revision;
}

function showDashboard(data, notice) {
  document.querySelector('#location-label').textContent = data.location;
  document.querySelector('#location-source').textContent = {
    default: 'Default location',
    zip: 'ZIP location',
    located: 'Located',
  }[data.mode];
  document.querySelector('#location-icon').classList.toggle('located', data.mode === 'located');
  frame.alt = `Weather charts for ${data.location}. Text readings follow.`;
  frame.width = data.width;
  frame.height = data.height;
  frame.src = `data:image/png;base64,${data.image}`;
  frame.hidden = false;
  placeholder.hidden = true;

  const readings = data.readings.flatMap(chart => {
    const label = document.createElement('dt');
    const value = document.createElement('dd');
    label.textContent = chart.label;
    value.textContent = [chart.current?.label, chart.summary?.label].filter(Boolean).join(' · ')
      || 'Unavailable';
    return [label, value];
  });
  document.querySelector('#readings').replaceChildren(...readings);
  document.querySelector('#reading-details').hidden = false;
  const time = new Intl.DateTimeFormat(undefined, {
    timeZone: data.timezone, hour: 'numeric', minute: '2-digit', timeZoneName: 'short',
  }).format(new Date(data.as_of));
  const feedStatus = [
    ['Weather', data.sources.weather.status], ['AQI', data.sources.air_quality.status],
  ].filter(([, state]) => state !== 'fresh').map(([label, state]) => `${label} ${state}`);
  status.textContent = [notice, `As of ${time}`, ...feedStatus].filter(Boolean).join(' · ');
}

async function loadDashboard(candidate, id, {
  notice = '', updateURL = false, showDallasOnError = false, rememberSelection = true,
} = {}) {
  const controller = new AbortController();
  request = controller;
  const timeout = setTimeout(() => controller.abort(), 50_000);
  try {
    const response = await fetch('/api/dashboard', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...candidate, screen: screenPicker.value, layout: layoutPicker.value }),
      signal: controller.signal,
    });
    const data = await response.json();
    if (id !== revision) return;
    if (!response.ok) throw new Error(data.error || 'Weather is temporarily unavailable.');
    showDashboard(data, notice);
    if (rememberSelection) selection = candidate;
    if (updateURL) {
      const url = new URL(window.location.href);
      if (candidate.zip) url.searchParams.set('zip', candidate.zip);
      else url.searchParams.delete('zip');
      window.history.replaceState(null, '', url);
      zipField.value = candidate.zip || '';
    }
  } catch (error) {
    if (id !== revision) return;
    if (showDallasOnError) {
      return await loadDashboard({}, id, {
        notice: 'ZIP lookup failed. Showing Dallas.', rememberSelection: false,
      });
    }
    const unavailable = !frame.hidden ? ' The previous dashboard is still shown.' : '';
    const reason = error.name === 'AbortError' ? 'Weather request timed out.' :
      error instanceof TypeError || error instanceof SyntaxError ? 'Could not load weather.' : error.message;
    status.textContent = `${reason}${unavailable}`;
    if (frame.hidden) placeholder.textContent = 'Dashboard unavailable';
  } finally {
    clearTimeout(timeout);
    if (id === revision) busy = false;
  }
}

function browserPosition() {
  if (!navigator.geolocation) return Promise.reject(new Error('Location unavailable'));
  return new Promise((resolve, reject) => {
    // The browser's timeout may start after the permission prompt is answered.
    const timer = setTimeout(reject, 15_000);
    navigator.geolocation.getCurrentPosition(
      position => { clearTimeout(timer); resolve(position); },
      error => { clearTimeout(timer); reject(error); },
      { timeout: 8000, maximumAge: 5 * 60 * 1000 },
    );
  });
}

locateButton.addEventListener('click', async () => {
  const id = startUpdate('Finding your location…');
  locateButton.disabled = true;
  let candidate = {};
  let notice = '';
  try {
    const { coords } = await browserPosition();
    candidate = {
      latitude: Number(coords.latitude.toFixed(2)),
      longitude: Number(coords.longitude.toFixed(2)),
      timezone: new Intl.DateTimeFormat().resolvedOptions().timeZone,
    };
  } catch {
    notice = 'Location unavailable. Showing Dallas.';
  } finally {
    locateButton.disabled = false;
  }
  if (id !== revision) return;
  await loadDashboard(candidate, id, { notice, updateURL: true });
});

document.querySelector('#zip-form').addEventListener('submit', event => {
  event.preventDefault();
  if (!zipField.reportValidity()) return;
  loadDashboard({ zip: zipField.value }, startUpdate('Looking up ZIP…'), { updateURL: true });
});

for (const picker of [screenPicker, layoutPicker]) {
  picker.addEventListener('change', () => {
    loadDashboard(selection, startUpdate('Updating the display…'));
  });
}

const initialZIP = new URL(window.location.href).searchParams.get('zip');
if (zipPattern.test(initialZIP ?? '')) {
  zipField.value = initialZIP;
  selection = { zip: initialZIP };
  loadDashboard(selection, startUpdate('Looking up ZIP…'), { showDallasOnError: true });
} else {
  loadDashboard({}, startUpdate('Loading Dallas weather…'), {
    notice: initialZIP === null ? '' : 'Invalid ZIP link. Showing Dallas.',
    updateURL: initialZIP !== null,
  });
}
setInterval(() => {
  if (!busy && !document.hidden) loadDashboard(selection, startUpdate('Refreshing weather…'));
}, 5 * 60 * 1000);
