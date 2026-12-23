/* cave-month-card: the month in numbers as one Home Assistant card (concept sections 6 and 10).
   No dependencies and no connection of its own. It asks three services of the system, which change
   nothing, and draws their answers; what it may call is fixed in _ask (tests/tools/test_cards.py).
   Its configuration, which tools/render_dashboard.py makes from the applied files, holds the
   rooms' pages, which parts exist and the language. */
const TEXT = {
  en: {prev: "Month before", next: "Month after", vsMonth: "Month before", vsYear: "Year before", loading: "Loading …",
    weather: "Weather outside", heat: "Heating", rooms: "Rooms", windows: "Windows", devices: "Measured devices", cooling: "Cooling", machines: "Machines",
    mean: "Mean", low: "Lowest", high: "Highest", degree_days: "Degree-days", heatTotal: "Heat demand, all rooms", units: "Units", euros: "Cost",
    hours: "h", chartHeat: "Heat demand (h per day)", chartOutside: "Outside (°C)", unknownDay: "not known", chartHint: "Tap a day for its values.",
    temperature: "Temperature", humidity: "Humidity", mould: "Days with a mould risk", openings: "Openings", openFor: "Open", times: "×",
    contact: "from the window contact", sensor: "from the room sensor or thermostat", mixed: "from different sources", thermostat: "Temperature at the thermostat, not a room sensor.",
    runs: "Runs", kwh: "Energy", allDevices: "All measured devices", notFlat: "Not the whole flat.",
    aDay: "per day", demand: "Heat demand", dayBefore: "Day before", dayAfter: "Day after", busy: "Too many questions at once. Try again in a moment.",
    of: "of", days: "days", knownFor: "known for", noFigure: "not known", noData: "No data for this month.", nothing: "Nothing to show for this month.",
    failed: "These figures could not be read.", retry: "Try again", unreadable: "The statistics could not be read: weather and room values are missing.",
    beforeBook: "Some days are older than the book of days: an outage then cannot be seen.", perDay: "Changes compare the average per counted day.",
    costsPage: "Costs", first: "Compared with", none: "No days yet.",
    est: "estimated", read: "read", billed: "billed", provisional: "provisional", estimated: "estimated", rough: "rough", unverified: "unverified", raw: "raw units",
    why_unknown: "no comparison: not known", why_few_days: "no comparison: fewer than 7 days", why_gaps: "no comparison: too many days missing",
    why_zero: "no comparison with zero", why_basis: "no comparison: raw and rated units", why_base_share: "no comparison: base share missing on one side",
    why_held: "no comparison: hours held back", why_changed: "no comparison: other devices", why_source: "no comparison: other source", why_rooms: "no comparison: other rooms",
    why_incomplete: "no comparison: values missing"},
  de: {prev: "Monat davor", next: "Monat danach", vsMonth: "Vormonat", vsYear: "Vorjahr", loading: "Wird geladen …",
    weather: "Wetter draußen", heat: "Heizen", rooms: "Räume", windows: "Fenster", devices: "Gemessene Geräte", cooling: "Kühlen", machines: "Waschen & Co.",
    mean: "Mittel", low: "Tiefster", high: "Höchster", degree_days: "Gradtage", heatTotal: "Heizbedarf, alle Räume", units: "Einheiten", euros: "Kosten",
    hours: "Std.", chartHeat: "Heizbedarf (Std. pro Tag)", chartOutside: "Außen (°C)", unknownDay: "unbekannt", chartHint: "Tippe auf einen Tag für seine Werte.",
    temperature: "Temperatur", humidity: "Luftfeuchte", mould: "Tage mit Schimmelrisiko", openings: "Geöffnet", openFor: "Offen", times: "×",
    contact: "vom Fensterkontakt", sensor: "vom Raumsensor oder Thermostat", mixed: "aus verschiedenen Quellen", thermostat: "Temperatur am Thermostat, kein Raumsensor.",
    runs: "Läufe", kwh: "Strom", allDevices: "Alle gemessenen Geräte", notFlat: "Nicht die ganze Wohnung.",
    aDay: "pro Tag", demand: "Heizbedarf", dayBefore: "Tag davor", dayAfter: "Tag danach", busy: "Zu viele Anfragen auf einmal. Versuche es gleich nochmal.",
    of: "von", days: "Tagen", knownFor: "bekannt für", noFigure: "unbekannt", noData: "Keine Daten für diesen Monat.", nothing: "Für diesen Monat gibt es nichts zu zeigen.",
    failed: "Diese Zahlen ließen sich nicht lesen.", retry: "Nochmal versuchen", unreadable: "Die Statistik ließ sich nicht lesen: Wetter und Raumwerte fehlen.",
    beforeBook: "Manche Tage sind älter als das Tagebuch: Ein Ausfall ist dort nicht zu erkennen.", perDay: "Veränderungen vergleichen den Schnitt pro gezähltem Tag.",
    costsPage: "Kosten", first: "Verglichen mit", none: "Noch keine Tage.",
    est: "geschätzt", read: "abgelesen", billed: "abgerechnet", provisional: "vorläufig", estimated: "geschätzt", rough: "grob", unverified: "ungeprüft", raw: "rohe Einheiten",
    why_unknown: "kein Vergleich: unbekannt", why_few_days: "kein Vergleich: weniger als 7 Tage", why_gaps: "kein Vergleich: zu viele Tage fehlen",
    why_zero: "kein Vergleich mit null", why_basis: "kein Vergleich: rohe und bewertete Einheiten", why_base_share: "kein Vergleich: Grundkosten fehlen auf einer Seite",
    why_held: "kein Vergleich: Stunden zurückgehalten", why_changed: "kein Vergleich: andere Geräte", why_source: "kein Vergleich: andere Quelle", why_rooms: "kein Vergleich: andere Räume",
    why_incomplete: "kein Vergleich: Werte fehlen"},
};
const PARTS = ["cave_heating", "cave_costs", "cave_laundry"];
const PATH = /^\/cave-heating(\/[a-z0-9_-]+)*$/, MONTH = /^[0-9]{4}-(0[1-9]|1[0-2])$/;
const WAIT_MS = 30000;
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const known = v => typeof v === "number" && Number.isFinite(v);
const localMonth = ago => { const d = new Date(Date.now() - ago * 86400000); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`; };
const step = (month, by) => { const n = Number(month.slice(0, 4)) * 12 + Number(month.slice(5)) - 1 + by; return `${Math.floor(n / 12)}-${String(n % 12 + 1).padStart(2, "0")}`; };
const CSS = `
:host{display:block}
.p{--ink:#f4f1fa;--ink2:#bdb7cf;--heat:#d97a2b;--temp:#3d9fd6;--line:rgba(255,255,255,.1);box-sizing:border-box;padding:12px;min-height:100%;color:var(--ink);
  font-family:var(--ha-font-family-body,Roboto,sans-serif);font-size:14px;line-height:1.35;overflow-wrap:break-word;
  background:radial-gradient(60% 40% at 30% 10%,#2c1d50 0%,transparent 75%),radial-gradient(50% 40% at 100% 0%,#143a5c 0%,transparent 70%),#0d0b1a;container-type:inline-size}
button{font:inherit;color:inherit;background:none;border:0;padding:0;margin:0;cursor:pointer;-webkit-tap-highlight-color:transparent}
button:focus-visible{outline:2px solid #d56bff;outline-offset:2px;border-radius:.6em}button:disabled{opacity:.35;cursor:default}
header{display:grid;gap:8px;margin:0 auto 12px;max-width:1100px}
.nav{display:flex;align-items:center;gap:8px}.nav h1{flex:1;margin:0;text-align:center;font-size:21px;font-weight:600}
.arrow{width:44px;height:44px;flex:none;border-radius:22px;border:1px solid var(--line);background:rgba(255,255,255,.07);font-size:22px}
.span{text-align:center;color:var(--ink2);font-size:13px}
.seg{display:flex;justify-content:center;gap:6px}.seg button{min-height:44px;padding:0 16px;border-radius:22px;border:1px solid var(--line);font-size:13px}
.seg button[aria-pressed=true]{background:rgba(255,255,255,.18);border-color:rgba(255,255,255,.45);font-weight:600}
.seg button[aria-pressed=true]::before{content:"✓ "}
.grid{max-width:1100px;margin:0 auto;column-gap:12px}
.col{display:contents}
section{break-inside:avoid;margin:0 0 12px;min-width:0;padding:14px;border-radius:20px;background:linear-gradient(160deg,rgba(255,255,255,.08),rgba(255,255,255,.02));border:1px solid var(--line)}
h2{margin:0 0 8px;font-size:16px;font-weight:600}h3{margin:12px 0 2px;font-size:14px;font-weight:600}
h3 button{min-height:44px;min-width:44px;text-align:left;font-weight:600;text-decoration:underline;text-underline-offset:3px;text-decoration-color:rgba(255,255,255,.35)}
.f{padding:7px 0;border-top:1px solid var(--line)}.f:first-of-type{border-top:0}
.r{display:flex;justify-content:space-between;align-items:baseline;gap:4px 10px;flex-wrap:wrap}
.r>span:first-child{color:var(--ink2)}.r .v{margin-left:auto;text-align:right;font-variant-numeric:tabular-nums}.v b{font-size:17px;font-weight:600}
.nw{white-space:nowrap}.d{white-space:nowrap;font-weight:600}
.s{color:var(--ink2);font-size:12.5px;text-align:right}.s .d{color:var(--ink);font-size:14px}
.note{color:var(--ink2);font-size:12.5px;margin:6px 0 0}
.chart{display:block;width:100%;max-width:640px;height:auto;margin:6px auto 0}
.chart text{font-size:9px;fill:var(--ink2)}.chart .hit{fill:transparent;cursor:pointer}.chart .pick{fill:rgba(255,255,255,.14)}
.key{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:12.5px;color:var(--ink2)}.key span{display:inline-flex;align-items:center;gap:6px}
.key i{width:14px;height:10px;border-radius:2px;background:var(--heat)}.key .t i{height:3px;background:var(--temp)}
.key .u i{background:repeating-linear-gradient(45deg,rgba(255,255,255,.55) 0 1.5px,transparent 1.5px 4px);border:1px solid rgba(255,255,255,.4);box-sizing:border-box}
.pick-day{display:flex;align-items:center;gap:8px;margin-top:4px}.read{flex:1;min-width:0;text-align:center;font-size:13px}
.link{min-height:44px;padding:0 18px;border-radius:22px;border:1px solid var(--line);background:rgba(255,255,255,.07)}
@container (min-width:720px){.grid{column-count:2}}
`;

class CaveMonthCard extends HTMLElement {
  setConfig(c) {
    if (!c || !Array.isArray(c.rooms)) throw new Error("rooms is missing");
    this._c = c; this._asked = null; this._compare = "before"; this._data = {}; this._first = {}; this._seq = 0;
    if (!this.shadowRoot) {
      this.attachShadow({mode: "open"});
      this.shadowRoot.addEventListener("click", e => this._click(e));
    }
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div class="p"><header></header><div class="grid"></div></div>`;
    if (this._h) this._load();
  }
  getCardSize() { return 20; }
  set hass(h) { const first = !this._h; this._h = h; if (first && this._c) this._load(); else if (this._lang !== this._drawn) this._draw(); }
  get _lang() { return String(this._c?.language || this._h?.locale?.language || "en").startsWith("de") ? "de" : "en"; }
  get _locale() { return this._lang === "de" ? "de-DE" : "en-GB"; }
  _t(key) { return TEXT[this._lang][key] ?? TEXT.en[key] ?? key; }
  _fmt(n, d = 1) { return n.toLocaleString(this._locale, {minimumFractionDigits: d, maximumFractionDigits: d}); }
  connectedCallback() { if (!this._h || !this._left) return; this._left = false; this._load(); }   // fresh at every visit, nothing in between
  disconnectedCallback() { this._left = true; }

  // The one way to a service: the month of the system's own three parts, which changes nothing.
  _ask(domain, month) {
    if (!PARTS.includes(domain)) return Promise.reject(new Error(`not allowed: ${domain}`));
    return this._h.callService(domain, "month", month ? {month} : {}, undefined, false, true);
  }
  _wanted() { return PARTS.filter(part => part === "cave_heating" || (part === "cave_costs" ? this._c.costs : this._c.laundry)); }
  _load() {
    if (!this._h) return;
    const seq = ++this._seq, month = this._asked;
    this._data = {}; this._day = null; this._draw();
    for (const part of this._wanted()) {
      let timer;
      const late = new Promise((_, no) => { timer = setTimeout(() => no(new Error("timeout")), WAIT_MS); });
      Promise.race([Promise.resolve().then(() => this._ask(part, month)), late]).then(
        found => ({ok: found?.response ?? null}),
        error => error?.translation_key === "month_before" ? {none: true} : error?.translation_key === "month_busy" ? {failed: true, busy: true} : {failed: true},
      ).then(result => {
        clearTimeout(timer);
        if (seq !== this._seq) return;              // an answer for a month no longer shown
        const spans = result.ok?.ranges;
        if (result.ok && !(spans?.now && spans.before && spans.year)) result = {failed: true};
        this._data[part] = result;
        if (result.ok && MONTH.test(result.ok.first)) this._first[part] = result.ok.first;
        this._draw();
      });
    }
  }
  get _month() {
    const found = this._wanted().map(part => this._data[part]?.ok?.month).find(Boolean);
    return this._asked ?? (MONTH.test(found) ? found : localMonth(1));
  }
  _click(e) {
    const b = e.target.closest("[data-go],[data-month],[data-compare],[data-day],[data-step],[data-retry]");
    if (!b) return;
    const d = b.dataset;
    if (d.go) return this._go(d.go);
    if (d.retry !== undefined) return this._load();
    if (d.compare) { this._compare = d.compare === "year" ? "year" : "before"; return this._draw(); }
    if (d.month) { if (b.disabled) return; this._asked = step(this._month, Number(d.month)); return this._load(); }
    if (d.day) return this._show(Number(d.day));
    if (d.step) {
      const days = (this._data.cave_heating?.ok?.heat?.days || []).map(x => x.day), at = days.indexOf(this._day), by = Number(d.step);
      this._show(days.at(at < 0 ? (by > 0 ? 0 : -1) : Math.min(days.length - 1, Math.max(0, at + by))));
    }
  }
  _show(day) {      // one day's values under the chart
    const bar = this._data.cave_heating?.ok?.heat?.days?.find(x => x.day === day), out = this.shadowRoot.querySelector(".read");
    if (!bar || !out) return;
    this._day = day;
    for (const r of this.shadowRoot.querySelectorAll(".pick")) r.setAttribute("opacity", Number(r.dataset.pick) === day ? 1 : 0);
    out.textContent = `${new Date(Number(this._month.slice(0, 4)), Number(this._month.slice(5)) - 1, bar.day).toLocaleDateString(this._locale, {day: "numeric", month: "short"})}: ${known(bar.hours) ? `${this._fmt(bar.hours)} ${this._t("hours")}` : this._t("unknownDay")}${known(bar.outdoor) ? `, ${this._fmt(bar.outdoor)} °C` : ""}`;
  }
  _go(path) {       // only to the heating dashboard's own pages
    if (!PATH.test(path)) return;
    history.pushState(null, "", path); window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}, bubbles: true, composed: true}));
  }

  // --- words ---
  _monthName(month, long = true) { return new Date(Number(month.slice(0, 4)), Number(month.slice(5)) - 1, 1).toLocaleDateString(this._locale, {month: long ? "long" : "short", year: "numeric"}); }
  _span(range) {
    if (!range?.first) return this._t("none");
    const date = iso => new Date(Number(iso.slice(0, 4)), Number(iso.slice(5, 7)) - 1, Number(iso.slice(8))).toLocaleDateString(this._locale, {day: "numeric", month: "short", year: "numeric"});
    return range.first === range.last ? date(range.first) : `${date(range.first)} – ${date(range.last)}`;
  }
  _value(v, unit, digits) {
    if (!known(v)) return this._t("noFigure");
    const text = this._fmt(v, digits);
    return unit === "€" ? (this._lang === "de" ? `${text} €` : `€ ${text}`) : unit ? `${text} ${unit}` : text;
  }
  _change(change, unit) {
    const mark = change > 0 ? "▲" : change < 0 ? "▼" : "=";
    return `${mark} ${this._fmt(Math.abs(change), unit === "%" || unit === "pts" ? 0 : 1)} ${unit === "pts" ? (this._lang === "de" ? "Punkte" : "points") : unit}${unit === "%" ? ` ${this._t("aDay")}` : ""}`;
  }
  _missing(side, range) { return known(side.value) && range.days && side.days < range.days ? `${side.days} ${this._t("of")} ${range.days} ${this._t("days")}` : ""; }
  _known(side, count) { return known(side.value) && known(side.known) && count && side.known < count.value ? `${this._t("knownFor")} ${side.known} ${this._t("of")} ${count.value}` : ""; }

  // One figure: its value and change, and under them the compared value, the days and why.
  _figure(label, fig, ranges, {unit = "", digits = 1, change = "%", kind = false, count = null} = {}) {
    if (!fig) return "";
    const now = fig.now, then = fig[this._compare], tag = s => kind && known(s.value) && s.kind ? ` (${this._t(s.kind)}${s.basis === "raw" ? `, ${this._t("raw")}` : ""})` : "";
    const counted = count?.[this._compare], sides = [];
    if (ranges[this._compare].days) {
      const short = [this._missing(then, ranges[this._compare]), this._known(then, counted)].filter(Boolean).join(", ");
      sides.push(`${this._monthName(this._other, false)}: ${this._value(then.value, unit, digits)}${tag(then)}${short ? ` (${short})` : ""}`);
    }
    if (then.why && known(now.value)) sides.push(this._t(`why_${then.why}`));
    const mine = [this._missing(now, ranges.now), this._known(now, count?.now)].filter(Boolean).join(", ");
    const delta = known(then.change) ? `<span class="d">${esc(this._change(then.change, change))}${kind && then.change_kind ? ` <small>(${esc(this._t(then.change_kind))})</small>` : ""}</span>` : "";
    return `<div class="f"><div class="r"><span>${esc(label)}</span><span class="v"><b>${esc(this._value(now.value, unit, digits))}</b>${esc(tag(now))}</span></div>
      ${delta ? `<div class="s">${delta}</div>` : ""}${mine ? `<div class="s">${esc(mine)}</div>` : ""}${sides.length ? `<div class="s">${sides.map(esc).join(" · ")}</div>` : ""}</div>`;
  }
  get _other() { return this._compare === "year" ? step(this._month, -12) : step(this._month, -1); }
  _room(id, name) {
    const page = (this._c.rooms.find(r => r.id === id) || {}).page;
    return page ? `<h3><button data-go="${esc(page)}">${esc(name)} ›</button></h3>` : `<h3>${esc(name)}</h3>`;
  }
  _section(title, inner) { return inner ? `<section><h2>${esc(title)}</h2>${inner}</section>` : ""; }

  // --- the parts ---
  _chart(days, month) {
    const n = new Date(Number(month.slice(0, 4)), Number(month.slice(5)), 0).getDate(), W = 320, L = 26, slot = (W - L) / n;
    const hours = days.map(d => d.hours).filter(known), temps = days.map(d => d.outdoor).filter(known);
    const peak = Math.max(1, Math.ceil(Math.max(0, ...hours))), lo = Math.floor(Math.min(0, ...temps)), hi = Math.ceil(Math.max(lo + 5, ...temps));
    const x = day => L + (day - 1) * slot, y = h => 76 - 66 * h / peak, ty = t => 142 - 40 * (t - lo) / (hi - lo);
    let bars = "", line = "", pen = false, dots = "";
    for (const d of days) {
      const at = x(d.day);
      bars += known(d.hours)
        ? `<rect x="${(at + .8).toFixed(1)}" y="${y(d.hours).toFixed(1)}" width="${(slot - 1.6).toFixed(1)}" height="${Math.max(0, 76 - y(d.hours)).toFixed(1)}" rx="1.5" fill="var(--heat)"/>`
        : `<rect x="${(at + .8).toFixed(1)}" y="10" width="${(slot - 1.6).toFixed(1)}" height="66" fill="url(#unknown)" stroke="rgba(255,255,255,.28)" stroke-width=".5"/>`;
      if (known(d.outdoor)) {
        const p = `${(at + slot / 2).toFixed(1)} ${ty(d.outdoor).toFixed(1)}`;
        line += `${pen ? "L" : "M"}${p}`; pen = true; dots += `<circle cx="${(at + slot / 2).toFixed(1)}" cy="${ty(d.outdoor).toFixed(1)}" r="1.5" fill="var(--temp)"/>`;
      } else pen = false;
    }
    const marks = [1, 8, 15, 22, 29].filter(d => d <= n).map(d => `<text x="${(x(d) + slot / 2).toFixed(1)}" y="156" text-anchor="middle">${d}</text>`).join("");
    const hits = days.map(d => `<rect class="pick" data-pick="${d.day}" x="${x(d.day).toFixed(1)}" y="8" width="${slot.toFixed(1)}" height="136" opacity="0"/>`).join("");
    const taps = days.map(d => `<rect class="hit" data-day="${d.day}" x="${x(d.day).toFixed(1)}" y="0" width="${slot.toFixed(1)}" height="160"/>`).join("");
    return `<svg class="chart" viewBox="0 0 ${W} 160" role="img" aria-label="${esc(this._t("chartHeat"))}, ${esc(this._t("chartOutside"))}">
      <defs><pattern id="unknown" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line y2="4" stroke="rgba(255,255,255,.4)" stroke-width="1.6"/></pattern></defs>
      <path d="M${L} 10H${W}M${L} 76H${W}M${L} 102H${W}M${L} 142H${W}" stroke="rgba(255,255,255,.12)" fill="none"/>
      <text x="${L - 4}" y="13" text-anchor="end">${peak}</text><text x="${L - 4}" y="79" text-anchor="end">0</text>
      <text x="${L - 4}" y="105" text-anchor="end">${hi}°</text><text x="${L - 4}" y="145" text-anchor="end">${lo}°</text>
      ${hits}${bars}<path d="${line}" stroke="var(--temp)" stroke-width="2" fill="none" stroke-linejoin="round"/>${dots}${marks}${taps}</svg>
      <div class="key"><span><i></i>${esc(this._t("chartHeat"))}</span><span class="t"><i></i>${esc(this._t("chartOutside"))}</span><span class="u"><i></i>${esc(this._t("unknownDay"))}</span></div>
      <div class="pick-day"><button class="arrow" data-step="-1" aria-label="${esc(this._t("dayBefore"))}">‹</button><div class="read" role="status"><small>${esc(this._t("chartHint"))}</small></div><button class="arrow" data-step="1" aria-label="${esc(this._t("dayAfter"))}">›</button></div>`;
  }
  _weather(a) {
    const w = a.weather, r = a.ranges, t = {unit: "°C", change: "°C"};
    return w ? this._section(this._t("weather"), this._figure(this._t("mean"), w.mean, r, t) + this._figure(this._t("low"), w.low, r, t) + this._figure(this._t("high"), w.high, r, t) + this._figure(this._t("degree_days"), w.degree_days, r, {digits: 0})) : "";
  }
  _heating(a, costs) {
    const h = a?.heat, c = costs?.heating;
    let out = "";
    if (h) {
      out += this._figure(this._t("heatTotal"), h.total, a.ranges, {unit: this._t("hours")});
      if (h.days.length) out += this._chart(h.days, a.month);
      out += h.rooms.map(room => this._room(room.id, room.name) + this._figure(this._t("demand"), room, a.ranges, {unit: this._t("hours")})).join("");
    }
    if (c) out += `<h3>${esc(this._t("units"))} · ${esc(this._t("euros"))}</h3>` + this._figure(this._t("units"), c.units, costs.ranges, {kind: true, digits: 2}) + this._figure(this._t("euros"), c.euros, costs.ranges, {unit: "€", digits: 2, kind: true});
    return this._section(this._t("heat"), out);
  }
  _climate(a) {
    return this._section(this._t("rooms"), a.climate.map(room => {
      const r = a.ranges, t = room.temperature, h = room.humidity;
      let out = "";
      if (t) out += this._figure(this._t("temperature"), t.mean, r, {unit: "°C", change: "°C"}) + this._range(t, "°C", 1);
      if (h) out += this._figure(this._t("humidity"), h.mean, r, {unit: "%", digits: 0, change: "pts"}) + this._range(h, "%", 0);
      if (room.mould) out += this._figure(this._t("mould"), room.mould, r, {digits: 0});
      if (t && room.thermostat) out += `<p class="note">${esc(this._t("thermostat"))}</p>`;
      return this._room(room.id, room.name) + (out || `<p class="note">${esc(this._t("noFigure"))}</p>`);
    }).join(""));
  }
  _range(levels, unit, digits) {
    const say = side => known(levels.low[side].value) ? `${this._fmt(levels.low[side].value, digits)} … ${this._value(levels.high[side].value, unit, digits)}` : "";
    const now = say("now"), then = say(this._compare);
    return now || then ? `<div class="s">${esc(this._t("low"))} … ${esc(this._t("high"))}: <span class="nw">${esc(now || this._t("noFigure"))}</span></div>${then ? `<div class="s">${esc(this._monthName(this._other, false))}: <span class="nw">${esc(then)}</span></div>` : ""}` : "";
  }
  _openings(a) {
    return this._section(this._t("windows"), a.windows.map(line => `<h3>${esc(line.names.join(", "))}</h3>`
      + this._figure(this._t("openings"), line.openings, a.ranges, {unit: this._t("times"), digits: 0})
      + this._figure(this._t("openFor"), line.open_hours, a.ranges, {unit: this._t("hours")})
      + (line.source ? `<p class="note">${esc(this._t(line.source))}</p>` : "")).join(""));
  }
  _energy(entry, ranges) {
    return this._figure(this._t("kwh"), entry.kwh, ranges, {unit: "kWh", digits: 2, kind: true}) + this._figure(this._t("euros"), entry.euros, ranges, {unit: "€", digits: 2, kind: true});
  }
  _devices(a) {
    let out = a.devices.map(d => `<h3>${esc(d.name)}</h3>${this._energy(d, a.ranges)}`).join("");
    if (a.devices.length > 1 && a.devices_total) out += `<h3>${esc(this._t("allDevices"))}</h3>${this._energy(a.devices_total, a.ranges)}`;
    if (out) out += `<p class="note">${esc(this._t("notFlat"))}</p>`;
    return this._section(this._t("devices"), out) + (a.cooling ? this._section(this._t("cooling"), this._energy(a.cooling, a.ranges)) : "");
  }
  _machines(a) {
    return this._section(this._t("machines"), a.machines.map(m => `<h3>${esc(m.name)}</h3>`
      + this._figure(this._t("runs"), m.runs, a.ranges, {digits: 0})
      + this._figure(this._t("kwh"), m.kwh, a.ranges, {unit: "kWh", digits: 2, count: m.runs})
      + this._figure(this._t("euros"), m.euros, a.ranges, {unit: "€", digits: 2, count: m.runs})).join(""));
  }

  // What stands in a part's place while it has no answer to draw.
  _state(part, title) {
    const d = this._data[part];
    if (!d) return `<section><h2>${esc(title)}</h2><p class="note">${esc(this._t("loading"))}</p></section>`;
    if (d.none) return `<section><h2>${esc(title)}</h2><p class="note">${esc(this._t("noData"))}</p></section>`;
    if (d.failed) return `<section><h2>${esc(title)}</h2><p class="note">${esc(this._t(d.busy ? "busy" : "failed"))}</p><button class="link" data-retry>${esc(this._t("retry"))}</button></section>`;
    return "";
  }
  _header(answers) {
    const month = this._month, ranges = answers[0]?.ranges;
    const firsts = this._wanted().map(part => this._first[part]).filter(Boolean).sort();
    const yearly = answers.some(a => a.ranges.year.days && this._hasYear(a));
    if (!yearly) this._compare = "before";
    const seg = yearly ? `<div class="seg">${["before", "year"].map(k => `<button data-compare="${k}" aria-pressed="${this._compare === k}">${esc(this._t(k === "year" ? "vsYear" : "vsMonth"))}</button>`).join("")}</div>` : "";
    return `<div class="nav"><button class="arrow" data-month="-1" aria-label="${esc(this._t("prev"))}" ${firsts.length && month <= firsts[0] ? "disabled" : ""}>‹</button>
      <h1>${esc(this._monthName(month))}</h1><button class="arrow" data-month="1" aria-label="${esc(this._t("next"))}" ${month >= localMonth(0) ? "disabled" : ""}>›</button></div>
      ${ranges ? `<div class="span">${esc(this._span(ranges.now))}<br>${esc(this._t("first"))}: ${esc(this._span(ranges[this._compare]))}</div>` : ""}${seg}`;
  }
  // Whether any figure of an answer has a value a year before.
  _hasYear(node) {
    if (Array.isArray(node)) return node.some(x => this._hasYear(x));
    if (!node || typeof node !== "object") return false;
    if (node.year && "value" in node.year) return known(node.year.value);
    return [node.weather, node.heat, node.total, node.rooms, node.climate, node.windows, node.temperature, node.humidity, node.mean, node.mould, node.openings,
      node.heating, node.units, node.euros, node.kwh, node.runs, node.devices, node.devices_total, node.cooling, node.machines].some(x => this._hasYear(x));
  }
  _draw() {
    if (!this.shadowRoot || !this._c || !this._h) return;
    this._drawn = this._lang;
    const heating = this._data.cave_heating?.ok, costs = this._c.costs ? this._data.cave_costs?.ok : null, laundry = this._c.laundry ? this._data.cave_laundry?.ok : null;
    const answers = [heating, costs, laundry].filter(Boolean);
    this._put(this.shadowRoot.querySelector("header"), this._header(answers));
    let out = "";
    try {
      const left = [], right = [];
      left.push(this._state("cave_heating", this._t("heat")));
      if (heating) left.push(this._weather(heating));
      left.push(this._heating(heating, costs));
      if (this._c.costs) right.push(this._state("cave_costs", this._t("devices")));
      if (heating) right.push(this._climate(heating), this._openings(heating));
      if (costs) right.push(this._devices(costs));
      if (this._c.laundry) right.push(this._state("cave_laundry", this._t("machines")));
      if (laundry) right.push(this._machines(laundry));
      const notes = [...(costs?.notes || []), ...(heating?.unreadable ? [this._t("unreadable")] : []), ...(heating?.before_book ? [this._t("beforeBook")] : []), ...(answers.length ? [this._t("perDay")] : [])];
      const foot = `${this._c.costs ? `<button class="link" data-go="${esc(this._c.costs_page)}">${esc(this._t("costsPage"))} ›</button>` : ""}${notes.map(n => `<p class="note">${esc(n)}</p>`).join("")}`;
      const body = [...left, ...right].join("");
      if (!body && answers.length) right.push(`<section><p class="note">${esc(this._t("nothing"))}</p></section>`);
      right.push(foot ? `<section>${foot}</section>` : "");
      out = `<div class="col">${left.join("")}</div><div class="col">${right.join("")}</div>`;
    } catch (e) {       // an answer of another shape must not leave half a page
      console.warn("cave-month-card", e);
      out = `<section><p class="note">${esc(this._t("failed"))}</p></section>`;
    }
    this._put(this.shadowRoot.querySelector(".grid"), out);
    if (this._day) this._show(this._day);
  }
  _put(el, html) { el.innerHTML = html; }
}
if (!customElements.get("cave-month-card")) customElements.define("cave-month-card", CaveMonthCard);
