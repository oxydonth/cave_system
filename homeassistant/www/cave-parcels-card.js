/* cave-parcels-card: what is in a parcel or who sent it, under the list on the page "Parcels"
   (concept section 19.3, P11). No dependencies and no connection of its own. It calls one action,
   cave_parcels.details, which answers only to a named person; what it may call is fixed in _ask
   (tests/tools/test_cards.py). For everybody else, and after an error, it takes no room and says
   nothing. The answer is kept nowhere but on the page and is dropped when the page is left. The
   texts were written by whoever wrote a message: they are only ever written through esc. */
const TEXT = {
  en: {title: "What is in them", maybe: "maybe:", and: "and", one_more: "more", more: "more", today: "today", tomorrow: "tomorrow", by: "by",
    ready_for_pickup: "ready for pickup", not_delivered: "could not be delivered", delivered: "delivered", overdue: "overdue",
    dhl: "DHL", hermes: "Hermes", dpd: "DPD", ups: "UPS", amazon: "Amazon"},
  de: {title: "Was drin ist", maybe: "vielleicht:", and: "und", one_more: "weiterer", more: "weitere", today: "heute", tomorrow: "morgen", by: "bis",
    ready_for_pickup: "abholbereit", not_delivered: "nicht zugestellt", delivered: "zugestellt", overdue: "überfällig",
    dhl: "DHL", hermes: "Hermes", dpd: "DPD", ups: "UPS", amazon: "Amazon"},
};
const ENTITY = "sensor.cave_parcels";
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const CSS = `
:host{display:block}:host([hidden]){display:none}
ha-card{display:block;padding:12px 16px;overflow-wrap:anywhere}
h2{margin:0 0 4px;font-size:16px;font-weight:600}
ul{list-style:none;margin:0;padding:0}
li{padding:8px 0;border-top:1px solid var(--divider-color,rgba(127,127,127,.3))}li:first-child{border-top:0}
.what{font-weight:600}.how{color:var(--secondary-text-color);font-size:.9em}
`;

class CaveParcelsCard extends HTMLElement {
  setConfig(c) {
    this._c = c; this._seq = 0; this._seen = null;
    // Stay on the page while hidden, or nothing would ever show it again.
    this.connectedWhileHidden = true; this.hidden = true;
    if (!this.shadowRoot) this.attachShadow({mode: "open"});
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div></div>`;
  }
  getCardSize() { return 2; }
  set hass(h) { this._h = h; this._check(); }
  get _lang() { return String(this._c?.language || this._h?.locale?.language || "en").startsWith("de") ? "de" : "en"; }
  _t(key) { return TEXT[this._lang][key] ?? TEXT.en[key] ?? key; }
  connectedCallback() { this._check(); }   // fresh at every visit
  disconnectedCallback() { this._seq++; this._seen = null; this._show(""); }

  // The one way to an action: what is in the parcels, which changes nothing and takes no field.
  _ask() {
    return this._h.callService("cave_parcels", "details", {}, undefined, false, true);
  }
  _check() {
    if (!this._h || !this.isConnected) return;
    const state = this._h.states[ENTITY] ?? "none";   // a new object after every change
    if (state === this._seen) return;
    this._seen = state;
    const seq = ++this._seq;
    Promise.resolve().then(() => this._ask()).then(found => found?.response, () => null).then(answer => {
      if (seq !== this._seq) return;   // the page was left, or a newer question is out
      let html = "";
      try {
        if (answer?.allowed === true) html = answer.parcels.map(p => this._line(p)).join("");
      } catch {       // an answer of another shape shows nothing, and is written nowhere
        html = "";
      }
      this._show(html && `<ha-card><h2>${esc(this._t("title"))}</h2><ul>${html}</ul></ha-card>`);
    });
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
    if (p.overdue) return this._t("overdue");
    const day = p.day_latest || p.day;
    if (!DAY.test(day)) return "";
    return p.day_latest ? `${this._t("by")} ${this._day(day)}` : this._day(day);
  }
  _line(p) {
    let what = p.sender;
    if (p.item) {
      const count = p.pieces > 1 ? `${p.pieces} × ` : "";
      what = `${count}${p.item}${p.more > 0 ? ` ${this._t("and")} ${p.more} ${this._t(p.more === 1 ? "one_more" : "more")}` : ""}`;
    }
    if (!what) return "";
    const how = [this._t(p.carrier), this._when(p)].filter(Boolean).join(" · ");
    const maybe = p.item && p.maybe ? `${this._t("maybe")} ` : "";
    return `<li><div class="what">${esc(maybe)}<bdi>${esc(what)}</bdi></div><div class="how">${esc(how)}</div></li>`;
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
