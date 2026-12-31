// Shared by every page: language, theme, bug reports, the update check and the last-resort error screen.
// The server, or bundle.py, puts `const APP` (app.json) and `const STRINGS` (i18n/) in front of this.
// Old Android WebViews (before Chrome 86) lack it.
if (!Element.prototype.replaceChildren)  // no `||=` here: those WebViews cannot parse it either
  Element.prototype.replaceChildren = function (...nodes) { this.textContent = ''; this.append(...nodes); };

const query = new URLSearchParams(location.search);
const pref = name => { try { return localStorage.getItem(name) || ''; } catch { return ''; } };
const LANG = [query.get('lang'), pref('lang'), ...navigator.languages]
  .map(tag => (tag || '').slice(0, 2).toLowerCase()).find(tag => tag in STRINGS) || 'en';
function t(key, values = {}) {
  const text = STRINGS[LANG][key] ?? STRINGS.en[key] ?? key;
  return text.replace(/\{(\w+)\}/g, (_, name) => values[name] ?? '');
}
document.documentElement.lang = LANG;

// "light", "dark", or nothing to follow the system. The Android apps pass theirs in the address.
function applyTheme() {
  const theme = query.get('theme') || pref('theme');
  document.documentElement.classList.toggle('dark', theme === 'dark');
  document.documentElement.classList.toggle('light', theme === 'light');
}
applyTheme();

// How many pictures a second this screen shows. Measured, because browsers do not say. While the page is hidden, it waits.
function screenRate(tell, last = 0, gaps = []) {
  requestAnimationFrame(now => {
    if (last) gaps.push(now - last);
    if (gaps.length < 60) return screenRate(tell, now, gaps);
    // The middle one: a few hiccups while the page loads do not count. Under 60 it is a phone saving power, not its screen.
    tell(Math.min(240, Math.max(60, Math.round(1000 / gaps.sort((a, b) => a - b)[30]))));
  });
}

function translate(scope = document) {
  for (const e of scope.querySelectorAll('[data-i18n]')) e.textContent = t(e.dataset.i18n);
  for (const name of ['placeholder', 'aria-label', 'alt'])
    for (const e of scope.querySelectorAll(`[data-i18n-${name}]`)) e.setAttribute(name, t(e.getAttribute(`data-i18n-${name}`)));
}

// What this device is called until the user says otherwise.
function deviceName() {
  const agent = navigator.userAgent;
  return /Android/.test(agent) ? 'Android' : /Windows/.test(agent) ? 'Windows PC'
    : /iPhone|iPad/.test(agent) ? 'iPhone / iPad' : /Linux/.test(agent) ? 'Linux PC' : t('guest.device');
}

// A prefilled report the user reviews and sends. No names, addresses or messages: issues are public.
function platform() {
  const agent = navigator.userAgent;
  return /Android/.test(agent) ? 'Android' : /Windows/.test(agent) ? 'Windows'
    : /Mac OS|iPhone|iPad/.test(agent) ? 'Apple' : /Linux/.test(agent) ? 'Linux' : 'unknown';
}
const bugLink = (kind = '') => `${APP.repository}/issues/new?labels=bug&body=` + encodeURIComponent(
  `Version: ${APP.version}\nSystem: ${platform()}\n${kind ? `Error: ${kind}\n` : ''}\nSteps to reproduce:\n`);

