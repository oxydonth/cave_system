/* cave-plan-card: the home's floor plan as one Home Assistant card (concept sections 6 and 10),
   drawn from the card's configuration, which tools/render_dashboard.py makes from cave/plan.yaml
   and the other applied files. No dependencies and no connection of its own. It switches only the
   lamps and the guest-mode switches of its configuration, and the TV through its two buttons, and
   presses "Emptied" of a machine that is done or interrupted (_may); everything else only shows.
   A camera's button opens Home Assistant's live view, asks for no picture before, and says what
   the configuration's `states` say: the rule is the generator's. */
const TEXT = {
  en: {target: "Target", off: "Off", on: "on", offWord: "off", running: "running", done: "done", stopped: "interrupted", idle: "off",
    unreachable: "Not reachable", noTv: "The TV cannot be reached. Switch it on with its remote.", tvStarting: "The TV is being switched on. If it stays off, tap again in half a minute.", home: "home", out: "out", unknown: "unknown", outside: "Outside", guest: "Guest mode", minutes: "min", hours: "h",
    "clear-night": "Clear", cloudy: "Cloudy", fog: "Fog", hail: "Hail", lightning: "Thunderstorm", "lightning-rainy": "Thunderstorm",
    partlycloudy: "Partly cloudy", pouring: "Heavy rain", rainy: "Rain", snowy: "Snow", "snowy-rainy": "Sleet", sunny: "Sunny",
    windy: "Windy", "windy-variant": "Windy", exceptional: "Severe weather", failed: "That did not work", emptied: "Emptied", details: "Details", close: "Close"},
  de: {target: "Ziel", off: "Aus", on: "an", offWord: "aus", running: "läuft", done: "fertig", stopped: "unterbrochen", idle: "aus",
    unreachable: "nicht erreichbar", noTv: "Der Fernseher ist nicht erreichbar. Schalte ihn mit seiner Fernbedienung ein.", tvStarting: "Der Fernseher wird eingeschaltet. Bleibt er aus, tippe in einer halben Minute noch einmal.", home: "zu Hause", out: "unterwegs", unknown: "unbekannt", outside: "Außen", guest: "Gastmodus", minutes: "Min.", hours: "Std.",
    "clear-night": "Klar", cloudy: "Bewölkt", fog: "Nebel", hail: "Hagel", lightning: "Gewitter", "lightning-rainy": "Gewitter",
    partlycloudy: "Leicht bewölkt", pouring: "Starkregen", rainy: "Regen", snowy: "Schnee", "snowy-rainy": "Schneeregen", sunny: "Sonnig",
    windy: "Windig", "windy-variant": "Windig", exceptional: "Unwetter", failed: "Hat nicht geklappt", emptied: "Ausgeräumt", details: "Details", close: "Schließen"},
};
const WEATHER = {"clear-night": "mdi:weather-night", cloudy: "mdi:weather-cloudy", fog: "mdi:weather-fog", hail: "mdi:weather-hail",
  lightning: "mdi:weather-lightning", "lightning-rainy": "mdi:weather-lightning-rainy", partlycloudy: "mdi:weather-partly-cloudy",
  pouring: "mdi:weather-pouring", rainy: "mdi:weather-rainy", snowy: "mdi:weather-snowy", "snowy-rainy": "mdi:weather-snowy-rainy",
  sunny: "mdi:weather-sunny", windy: "mdi:weather-windy", "windy-variant": "mdi:weather-windy-variant", exceptional: "mdi:alert"};
const MACHINE = ["running", "done", "stopped", "idle"], ENDED = ["done", "stopped"];
const COLD = 12, WARM = 24, HOLD_MS = 500;
const ENTITY = /^[a-z_]+\.[a-z0-9_]+$/, PATH = /^(\/cave-heating(\/[a-z0-9_-]+)*|\/cave-neon\/(neon|plan))$/;
const num = v => { const n = parseFloat(v); return Number.isFinite(n) ? n : null; };
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const boxOf = s => { if (s.rect) return s.rect.map(Number);
  const xs = s.polygon.map(p => +p[0]), ys = s.polygon.map(p => +p[1]), x = Math.min(...xs), y = Math.min(...ys); return [x, y, Math.max(...xs) - x, Math.max(...ys) - y]; };
const inside = (s, [x, y]) => { if (s.rect) { const [a, b, w, h] = s.rect; return x >= a && x <= a + w && y >= b && y <= b + h; }
  let hit = false; for (let i = 0, j = s.polygon.length - 1; i < s.polygon.length; j = i++) { const [xi, yi] = s.polygon[i], [xj, yj] = s.polygon[j]; if (yi > y !== yj > y && x < (xj - xi) * (y - yi) / (yj - yi) + xi) hit = !hit; } return hit; };
