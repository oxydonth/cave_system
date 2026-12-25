/* cave-parcels-card: the parcels with what is in them or who sent them, each with a button "Got
   it", under the list on the page "Parcels" (concept section 19.3, P11 and P12). No dependencies
   and no connection of its own. It calls two actions, which answer only to a named person:
   cave_parcels.details, and cave_parcels.done after two taps on a parcel's button. What it may
   call and how it takes a tap are fixed forms (tests/tools/test_cards.py). For
   everybody else, and after an error in asking, it takes no room and says nothing. The answer is
   kept nowhere but on the page and is dropped when the page is left. The texts were written by
   whoever wrote a message: they are only ever written through esc. */
const TEXT = {
  en: {title: "Details", got: "Got it", sure: "Really? Tap again", failed: "That did not work. Try again.", maybe: "maybe:", and: "and", one_more: "more", more: "more", today: "today", tomorrow: "tomorrow", by: "by",
    ready_for_pickup: "ready for pickup", not_delivered: "could not be delivered", delivered: "delivered", overdue: "overdue", out_for_delivery: "out for delivery", expected: "expected", clock: "",
    dhl: "DHL", hermes: "Hermes", dpd: "DPD", ups: "UPS", amazon: "Amazon"},
  de: {title: "Details", got: "Hab ich", sure: "Wirklich? Noch mal tippen", failed: "Das hat nicht geklappt. Bitte noch einmal.", maybe: "vielleicht:", and: "und", one_more: "weiterer", more: "weitere", today: "heute", tomorrow: "morgen", by: "bis",
    ready_for_pickup: "abholbereit", not_delivered: "nicht zugestellt", delivered: "zugestellt", overdue: "überfällig", out_for_delivery: "in Zustellung", expected: "erwartet", clock: " Uhr",
    dhl: "DHL", hermes: "Hermes", dpd: "DPD", ups: "UPS", amazon: "Amazon"},
};
const ENTITY = "sensor.cave_parcels";
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const CLOCK = /^\d{2}:\d{2}$/;
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const CSS = `
:host{display:block}:host([hidden]){display:none}
ha-card{display:block;padding:12px 16px;overflow-wrap:anywhere}
h2{margin:0 0 4px;font-size:16px;font-weight:600}
ul{list-style:none;margin:0;padding:0}
li{padding:8px 0;border-top:1px solid var(--divider-color,rgba(127,127,127,.3))}li:first-child{border-top:0}
.what{font-weight:600}.how{color:var(--secondary-text-color);font-size:.9em}
button{display:block;margin-top:6px;min-height:44px;min-width:44px;padding:0 16px;font:inherit;cursor:pointer;color:var(--primary-color);background:none;border:1px solid;border-radius:8px}
button[aria-disabled=true]{opacity:.5}
.failed{color:var(--error-color,#db4437)}
`;

