/* cave-wall-card: the wall tablet's screen as one Home Assistant card (concept sections 6 and 10).
   No dependencies and no connection of its own. Everything of the home is in the card's
   configuration, which tools/render_dashboard.py makes from the applied files; what the card may
   call, and on which entities, is fixed in _may (tests/tools/test_cards.py, tests/e2e/cards_browser.py). */
const TEXT = {
  en: {comfort: "Comfort", eco: "Eco", boost: "Boost", override: "By hand", away: "Away", window: "Window open",
    room_off: "Off", summer: "Summer", mould: "Mould protection", holiday: "Holiday", warmup: "Warming up", preheat: "Pre-heating",
    running: "running", done: "done", stopped: "interrupted", idle: "off",
    "clear-night": "Clear", cloudy: "Cloudy", fog: "Fog", hail: "Hail", lightning: "Thunderstorm", "lightning-rainy": "Thunderstorm",
    partlycloudy: "Partly cloudy", pouring: "Heavy rain", rainy: "Rain", snowy: "Snow", "snowy-rainy": "Sleet", sunny: "Sunny",
    windy: "Windy", "windy-variant": "Windy", exceptional: "Severe weather",
    problems: "Problem", windows: "Window open", humidity: "Too humid", battery: "Battery low", unavailable: "Not reachable",
    home: "home", out: "out", unknown: "?", outside: "Outside", target: "Target", to: "to", now: "Room", unreachable: "Not reachable",
    thermostat: "Thermostat not reachable", roomOff: "Room is switched off", setting: "setting", highRisk: "High mould risk",
    temperature: "Temperature", airHumidity: "Humidity", dayAgo: "24 h ago", nowShort: "now", colder: "Colder", warmer: "Warmer",
    resume: "Back to the schedule", on: "On", off: "Off", heating: "Heating", heatingOff: "Heating off", leaving: "We are leaving",
    back: "Back home", lowered: "Heating is lowered", lower: "Lower the heating", settings: "Settings", cancel: "Cancel",
    confirm: "Please confirm", ok: "OK", askAway: "Lower the heating? It stays low until someone presses “Back home”.",
    askBack: "Let the heating follow the schedule again?", failed: "That did not work", minutes: "min", hours: "h",
    unit: "°C", page: "Open the room's page",
    allOff: "Everything off", goodNight: "Good night", lampsOn: "On", noLamp: "No lamp is on.", noneReached: "No reachable lamp is on.",
    stays: "stays on", lampsLost: "Not reachable", winOpen: "Window open", winMaybe: "Maybe open", winNone: "No open window known.", winSeen: "Watched: {n} of {m} rooms.",
    watching: "watching", notWatching: "not watching", paused: "paused",
    tvLost: "Not reachable. Switch it on with its own remote control.", tvDown: "Quieter", tvPlay: "Play", tvPause: "Pause", tvUp: "Louder", tvStop: "Switch off"},
  de: {comfort: "Komfort", eco: "Eco", boost: "Boost", override: "Von Hand", away: "Abwesend", window: "Fenster offen",
    room_off: "Aus", summer: "Sommer", mould: "Schimmelschutz", holiday: "Urlaub", warmup: "Aufheizen", preheat: "Vorheizen",
    running: "läuft", done: "fertig", stopped: "unterbrochen", idle: "aus",
    "clear-night": "Klar", cloudy: "Bewölkt", fog: "Nebel", hail: "Hagel", lightning: "Gewitter", "lightning-rainy": "Gewitter",
    partlycloudy: "Leicht bewölkt", pouring: "Starkregen", rainy: "Regen", snowy: "Schnee", "snowy-rainy": "Schneeregen", sunny: "Sonnig",
    windy: "Windig", "windy-variant": "Windig", exceptional: "Unwetter",
    problems: "Störung", windows: "Fenster offen", humidity: "Zu feucht", battery: "Batterie leer", unavailable: "Nicht erreichbar",
    home: "da", out: "weg", unknown: "?", outside: "Außen", target: "Ziel", to: "bis", now: "Raum", unreachable: "Nicht erreichbar",
    thermostat: "Thermostat nicht erreichbar", roomOff: "Raum ist ausgeschaltet", setting: "wird eingestellt", highRisk: "Schimmelrisiko hoch",
    temperature: "Temperatur", airHumidity: "Luftfeuchte", dayAgo: "vor 24 Std.", nowShort: "jetzt", colder: "Kälter", warmer: "Wärmer",
    resume: "Zurück zum Zeitplan", on: "An", off: "Aus", heating: "Heizung", heatingOff: "Heizung aus", leaving: "Wir gehen",
    back: "Wieder da", lowered: "Heizung ist abgesenkt", lower: "Heizung absenken", settings: "Einstellungen", cancel: "Abbrechen",
    confirm: "Bitte bestätigen", ok: "OK", askAway: "Heizung absenken? Sie bleibt niedrig, bis jemand „Wieder da“ drückt.",
    askBack: "Heizung wieder nach Zeitplan laufen lassen?", failed: "Hat nicht geklappt", minutes: "Min.", hours: "Std.",
    unit: "°C", page: "Seite des Raums öffnen",
    allOff: "Alles aus", goodNight: "Gute Nacht", lampsOn: "An", noLamp: "Keine Lampe ist an.", noneReached: "Keine erreichbare Lampe ist an.",
    stays: "bleibt an", lampsLost: "Nicht erreichbar", winOpen: "Fenster offen", winMaybe: "Vielleicht offen", winNone: "Kein offenes Fenster bekannt.", winSeen: "Überwacht: {n} von {m} Räumen.",
    watching: "beobachtet", notWatching: "beobachtet nicht", paused: "pausiert",
    tvLost: "Nicht erreichbar. Schalte ihn mit seiner eigenen Fernbedienung ein.", tvDown: "Leiser", tvPlay: "Abspielen", tvPause: "Pause", tvUp: "Lauter", tvStop: "Ausschalten"},
};
const WEATHER = {"clear-night": "mdi:weather-night", cloudy: "mdi:weather-cloudy", fog: "mdi:weather-fog", hail: "mdi:weather-hail",
  lightning: "mdi:weather-lightning", "lightning-rainy": "mdi:weather-lightning-rainy", partlycloudy: "mdi:weather-partly-cloudy",
  pouring: "mdi:weather-pouring", rainy: "mdi:weather-rainy", snowy: "mdi:weather-snowy", "snowy-rainy": "mdi:weather-snowy-rainy",
  sunny: "mdi:weather-sunny", windy: "mdi:weather-windy", "windy-variant": "mdi:weather-windy-variant", exceptional: "mdi:alert"};