const seg = l => `M${+l[0][0]} ${+l[0][1]}L${+l[1][0]} ${+l[1][1]}`;
const arrow = points => { const p = points.map(q => [+q[0], +q[1]]), [a, b] = p.slice(-2), t = Math.atan2(b[1] - a[1], b[0] - a[0]);
  const head = d => `${(b[0] - 26 * Math.cos(t + d)).toFixed(1)} ${(b[1] - 26 * Math.sin(t + d)).toFixed(1)}`; return `M${p.map(q => q.join(" ")).join("L")}M${head(.7)}L${b.join(" ")}L${head(-.7)}`; };
const CSS = `
:host{display:block}
.p{--ink:#f4f1fa;--ink2:#bdb7cf;--cool:#7fd3ff;--line:rgba(255,255,255,.1);box-sizing:border-box;padding:16px;border-radius:18px;color:var(--ink);
  font-family:var(--ha-font-family-body,Roboto,sans-serif);user-select:none;-webkit-user-select:none;-webkit-touch-callout:none;touch-action:manipulation;
  background:radial-gradient(50% 50% at 40% 40%,#2c1d50 0%,transparent 75%),radial-gradient(45% 50% at 0% 100%,#41202e 0%,transparent 70%),radial-gradient(45% 50% at 100% 0%,#143a5c 0%,transparent 70%),#0d0b1a;container-type:inline-size}
button{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:pointer;-webkit-tap-highlight-color:transparent}
button:focus-visible{outline:2px solid #d56bff;outline-offset:2px;border-radius:.6em}button:active{filter:brightness(1.3)}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
.chip{display:inline-flex;align-items:center;gap:7px;min-height:44px;padding:0 15px;border-radius:22px;font-size:14px;font-weight:500;white-space:nowrap;background:linear-gradient(160deg,rgba(255,255,255,.13),rgba(255,255,255,.04));border:1px solid var(--line)}
.chip ha-icon{--mdc-icon-size:19px;color:var(--ink2)}.chip.on ha-icon{color:#5fe3a1}.chip.wx ha-icon{color:var(--cool)}
.grid{display:grid;gap:14px;align-items:start;grid-template-columns:minmax(0,1fr)}
.side{display:grid;gap:14px;min-width:0}
.fl{min-width:0;padding:14px;border-radius:22px;background:linear-gradient(160deg,rgba(255,255,255,.08),rgba(255,255,255,.02));border:1px solid var(--line);box-shadow:0 8px 26px rgba(0,0,0,.35)}
.fl h2{margin:0 0 10px;font-size:15px;font-weight:600;display:flex;justify-content:space-between;align-items:center;gap:8px}
.scale{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:400;color:var(--ink2)}.scale i{width:70px;height:7px;border-radius:4px;background:linear-gradient(90deg,rgba(248,100,60,.07),rgba(248,100,60,.38));border:1px solid var(--line)}
.draw{position:relative;container-type:inline-size}
.draw>svg{display:block;width:100%;height:auto}
.w{fill:rgba(255,255,255,.035);stroke:#8f86ad;stroke-width:3;stroke-linejoin:round}.w.tap{cursor:pointer}.tint{fill:#f8643c;transition:opacity .6s}
.x{fill:url(#hatch);stroke:rgba(143,134,173,.4);stroke-width:2}
.mk{stroke:#ff8f86;stroke-width:4;fill:none;stroke-linecap:round;stroke-linejoin:round}.gap{stroke:#1b1730;stroke-width:9}.cur{stroke:#8f86ad;stroke-width:4;stroke-dasharray:10 9}
.r{position:absolute;box-sizing:border-box;padding:.5em .5em .4em;display:flex;overflow:hidden;--ink2:#d6d1e4;--cool:#a8e1ff;flex-direction:column;align-items:center;pointer-events:none;font-size:clamp(10px,2cqw,18px);line-height:1.15;text-align:center}
button.r{pointer-events:auto}
.r .n{align-self:flex-start;font-weight:600;font-size:1.08em;color:var(--ink);hyphens:manual;text-align:left;max-width:100%;overflow-wrap:break-word}.r.other .n{color:var(--ink2);font-weight:400}
.r .v{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;white-space:nowrap}
.r .t{font-size:1.85em;font-weight:500;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.r .s{display:flex;gap:.5em;color:var(--ink2);font-size:1.02em}.r .h{color:var(--cool)}
.r.slim{padding-left:.2em;padding-right:.2em}.r.slim .n{padding-left:.3em;font-size:.92em}.r.slim .t{font-size:1.6em}
.r.narrow{padding-left:.35em;padding-right:.2em}.r.narrow .n{font-size:1em;letter-spacing:-.01em}.r.narrow .s{flex-direction:column;align-items:center;gap:0}
.lab{position:absolute;transform:translateY(-50%);font-size:clamp(11px,1.6cqw,14px);color:#ffada6;white-space:nowrap;pointer-events:none}
.sw{position:absolute;transform:translate(-50%,-50%);width:max(44px,5.6cqw);height:max(44px,5.6cqw);border-radius:50%;display:grid;place-items:center;background:rgba(20,16,38,.75);border:1px solid rgba(255,255,255,.3)}
.sw ha-icon{--mdc-icon-size:max(24px,3cqw);color:var(--ink2)}.sw.on{background:#ffc44d;border-color:#ffe2a0;box-shadow:0 0 22px rgba(255,196,77,.75)}.sw.on ha-icon{color:#241600}
.sw.pill{width:auto;min-width:44px;height:44px;border-radius:22px;padding:0 14px;display:flex;align-items:center;gap:7px;font-size:13px;font-weight:500;white-space:nowrap}.sw.pill.on{color:#241600}
.sw.na{border:2px dashed var(--ink2)}.sw.na::after{content:"";position:absolute;left:50%;top:50%;width:2px;height:118%;background:#ff9ea6;transform:translate(-50%,-50%) rotate(45deg)}   /* not reachable: dashed and struck through, as in the neon look */
@container (max-width:350px){.r{font-size:9.2px;padding-top:.35em}.sw.pill{width:44px;padding:0;justify-content:center}.sw.pill span{display:none}}
@container (max-width:520px){.r.up .v{justify-content:flex-start}.r.down .v{justify-content:flex-end}}   /* clear of a machine in the room */
@media (max-width:600px){.sw.pill{padding:0 10px;gap:5px;font-size:12px}.sw.pill ha-icon{--mdc-icon-size:20px}}
.tvl{position:absolute;transform:translate(-50%,max(24px,3cqw));font-size:clamp(10px,1.7cqw,13px);white-space:nowrap;color:var(--ink2);background:rgba(20,16,38,.85);padding:0 .35em;border-radius:.4em;pointer-events:none}.tvl[hidden]{display:none}@container (max-width:520px){.tvl{display:none}}   /* no room for the word: the struck icon and a tap say it */
.sw[hidden]{display:none}.cam.na{border-color:#ff9ea6}.cam.quiet::after{display:none}   /* a camera: watching filled with an eye, paused with a pause sign, lost struck out, reporting nothing with a "!" and not struck; the last two dashed, with the word */
.cam i{position:absolute;right:-9px;bottom:-9px;width:22px;height:22px;border-radius:50%;display:grid;place-items:center;background:#f4f1fa;border:2px solid #14102a}.cam i ha-icon,.cam.on i ha-icon{--mdc-icon-size:14px;color:#14102a}
.dev{position:absolute;transform:translate(-50%,-50%);display:flex;flex-direction:column;align-items:center;gap:4px;min-width:44px;font-size:clamp(11px,2cqw,15px);line-height:1.2;color:var(--ink2);white-space:nowrap;text-align:center}
.dev i{width:max(48px,7cqw);height:max(48px,7cqw);border-radius:50%;display:grid;place-items:center;background:rgba(20,16,38,.75);border:1px solid rgba(255,255,255,.22)}.dev ha-icon{--mdc-icon-size:max(28px,4cqw)}
.dev b{display:block;font-weight:600;color:var(--ink)}.dev.running i{border-color:#ffb45c;box-shadow:0 0 18px rgba(255,180,92,.6)}.dev.running ha-icon{color:#ffb45c;animation:turn 3s linear infinite}@keyframes turn{to{transform:rotate(360deg)}}
.dev:not(.running,.done,.stopped,.idle) i{border:2px dashed var(--ink2)}.dev.done i{background:#5fe3a1;border-color:#b6f5d3}.dev.done ha-icon{color:#06281a}.dev.stopped i{border-color:#ff7b86}.dev.stopped ha-icon{color:#ff9ea6}@media (prefers-reduced-motion:reduce){.dev.running ha-icon{animation:none}}
.ask{padding:0;border:0;background:none;color:var(--ink);max-width:min(92vw,24em)}.ask::backdrop{background:rgba(8,6,18,.72)}   /* a done machine's window */
.ask>div{background:#262041;border:1px solid var(--line);border-radius:22px;padding:20px;font-size:16px;line-height:1.4}.ask p{margin:0 0 16px;overflow-wrap:anywhere}.ask p b{display:block;font-size:1.15em}
.ask nav{display:flex;flex-wrap:wrap;gap:10px}.ask button{min-height:48px;padding:0 18px;border-radius:24px;background:rgba(255,255,255,.1)}.ask .yes{flex:1 1 100%;background:#5fe3a1;color:#06281a;font-weight:600}
@container (min-width:900px){.grid.two{grid-template-columns:minmax(0,58%) minmax(0,1fr)}}
.p.full{position:fixed;inset:0 0 0 var(--left,0);height:100vh;height:100dvh;border-radius:0;z-index:5;overflow-y:auto}
@media (max-aspect-ratio:1/1),(max-height:500px){.p.full{position:relative;inset:auto;height:auto;z-index:0;overflow-y:visible}}
@media (max-width:600px){.p{padding:8px}.fl{padding:10px 8px}.chip{padding:0 12px;font-size:13px}}
`;