// ---- updates: GitHub's list of releases. Nothing is downloaded, only linked to. ----
// "0.0.2-nightly.1" sorts below "0.0.2", and 0.0.10 above 0.0.9.
function rank(version) {
  const m = /^(\d+)\.(\d+)\.(\d+)(?:-[a-z]+\.(\d+))?$/.exec(version);
  return m && [m[1], m[2], m[3], m[4] === undefined ? 1 : 0, m[4] || 0].map(Number);
}
function newer(a, b) {
  const x = rank(a), y = rank(b);
  if (!x || !y) return false;
  const at = x.findIndex((part, i) => part !== y[i]);
  return at >= 0 && x[at] > y[at];
}
async function releases() {
  const response = await fetch(APP.repository.replace('github.com', 'api.github.com/repos') + '/releases?per_page=30');
  if (!response.ok) throw new Error(`GitHub ${response.status}`);
  const list = (await response.json()).filter(r => !r.draft).map(r => ({
    tag: r.tag_name, date: (r.published_at || '').slice(0, 10), notes: r.body || '', url: r.html_url, pre: r.prerelease }));
  store('releases', JSON.stringify(list));
  return list;
}
// Without storage (a full or blocked one) the check still works, it only remembers nothing.
function store(name, value) { try { localStorage.setItem(name, value); } catch (error) { console.error(error); } }
function cachedReleases() {
  try {
    const list = JSON.parse(pref('releases') || '[]');
    return Array.isArray(list) ? list : [];
  } catch { return []; }
}
// The newest release above this version, or null. Nightly builds are offered only to nightly builds, beta to beta.
const flavour = version => (/-([a-z]+)\./.exec(version) || [])[1];
function newest(list) {
  return list.filter(r => (flavour(r.tag) ? flavour(r.tag) === flavour(APP.version) : !r.pre) && newer(r.tag, APP.version))
    .sort((a, b) => newer(a.tag, b.tag) ? -1 : 1)[0] || null;
}
// Off unless the user turned it on. Silent when it fails; `show` gets the release if there is one.
async function dailyUpdate(show) {
  if (pref('updates') !== 'on' || !rank(APP.version)) return;
  let list;
  if (Date.now() - Number(pref('checked')) > 864e5) {
    store('checked', Date.now());
    list = await releases().catch(() => null);
  }
  const found = newest(list || cachedReleases());
  if (found) show(found);
}

// ---- last resort: a crash shows a card, not a dead page ----
function crashed(error) {
  console.error(error);
  if (!document.body || document.getElementById('crash')) return;
  const make = (tag, text, properties) => Object.assign(document.createElement(tag), { textContent: text, ...properties });
  const box = make('div', '', { id: 'crash', className: 'card' });
  box.setAttribute('role', 'alert');
  box.append(make('b', t('crash.title')), make('span', t('crash.body')),
    make('button', t('reload'), { className: 'primary', onclick: () => location.reload() }),
    make('a', t('report'), { href: bugLink(error?.name || 'Error'), target: '_blank', rel: 'noopener' }));
  document.body.append(box);
}
addEventListener('error', event => event.error && crashed(event.error));
addEventListener('unhandledrejection', event => crashed(event.reason));

// Linux: the encoder that Automatic takes. A graphics chip, with the format that most devices show best.
const automatic = encoders => ['VP8', 'VP9', 'AV1'].map(codec => encoders.find(e => e.chip && !e.error && e.codec === codec)).find(Boolean);
// The id of the fastest one, '' for Automatic. Hardware leaves the processor alone, whatever the format.
const fastest = encoders => automatic(encoders) ? '' : (encoders.find(e => e.hardware && !e.error) || { id: '' }).id;
const encoderOptions = (encoders, best = fastest(encoders)) => [['', t('host.encoderAuto')], ['browser', t('host.encoderBrowser')], ...encoders.map(e => [e.id, e.name, !!e.error])]
  .map(([id, name, disabled = false]) => Object.assign(new Option(id === best ? t('host.encoderBest', { name }) : name, id), { disabled }));

// This device's addresses on the local network come all at once. Browsers then look for others for 100 ms more, in vain.
const gathered = pc => new Promise(done => {
  let quiet;
  if (pc.iceGatheringState === 'complete') return done();
  pc.onicecandidate = () => {
    clearTimeout(quiet);
    quiet = setTimeout(done, 30);
  };
  pc.onicegatheringstatechange = () => pc.iceGatheringState === 'complete' && done();
  setTimeout(done, 2000);
});