const ALERTS = {problems: "mdi:alert", windows: "mdi:window-open", humidity: "mdi:water-alert", battery: "mdi:battery-alert", unavailable: "mdi:lan-disconnect"};
const MACHINE = ["running", "done", "stopped", "idle"];
const REASONS = ["comfort", "eco", "boost", "override", "away", "window", "room_off", "summer", "mould", "holiday", "warmup", "preheat"];
const PRESETS = [["comfort", "mdi:sofa"], ["eco", "mdi:leaf"], ["boost", "mdi:rocket-launch"]];
const HOURS = 24, IDLE_MS = 120000, A0 = 135, SWEEP = 270, R = 174;
const ENTITY = /^[a-z_]+\.[a-z0-9_]+$/, PATH = /^\/cave-heating(\/[a-z0-9_-]+)*$/, COLOR = /^#[0-9a-f]{6}$/;
const num = v => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const pt = (deg, r = R) => { const a = deg * Math.PI / 180; return [200 + r * Math.cos(a), 200 + r * Math.sin(a)]; };
const arc = (from, to) => { const [x1, y1] = pt(from), [x2, y2] = pt(to); return `M${x1} ${y1}A${R} ${R} 0 ${to - from > 180 ? 1 : 0} 1 ${x2} ${y2}`; };
// The lamps stand in rows of their own above the other buttons: rows of three, the last ones of two
// (1: one wide button; 2: a pair; 3: three; 4: two pairs; 5: three and two). The number is the
// width of each in sixths.
const lampSpans = n => { const out = []; while (n > 4) { out.push(2, 2, 2); n -= 3; } return out.concat(n === 4 ? [3, 3, 3, 3] : n === 3 ? [2, 2, 2] : n === 2 ? [3, 3] : n === 1 ? [6] : []); };

const CSS = `
:host{display:block}
.w{--ink:#f4f1fa;--ink2:#b9b3cc;--warm:#ff8a4c;--cool:#5cc8ff;--sel:#d56bff;--line:rgba(255,255,255,.09);
  box-sizing:border-box;color:var(--ink);font-family:var(--ha-font-family-body,Roboto,sans-serif);
  font-size:var(--fs,min(1.25vw,2vh));display:grid;grid-template-rows:auto 1fr;gap:.9em;padding:1em 1.2em 1.1em;height:calc(100vh - 56px);
  background:radial-gradient(60% 70% at 50% 55%,#33205a 0%,transparent 70%),radial-gradient(45% 60% at 0% 100%,#4a2230 0%,transparent 70%),
    radial-gradient(45% 60% at 100% 0%,#143a5c 0%,transparent 70%),#0d0b1a;overflow:hidden;user-select:none;-webkit-user-select:none;touch-action:manipulation}
.w.full{position:fixed;inset:0 0 0 var(--left,0);height:100vh;height:100dvh;z-index:5}
.w.low{overflow-y:auto}
button{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;text-align:inherit;cursor:pointer;-webkit-tap-highlight-color:transparent}
button:focus-visible{outline:2px solid var(--sel);outline-offset:2px}
.w button{min-width:44px;min-height:44px}
.glass{background:linear-gradient(160deg,rgba(255,255,255,.12),rgba(255,255,255,.035));border:1px solid var(--line);box-shadow:0 .4em 1.2em rgba(0,0,0,.35)}
.top{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:1em}
.clock{font-size:2.5em;font-weight:300;line-height:1;font-variant-numeric:tabular-nums}.clock small{font-size:.38em;color:var(--ink2);margin-left:.7em;font-weight:400}
.chips{display:flex;flex-wrap:wrap;gap:.6em;align-items:center}.chips.r{justify-content:flex-end}
.chip{display:inline-flex;align-items:center;gap:.45em;height:2.5em;padding:0 1em;border-radius:1.3em;white-space:nowrap;font-weight:500}
.chip.wrap{white-space:normal;height:auto;min-height:2.5em;text-align:left;max-width:100%}.chip.wrap ha-icon{flex:none}.chip ha-icon{--mdc-icon-size:1.3em;color:var(--ink2)}.chip.on ha-icon{color:#5fe3a1}.chip.off{color:var(--ink2)}.chip.wx ha-icon{color:var(--cool)}
.people .chip{padding:0 .75em}.chip.run{border-color:#ffb45c}.chip.run ha-icon{color:#ffb45c;animation:turn 3s linear infinite}@keyframes turn{to{transform:rotate(360deg)}}@media (prefers-reduced-motion:reduce){.chip.run ha-icon{animation:none}}
.chip.warn{background:#6d1f2c;border-color:#ff7b86}.chip.warn ha-icon{color:#ffb3ba}
.main{display:grid;grid-template-columns:1fr 30em 1fr;grid-template-rows:minmax(0,1fr) auto;gap:0 1.1em;min-height:0}
.col{grid-column:1;grid-row:1/3}.col.rt{grid-column:3;grid-row:1}.mid{grid-column:2;grid-row:1/3}
.col{display:grid;grid-auto-rows:1fr;gap:.75em;min-height:0}
.room{position:relative;display:flex;flex-direction:column;justify-content:flex-start;overflow:hidden;border-radius:1.5em;width:var(--wd);min-height:0;transition:border-color .25s,box-shadow .25s}
.col.rt .room{justify-self:end}
.room .bg{position:absolute;inset:0;background:radial-gradient(70% 160% at 0% 40%,var(--c),transparent 75%);opacity:.38}
.room svg{position:absolute;left:0;right:0;bottom:0;width:100%;height:36%}
.room .hd{position:relative;display:flex;align-items:center;gap:.8em;padding:.75em 1.2em 0 .8em;width:100%;box-sizing:border-box}
.ic{flex:none;width:3.1em;height:3.1em;border-radius:50%;display:grid;place-items:center;background:radial-gradient(circle at 30% 25%,var(--c),rgba(0,0,0,.35));border:1px solid rgba(255,255,255,.22)}
.ic ha-icon{--mdc-icon-size:1.6em}
.nm{flex:1;min-width:0}.nm b{display:block;font-weight:600;font-size:1.08em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.nm span{color:var(--ink2);font-size:.86em;white-space:nowrap}.hv{font-style:normal}
.val{text-align:right;white-space:nowrap}.val b{font-size:1.65em;font-weight:500;font-variant-numeric:tabular-nums}
.val span{display:block;color:var(--ink2);font-size:.9em}.val ha-icon{--mdc-icon-size:1em;color:var(--cool);vertical-align:-.15em}
.room.sel{border-color:var(--sel);box-shadow:0 0 0 1px var(--sel),0 0 1.6em rgba(213,107,255,.45)}
.mid{display:grid;grid-template-rows:1fr auto;gap:.8em;min-height:0}
.dial{position:relative;min-height:180px;display:grid;place-items:center;container-type:size}
.disc{position:relative;font-size:min(1em,100cqh / 30);width:30em;height:30em;border-radius:50%;background:radial-gradient(circle at 50% 30%,rgba(255,255,255,.17),rgba(255,255,255,.04) 65%);border:1px solid rgba(255,255,255,.14);box-shadow:0 0 4em rgba(140,80,255,.35),inset 0 0 3em rgba(0,0,0,.35)}
.disc>svg{position:absolute;inset:0;width:100%;height:100%}
.knob{position:absolute;width:5.2em;height:5.2em;transform:translate(-50%,-50%);border-radius:50%;touch-action:none;cursor:grab}   /* only the knob drags: a swipe over the ring scrolls */
.in{position:absolute;inset:0 0 13%;display:flex;flex-direction:column;align-items:center;justify-content:center;pointer-events:none;text-align:center}
.in button{pointer-events:auto}.in button.t{min-height:44px;text-align:center}.in .t{font-size:1.2em;font-weight:600}.in .s{color:var(--ink2);margin:.15em 0 0}
.in .big{font-size:4.8em;font-weight:300;line-height:1.05;font-variant-numeric:tabular-nums}.in .big sup{font-size:.35em;vertical-align:1.1em;font-weight:400}
.pm{display:flex;gap:1.1em;margin:.8em 0 0}.pm button{width:3.4em;height:3.4em;min-width:44px;min-height:44px;border-radius:50%;border:1px solid rgba(255,255,255,.35);display:grid;place-items:center;background:rgba(255,255,255,.06)}
.in.g{inset:0}.pre{position:absolute;left:0;right:0;bottom:44px;display:flex;gap:.45em;justify-content:center}.res{position:absolute;left:0;right:0;bottom:0;height:44px;text-align:center}.res button{height:2.2em;padding:0 1em;color:var(--ink2);text-decoration:underline}.pre button{height:2.9em;padding:0 .85em;border-radius:1.45em;display:flex;align-items:center;gap:.35em;border:1px solid var(--line);background:rgba(0,0,0,.25);font-size:.92em}
.pre button.on{background:#a8481c;border-color:var(--warm)}.pre ha-icon{--mdc-icon-size:1.25em}
.graph{width:19.5em}.graph h4{margin:.55em 0 .1em;font-weight:500;font-size:.95em;display:flex;justify-content:space-between}.graph h4 span{color:var(--ink2)}
.graph svg{display:block;width:100%;height:4.3em}.graph .ax{display:flex;justify-content:space-between;color:var(--ink2);font-size:.8em}
.acts{display:grid;grid-template-columns:repeat(6,1fr);gap:.65em}
.act{display:flex;align-items:center;gap:.75em;min-width:0;height:3.9em;padding:0 .8em;border-radius:1.4em;font-weight:500}
.act i{flex:none;width:2.6em;height:2.6em;border-radius:50%;display:grid;place-items:center;background:rgba(255,255,255,.1)}.act ha-icon{--mdc-icon-size:1.45em}
.act small{display:block;color:var(--ink2);font-weight:400}.act.lit{background:linear-gradient(160deg,rgba(255,196,77,.38),rgba(255,196,77,.1));border-color:rgba(255,205,110,.6)}.act.lit i{background:#ffc44d;color:#241600}
.night{grid-column:3;grid-row:2;display:grid;grid-template-columns:1fr 1fr;gap:.65em}.night:empty{display:none}.night:not(:empty){margin-top:.75em}
.lines{grid-column:span 2;color:var(--ink2);font-size:.9em;line-height:1.35;text-align:center;overflow-wrap:anywhere}
.tvline{grid-column:1/-1}.act.tvkey{justify-content:center;padding:0}
.act.small{padding:0 .5em;gap:.45em}.act.small i{width:2.1em;height:2.1em}.act.small span{font-size:.9em;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
button:active{filter:brightness(1.25)}
.ask{position:fixed;inset:0;z-index:9;display:none;place-items:center;background:rgba(8,6,18,.72)}.ask.open{display:grid}
.ask div{background:#262041;border:1px solid var(--line);border-radius:1.6em;padding:1.6em 1.8em;max-width:30em;font-size:1.15em;line-height:1.4}
.ask p{margin:0 0 1.2em}.ask nav{display:flex;justify-content:flex-end;gap:.7em}.ask button{height:3em;padding:0 1.5em;border-radius:1.5em;background:rgba(255,255,255,.1)}.ask .yes{background:#8a3fd1}
@media (max-aspect-ratio:1/1),(max-height:500px){.chip{min-height:44px}.pre button{min-height:44px}.pm button{min-width:48px;min-height:48px}
  .w,.w.full{position:relative;inset:auto;height:auto;font-size:min(14px,3vw);overflow:visible;z-index:0}
  .top{grid-template-columns:1fr}.chips,.chips.r{flex-wrap:wrap;justify-content:flex-start}.main{grid-template-columns:1fr;justify-items:center}.main{row-gap:1.1em}.col,.col.rt,.mid,.night{grid-column:auto;grid-row:auto}.mid,.night{order:-1}.night{width:100%;max-width:30em}.night:not(:empty){margin-top:0}.col{width:100%;grid-auto-rows:6.6em}.dial{container-type:normal}.disc{font-size:1em}.pre{top:82%;bottom:auto}.res{top:91.5%;bottom:auto;height:auto}.room{width:100%}}
`;