class CavePlanCard extends HTMLElement {
  setConfig(c) {
    if (!c || !Array.isArray(c.floors) || !c.floors.length) throw new Error("floors is missing");
    const may = [], press = [], empty = [];
    const take = (entity, pattern) => { if (!ENTITY.test(entity) || !pattern.test(entity)) throw new Error(`not an entity this card may switch: ${entity}`); may.push(entity); };
    for (const f of c.floors) {
      for (const l of f.lamps || []) take(l.entity, /^(switch|light)\./);
      for (const r of f.rooms || []) if (r.switch) take(r.switch.entity, /^input_boolean\./);
      if (f.tv) { const t = f.tv;
        if (!/^media_player\.[a-z0-9_]+$/.test(t.entity) || t.on !== "input_button.cave_tv_on" || t.off !== "input_button.cave_tv_off") throw new Error(`not a TV this card may switch: ${t.entity}`);
        press.push(t.on, t.off); this._tv = t; }
      for (const m of f.machines || []) if (m.emptied) {   // the integration's own button of this very machine
        if (!/^sensor\.cave_laundry_[a-z0-9_]+$/.test(m.entity) || m.emptied !== `button.${m.entity.slice(7)}_emptied`) throw new Error(`not a machine's button: ${m.emptied}`);
        empty.push(m.emptied); }
      for (const k of f.cameras || []) if (k.live && !/^camera\.[a-z0-9_]+$/.test(k.live)) throw new Error(`not a camera: ${k.live}`);
    }
    this._may = {"homeassistant.toggle": may, "input_button.press": press, "button.press": empty}; this._c = c; this._sig = {}; this._asked = null;
    if (!this.shadowRoot) { this.attachShadow({mode: "open"}); this._listen(); }
    this._build(); if (this._h) this._draw();
  }
  getCardSize() { return 14; }
  set hass(h) { this._h = h; if (!this._down || Date.now() - this._down > 5000) this._draw(); }   // nothing is redrawn under a finger
  get _lang() { return /^de/.test(this._c?.language || this._h?.locale?.language) ? "de" : "en"; }
  _t(key) { return TEXT[this._lang][key] ?? TEXT.en[key] ?? key; }
  _fmt(n, d = 1) { return n === null || n === undefined ? "–" : n.toLocaleString(this._lang === "de" ? "de-DE" : "en-GB", {minimumFractionDigits: d, maximumFractionDigits: d}); }
  _since(s) { const m = Math.max(0, Math.round((Date.now() - Date.parse(s)) / 60000)); return !Number.isFinite(m) ? "" : m < 60 ? `${m} ${this._t("minutes")}` : `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")} ${this._t("hours")}`; }
  connectedCallback() {
    this.disconnectedCallback();   // never two of anything
    this._tm = setInterval(() => { if (!this._down) this._draw(); }, 60000);
    this._up = () => { clearTimeout(this._hold); setTimeout(() => { this._down = 0; this._draw(); }, 80); };
    for (const n of ["pointerup", "pointercancel"]) window.addEventListener(n, this._up);
    if (this._h) this._draw();
    // Only with tabs (the neon look): the whole screen on a touch device, as the wall card does.
    if (this._c?.tabs) { this._full(); this._loc = () => this._full(); window.addEventListener("location-changed", this._loc);
      this._ro = new ResizeObserver(() => this._size()); this._ro.observe(this); }
  }
  _full() { if (!this.$) return;   // a computer keeps the header and the sidebar
    this.$(".p").classList.toggle("full", matchMedia("(pointer: coarse)").matches && !/[?&]edit=1/.test(location.search)); this._size(); }
  _size() { this.$(".p").style.setProperty("--left", `${Math.max(0, this.getBoundingClientRect().left)}px`); }   // beside a docked sidebar
  disconnectedCallback() { this._shut(); if (this._loc) { window.removeEventListener("location-changed", this._loc); this._loc = null; this._ro.disconnect(); }
    clearInterval(this._tm); clearTimeout(this._hold); this._down = 0; for (const n of ["pointerup", "pointercancel"]) window.removeEventListener(n, this._up); }
  _st(e) { return e && this._h ? this._h.states[e] : undefined; }
  _n(e) { const s = this._st(e); return s ? num(s.state) : null; }

