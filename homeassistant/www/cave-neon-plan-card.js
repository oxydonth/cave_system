/* cave-neon-plan-card: the plan card in the neon look (concept section 6): the monitor and the tabs
   of the neon card around the floor plan. It draws; what may be switched, the taps, the long press,
   the navigation and the whole-screen rule stay the plan card's own. Its font, Rajdhani, is
   registered by the neon card. */
const PLAN_WORDS = {
  en: {rooms: "Rooms", plan: "Plan", path: "plan"},
  de: {rooms: "Räume", plan: "Plan", path: "plan"},
};
const PLAN_LOOK = `
.p{--ink:#cfeee8;--ink2:#6fb9b6;--tl:#58dcd9;--tl2:rgba(88,220,217,.42);--tl3:rgba(88,220,217,.1);--red:#ff5647;--cream:#f3e3b6;--dark:#031514;--cool:#58dcd9;--line:var(--tl2);--ch:1.5em;
  font-family:Rajdhani,var(--ha-font-family-body,Roboto),sans-serif;font-weight:500;letter-spacing:.02em;font-size:min(1.25vw,2vh);border-radius:0;position:relative;
  display:grid;grid-template-columns:auto minmax(0,1fr);grid-template-rows:auto auto 1fr;padding:1.5em 1.9em 1.6em;min-height:calc(100vh - 56px);
  background:radial-gradient(70% 50% at 0% 0%,rgba(110,20,28,.55),transparent 70%),radial-gradient(60% 50% at 100% 100%,rgba(110,20,28,.45),transparent 70%),#0b0506}
.p.full{min-height:0;border-radius:0}
.nav{display:contents}
/* the monitor: a glowing edge with cut corners, and the glass in it */
.halo,.edge,.glassy{grid-area:1/1/4/3;position:absolute;pointer-events:none}
.halo{inset:-.9em -1.3em -1em;border-radius:1.6em;box-shadow:0 0 1.6em .3em rgba(255,72,56,.55),inset 0 0 2.6em rgba(255,72,56,.35)}
.edge,.glassy{clip-path:polygon(var(--ch) 0,calc(100% - var(--ch)) 0,100% var(--ch),100% calc(100% - var(--ch)),calc(100% - var(--ch)) 100%,var(--ch) 100%,0 calc(100% - var(--ch)),0 var(--ch))}
.edge{inset:-.95em -1.35em -1.05em;background:linear-gradient(180deg,#ff3f55,#ff7a4a 45%,#ff5636)}
.glassy{inset:-.72em -1.12em -.82em;background:repeating-linear-gradient(0deg,rgba(0,0,0,.26) 0 1px,transparent 1px 3px),radial-gradient(75% 80% at 50% 48%,#072523 0%,#041513 55%,#020a0a 100%)}
/* the tabs */
.tabs{grid-area:1/1;position:relative;display:flex;align-items:flex-end;gap:.2em;padding:0 .9em}
.tab{display:flex;align-items:center;gap:.7em;min-height:44px;height:3.5em;padding:0 1em 0 .8em;border:1px solid transparent;border-bottom:0;color:var(--ink2);font-size:1.02em;font-weight:600;font-family:inherit}
.tab .br{position:relative;width:2.1em;height:2.1em;display:grid;place-items:center;color:var(--tl);background-repeat:no-repeat;background-image:
  linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl)),linear-gradient(var(--tl),var(--tl));
  background-size:.45em 1px,1px .45em,.45em 1px,1px .45em,.45em 1px,1px .45em,.45em 1px,1px .45em;background-position:0 0,0 0,100% 0,100% 0,0 100%,0 100%,100% 100%,100% 100%}
.tab .br ha-icon{--mdc-icon-size:1.35em}
.tab .lb{min-width:6.6em;padding:.34em .7em;border:1px solid var(--tl2);background:linear-gradient(90deg,var(--tl3),transparent)}
.tab.now{border-color:var(--tl);color:var(--ink);background:#04100f;margin-bottom:-1px;z-index:1;cursor:default}.tab.now .lb{background:linear-gradient(90deg,rgba(88,220,217,.32),rgba(88,220,217,.08));border-color:var(--tl)}
/* the people and the weather, beside the tabs */
.chips{grid-area:1/2;position:relative;justify-content:flex-end;align-self:center;gap:0 1.15em;margin:0;padding:.2em .4em}
.chip{min-height:44px;padding:0;border:0;border-radius:0;box-shadow:none;background:none;font-size:.98em;font-weight:600;color:var(--ink);white-space:normal;text-align:left}
.chip ha-icon,.chip.wx ha-icon,.chip.on ha-icon{color:var(--tl);--mdc-icon-size:1.35em}
/* the window with its address bar */
.win{grid-area:2/1/4/3;position:relative;border:1px solid var(--tl);background:rgba(3,14,14,.72)}
.bar{grid-area:2/1/3/3;position:relative;display:flex;align-items:center;height:2.7em;min-width:0;border-bottom:1px solid var(--tl);background:rgba(88,220,217,.07)}
.brand{display:flex;align-items:center;gap:.5em;height:100%;padding:0 .9em;font-size:1.35em;font-weight:700;letter-spacing:.2em;color:var(--ink);border-right:1px solid var(--tl);box-sizing:border-box}.brand ha-icon{--mdc-icon-size:1.1em;color:var(--tl)}
.addr{flex:1;min-width:0;margin:0 .7em;padding:.22em .9em;background:linear-gradient(90deg,rgba(88,220,217,.26),rgba(88,220,217,.05));color:var(--ink);font-weight:600;font-size:.98em;text-transform:uppercase;letter-spacing:.05em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
/* the floors; the key has a room's two ends (the tint's opacity, .07 to .38) under the same teal film */
.grid{grid-area:3/1/4/3;position:relative;padding:.8em;gap:.8em;align-content:start}.side{gap:.8em}
.fl{border-radius:0;box-shadow:none;background:rgba(3,18,18,.55);border:1px solid var(--tl2);padding:.6em .7em .7em}
.fl h2{justify-content:flex-start;font-size:1.1em;font-weight:700;text-transform:uppercase;letter-spacing:.1em;color:var(--tl);border-bottom:1px solid var(--tl2);padding-bottom:.25em}
.fl h2::before{content:"";width:.45em;height:1.05em;margin-right:-.3em;background:var(--red);flex:none}.fl h2 .scale{margin-left:auto}
.scale{font-size:.78em;font-weight:600;letter-spacing:.04em;color:var(--ink2)}.scale i{width:5.5em;height:.6em;border-radius:0;border:1px solid var(--tl2);background:repeating-linear-gradient(90deg,transparent 0 .5em,rgba(2,10,10,.9) .5em .65em),linear-gradient(rgba(88,220,217,.045),rgba(88,220,217,.045)),linear-gradient(90deg,rgba(255,86,71,.07),rgba(255,86,71,.38))}
.w{fill:rgba(88,220,217,.045);stroke:var(--tl);stroke-width:3;stroke-linejoin:miter}.tint{fill:#ff5647;transition:none}
.x{stroke:rgba(88,220,217,.45);stroke-dasharray:8 8}
.mk{stroke:var(--red)}.gap{stroke:#041513}.cur{stroke:var(--tl);stroke-width:4;stroke-dasharray:6 8}
[data-glow]{fill-opacity:.65}
.r{--ink2:#e4f8f6;--cool:#9af0ee;font-size:clamp(11.5px,2cqw,18px)}
.r .n{font-weight:700;text-transform:uppercase;letter-spacing:.04em;font-size:1.02em;color:var(--ink)}.r.other .n{color:var(--ink2);font-weight:600}
.r .t{font-weight:600}.r .s{font-weight:600}
.r.slim .n{font-size:.86em;letter-spacing:0}.r.narrow .n{font-size:.94em;letter-spacing:0}
button.r:focus-visible{outline:2px solid var(--cream);outline-offset:-4px;border-radius:0}button:focus-visible{outline-color:var(--cream)}
.lab{color:#ffaaa1;font-weight:600;text-transform:uppercase;letter-spacing:.05em}
/* in landscape a floor is no higher than what the screen leaves below the tabs; --ar is its width by its height */
@media (min-aspect-ratio:1/1) and (min-height:501px){.draw{max-width:calc((100vh - 15.5em - 56px)*var(--ar));margin:0 auto}.p.full .draw{max-width:calc((100dvh - 15.5em)*var(--ar))}}
/* lamps and guest mode: off an outline, on filled and ringed, not reachable dashed and struck out */
.sw{border-radius:0;background:rgba(3,20,20,.9);border:1px solid var(--tl)}.sw ha-icon{color:var(--tl)}
.sw.on{background:var(--cream);border-color:var(--cream);box-shadow:0 0 0 3px var(--dark),0 0 0 5px var(--cream),0 0 1.2em rgba(243,227,182,.55)}.sw.on ha-icon,.sw.pill.on{color:#221a05}
.sw.na{opacity:1;border:2px dashed var(--ink2)}.sw.na ha-icon{color:var(--ink2)}
.sw.na::after{content:"";position:absolute;left:50%;top:50%;width:2px;height:118%;background:var(--red);transform:translate(-50%,-50%) rotate(45deg)}
.cam.na{border-color:var(--ink2)}.cam.na i ha-icon{color:var(--dark)}.cam i{border-radius:0;background:var(--ink);border-color:var(--dark)}.cam i ha-icon,.cam.on i ha-icon{color:var(--dark)}
.sw.pill{border-radius:0;font-weight:700;text-transform:uppercase;letter-spacing:.04em}.sw.pill.on ha-icon{color:#221a05}
/* the machines: running a double edge, done filled, interrupted a dashed red edge */
.dev{color:var(--ink2);font-weight:600}.dev b{font-weight:700;color:var(--ink);text-transform:uppercase;letter-spacing:.04em}
.dev i{border-radius:0;background:rgba(3,20,20,.9);border:1px solid var(--tl2)}.dev ha-icon{color:var(--tl)}
.dev.running i{border:4px double var(--cream);box-shadow:0 0 1.1em rgba(243,227,182,.5)}.dev.running ha-icon{color:var(--cream);animation:none}
.dev.done i{background:var(--tl);border-color:var(--tl);box-shadow:none}.dev.done ha-icon{color:var(--dark)}
.dev.stopped i{border:3px dashed var(--red)}.dev.stopped ha-icon{color:var(--red)}
.dev:not(.running,.done,.stopped,.idle) i{border:2px dashed var(--ink2)}.dev:not(.running,.done,.stopped,.idle) ha-icon{color:var(--ink2)}
/* the window of a done machine: a frame in the glass's colours */
.ask>div{border-radius:0;background:#041513;border:1px solid var(--tl);box-shadow:0 0 1.6em rgba(255,72,56,.45)}.ask p b{text-transform:uppercase;letter-spacing:.06em;color:var(--tl)}
.ask button{border-radius:0;border:1px solid var(--tl2);background:var(--tl3);font-weight:600}.ask .yes{background:var(--tl);border-color:var(--tl);color:var(--dark);font-weight:700}
@container (max-width:420px){.r .n{letter-spacing:0;font-size:.95em}.r{padding-left:.25em;padding-right:.25em}.dev{gap:2px}.dev b{text-transform:none;letter-spacing:0}.dev i{width:36px;height:36px}.dev ha-icon{--mdc-icon-size:20px}.dev span{background:rgba(3,20,20,.9);padding:0 .25em}.sw.on{box-shadow:0 0 0 2px var(--dark),0 0 0 3px var(--cream)}}
/* only the floors' names are wiped in: nothing that can be tapped is ever clipped */
@media (prefers-reduced-motion:no-preference){.fl h2{animation:load .24s steps(4)}@keyframes load{0%{clip-path:inset(0 0 100% 0)}100%{clip-path:inset(0)}}}
@media (max-width:1400px){.tab{gap:.45em;padding:0 .5em}.tab .lb{min-width:0}}
@media (max-aspect-ratio:1/1),(max-height:500px){.p,.p.full{font-size:min(14px,3.4vw);padding:1.4em 1.4em 1.6em;grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto auto 1fr;min-height:calc(100vh - 56px)}
  .halo,.edge,.glassy{grid-area:1/1/5/2}.chips{grid-area:1/1;justify-content:flex-start}.tabs{grid-area:2/1;padding:0}.tab{padding:0 .5em}
  .win{grid-area:3/1/5/2}.bar{grid-area:3/1/4/2}.brand span{display:none}.brand{letter-spacing:.08em}.grid{grid-area:4/1/5/2;padding:.45em}.fl{padding:.45em}}
`;
customElements.whenDefined("cave-plan-card").then(() => {
  const esc = s => String(s).replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  if (!customElements.get("cave-neon-plan-card")) customElements.define("cave-neon-plan-card", class extends customElements.get("cave-plan-card") {
  _w(key) { return PLAN_WORDS[this._lang][key]; }
  _build() {
    super._build(); const c = this._c;
    this.$("style").textContent += PLAN_LOOK;
    if (!c.tabs) return;
    const tab = (cls, attr, icon, id) => `<button class="tab ${cls}" ${attr}><span class="br"><ha-icon icon="${icon}"></ha-icon></span><span class="lb" data-w="${id}"></span></button>`;
    const rooms = c.tabs.find(t => t.kind === "rooms")?.path;
    this._put("nav", this.$(".nav"), `<div class="halo"></div><div class="edge"></div><div class="glassy"></div>
      <div class="tabs">${rooms ? tab("", `data-go="${esc(rooms)}"`, "mdi:folder-home-outline", "rooms") : ""}${tab("now", `aria-current="page"`, "mdi:floor-plan", "plan")}</div>
      <div class="win"></div><div class="bar"><div class="brand"><ha-icon icon="mdi:home-lightning-bolt-outline"></ha-icon><span>CAVE</span></div><div class="addr"></div></div>`);
    for (const d of this.$$(".draw")) { const box = d.querySelector("svg").viewBox.baseVal; d.style.setProperty("--ar", box.width / box.height); }
  }
  _draw() {
    super._draw(); if (!this._h || !this._c?.tabs) return;
    for (const x of this.$$("[data-w]")) { const s = this._w(x.dataset.w); if (x.textContent !== s) { x.textContent = s; x.parentElement.setAttribute("aria-label", s); } }
    const at = this.$(".addr"), here = `home://${this._w("path")}`; if (at.textContent !== here) at.textContent = here;
  }
  });
});
