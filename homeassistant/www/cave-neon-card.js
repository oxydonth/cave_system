/* cave-neon-card: the wall card as a neon terminal (concept section 6): a glowing monitor, tabs,
   an address bar, the rooms as a file list and the chosen room as a record. It draws; what may be
   switched, and every call, stays the wall card's own. Its font is Rajdhani, under the SIL Open
   Font License (fonts/OFL.txt): the Latin subsets of Google Fonts ofl/rajdhani, version 1.201, made with
   pyftsubset --flavor=woff2 --unicodes=U+0020-007E,U+00A0-017F,U+2013-2014,U+2018-201E,U+2020-2022,U+2026,U+2212 */
const WORDS = {
  en: {rooms: "Rooms", plan: "Plan", service: "Maintenance", room: "Room", state: "Status", humidity: "Humidity", span: "Last 24 h", schedule: "Schedule", watch: "Display only", path: "rooms"},
  de: {rooms: "Räume", plan: "Plan", service: "Wartung", room: "Raum", state: "Status", humidity: "Luftfeuchte", span: "Letzte 24 Std.", schedule: "Zeitplan", watch: "Nur Anzeige", path: "räume"},
};
const NEON = `
.w,.w.full{--ink:#cfeee8;--ink2:#6fb9b6;--tl:#58dcd9;--tl2:rgba(88,220,217,.42);--tl3:rgba(88,220,217,.1);--red:#ff5647;--cream:#f3e3b6;--dark:#031514;
  --warm:var(--red);--cool:var(--tl);--sel:var(--tl);--ch:1.5em;
  font-family:Rajdhani,var(--ha-font-family-body,Roboto),sans-serif;font-weight:500;letter-spacing:.02em;display:grid;grid-template-rows:auto 1fr;grid-template-columns:minmax(0,1fr);gap:0;padding:1.5em 1.9em 1.6em;
  background:radial-gradient(70% 50% at 0% 0%,rgba(110,20,28,.55),transparent 70%),radial-gradient(60% 50% at 100% 100%,rgba(110,20,28,.45),transparent 70%),#0b0506}
/* the monitor: a glowing edge with cut corners, and the glass in it */
.edge,.glassy{position:absolute;pointer-events:none;clip-path:polygon(var(--ch) 0,calc(100% - var(--ch)) 0,100% var(--ch),100% calc(100% - var(--ch)),calc(100% - var(--ch)) 100%,var(--ch) 100%,0 calc(100% - var(--ch)),0 var(--ch))}
.w{position:relative}
.halo,.edge,.glassy{grid-area:1/1/3/2}
.halo{position:absolute;inset:-.9em -1.3em -1em;pointer-events:none;border-radius:1.6em;box-shadow:0 0 1.6em .3em rgba(255,72,56,.55),inset 0 0 2.6em rgba(255,72,56,.35)}
.edge{inset:-.95em -1.35em -1.05em;background:linear-gradient(180deg,#ff3f55,#ff7a4a 45%,#ff5636)}
.glassy{inset:-.72em -1.12em -.82em;background:repeating-linear-gradient(0deg,rgba(0,0,0,.26) 0 1px,transparent 1px 3px),
  radial-gradient(75% 80% at 50% 48%,#072523 0%,#041513 55%,#020a0a 100%)}
.tabs,.win{position:relative}
.tabs{display:flex;align-items:flex-end;gap:.2em;padding:0 .9em}
.tab{display:flex;align-items:center;gap:.7em;height:3.5em;padding:0 1em 0 .8em;border:1px solid transparent;border-bottom:0;color:var(--ink2);font-size:1.02em;font-weight:600}
.tab .br{position:relative;width:2.1em;height:2.1em;display:grid;place-items:center;color:var(--tl);background:
  linear-gradient(var(--tl),var(--tl)) 0 0/.45em 1px,linear-gradient(var(--tl),var(--tl)) 0 0/1px .45em,linear-gradient(var(--tl),var(--tl)) 100% 0/.45em 1px,linear-gradient(var(--tl),var(--tl)) 100% 0/1px .45em,
  linear-gradient(var(--tl),var(--tl)) 0 100%/.45em 1px,linear-gradient(var(--tl),var(--tl)) 0 100%/1px .45em,linear-gradient(var(--tl),var(--tl)) 100% 100%/.45em 1px,linear-gradient(var(--tl),var(--tl)) 100% 100%/1px .45em;background-repeat:no-repeat}
.tab .br ha-icon{--mdc-icon-size:1.35em}
.tab .lb{min-width:6.6em;padding:.34em .7em;border:1px solid var(--tl2);background:linear-gradient(90deg,var(--tl3),transparent)}
.tab.now{border-color:var(--tl);color:var(--ink);background:#04100f;margin-bottom:-1px;z-index:1}.tab.now .lb{background:linear-gradient(90deg,rgba(88,220,217,.32),rgba(88,220,217,.08));border-color:var(--tl)}
.chip{max-width:100%;white-space:normal;text-align:left}
.stat{min-width:0;flex:1;margin-left:auto;display:flex;flex-wrap:wrap;justify-content:flex-end;gap:0 1.15em;align-self:center}
.chips,.chips.r{gap:0 1.15em}
.chip{height:auto;min-height:2.1em;padding:0;border:0;border-radius:0;box-shadow:none;background:none;font-size:.98em;font-weight:600;color:var(--ink)}
.chip ha-icon,.chip.wx ha-icon,.chip.on ha-icon{color:var(--tl)}.chip.pk,.chip.bins{min-height:44px}.chip.off,.chip.off ha-icon{color:var(--ink2)}
.chip.run,.chip.run ha-icon{color:var(--cream);animation:none}.chip.warn,.chip.warn ha-icon{background:none;color:#ffc53d}
/* the window */
.win{display:grid;grid-template-columns:22.5em minmax(0,1fr);grid-template-rows:auto 1fr auto auto;border:1px solid var(--tl);background:rgba(3,14,14,.72)}
.bar{grid-column:1/3;display:grid;grid-template-columns:22.5em minmax(0,1fr) auto;align-items:center;height:2.7em;border-bottom:1px solid var(--tl);background:rgba(88,220,217,.07)}
.brand{display:flex;align-items:center;gap:.5em;height:100%;padding:0 .9em;font-size:1.35em;font-weight:700;letter-spacing:.2em;color:var(--ink);border-right:1px solid var(--tl);box-sizing:border-box}.brand ha-icon{--mdc-icon-size:1.1em;color:var(--tl)}
.addr{margin:0 .7em;padding:.22em .9em;background:linear-gradient(90deg,rgba(88,220,217,.26),rgba(88,220,217,.05));color:var(--ink);font-weight:600;font-size:.98em;text-transform:uppercase;letter-spacing:.05em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.clock{padding:0 1em;font-size:1.35em;font-weight:700;color:var(--tl);white-space:nowrap}.clock small{font-size:.68em;font-weight:600;margin-left:.8em;color:var(--ink2);text-transform:uppercase}
.list{grid-row:2/5;display:grid;grid-auto-rows:minmax(44px,1fr);gap:.32em;padding:.7em .6em;border-right:1px solid var(--tl2)}
.list .room{width:auto;min-height:44px;max-height:6em;display:grid;grid-template-columns:auto minmax(0,1fr) 3.4em 4.3em;align-items:center;gap:.7em;padding:0 .7em;border:1px solid transparent;border-bottom-color:var(--tl2);border-radius:0;box-shadow:none;background:none;transition:none;overflow:hidden}
.room .ic{width:1.9em;height:2.2em;border:0;border-radius:0;background:var(--tl);color:var(--dark);clip-path:polygon(0 0,70% 0,100% 24%,100% 100%,0 100%)}.room .ic ha-icon{--mdc-icon-size:1.25em}
.room .nm b{font-size:1.04em;font-weight:600;text-transform:uppercase;letter-spacing:.05em;line-height:1.15}.room .nm span{font-size:.86em;color:var(--ink2);overflow:hidden;text-overflow:ellipsis;display:block;white-space:normal;line-height:1.15}
.room svg{position:static;width:100%;height:1.9em}.room svg path:first-child{fill:var(--tl);opacity:.12}.room svg path:last-child{stroke:var(--tl2);stroke-width:1.3}
.room .val b{font-size:1.32em;font-weight:600;color:var(--ink)}.room .val span{font-size:.84em}.room .val ha-icon{color:inherit;--mdc-icon-size:.95em}
.room.sel{border-color:var(--tl);background:linear-gradient(90deg,#6fe6e2,#3fb6b4);color:var(--dark);box-shadow:0 0 1.1em rgba(88,220,217,.28)}
.room.sel .nm span,.room.sel .val b,.room.sel .val span{color:var(--dark)}.room.sel .ic{background:var(--dark);color:var(--tl)}.room.sel svg path:last-child{stroke:var(--dark)}.room.sel svg path:first-child{fill:var(--dark)}
.dial{display:grid;place-items:stretch;min-width:0;min-height:auto;container-type:normal}
.disc{width:100%;height:100%;box-sizing:border-box;border:0;border-radius:0;box-shadow:none;background:none;font-size:1em;display:grid;grid-template-columns:14.5em minmax(0,1fr);gap:1em;padding:.7em 1em .6em}
/* the record of the chosen room: a printed card */
.rec{position:relative;display:flex;flex-direction:column;background:linear-gradient(180deg,#5fd6d3,#379f9e);color:var(--dark);padding:.8em .9em .7em 1.5em;overflow:clip}
.rec::before{content:"";position:absolute;left:0;top:0;bottom:0;width:.62em;background:repeating-linear-gradient(180deg,var(--dark) 0 2px,transparent 2px 5px,var(--dark) 5px 6px,transparent 6px 11px)}
.rec .ph{display:grid;place-items:center;flex:1 1 0;max-height:6.2em;min-height:0;container-type:size;background:var(--dark);color:var(--tl);margin-bottom:.65em;overflow:hidden}.rec .ph ha-icon{--mdc-icon-size:min(3.9em,80cqh)}
@container (max-height:2em){.rec .ph ha-icon{display:none}}
.rec dl{margin:0;display:grid;gap:.42em}.rec dl div{border-bottom:1px solid rgba(3,21,20,.55);padding-bottom:.16em}
.rec dt{font-size:.8em;font-weight:600;text-transform:uppercase;letter-spacing:.08em;line-height:1.1}.rec dd{margin:0;font-size:1.14em;font-weight:700;text-transform:uppercase;letter-spacing:.03em;line-height:1.2;overflow-wrap:anywhere}
.rec dd button.t{max-width:100%;margin:-.55em 0;font-weight:700;text-transform:inherit;letter-spacing:inherit;text-align:left}.rec button:focus-visible{outline-color:var(--dark)}.rec dd button.t::after{content:" ›"}
.rec .bc{margin-top:auto;height:1.7em;flex:none;background:repeating-linear-gradient(90deg,var(--dark) 0 2px,transparent 2px 4px,var(--dark) 4px 5px,transparent 5px 9px,var(--dark) 9px 12px,transparent 12px 14px)}
.body{display:grid;grid-template-rows:auto 1fr;grid-template-columns:minmax(0,1fr);min-width:0}
.pre{position:static;display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:.35em;justify-content:stretch}
.pre button{height:2.6em;padding:0 .6em;border-radius:0;border:1px solid var(--tl2);background:rgba(3,20,20,.8);font-size:1em;font-weight:600;text-transform:uppercase;letter-spacing:.04em;color:var(--ink);justify-content:flex-start;gap:.5em;white-space:nowrap}
.pre button.on{background:linear-gradient(90deg,#6fe6e2,#3fb6b4);border-color:var(--tl);color:var(--dark)}.pre [data-resume]{border-color:var(--cream);color:var(--cream)}.pre button[disabled]{opacity:.45;cursor:default}
.pane{position:relative;display:grid;grid-template-rows:auto auto minmax(1.8em,1.5fr) auto minmax(1.2em,1fr) auto;border:1px solid var(--tl2);margin-top:.5em;padding:.7em 1.1em .5em;overflow:clip;background:rgba(3,18,18,.55)}
.pane>.wm{position:absolute;right:-.12em;top:50%;transform:translateY(-50%);--mdc-icon-size:21em;color:var(--tl);opacity:.045;pointer-events:none}
.now2{display:flex;align-items:center;gap:1.1em;min-height:3.6em}
.now2 .big{font-size:4.3em;font-weight:600;line-height:1;color:var(--ink);font-variant-numeric:tabular-nums;white-space:nowrap}.now2 .big sup{font-size:.42em;font-weight:500;vertical-align:.95em;color:var(--tl)}
.now2 p{margin:0;font-weight:600;text-transform:uppercase;letter-spacing:.05em;line-height:1.3;color:var(--ink2);min-width:0}.now2 p b{display:block;color:var(--tl);font-weight:600}
.pm{margin:0 0 0 auto;gap:.5em}.pm button{width:3.3em;height:3em;border-radius:0;border:1px solid var(--tl);background:var(--tl3);color:var(--tl)}
.gauge{position:relative;height:1.05em;margin:.35em 0 .3em;background:repeating-linear-gradient(90deg,rgba(88,220,217,.2) 0 .38em,transparent .38em .6em)}
.gauge i{position:absolute;left:0;top:0;bottom:0;background:repeating-linear-gradient(90deg,var(--tl) 0 .38em,transparent .38em .6em)}.gauge b{position:absolute;top:-.2em;bottom:-.2em;width:3px;background:var(--red);box-shadow:0 0 .5em var(--red)}
.pane h4{margin:.35em 0 .2em;display:flex;justify-content:space-between;font-size:.98em;font-weight:600;text-transform:uppercase;letter-spacing:.05em;color:var(--red)}.pane h4.h{color:var(--tl)}.pane h4 span:last-child{color:var(--ink2)}
.pane svg{display:block;width:100%;height:0;min-height:100%}.pane .g1{border-bottom:1px solid var(--red);background:repeating-linear-gradient(0deg,transparent 0 calc(25% - 1px),rgba(255,86,71,.17) calc(25% - 1px) 25%)}
.pane .g2{border-bottom:1px solid var(--tl2)}.pane .g2 path:first-child{fill:var(--tl)}.pane .g2 path:last-child{stroke:var(--tl);stroke-width:1.5}
.ax{display:flex;justify-content:space-between;font-size:.84em;color:var(--ink2);text-transform:uppercase;letter-spacing:.05em;padding-top:.2em}
/* the buttons under the record */
.acts{padding:0 1em .45em;gap:.45em}.act,.act.small{height:3.3em;padding:0 .7em;gap:.65em;border-radius:0;border:1px solid var(--tl2);box-shadow:none;background:rgba(3,20,20,.8);font-weight:600;font-size:1em}
.acts>.act[data-go]:last-child{display:none}.acts>.act[data-mode],.acts>.act[data-go]:nth-last-child(2){grid-column:1/-1!important}.acts>.act[data-pairs]+.act.act{grid-column:span 3!important}.act span{min-width:0;overflow:hidden;text-overflow:ellipsis}.stat .chips{justify-content:flex-end}.room.risk:not(.sel) .sub{color:#ffc53d}.act i,.act.small i{width:2em;height:2em;border-radius:0;background:none;color:var(--tl);border:1px solid var(--tl2)}.act span{line-height:1.12;text-transform:uppercase;letter-spacing:.03em}.act small{font-weight:500;text-transform:none}
.act.lit{background:linear-gradient(90deg,rgba(243,227,182,.2),rgba(243,227,182,.05));border-color:var(--cream)}.act.lit i{background:var(--cream);border-color:var(--cream);color:#221a05}.act.lit small{color:var(--cream)}
.night{grid-column:2;grid-row:auto;order:0;max-width:none;padding:0 1em .9em;gap:.45em}.night:not(:empty){margin:0}.lines{text-align:left;text-transform:none}
.ask{background:rgba(2,8,8,.8)}.ask div{border-radius:0;background:#041a19;border:1px solid var(--tl);border-top-width:.5em}.ask button{border-radius:0;border:1px solid var(--tl2);background:none;font-weight:600}.ask .yes{background:var(--tl);color:var(--dark)}
button:focus-visible{outline-color:var(--cream)}
@media (prefers-reduced-motion:no-preference){.pane .wm,.rec dl{animation:load .24s steps(4)}@keyframes load{0%{clip-path:inset(0 0 100% 0)}100%{clip-path:inset(0)}}}
@media (max-width:1400px){.tab{gap:.45em;padding:0 .5em}.tab .lb{min-width:0}.stat{column-gap:.6em}.stat .chips{display:contents}}
@media (max-aspect-ratio:1/1),(max-height:500px){.w,.w.full{font-size:min(14px,3.4vw);padding:1.4em 1.4em 1.6em}.tabs{flex-wrap:wrap;padding:0}.tab{padding:0 .5em}.tab .lb{min-width:0}.tab:not(.now) .lb{display:none}.stat .chips{justify-content:flex-start}.act.small{padding:0 .45em;gap:.4em}.act.small i{width:1.7em;height:1.7em}.act.small span{font-size:.84em;letter-spacing:0}.now2{gap:.7em}.now2 .big{font-size:3.6em}.pm button{width:44px;height:44px}.stat{order:-1;flex:none;margin:0;width:100%;justify-content:flex-start;padding:.2em .4em .5em}.chip{min-height:44px}
  .win{grid-template-columns:minmax(0,1fr)}.bar{grid-column:1;grid-template-columns:auto 1fr auto}.brand{letter-spacing:.08em}.clock small,.brand span{display:none}.list,.dial,.acts,.night{grid-column:1;grid-row:auto}.night{width:auto}.list{order:5;border:0;border-top:1px solid var(--tl2);grid-auto-rows:3.9em}
  .disc{grid-template-columns:minmax(0,1fr);height:auto;padding:.7em}.rec{padding-bottom:.5em}.rec .ph,.rec .bc{display:none}.rec dl{grid-template-columns:1fr 1fr;gap:.4em 1em}.pane{grid-template-rows:auto auto 6em auto 4em auto}.pre{grid-auto-flow:row;grid-template-columns:1fr 1fr}.pre button{height:44px}.acts,.night{padding:0 .7em .8em}}
`;
for (const [cut, weight] of [["Medium", "500"], ["SemiBold", "600"], ["Bold", "700"]]) {
  new FontFace("Rajdhani", `url(/local/cave/fonts/rajdhani-${cut}.woff2)`, {weight}).load()
    .then(face => document.fonts.add(face), () => {});   // without it the look keeps the usual font
}
customElements.whenDefined("cave-wall-card").then(() => {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  if (!customElements.get("cave-neon-card")) customElements.define("cave-neon-card", class extends customElements.get("cave-wall-card") {
  _w(key) { return WORDS[this._lang][key]; }
  _acts() {
    super._acts();   // the settings are a tab here: an odd camera goes beside the mode tile, which saves a row
    const tiles = this.$$(".acts>[data-cam]"), mode = this.$(".acts>[data-mode],.acts>[data-go]:nth-last-child(2)");
    if (tiles.length % 2 && mode) { const odd = tiles.at(-1); odd.dataset.pairs = ""; if (odd.nextElementSibling !== mode) mode.before(odd); }  // moved again, it would lose the focus
  }
  _build() {
    super._build(); const c = this._c;
    this.$("style").textContent += NEON;
    const tab = (cls, attr, icon, id) => `<button class="tab ${cls}" ${attr}><span class="br"><ha-icon icon="${icon}"></ha-icon></span><span class="lb" data-w="${id}"></span></button>`;
    const link = (path, icon, id) => path ? tab("", `data-go="${esc(path)}"`, icon, id) : "";
    const row = (r, i) => `<button class="room" data-room="${i}"><div class="ic"><ha-icon icon="${esc(r.icon)}"></ha-icon></div><div class="nm"><b>${esc(r.name)}</b><span class="sub"></span></div>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none"></svg><div class="val"><b class="tv"></b><span><ha-icon icon="mdi:water-outline"></ha-icon> <i class="hv"></i></span></div></button>`;
    this._put(this.$(".w"), `<div class="halo"></div><div class="edge"></div><div class="glassy"></div>
      <div class="tabs">${tab("now", `aria-current="page"`, "mdi:folder-home-outline", "rooms")}${link(c.tabs?.find(t => t.kind === "plan")?.path, "mdi:floor-plan", "plan")}${link(c.settings_path, "mdi:cog-outline", "settings")}${link(c.maintenance_path, "mdi:wrench-outline", "service")}
        <div class="stat"><div class="chips people"></div><div class="chips r info"></div></div></div>
      <div class="win"><div class="bar"><div class="brand"><ha-icon icon="mdi:home-lightning-bolt-outline"></ha-icon><span>CAVE</span></div><div class="addr"></div><div class="clock"></div></div>
        <div class="list">${c.rooms.map(row).join("")}</div><div class="dial"><div class="disc"></div></div><div class="acts"></div><div class="night"></div></div>
      <div class="ask" role="dialog" aria-modal="true"><div><p></p><nav><button class="no"></button><button class="yes"></button></nav></div></div>`);
  }
  _fit() { const w = this.$(".w"); w.classList.toggle("low", w.scrollHeight > w.clientHeight + 1); }
  _bars(id) {                        // the day as bars, two values of the history to one
    const d = this._hist[id] || [], v = d.filter(x => x !== null); if (v.length < 2) return "";
    let lo = Math.min(...v), hi = Math.max(...v); if (hi - lo < 2) { const m = (hi + lo) / 2; lo = m - 1; hi = m + 1; }
    const n = d.length / 2, out = [];
    for (let i = 0; i < n; i++) { const p = [d[2 * i], d[2 * i + 1]].filter(x => x !== null); if (!p.length) continue;
      const h = 4 + (p.reduce((a, b) => a + b, 0) / p.length - lo) / (hi - lo) * 92; out.push(`<rect x="${(i * 100 / n).toFixed(2)}" y="${(100 - h).toFixed(1)}" width="${(72 / n).toFixed(2)}" height="${h.toFixed(1)}"/>`); }
    return `<g fill="#ff5647">${out.join("")}</g>`;
  }
  _disc() {
    const r = this._c.rooms[this._sel], k = r.climate && this._st(r.climate), now = this._n(r.temperature), disc = this.$(".disc");
    const kind = !r.climate ? "watch" : !this._live(k) ? "na" : k.state === "off" ? "off" : "heat", heat = kind === "heat";
    for (const x of this.$$("[data-w]")) { const s = x.dataset.w === "settings" ? this._t("settings") : this._w(x.dataset.w); if (x.textContent !== s) { x.textContent = s; x.parentElement.setAttribute("aria-label", s); } }
    this._c.rooms.forEach((x, i) => this.$(`.room[data-room="${i}"]`).classList.toggle("risk", !!x.mould && this._st(x.mould)?.state === "high"));
    this._text(".addr", `home://${this._w("path")}/${r.name}`);
    const field = (label, cls, html = "") => `<div><dt>${esc(label)}</dt><dd class="${cls}">${html}</dd></div>`;
    const name = r.page ? `<button class="t" data-go="${esc(r.page)}" aria-label="${esc(r.name)}: ${esc(this._t("page"))}">${esc(r.name)}</button>` : esc(r.name);
    const pre = heat ? [["comfort", "mdi:sofa"], ["eco", "mdi:leaf"], ["boost", "mdi:rocket-launch"]].map(([p, i]) => `<button data-preset="${p}"><ha-icon icon="${i}"></ha-icon>${esc(this._t(p))}</button>`).join("")
      + (r.resume ? `<button data-resume aria-label="${esc(this._t("resume"))}"><ha-icon icon="mdi:calendar-clock"></ha-icon>${esc(this._w("schedule"))}</button>` : "")
      : `<button disabled><ha-icon icon="mdi:eye-outline"></ha-icon>${esc(kind === "watch" ? this._w("watch") : this._t(kind === "na" ? "thermostat" : "roomOff"))}</button>`;
    this._put(disc, `<!--${this._sel}--><div class="rec"><div class="ph"><ha-icon icon="${esc(r.icon)}"></ha-icon></div><dl>${field(this._w("room"), "", name)}${field(this._w("state"), "f1")}${heat ? field(this._t("target"), "f2") : ""}${field(this._w("humidity"), "f3")}${field(this._w("span"), "f4")}</dl><div class="bc"></div></div>
      <div class="body"><div class="pre">${pre}</div><div class="pane"><ha-icon class="wm" icon="${esc(r.icon)}"></ha-icon>
        <div class="hd2"><div class="now2"><div class="big"><span class="b1"></span><sup class="b2"></sup></div><p><b class="why"></b><span class="room-now"></span></p>${heat ? `<div class="pm"><button data-step="-1" aria-label="${esc(this._t("colder"))}"><ha-icon icon="mdi:minus"></ha-icon></button><button data-step="1" aria-label="${esc(this._t("warmer"))}"><ha-icon icon="mdi:plus"></ha-icon></button></div>` : ""}</div>
        <div class="gauge" ${heat ? "" : "hidden"}><i></i><b></b></div></div>
        <h4><span>${esc(this._t("temperature"))}</span><span class="r1"></span></h4><svg class="g1" viewBox="0 0 100 100" preserveAspectRatio="none"></svg><h4 class="h"><span>${esc(this._t("airHumidity"))}</span><span class="r2"></span></h4><svg class="g2" viewBox="0 0 100 30" preserveAspectRatio="none"></svg><div class="ax"><span>${esc(this._t("dayAgo"))}</span><span>${esc(this._t("nowShort"))}</span></div></div></div>`);
    const t = heat ? this._target(k) : null, shown = heat ? t : now, [a, b] = this._fmt(shown).split(this._lang === "de" ? "," : ".");
    this._text(".b1", a); this._text(".b2", b === undefined ? "" : `${this._lang === "de" ? "," : "."}${b} °C`);
    const reason = heat ? (this._local !== null ? this._t("setting") : this._reason(k)) : kind === "watch" ? "" : this._t(kind === "na" ? "unreachable" : "off");
    this._text(".why", heat ? this._t("target") : this._t("now")); this._text(".room-now", heat ? `${this._t("now")} ${this._fmt(now)} °C` : "");
    this._text(".f1", (r.windows || []).some(x => this._st(x)?.state === "on") ? this._t("window") : r.mould && this._st(r.mould)?.state === "high" ? this._t("highRisk") : kind !== "watch" ? reason || "–"
      : now === null || (r.humidity && this._n(r.humidity) === null) ? this._t("unreachable") : "OK");
    this._text(".f2", `${this._fmt(t)} °C`); this._text(".f3", `${this._fmt(this._n(r.humidity), 0)} %`); this._text(".f4", this._span(r.temperature, "°C") || "–");
    this._text(".r1", this._span(r.temperature, "°C")); this._text(".r2", this._span(r.humidity, "%"));
    this._put(this.$(".g1"), `<!--${this._sel}-->` + this._bars(r.temperature)); this._put(this.$(".g2"), `<!--${this._sel}-->` + this._plot(r.humidity, "#58dcd9", 30, 8));
    if (!heat) return;
    const [lo, hi] = this._range(k), at = v => Math.min(100, Math.max(0, (v - lo) / (hi - lo) * 100));
    this.$(".gauge i").style.width = `${at(t ?? lo)}%`; const m = this.$(".gauge b"); m.style.left = `${at(now ?? lo)}%`; m.hidden = now === null;
    for (const x of this.$$("[data-preset]")) x.classList.toggle("on", k.attributes.reason === x.dataset.preset);
    const back = this.$("[data-resume]"); if (back) back.disabled = !["override", "boost"].includes(k.attributes.reason);
  }
  });
});