class CaveParcelsCard extends HTMLElement {
  setConfig(c) {
    this._c = c; this._seq = 0; this._seen = null; this._forget();
    // Stay on the page while hidden, or nothing would ever show it again.
    this.connectedWhileHidden = true; this.hidden = true;
    if (!this.shadowRoot) { this.attachShadow({mode: "open"}); this._listen(); }
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div></div>`;
  }
  getCardSize() { return 2; }
  set hass(h) { this._h = h; this._check(); }
  get _lang() { return String(this._c?.language || this._h?.locale?.language || "en").startsWith("de") ? "de" : "en"; }
  _t(key) { return TEXT[this._lang][key] ?? TEXT.en[key] ?? key; }
  connectedCallback() { this._check(); }   // fresh at every visit
  disconnectedCallback() { this._seq++; this._seen = null; this._forget(); this._show(""); }
  _forget() {
    clearTimeout(this._timer);
    this._answer = this._armed = this._failed = null; this._sent = new Set();
  }

  // The one way to an action: what is in the parcels, which changes nothing and takes no field.
  _ask() {
    return this._h.callService("cave_parcels", "details", {}, undefined, false, true);
  }
  // The one way to change something: a parcel the person has, by its id, after two taps.
  _done(parcel) {
    return this._h.callService("cave_parcels", "done", {parcel}, undefined, false);
  }
  // How a tap is taken, fixed as a whole: the buttons' listener, the one timer, by which a first
  // tap expires, and the second tap. Neither a held key nor a double tap counts as the second.
  _listen() {
    this.shadowRoot.addEventListener("keydown", e => { if (e.repeat && e.key === "Enter") e.preventDefault(); });
    this.shadowRoot.addEventListener("click", e => this._tap(e.target.closest("button")?.dataset.id));
  }
  _wait() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._disarm(), 5000);
  }
  _disarm() { this._armed = null; this._draw(); }
  _tap(id) {
    if (!id || this._sent.has(id)) return;
    this._failed = null;
    if (this._armed !== id) { this._armed = id; this._at = performance.now(); this._wait(); this._draw(); return; }
    if (performance.now() - this._at < 400) return;
    clearTimeout(this._timer);
    this._sent.add(id);
    this._disarm();
    Promise.resolve().then(() => this._done(id)).catch(() => {
      this._sent.delete(id);
      this._failed = id;
      this._draw();
    });
  }
  _check() {
    if (!this._h || !this.isConnected) return;
    const state = this._h.states[ENTITY] ?? "none";   // a new object after every change
    if (state === this._seen) return;
    this._seen = state;
    const seq = ++this._seq;
    Promise.resolve().then(() => this._ask()).then(found => found?.response, () => null).then(answer => {
      if (seq !== this._seq) return;   // the page was left, or a newer question is out
      this._answer = answer;
      this._draw();
    });
  }
  _draw() {
    let html = "";
    try {
      if (this._answer?.allowed === true) html = this._answer.parcels.map(p => this._line(p)).join("");
    } catch {       // an answer of another shape shows nothing, and is written nowhere
      html = "";
    }
    const focused = this.shadowRoot.activeElement?.dataset.id;
    this._show(html && `<ha-card><h2>${esc(this._t("title"))}</h2><ul>${html}</ul></ha-card>`);
    if (focused) this.shadowRoot.querySelectorAll("button").forEach(b => { if (b.dataset.id === focused) b.focus(); });
  }
  _day(day) {
    if (day === iso(new Date())) return this._t("today");
    const next = new Date();
    next.setDate(next.getDate() + 1);
    if (day === iso(next)) return this._t("tomorrow");
    const d = new Date(`${day}T12:00:00`);
    const name = d.toLocaleDateString(this._lang === "de" ? "de-DE" : "en-GB", {weekday: "short"});
    return `${name} ${day.slice(8)}.${day.slice(5, 7)}.`;
  }
  _when(p) {
    if (p.status === "ready_for_pickup" || p.status === "not_delivered" || p.status === "delivered") return this._t(p.status);
    // As the list above says it: two parcels of one carrier are told apart by it.
    const day = p.day_latest || p.day, dated = DAY.test(day);
    if (p.overdue) return this._t("overdue") + (dated ? `, ${this._t("expected")} ${this._day(day)}` : "");
    const out = p.status === "out_for_delivery" ? this._t(p.status) : "";
    if (!dated) return out;
    let hours = "";
    if (CLOCK.test(p.until)) hours = (CLOCK.test(p.from) ? ` ${p.from}–${p.until}` : ` ${this._t("by")} ${p.until}`) + this._t("clock");
    return [(p.day_latest ? `${this._t("by")} ` : "") + this._day(day) + hours, out].filter(Boolean).join(" · ");
  }
  _line(p) {
    let what = p.sender;
    if (p.item) {
      const count = p.pieces > 1 ? `${p.pieces} × ` : "";
      what = `${count}${p.item}${p.more > 0 ? ` ${this._t("and")} ${p.more} ${this._t(p.more === 1 ? "one_more" : "more")}` : ""}`;
    }
    const how = [what && this._t(p.carrier), this._when(p)].filter(Boolean).join(" · ");
    what ||= this._t(p.carrier);
    const maybe = p.item && p.maybe ? `${this._t("maybe")} ` : "";
    return `<li><div class="what">${esc(maybe)}<bdi>${esc(what)}</bdi></div><div class="how">${esc(how)}</div>${this._button(p, [maybe + what, how].filter(Boolean).join(", "))}</li>`;
  }
  _button(p, name) {
    if (!p.id || p.status === "delivered") return "";
    const text = this._t(this._armed === p.id ? "sure" : "got");
    const busy = this._sent.has(p.id) ? ' aria-disabled="true"' : "";
    const failed = this._failed === p.id ? `<div class="failed" role="alert">${esc(this._t("failed"))}</div>` : "";
    return `${failed}<button type="button" data-id="${esc(p.id)}" aria-label="${esc(`${text}: ${name}`)}"${busy}>${esc(text)}</button>`;
  }
  _show(html) {
    if (!this.shadowRoot) return;
    this._put(this.shadowRoot.querySelector("div"), html);
    if (this.hidden === !html) return;
    this.hidden = !html;
    this.dispatchEvent(new CustomEvent("card-visibility-changed", {bubbles: true, composed: true}));
  }
  _put(el, html) { el.innerHTML = html; }
}
if (!customElements.get("cave-parcels-card")) customElements.define("cave-parcels-card", CaveParcelsCard);