const iso = d => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(v => String(v).padStart(2, "0")).join("-");
const day = n => { const d = new Date(); d.setDate(d.getDate() + n); return iso(d); };   // the date n days from today
const goChip = (cls, path, icon, text) => `<button class="chip glass wrap ${cls}" data-go="${esc(path)}"><ha-icon icon="${icon}"></ha-icon><span>${esc(text)}</span></button>`;
class CaveWallCard extends HTMLElement {
  setConfig(c) {
    if (!c || !Array.isArray(c.rooms) || !c.rooms.length) throw new Error("rooms is missing");
    const may = {"climate.set_temperature": [], "climate.set_preset_mode": [], "button.press": [], "homeassistant.toggle": [], "select.select_option": [], "media_player.volume_down": [], "media_player.media_play": [], "media_player.media_pause": [], "media_player.volume_up": [], "input_button.press": []};
    const take = (key, entity, pattern) => { if (!ENTITY.test(entity) || !pattern.test(entity)) throw new Error(`not an entity this card may control: ${entity}`); may[key].push(entity); };
    for (const r of c.rooms) {
      if (r.climate) { take("climate.set_temperature", r.climate, /^climate\.cave_/); take("climate.set_preset_mode", r.climate, /^climate\.cave_/); }
      if (r.resume) take("button.press", r.resume, /^button\.cave_/);
    }
    for (const l of c.lamps || []) take("homeassistant.toggle", l.entity, /^(switch|light)\./);
    if (c.home_mode) take("select.select_option", c.home_mode, /^select\.cave_home_mode$/);
    for (const b of [c.everything_off, c.good_night?.button]) if (b) take("input_button.press", b, /^input_button\.cave_(everything_off|good_night)$/);
    const tv = c.tv; if (tv) { take("media_player.volume_down", tv.entity, /^media_player\./); take("media_player.media_play", tv.entity, /^media_player\./);
      take("media_player.media_pause", tv.entity, /^media_player\./); take("media_player.volume_up", tv.entity, /^media_player\./); take("input_button.press", tv.off, /^input_button\.cave_tv_off$/); }
    for (const k of c.cameras || []) if (k.live && !/^camera\.[a-z0-9_]+$/.test(k.live)) throw new Error(`not a camera: ${k.live}`);
    this._may = may; this._c = c; this._words = new Map(c.words || []); this._sel = 0; this._hist = {}; this._local = null; this._pending = null;
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    this._build(); if (this.isConnected) { this._watch(); this._load(); this._draw(); }
  }
  getCardSize() { return 12; }
  set hass(h) { const first = !this._h; this._h = h; if (first) this._load();
    if (!this._down || Date.now() - this._down > 5000) this._draw(); }   // nothing is redrawn under a finger
  get _lang() { return String(this._h?.locale?.language || "en").startsWith("de") ? "de" : "en"; }
  get _locale() { return this._lang === "de" ? "de-DE" : "en-GB"; }
  _day(at) { return at === day(0) ? this._t("today") : at === day(1) ? this._t("tomorrow") : new Date(`${at}T12:00`).toLocaleDateString(this._locale, {weekday: "short", day: "numeric", month: "numeric"}); }
  _t(key) { return TEXT[this._lang][key] ?? this._words.get(`${this._lang}.${key}`) ?? TEXT.en[key] ?? key; }
  _fmt(n, d = 1) { return n === null || n === undefined ? "–" : n.toLocaleString(this._locale, {minimumFractionDigits: d, maximumFractionDigits: d}); }
  _since(s) { const m = Math.max(0, Math.round((Date.now() - Date.parse(s)) / 60000)); return !Number.isFinite(m) ? "" : m < 60 ? `${m} ${this._t("minutes")}` : `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} ${this._t("hours")}`; }
  _watch() { this._ro?.disconnect(); this._ro = new ResizeObserver(() => { this._size(); this._fit(); }); for (const e of [this.$(".w"), this.$(".disc"), this]) this._ro.observe(e); }
  connectedCallback() {
    if (!this.$) return;
    this.disconnectedCallback();   // never two of anything
    this._full(); this._loc = () => this._full(); window.addEventListener("location-changed", this._loc);
    this._watch();
    this._up = () => setTimeout(() => { this._down = 0; this._draw(); }, 80);
    for (const n of ["pointerup", "pointercancel"]) window.addEventListener(n, this._up);
    this._t1 = setInterval(() => this._tick(), 1000); this._t2 = setInterval(() => this._load(), 300000);
    if (this._h) { this._load(); this._draw(); }
  }
  disconnectedCallback() {
    this._ro?.disconnect(); this._endDrag?.(false); this._flush(); this._local = null; this._down = 0; this.$?.(".ask").classList.remove("open");
    for (const n of ["pointerup", "pointercancel"]) window.removeEventListener(n, this._up);
    clearInterval(this._t1); clearInterval(this._t2); clearTimeout(this._send); clearTimeout(this._idle); window.removeEventListener("location-changed", this._loc);
  }
  _full() { if (!this.$) return; const w = this.$(".w");   // the whole screen on a touch device; a computer keeps the header and the sidebar
    w.classList.toggle("full", matchMedia("(pointer: coarse)").matches && !/[?&]edit=1/.test(location.search)); this._size(); }
  _size() { const w = this.$(".w"); w.style.setProperty("--left", `${Math.max(0, this.getBoundingClientRect().left)}px`);   // beside a docked sidebar
    const b = w.getBoundingClientRect(); if (b.width) w.style.setProperty("--fs", `${Math.min(b.width * .0125, b.height * .0215)}px`); }
  _st(e) { return e && this._h ? this._h.states[e] : undefined; }
  _n(e) { const s = this._st(e); return s ? num(s.state) : null; }