  _build() {
    const floor = (f, i) => {
      const [vx, vy, vw, vh] = f.view_box.map(Number), pos = (x, y) => `left:${(x - vx) / vw * 100}%;top:${(y - vy) / vh * 100}%`;
      const shape = (s, cls, more = "") => s.polygon ? `<polygon class="${cls}" points="${s.polygon.map(p => `${+p[0]},${+p[1]}`).join(" ")}" ${more}/>` : `<rect class="${cls}" x="${+s.rect[0]}" y="${+s.rect[1]}" width="${+s.rect[2]}" height="${+s.rect[3]}" ${more}/>`;
      const id = j => `${i}-${j}`, rooms = f.rooms || [], outside = f.outside || [], lamps = f.lamps || [], cams = f.cameras || [];
      const tap = r => r.page ? `data-go="${esc(r.page)}"` : r.temperature ? `data-more="${esc(r.temperature)}"` : "";
      const glows = lamps.map((l, k) => { const room = rooms.find(r => inside(r.shape, [+l.at[0], +l.at[1]]));
        return room ? `<clipPath id="c${i}-${k}">${shape(room.shape, "")}</clipPath><circle data-glow="${esc(l.entity)}" clip-path="url(#c${i}-${k})" cx="${+l.at[0]}" cy="${+l.at[1]}" r="230" fill="url(#glow)" opacity="0"/>` : ""; }).join("");
      const svg = rooms.map((r, j) => `${shape(r.shape, "tint", `data-tint="${id(j)}" opacity="0"`)}${shape(r.shape, tap(r) ? "w tap" : "w", tap(r))}`).join("") + outside.map(o => shape(o.shape, "x")).join("");
      const lines = (f.walls_open || []).map(l => `<path class="gap" d="${seg(l)}"/>`).join("") +
        (f.curtains || []).map(l => `<path class="gap" d="${seg(l)}"/><path class="cur" d="${seg(l)}"/>`).join("") +
        (f.arrows || []).map(a => `<path class="mk" d="${arrow(a.points)}"/>`).join("");
      const tile = (box, name, extra, cls, attrs, tag) => `<${tag} class="r ${cls} ${box[2] / vw < .15 ? "narrow slim" : box[2] / vw < .2 ? "narrow" : ""}" style="${pos(box[0], box[1])};width:${box[2] / vw * 100}%;height:${box[3] / vh * 100}%" ${attrs}><span class="n">${esc(name).replace(/\|/g, "&shy;")}</span>${extra}</${tag}>`;
      const swAt = r => { const b = r.label_box || boxOf(r.shape); return r.switch.at || [b[0] + b[2] / 2, b[1] + b[3] - 30]; };
      const things = [...(f.machines || []), ...lamps, ...cams, ...(f.tv ? [f.tv] : [])].map(x => x.at).concat(rooms.filter(r => r.switch).map(swAt));
      // A room with a machine moves its values to a half that has no symbol in or near it, if there is one.
      const aside = r => { const [x, y, w, h] = r.label_box || boxOf(r.shape), near = vw / 12;
        const free = (a, b) => !things.some(([p, q]) => +p > x - near && +p < x + w + near && +q >= a && +q <= b);
        return !(f.machines || []).some(m => inside(r.shape, [+m.at[0], +m.at[1]])) ? "" : free(y - near, y + h / 2) ? "up" : free(y + h / 2, y + h + near) ? "down" : ""; };
      const html = rooms.map((r, j) => tile(r.label_box || boxOf(r.shape), r.name, r.temperature ? `<span class="v" data-room="${id(j)}"></span>` : "", aside(r), tap(r), tap(r) ? "button" : "div")).join("") +
        outside.filter(o => o.label).map(o => tile(boxOf(o.shape), o.label, "", "other", "", "div")).join("") +
        rooms.filter(r => r.switch).map(r => `<button class="sw pill" style="${pos(...swAt(r))}" data-switch="${esc(r.switch.entity)}"><ha-icon icon="mdi:account-group"></ha-icon><span></span></button>`).join("") +
        lamps.map(l => `<button class="sw" style="${pos(l.at[0], l.at[1])}" data-switch="${esc(l.entity)}" data-name="${esc(l.name)}" aria-label="${esc(l.name)}" title="${esc(l.name)}"><ha-icon icon="mdi:floor-lamp"></ha-icon></button>`).join("") +
        (f.tv ? `<button class="sw tv" style="${pos(f.tv.at[0], f.tv.at[1])}" data-tv="1"><ha-icon icon="mdi:television"></ha-icon></button><span class="tvl" style="${pos(f.tv.at[0], f.tv.at[1])}" data-tvl="1" hidden></span>` : "") +
        cams.map((k, j) => { const [tag, more] = k.live ? ["button", `data-more="${esc(k.live)}"`] : ["div", `role="img"`], at = pos(k.at[0], k.at[1]);   // without a live picture there is nothing to tap, as on its card
          return `<${tag} class="sw cam" style="${at}" data-cam="${id(j)}" ${more}></${tag}><span class="tvl" style="${at}" data-caml="${id(j)}" hidden></span>`; }).join("") +
        (f.machines || []).map(m => `<button class="dev" style="${pos(m.at[0], m.at[1])}" data-machine="${esc(m.entity)}" data-more="${esc(m.entity)}"><i><ha-icon icon="${esc(m.icon)}"></ha-icon></i><span></span></button>`).join("") +
        (f.labels || []).map(l => `<span class="lab" style="${pos(l.at[0], l.at[1])}">${esc(l.text)}</span>`).join("");
      return `<section class="fl"><h2>${esc(f.name)}${i ? "" : `<span class="scale">${COLD}°<i></i>${WARM}°</span>`}</h2><div class="draw"><svg viewBox="${[vx, vy, vw, vh].join(" ")}" aria-hidden="true"><defs>
        <pattern id="hatch" width="14" height="14" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="14" height="14" fill="rgba(255,255,255,.015)"/><line y2="14" stroke="rgba(255,255,255,.07)" stroke-width="5"/></pattern>
        <radialGradient id="glow"><stop offset="0" stop-color="#ffd884" stop-opacity=".6"/><stop offset="1" stop-color="#ffc44d" stop-opacity="0"/></radialGradient></defs>${svg}${glows}${lines}</svg>${html}</div></section>`;
    };
    const F = this._c.floors.map(floor);
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="p">${this._c.tabs ? `<div class="nav"></div>` : ""}<div class="chips"></div><div class="grid ${F.length > 1 ? "two" : ""}">${F[0]}${F.length > 1 ? `<div class="side">${F.slice(1).join("")}</div>` : ""}</div>
      <dialog class="ask" aria-describedby="asked"><div><p id="asked"></p><nav><button class="yes" data-empty="1"></button><button data-details="1"></button><button data-shut="1"></button></nav></div></dialog></div>`;
    this.$ = q => this.shadowRoot.querySelector(q); this.$$ = q => [...this.shadowRoot.querySelectorAll(q)];
    if (this._c.tabs && this.isConnected) this._full();
  }
  _put(key, el, html) { if (this._sig[key] !== html) { this._sig[key] = html; el.innerHTML = html; } }

  _draw() {
    if (!this._h || !this.$ || !this._c) return; const c = this._c;
    const people = (c.people || []).map(p => { const s = this._st(p.entity), on = s && (s.state === "home" || s.state === "on");
      const where = on ? this._t("home") : !s || ["unknown", "unavailable"].includes(s.state) ? this._t("unknown") : ["not_home", "off"].includes(s.state) ? this._t("out") : "· " + s.state;
      return `<button class="chip ${on ? "on" : ""}" data-more="${esc(p.entity)}"><ha-icon icon="${on ? "mdi:home-account" : "mdi:account-arrow-right"}"></ha-icon>${esc(s?.attributes.friendly_name || p.entity)} ${esc(where)}</button>`; });
    const h = this._n(c.outdoor_humidity);
    if (c.outdoor_temperature) people.push(`<button class="chip wx out" data-more="${esc(c.outdoor_temperature)}"><ha-icon icon="mdi:thermometer"></ha-icon>${esc(this._t("outside"))} ${esc(this._fmt(this._n(c.outdoor_temperature)))} °C${h === null ? "" : ` · ${esc(this._fmt(h, 0))} %`}</button>`);
    const w = this._st(c.weather);
    if (w && WEATHER[w.state]) people.push(`<button class="chip wx" data-more="${esc(c.weather)}"><ha-icon icon="${WEATHER[w.state]}"></ha-icon>${esc(this._t(w.state))} ${esc(this._fmt(num(w.attributes.temperature)))} °C</button>`);
    this._put("chips", this.$(".chips"), people.join(""));
    c.floors.forEach((f, i) => (f.rooms || []).forEach((r, j) => {
      if (!r.temperature) return;
      const id = `${i}-${j}`, k = this._st(r.climate), t = this._n(r.temperature) ?? num(k?.attributes.current_temperature), z = num(k?.attributes.temperature);
      const goal = k && (k.state === "off" ? this._t("off") : z === null ? "" : `${this._t("target")} ${this._fmt(z, z % 1 ? 1 : 0)}°`);
      this._put(id, this.$(`[data-room="${id}"]`), `<span class="t">${esc(this._fmt(t))}°</span><span class="s">${goal ? `<span>${esc(goal)}</span>` : ""}${r.humidity ? `<span class="h">${esc(this._fmt(this._n(r.humidity), 0))} %</span>` : ""}</span>`);
      this.$(`[data-tint="${id}"]`).setAttribute("opacity", t === null ? 0 : (.07 + .31 * Math.min(1, Math.max(0, (t - COLD) / (WARM - COLD)))).toFixed(2));
    }));
    for (const f of c.floors) for (const m of f.machines || []) {      // nothing here switches a machine
      const s = this._st(m.entity), v = s && MACHINE.includes(s.state), b = this.$$("[data-machine]").find(x => x.dataset.machine === m.entity);
      b.className = `dev ${v ? s.state : ""}`;
      this._put("m" + m.entity, b.querySelector("span"), `<b>${esc(m.name)}</b>${esc(v ? this._t(s.state) : this._t("unreachable"))}${v && s.state === "running" && s.attributes.started ? ` · ${esc(this._since(s.attributes.started))}` : ""}`);
    }
    if (this._asked) { if (this._ended(this._asked)) this._says(this._asked); else this._shut(); }   // else: emptied elsewhere, or running again
    for (const b of this.$$("[data-switch]")) {
      const st = this._st(b.dataset.switch), on = st?.state === "on", na = !st || !["on", "off"].includes(st.state);
      b.classList.toggle("on", on); b.classList.toggle("na", na); b.setAttribute("aria-pressed", on);
      const label = b.querySelector("span"), name = b.dataset.name || this._t("guest"), said = na ? `${name}, ${this._t("unreachable")}` : name;
      b.setAttribute("aria-label", said); b.title = said;   // on and off are aria-pressed's
      if (label) this._put("l" + b.dataset.switch, label, esc(`${this._t("guest")} ${na ? "?" : on ? this._t("on") : this._t("offWord")}`));
    }
    for (const b of this.$$("[data-tv]")) {            // on or off by its icon and its name, not by colour alone
      const t = this._tv, state = this._st(t.entity)?.state, on = state === "on", na = !on && state !== "off";
      const said = `${t.name}: ${on ? this._t("on") : this._t("offWord")}${na ? `, ${this._t("unreachable")}` : ""}`;
      b.classList.toggle("on", on); b.classList.toggle("na", na); b.setAttribute("aria-pressed", on); b.setAttribute("aria-label", said); b.title = said;
      this._put("tvi", b, `<ha-icon icon="${on ? "mdi:television-play" : na ? "mdi:television-off" : "mdi:television"}"></ha-icon>`);   // struck through: lost
      const word = this.$("[data-tvl]"); word.hidden = !na; this._put("tvl", word, esc(this._t("unreachable")));
    }
    c.floors.forEach((f, i) => (f.cameras || []).forEach((k, j) => {
      const id = `${i}-${j}`, holds = ([entity, state]) => this._st(entity)?.state === state, b = this.$(`[data-cam="${id}"]`), word = this.$(`[data-caml="${id}"]`);
      const is = (k.states || []).find(s => (s.when || []).every(holds)) || {state: "not_reachable", word: this._t("unreachable")};
      const lost = ["not_reachable", "reports_nothing"].includes(is.state), said = `${k.name}: ${is.word}`;
      const sign = is.state === "watching" ? "mdi:eye" : is.state === "paused" ? "mdi:pause" : is.state === "reports_nothing" ? "mdi:exclamation" : "";
      b.classList.toggle("on", is.state === "watching"); b.classList.toggle("na", lost); b.classList.toggle("quiet", is.state === "reports_nothing"); b.setAttribute("aria-label", said); b.title = said;
      this._put("cam" + id, b, `<ha-icon icon="${is.state === "not_reachable" ? "mdi:cctv-off" : "mdi:cctv"}"></ha-icon>${sign ? `<i><ha-icon icon="${sign}"></ha-icon></i>` : ""}`);
      word.hidden = !lost; this._put("caml" + id, word, esc(is.word));
    }));
    for (const x of this.$$("[data-glow]")) x.setAttribute("opacity", this._st(x.dataset.glow)?.state === "on" ? 1 : 0);
  }

  _more(e) { this.dispatchEvent(new CustomEvent("hass-more-info", {bubbles: true, composed: true, detail: {entityId: e}})); }
  _ended(m) { return ENDED.includes(this._st(m.entity)?.state); }
  _machineTap(e) {  // done or interrupted: a small window with "Emptied"; otherwise the details
    const m = this._c.floors.flatMap(f => f.machines || []).find(x => x.entity === e);
    if (!m?.emptied || !this._ended(m)) return this._more(e);
    this._asked = m; this._askedAt = performance.now(); const box = this.$(".ask"); box.setAttribute("aria-label", m.name);
    this._says(m);
    this._put("ask1", this.$("[data-empty]"), esc(this._t("emptied"))); this._put("ask2", this.$("[data-details]"), esc(this._t("details"))); this._put("ask3", this.$("[data-shut]"), esc(this._t("close")));
    box.showModal();
  }
  _says(m) { this._put("ask", this.$(".ask p"), `<b>${esc(m.name)}</b> ${esc(this._t(this._st(m.entity).state))}`); }
  _early() { return performance.now() - this._askedAt < 400; }   // the second tap of a double tap on the machine
  _shut() { this._asked = null; this.$?.(".ask").close(); }
  _answer(d) {      // the window's three buttons
    const m = this._asked; if (!m || this._early()) return;
    this._shut();
    if (d.details) this._more(m.entity); else if (d.empty && this._ended(m)) this._call("button", "press", {entity_id: m.emptied});
  }
  // The one way to a service: this card's own lamps, guest-mode switches and buttons (_may).
  _call(domain, service, data) {
    if (!this._may[`${domain}.${service}`]?.includes(data.entity_id)) return Promise.reject(new Error(`not allowed: ${domain}.${service}`));
    return this._h.callService(domain, service, data).catch(e => { if (data.entity_id === this._tv?.on) this._onAt = 0; this.dispatchEvent(new CustomEvent("hass-notification", {bubbles: true, composed: true, detail: {message: `${this._t("failed")}: ${e.message || e}`}})); });
  }
  _tvTap(t) {       // one key on the TV: each button only in the state it is for, nothing while it cannot be reached
    const state = this._st(t.entity)?.state, say = key => this.dispatchEvent(new CustomEvent("hass-notification", {bubbles: true, composed: true, detail: {message: this._t(key)}}));
    if (Date.now() - this._onAt < 5000) return say("tvStarting");   // an impatient second tap, once it is on, would switch it off
    if (state === "off") { this._onAt = Date.now(); say("tvStarting"); this._call("input_button", "press", {entity_id: t.on}); }
    else if (state === "on") this._call("input_button", "press", {entity_id: t.off});
    else say("noTv");
  }
  _go(path) {       // only to the system's pages
    if (!PATH.test(path)) return;
    history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}, bubbles: true, composed: true}));
  }
  _listen() {                        // tap: page, details or toggle; a long press on a switch: details
    const root = this.shadowRoot, stop = () => clearTimeout(this._hold); let from = [0, 0];
    root.addEventListener("pointermove", e => { if (Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 12) stop(); });
    root.addEventListener("pointerdown", e => { this._held = false; this._down = Date.now(); from = [e.clientX, e.clientY]; stop(); const b = e.target.closest("[data-switch]"); if (b) this._hold = setTimeout(() => { this._held = true; this._more(b.dataset.switch); }, HOLD_MS); });
    for (const n of ["pointerup", "pointercancel", "pointerleave"]) root.addEventListener(n, stop);
    root.addEventListener("keydown", e => { if (e.repeat && e.key === "Enter") e.preventDefault(); });   // a held key is one press
    root.addEventListener("contextmenu", e => { if (e.target.closest("[data-switch]")) e.preventDefault(); });
    root.addEventListener("click", e => { if (this._held && e.detail) { this._held = false; return; }
      if (e.target.matches(".ask")) { if (!this._early()) this._shut(); return; }   // beside the window
      const b = e.target.closest(".ask button,[data-switch],[data-tv],[data-more],[data-go]"); if (!b) return;
      if (b.closest(".ask")) this._answer(b.dataset); else if (b.dataset.machine) this._machineTap(b.dataset.machine); else if (b.dataset.tv) this._tvTap(this._tv); else if (b.dataset.switch) this._call("homeassistant", "toggle", {entity_id: b.dataset.switch}); else if (b.dataset.go) this._go(b.dataset.go); else this._more(b.dataset.more); });
  }
}
if (!customElements.get("cave-plan-card")) customElements.define("cave-plan-card", CavePlanCard);
