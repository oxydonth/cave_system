/* cave-tv-card: the TV's part of the wall card and of the neon card (concept section 23), in a file
   of its own. The wall card puts the element among its buttons and gives it hass and its own
   configuration. Without this file, or if it fails, the wall card is drawn without the TV. What it
   may call, and on which entities, is fixed in _may (tests/tools/test_cards.py). */
{   // a block of its own: the names here are not the other cards'
  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const cut = v => { const fold = s => s.replace(/[\p{Z}\t-\r\x1c-\x1f\x85]+/gu, " ").trim(), a = [...fold(fold(String(v)).replace(/\p{C}/gu, "").replace(/(\p{M}{2})\p{M}+/gu, "$1"))]; return a.length > 80 ? a.slice(0, 79).join("").trimEnd() + "…" : a.join(""); };   // as shown.py

  let onAt = 0;   // the last "Switch on", not on the element: a redrawn row makes a new one
  class CaveTvCard extends HTMLElement {
    connectedCallback() { this.style.display = "contents"; this.addEventListener("click", this); }
    _st(e) { return e && this._h ? this._h.states[e] : undefined; }
    _put(el, html) { if (el._sig !== html) { el._sig = html; el.innerHTML = html; } }

    show(h, c) {
      this._h = h; const t = c.tv;
      if (!t || !/^media_player\.[a-z0-9_]+$/.test(t.entity) || t.off !== "input_button.cave_tv_off") return;
      if (t.on !== undefined && t.on !== "input_button.cave_tv_on") return;
      const may = {"media_player.volume_down": [t.entity], "media_player.media_play": [t.entity], "media_player.media_pause": [t.entity], "media_player.volume_up": [t.entity], "input_button.press": t.on ? [t.off, t.on] : [t.off]};
      this._may = may; this._tv = t;
      const lang = /^de/.test(c.language || this._h?.locale?.language) ? "de" : "en", words = new Map(c.words || []);
      this._t = key => words.get(`${lang}.${key}`) ?? words.get(`en.${key}`) ?? key;
      const s = this._st(t.entity), state = s?.state, cast = this._st(t.cast), playing = ["playing", "paused", "buffering"].includes(cast?.state) ? cast.attributes : {}, title = cut(playing.media_title || "");
      const app = t.apps.find(a => a[0] === s?.attributes.app_id);
      const said = state !== "on" ? this._t("tvOff") : title ? [title, cut(playing.app_name || "")].filter(Boolean).join(" · ") : app ? app[1] : this._t("tvOn");
      const lost = state === "on" || state === "off" ? "" : `<br>${esc(this._t("tvLost"))}`;
      const out = [`<div class="lines tvline" style="grid-column:1/-1"><b>${esc(t.name)}</b> · ${esc(said)}${lost}</div>`];
      const key = (span, k, icon, label) => out.push(`<button class="act glass tvkey" style="grid-column:span ${span};justify-content:center;padding:0" data-k="${k}" aria-label="${esc(this._t(label))}"><i><ha-icon icon="${icon}"></ha-icon></i></button>`);
      if (state === "on") {
        const loud = t.receiver !== true, wide = loud ? 1 : 2;   // behind a receiver the volume keys would do nothing
        if (loud) key(1, "volume_down", "mdi:volume-minus", "tvDown");
        key(wide, "media_play", "mdi:play", "tvPlay"); key(wide, "media_pause", "mdi:pause", "tvPause");
        if (loud) key(1, "volume_up", "mdi:volume-plus", "tvUp");
        key(2, "off", "mdi:power", "tvStop");
      }
      if (state === "off" && t.on) key(6, "on", "mdi:power", "tvStart");   // only while it is off (F16)
      this._put(this, out.join(""));
    }

    handleEvent(e) {
      const b = e.target.closest("button"), t = this._tv; if (!b || !t) return;
      const k = b.dataset.k;
      if (k === "off" && Date.now() - onAt < 5000) return this._say(this._t("tvStarting"));   // a second tap just after "Switch on"
      if (k === "off") return this._call("input_button", "press", {entity_id: t.off});
      if (k === "on") { onAt = Date.now(); this._say(this._t("tvStarting")); return this._call("input_button", "press", {entity_id: t.on}); }
      if (k === "volume_down") return this._call("media_player", "volume_down", {entity_id: t.entity});
      if (k === "media_play") return this._call("media_player", "media_play", {entity_id: t.entity});
      if (k === "media_pause") return this._call("media_player", "media_pause", {entity_id: t.entity});
      if (k === "volume_up") return this._call("media_player", "volume_up", {entity_id: t.entity});
    }

    _say(message) { this.dispatchEvent(new CustomEvent("hass-notification", {bubbles: true, composed: true, detail: {message}})); }
    // The one way to a service.
    _call(domain, service, data) {
      if (!this._may[`${domain}.${service}`]?.includes(data.entity_id)) return Promise.reject(new Error(`not allowed: ${domain}.${service}`));
      return this._h.callService(domain, service, data).catch(e => { if (data.entity_id === this._tv?.on) onAt = 0; this._say(`${this._t("tvFailed")}: ${e.message || e}`); });
    }
  }
  if (!customElements.get("cave-tv-card")) customElements.define("cave-tv-card", CaveTvCard);
}