  _build() {
    const c = this._c, half = Math.ceil(c.rooms.length / 2);
    const width = (i, n) => 100 - 13 * (1 - Math.abs(i - (n - 1) / 2) / ((n - 1) / 2 || 1));   // bends the columns around the dial
    const tile = (r, i, k, n) => `<button class="room glass" data-room="${i}" style="--c:${COLOR.test(r.color) ? r.color : "#7a5cff"};--wd:${width(k, n)}%">
      <div class="bg"></div><svg viewBox="0 0 100 30" preserveAspectRatio="none"></svg><div class="hd"><div class="ic"><ha-icon icon="${esc(r.icon)}"></ha-icon></div>
      <div class="nm"><b>${esc(r.name)}</b><span class="sub"></span></div><div class="val"><b class="tv"></b><span><ha-icon icon="mdi:water"></ha-icon> <i class="hv"></i></span></div></div></button>`;
    const L = c.rooms.slice(0, half), Rr = c.rooms.slice(half);
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="w"><div class="top"><div class="chips people"></div><div class="clock"></div><div class="chips r info"></div></div>
      <div class="main"><div class="col">${L.map((r, i) => tile(r, i, i, L.length)).join("")}</div>
      <div class="mid"><div class="dial"><div class="disc"></div></div><div class="acts"></div></div><div class="night"></div>
      <div class="col rt">${Rr.map((r, i) => tile(r, i + half, i, Rr.length)).join("")}</div></div>
      <div class="ask" role="dialog" aria-modal="true"><div><p></p><nav><button class="no"></button><button class="yes"></button></nav></div></div></div>`;
    this.$ = q => this.shadowRoot.querySelector(q); this.$$ = q => [...this.shadowRoot.querySelectorAll(q)];
    this.$(".w").addEventListener("click", e => this._click(e));
    this.$(".w").addEventListener("pointerdown", e => { this._down = Date.now(); this._drag(e); });
    this.$(".w").addEventListener("keydown", e => { if (e.key === "Escape") this.$(".ask").classList.remove("open"); });
    this._full();
  }
  _put(el, html) { if (el._sig !== html) { el._sig = html; el.innerHTML = html; } }   // remembered on the element: a new one is filled

  _tick() {
    const d = new Date(); if (this._min !== d.getMinutes()) { this._min = d.getMinutes(); if (!this._down) this._draw(); }
    this._put(this.$(".clock"), `${d.toLocaleTimeString(this._locale, {hour: "2-digit", minute: "2-digit"})}<small>${d.toLocaleDateString(this._locale, {weekday: "long", day: "numeric", month: "long"})}</small>`);
  }
  async _load() {
    if (!this._h || this._busy || !this.isConnected) return; this._busy = true;
    try {
      const end = Date.now(), start = end - HOURS * 3600e3, ids = this._c.rooms.flatMap(r => [r.temperature, r.humidity]).filter(Boolean);
      const res = await this._h.callWS({type: "history/history_during_period", start_time: new Date(start).toISOString(), end_time: new Date(end).toISOString(),
        entity_ids: ids, minimal_response: true, no_attributes: true, significant_changes_only: false});
      const N = 96, step = (end - start) / N;
      for (const id of ids) {                         // mean per quarter of an hour; a value holds until the next, unavailable is a gap
        const sum = Array(N).fill(0), cnt = Array(N).fill(0), end_ = Array(N).fill(undefined);
        for (const p of res[id] || []) { const v = num(p.s), t = (p.lu ?? p.lc) * 1000, k = Math.min(N - 1, Math.max(0, Math.floor((t - start) / step))); end_[k] = v; if (v !== null) { sum[k] += v; cnt[k]++; } }
        let last = null; this._hist[id] = sum.map((s, k) => { const v = cnt[k] ? s / cnt[k] : last; if (end_[k] !== undefined) last = end_[k]; return v; });
      }
    } catch (e) { console.warn("cave-wall-card: history", e); } finally { this._busy = false; }
    if (!this._down) this._draw();
  }
  _plot(id, color, h = 30, minSpan = 2) {
    const d = this._hist[id]; const v = (d || []).filter(x => x !== null); if (v.length < 2) return "";
    let lo = Math.min(...v), hi = Math.max(...v); if (hi - lo < minSpan) { const m = (hi + lo) / 2; lo = m - minSpan / 2; hi = m + minSpan / 2; }
    const xy = d.map((x, i) => x === null ? null : [i / (d.length - 1) * 100, h - 2 - (x - lo) / (hi - lo) * (h - 5)]);
    let line = "", area = "", seg = [];
    const flush = () => { if (seg.length > 1) { const p = seg.map(a => a.map(n => n.toFixed(2)).join(" ")).join("L"); line += "M" + p; area += `M${seg[0][0].toFixed(2)} ${h}L${p}L${seg.at(-1)[0].toFixed(2)} ${h}Z`; } seg = []; };
    xy.forEach(p => p ? seg.push(p) : flush()); flush();
    return `<path d="${area}" fill="${color}" opacity=".16"/><path d="${line}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>`;
  }
  _span(id, unit) { const v = (this._hist[id] || []).filter(x => x !== null); return v.length ? `${this._fmt(Math.min(...v))} ${this._t("to")} ${this._fmt(Math.max(...v))} ${unit}` : ""; }

  _draw() {
    if (!this._h || !this.$ || !this._c) return; const c = this._c;
    this._tick();
    this._text(".ask .no", this._t("cancel")); this._text(".ask .yes", this._t("ok")); this.$(".ask").setAttribute("aria-label", this._t("confirm"));
    this._chips();
    c.rooms.forEach((r, i) => {
      const el = this.$(`[data-room="${i}"]`), k = r.climate && this._st(r.climate);
      el.classList.toggle("sel", i === this._sel);
      let sub = this._span(r.temperature, "°C");
      if (r.climate && !this._live(k)) sub = this._t("unreachable");
      else if (k) sub = k.state === "off" ? this._t("off") : `${this._t("target")} ${this._fmt(num(k.attributes.temperature))} · ${this._reason(k)}`;
      if ((r.windows || []).some(w => this._st(w)?.state === "on") && k?.attributes.reason !== "window") sub = this._t("window");
      if (r.mould && this._st(r.mould)?.state === "high") sub = this._t("highRisk");
      this._put(el.querySelector(".sub"), esc(sub));
      this._put(el.querySelector(".tv"), `${this._fmt(this._n(r.temperature))}°`); this._put(el.querySelector(".hv"), `${this._fmt(this._n(r.humidity), 0)} %`);
      this._put(el.querySelector("svg"), this._plot(r.temperature, "#ff8a4c"));
    });
    this._disc(); this._acts(); this._fit();
  }
  // Minus and plus do not shrink with the dial: what stands at its foot and would touch them is left
  // out (the presets and "Back to the schedule" are on the room's page too). Where even the smallest
  // dial does not fit, the card scrolls.
  _fit() {
    const w = this.$(".w"); w.classList.toggle("low", w.scrollHeight > w.clientHeight + 1);
    const pm = this.$(".pm"); if (!pm) return;
    for (const e of this.$$(".pre, .res")) { e.style.display = ""; if (e.getBoundingClientRect().top < pm.getBoundingClientRect().bottom + 4) e.style.display = "none"; }
  }
  _reason(k) { const r = k.attributes.reason; return REASONS.includes(r) ? this._t(r) : ""; }
  // One chip while a parcel is expected or was delivered today (concept section 19.4): their number and the next arrival.
  _parcels() {
    const s = this._c.parcels && this._st(this._c.parcels.entity), list = s?.attributes.parcels;
    if (!list?.length) return [];
    const n = num(s.state) || 0, live = list.filter(p => !["delivered", "not_delivered"].includes(p.status) && !p.overdue);
    const due = p => p.status !== "ready_for_pickup" && (p.day_latest || p.day) >= day(0);
    // Today's arrival before what waits in a shop, and that before a later day.
    const next = live.find(p => due(p) && p.day <= day(0)) || live.find(p => p.status === "ready_for_pickup") || live.find(due);
    let when = "";
    if (next?.status === "ready_for_pickup") when = this._t("pickup");
    else if (next) {
      const last = next.day_latest || next.day;
      when = [next.day_latest ? this._t("by") : "", this._day(last), next.from && next.until ? `${next.from}–${next.until}` : next.until ? `${this._t("by")} ${next.until}` : ""].filter(Boolean).join(" ");
    }
    const head = n ? `${n} ${this._t(n === 1 ? "parcel" : "parcels")}` : this._t("parcelDone");
    const tail = next ? `${this._t(next.carrier)} ${when}` : n ? this._t("onWay") : "";
    return [goChip("pk", this._c.parcels.path, "mdi:package-variant-closed", tail ? `${head} · ${tail}` : head)];
  }
  // One chip while a collection is today or tomorrow, or no date is left (concept section 21.3): the bins' names.
  _bins() {
    const s = this._c.bins && this._st(this._c.bins.entity);
    if (!s || s.state === "unavailable") return [];
    let text = "";
    if (s.state === "unknown") text = this._t("noBins");
    else if (s.state === day(0) || s.state === day(1)) {
      const names = (s.attributes.bins || []).filter(b => b.date === s.state).map(b => b.name).join(", ");
      const when = this._t(s.state === day(0) ? "today" : "tomorrow");
      text = `${when[0].toUpperCase()}${when.slice(1)}: ${names}`;
    }
    return text ? [goChip("bins", this._c.bins.path, "mdi:trash-can-outline", text)] : [];
  }
  // Weather warnings (concept 22): chips, the windows once.
  _warnings() {
    const c = this._c.warnings, s = c && this._st(c.entity); if (!s) return "";
    const lines = s.attributes.lines || [], asOf = new Date(s.attributes.as_of || NaN);
    const hm = d => d.toTimeString().slice(0, 5), at = d => `${this._day(iso(d))} ${hm(d)}`;
    const texts = lines.map(l => {
      const a = new Date(l.start), b = new Date(l.end), how = l.advance ? this._t("advance") : `${this._t("level")} ${l.level}`;
      return `${this._t(l.kind)}, ${how}, ${at(a)}–${a.toDateString() === b.toDateString() ? hm(b) : at(b)}`;
    });
    if (!this._live(s) || Date.now() - asOf > 3 * 3600e3) texts.unshift(this._t("stale") + (+asOf ? `: ${at(asOf)}` : ""));
    if (lines.some(l => l.windows)) {
      const w = this._st(c.windows), rooms = w?.attributes.rooms;
      texts.push(!this._live(w) || !rooms ? this._t("checkWindows") : this._open(rooms).filter(Boolean).join(" ") || this._t("winNone"));
    }
    return texts.map(text => goChip("dwd warn", c.path, "mdi:alert", text)).join("");
  }
  _open(rooms) {
    return [true, false].map(contact => {
      const names = rooms.filter(r => (r.source === "contact") === contact).map(r => r.name || r.id);
      return names.length ? `${this._t(contact ? "winOpen" : "winMaybe")}: ${names.join(", ")}.` : "";
    });
  }
  _chips() {
    const c = this._c;
    const people = (c.people || []).map(p => { const s = this._st(p.entity), on = s && (s.state === "home" || s.state === "on");
      const where = on ? this._t("home") : !this._live(s) ? this._t("unknown") : ["not_home", "off"].includes(s.state) ? this._t("out") : "· " + s.state;
      return `<span class="chip glass ${on ? "on" : "off"}"><ha-icon icon="${on ? "mdi:home-account" : "mdi:account-arrow-right"}"></ha-icon>${esc(s?.attributes.friendly_name || p.entity)} ${esc(where)}</span>`; });
    const machines = (c.machines || []).map(m => {      // shown only: nothing here switches a machine
      const s = this._st(m.entity), v = s && MACHINE.includes(s.state), cls = !v ? "off" : {running: "run", done: "on", stopped: "warn", idle: "off"}[s.state];
      const word = v ? this._t(s.state) : this._t("unreachable");
      return `<button class="chip glass ${cls}" data-more="${esc(m.entity)}"><ha-icon icon="${esc(m.icon)}"></ha-icon>${esc(m.name)} ${esc(word)}${v && s.state === "running" && s.attributes.started ? ` · ${esc(this._since(s.attributes.started))}` : ""}</button>`; });
    this._put(this.$(".people"), people.concat(machines, this._bins(), this._parcels()).join(""));
    const warn = (c.alerts || []).filter(a => ALERTS[a.kind] && (this._n(a.entity) || 0) > 0)
      .map(a => `<button class="chip glass warn" data-go="${esc(c.maintenance_path)}"><ha-icon icon="${ALERTS[a.kind]}"></ha-icon>${esc(this._t(a.kind))}</button>`).join("");
    const w = this._st(c.weather), weather = w && WEATHER[w.state] ? `<button class="chip glass wx" data-more="${esc(c.weather)}"><ha-icon icon="${WEATHER[w.state]}"></ha-icon>${esc(this._t(w.state))} ${esc(this._fmt(num(w.attributes.temperature)))} °C</button>` : "";
    const h = this._n(c.outdoor_humidity);
    const outdoor = c.outdoor_temperature ? `<button class="chip glass wx out" data-more="${esc(c.outdoor_temperature)}"><ha-icon icon="mdi:thermometer"></ha-icon>${esc(this._t("outside"))} ${esc(this._fmt(this._n(c.outdoor_temperature)))} °C${h === null ? "" : ` · ${esc(this._fmt(h, 0))} %`}</button>` : "";
    this._put(this.$(".info"), this._warnings() + warn + weather + outdoor);
  }
  _range(k) { return [k.attributes.min_temp ?? 8, k.attributes.max_temp ?? 28]; }
  _target(k) { return this._local ?? num(k.attributes.temperature); }
  _live(k) { return !!k && !["unavailable", "unknown"].includes(k.state); }
  _text(q, s) { const e = this.$(q); if (e && e.textContent !== s) e.textContent = s; }
  _disc() {                          // the frame changes only with the room and its kind, so buttons keep focus and presses
    const r = this._c.rooms[this._sel], k = r.climate && this._st(r.climate), now = this._n(r.temperature), disc = this.$(".disc");
    const kind = !r.climate ? "watch" : !this._live(k) ? "na" : k.state === "off" ? "off" : "heat", ring = kind === "heat" || kind === "off";
    const title = r.page ? `<button class="t" data-go="${esc(r.page)}" aria-label="${esc(r.name)}: ${esc(this._t("page"))}">${esc(r.name)}</button>` : `<div class="t">${esc(r.name)}</div>`;
    const graph = `<div class="graph"><h4>${esc(this._t("temperature"))} <span class="r1"></span></h4><svg class="g1" viewBox="0 0 100 30" preserveAspectRatio="none"></svg><h4><span class="hn"></span><span class="r2"></span></h4>
      <svg class="g2" viewBox="0 0 100 30" preserveAspectRatio="none"></svg><div class="ax"><span>${esc(this._t("dayAgo"))}</span><span>${esc(this._t("nowShort"))}</span></div></div>`;
    this._put(disc, `<!--${this._sel}-->` + (ring ? `<svg viewBox="0 0 400 400" aria-hidden="true"><defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#ff5f3c"/><stop offset="1" stop-color="#ffb45c"/></linearGradient></defs>
        <path d="${arc(A0, A0 + SWEEP)}" fill="none" stroke="rgba(255,255,255,.12)" stroke-width="20" stroke-linecap="round"/>
        <path class="lit-arc" fill="none" stroke="url(#g)" stroke-width="20" stroke-linecap="round"/><path class="cur" stroke="#fff" stroke-width="4" stroke-linecap="round"/>
        ${kind === "heat" ? `<g class="dot"><circle r="15" fill="#fff"/><circle r="7" fill="#ff7a45"/></g>` : ""}</svg>
        <div class="in">${title}<div class="s why"></div><div class="big"><span class="b1"></span><sup class="b2"></sup></div><div class="s room-now"></div>
        ${kind === "heat" ? `<div class="pm"><button data-step="-1" aria-label="${esc(this._t("colder"))}"><ha-icon icon="mdi:minus"></ha-icon></button><button data-step="1" aria-label="${esc(this._t("warmer"))}"><ha-icon icon="mdi:plus"></ha-icon></button></div>` : ""}</div>
        ${kind === "heat" ? `<div class="knob"></div><div class="pre">${PRESETS.map(([p, i]) => `<button data-preset="${p}"><ha-icon icon="${i}"></ha-icon>${esc(this._t(p))}</button>`).join("")}</div><div class="res"><button data-resume>${esc(this._t("resume"))}</button></div>` : ""}`
      : `<div class="in g">${title}${kind === "na" ? `<div class="s">${esc(this._t("thermostat"))}</div>` : ""}<div class="big"><span class="b1"></span><sup class="b2"></sup></div>${graph}</div>`));
    const point = this._lang === "de" ? "," : ".", big = v => { const [a, b] = this._fmt(v).split(point); this._text(".b1", a); this._text(".b2", b === undefined ? "" : `${point}${b} °C`); };
    if (!ring) {
      big(now); this._text(".r1", this._span(r.temperature, "°C")); this._text(".r2", this._span(r.humidity, "%")); this._text(".hn", `${this._t("airHumidity")} ${this._fmt(this._n(r.humidity), 0)} %`);
      this._put(this.$(".g1"), `<!--${this._sel}-->` + this._plot(r.temperature, "#ff8a4c")); this._put(this.$(".g2"), `<!--${this._sel}-->` + this._plot(r.humidity, "#5cc8ff", 30, 8));
      return;
    }
    const [lo, hi] = this._range(k), t = this._target(k), at = v => A0 + SWEEP * Math.min(1, Math.max(0, (v - lo) / (hi - lo))), off = kind === "off", a = at(t ?? lo);
    if (off) { this._text(".b1", this._t("off")); this._text(".b2", ""); } else big(t);
    this._text(".why", off ? this._t("roomOff") : this._local !== null ? this._t("setting") : this._reason(k)); this._text(".room-now", `${this._t("now")} ${this._fmt(now)} °C · ${this._fmt(this._n(r.humidity), 0)} %`);
    this.$(".lit-arc").setAttribute("d", off || t === null || a - A0 < 1 ? "" : arc(A0, a)); this.$(".cur").setAttribute("d", now === null ? "" : `M${pt(at(now), 143).join(" ")}L${pt(at(now), 128).join(" ")}`);
    if (off) return;
    const [x, y] = pt(a); this.$(".dot").setAttribute("transform", `translate(${x} ${y})`); const n = this.$(".knob"); n.style.left = `${x / 4}%`; n.style.top = `${y / 4}%`;
    this.$$("[data-preset]").forEach(b => b.classList.toggle("on", k.attributes.reason === b.dataset.preset));
    this.$(".res").style.visibility = r.resume && ["override", "boost"].includes(k.attributes.reason) ? "" : "hidden";
  }
  _acts() {
    const c = this._c, m = this._st(c.home_mode), out = [], spans = lampSpans((c.lamps || []).length);
    (c.lamps || []).forEach((l, i) => { const s = this._st(l.entity), on = s && s.state === "on";
      out.push(`<button class="act glass ${on ? "lit" : ""} ${spans[i] === 2 ? "small" : ""}" style="grid-column:span ${spans[i]}" data-lamp="${esc(l.entity)}" aria-pressed="${!!on}"><i><ha-icon icon="mdi:floor-lamp"></ha-icon></i><span>${esc(l.name)}<small>${esc(on ? this._t("on") : s && s.state === "off" ? this._t("off") : this._t("unreachable"))}</small></span></button>`); });
    const act = (attr, icon, label, small) => out.push(`<button class="act glass" style="grid-column:span 3" ${attr}><i><ha-icon icon="${icon}"></ha-icon></i><span>${esc(label)}${small ? `<small>${esc(small)}</small>` : ""}</span></button>`);
    const empty = this._st(c.occupied)?.state === "off", paused = this._st(c.camera_pause)?.state === "on";
    (c.cameras || []).forEach(k => { const s = this._st(k.detection)?.state;
      if (!empty && s !== "on") return;   // while somebody is home only a camera that still watches; nothing is loaded before a tap
      act(k.live ? `data-more="${esc(k.live)}"` : "", "mdi:cctv", k.name, this._t(s === "on" ? "watching" : s === "off" ? (paused ? "paused" : "notWatching") : "unreachable")); });
    this._tv(out);
    if (c.home_mode) {
      const go = `data-go="${esc(c.settings_path)}"`;
      if (!m || !["auto", "away", "off"].includes(m.state)) act(go, "mdi:alert-circle-outline", this._t("heating"), this._t("unreachable"));
      else if (m.state === "off") act(go, "mdi:radiator-off", this._t("heatingOff"));
      else { const away = m.state === "away"; act(`data-mode="${away ? "auto" : "away"}"`, away ? "mdi:home-import-outline" : "mdi:home-export-outline", this._t(away ? "back" : "leaving"), this._t(away ? "lowered" : "lower")); }
    }
    act(`data-go="${esc(c.settings_path)}"`, "mdi:cog", this._t("settings"));
    this._put(this.$(".acts"), out.join(""));
    this._night();
  }
  // The TV (concept section 23): what it does and, while it is on, its keys. No picture; a title is a stranger's text, cut.
  _tv(out) {
    const t = this._c.tv; if (!t) return;
    const s = this._st(t.entity), state = s?.state, cast = t.cast && this._st(t.cast), playing = ["playing", "paused", "buffering"].includes(cast?.state) ? cast.attributes : {};
    const cut = v => { const a = [...String(v).replace(/\s+/g, " ").trim()]; return a.length > 80 ? a.slice(0, 79).join("") + "…" : a.join(""); };
    const app = t.apps.find(a => a[0] === s?.attributes.app_id);
    const said = state !== "on" ? this._t("off") : playing.media_title ? [playing.media_title, playing.app_name].filter(Boolean).map(cut).join(" · ") : app ? app[1] : this._t("on");
    const lost = state === "on" || state === "off" ? "" : `<br>${esc(this._t("tvLost"))}`;
    out.push(`<div class="lines tvline"><b>${esc(t.name)}</b> · ${esc(said)}${lost}</div>`);
    if (state !== "on") return;
    const key = (span, attr, icon, label) => out.push(`<button class="act glass tvkey" style="grid-column:span ${span}" ${attr} aria-label="${esc(this._t(label))}"><i><ha-icon icon="${icon}"></ha-icon></i></button>`);
    key(1, `data-tv="volume_down"`, "mdi:volume-minus", "tvDown"); key(1, `data-tv="media_play"`, "mdi:play", "tvPlay"); key(1, `data-tv="media_pause"`, "mdi:pause", "tvPause");
    key(1, `data-tv="volume_up"`, "mdi:volume-plus", "tvUp"); key(2, `data-press="${esc(t.off)}"`, "mdi:power", "tvStop");
  }
  // "Everything off" and "Good night", and under them what is on and what is open (B13, B14).
  _night() {
    const c = this._c, night = c.good_night, out = []; if (!c.everything_off) return;
    const press = (id, icon, label) => out.push(`<button class="act glass" style="grid-column:span ${night ? 1 : 2}" data-press="${esc(id)}"><i><ha-icon icon="${icon}"></ha-icon></i><span>${esc(label)}</span></button>`);
    press(c.everything_off, "mdi:lightbulb-group-off", this._t("allOff")); if (night) press(night.button, "mdi:weather-night", this._t("goodNight"));
    const state = l => this._st(l.entity)?.state, name = l => night && l.stays_on ? `${l.name} (${this._t("stays")})` : l.name;
    const on = c.lamps.filter(l => state(l) === "on").map(name), lost = c.lamps.filter(l => !["on", "off"].includes(state(l))).map(l => l.name);
    const say = (key, names) => names.length ? `${this._t(key)}: ${names.join(", ")}.` : "";
    const lamps = [say("lampsOn", on) || this._t(lost.length ? "noneReached" : "noLamp"), say("lampsLost", lost)];
    const line = parts => out.push(`<div class="lines">${esc(parts.filter(Boolean).join(" "))}</div>`);
    line(lamps);
    if (night) {
      const s = this._st(night.windows)?.attributes, opened = s?.rooms || [], seen = (s?.watched || []).length;
      line([...this._open(opened), opened.length ? "" : this._t("winNone"),
        seen < night.rooms ? this._t("winSeen").replace("{n}", seen).replace("{m}", night.rooms) : ""]);
    }
    this._put(this.$(".night"), out.join(""));
  }

  // The one way to a service: a fixed list of services, each only on entities of this card's configuration.
  _call(domain, service, data) {
    if (!this._may[`${domain}.${service}`]?.includes(data.entity_id)) return Promise.reject(new Error(`not allowed: ${domain}.${service}`));
    return this._h.callService(domain, service, data).catch(e => this.dispatchEvent(new CustomEvent("hass-notification", {bubbles: true, composed: true, detail: {message: `${this._t("failed")}: ${e.message || e}`}})));
  }
  _go(path) {       // only to the heating dashboard's own pages
    if (!PATH.test(path)) return;
    history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}, bubbles: true, composed: true}));
  }
  _ask(text, fn) { this._yes = fn; this.$(".ask p").textContent = text; this.$(".ask").classList.add("open"); this.$(".ask .no").focus({preventScroll: true}); }
  _select(i) { this._endDrag?.(false); this._flush(); this._sel = i; this._local = null; this._draw(); }
  _awake() { clearTimeout(this._idle); this._idle = setTimeout(() => { this.$(".ask").classList.remove("open"); this._select(0); }, IDLE_MS); }
  _set(t) {
    const r = this._c.rooms[this._sel], k = r.climate && this._st(r.climate); if (!this._live(k) || k.state === "off") return; const [lo, hi] = this._range(k);
    this._local = Math.min(hi, Math.max(lo, Math.round(t * 2) / 2)); this._pending = {entity_id: r.climate, temperature: this._local};
    clearTimeout(this._send); this._draw();
  }
  _later() { clearTimeout(this._send); this._send = setTimeout(() => this._flush(), 900); }
  _flush() {
    clearTimeout(this._send); const p = this._pending; if (!p || !this._h) return; this._pending = null; const seq = this._seq = (this._seq || 0) + 1;
    this._call("climate", "set_temperature", p).then(() => setTimeout(() => { if (!this._pending && seq === this._seq && this.isConnected) { this._local = null; if (!this._down) this._draw(); } }, 1500));
  }
  _drag(e) {                         // one finger, from the knob, in one room; anything else ends it without sending
    if (this._endDrag || !e.target.classList.contains("knob")) return;
    const disc = this.$(".disc"), k = this._st(this._c.rooms[this._sel].climate), id = e.pointerId; if (!this._live(k)) return;
    const [lo, hi] = this._range(k), before = this._target(k); let last = ((before ?? lo) - lo) / (hi - lo) * SWEEP, moved = false;
    const move = ev => {
      if (ev.pointerId !== id) return; const b = disc.getBoundingClientRect(); this._down = Date.now(); this._awake();
      let a = (Math.atan2(ev.clientY - b.top - b.height / 2, ev.clientX - b.left - b.width / 2) * 180 / Math.PI - A0 + 720) % 360;
      if (a > SWEEP) a = last > SWEEP / 2 ? SWEEP : 0;            // in the gap below: stay at the end it came from
      if (Math.abs(a - last) > SWEEP / 2) return;                  // never across the gap to the other end
      last = a; const v = Math.round((lo + a / SWEEP * (hi - lo)) * 2) / 2; if (moved || v !== before) { moved = true; this._set(v); } };
    const up = ev => { if (ev.pointerId === id) this._endDrag(ev.type === "pointerup"); };
    this._endDrag = send => { this._endDrag = null; window.removeEventListener("pointermove", move); for (const n of ["pointerup", "pointercancel"]) window.removeEventListener(n, up);
      if (!moved) return; if (send) this._later(); else { this._pending = null; clearTimeout(this._send); this._local = null; } };
    window.addEventListener("pointermove", move); for (const n of ["pointerup", "pointercancel"]) window.addEventListener(n, up); this._awake();
  }
  _click(e) {
    this._awake(); const b = e.target.closest("button"); if (!b) return; const d = b.dataset, r = this._c.rooms[this._sel], c = this._c;
    if (b.classList.contains("no")) return this.$(".ask").classList.remove("open");
    if (b.classList.contains("yes")) { this.$(".ask").classList.remove("open"); return this._yes && this._yes(); }
    if (d.room !== undefined) return this._select(+d.room);
    if (d.step) { const k = this._st(r.climate); if (!this._live(k) || k.state === "off") return; this._set((this._target(k) ?? 20) + d.step * .5); return this._later(); }
    if (d.preset) { this._pending = null; this._local = null; clearTimeout(this._send); return this._call("climate", "set_preset_mode", {entity_id: r.climate, preset_mode: d.preset}); }
    if (d.resume !== undefined) { this._pending = null; this._local = null; return this._call("button", "press", {entity_id: r.resume}); }
    if (d.lamp) return this._call("homeassistant", "toggle", {entity_id: d.lamp});
    if (d.press) return this._call("input_button", "press", {entity_id: d.press});
    if (d.tv === "volume_down") return this._call("media_player", "volume_down", {entity_id: c.tv.entity});
    if (d.tv === "media_play") return this._call("media_player", "media_play", {entity_id: c.tv.entity});
    if (d.tv === "media_pause") return this._call("media_player", "media_pause", {entity_id: c.tv.entity});
    if (d.tv === "volume_up") return this._call("media_player", "volume_up", {entity_id: c.tv.entity});
    if (d.mode) { const was = this._st(c.home_mode)?.state; return this._ask(this._t(d.mode === "away" ? "askAway" : "askBack"),
      () => this._st(c.home_mode)?.state === was && this._call("select", "select_option", {entity_id: c.home_mode, option: d.mode})); }
    if (d.more) return this.dispatchEvent(new CustomEvent("hass-more-info", {bubbles: true, composed: true, detail: {entityId: d.more}}));
    if (d.go) this._go(d.go);
  }
}
if (!customElements.get("cave-wall-card")) customElements.define("cave-wall-card", CaveWallCard);
