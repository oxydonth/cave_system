# WP77 — What the machines cost

**State:** built; planned on 22 December 2026; built and merged on 23 December 2026 (#246).

**Depends on:** 29, 55, 73

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium. **Why this level:** The cooling's counter code used for a second kind of device: a reset, a gap or a price's change must not make money out of nothing, and the laundry must work as before without the costs

**Waits for:** the first step of work package 73 (the laundry's messages).

**Goal.** The costs view shows what each measured device used and cost, for the cooling's six periods from today to last year, and a machine's run says what it cost: "1 h 12 min, 0.8 kWh, 0.29 €".

**Background.** The plugs of the laundry and the lamps have an energy counter. `cave_costs` already counts such a counter hour by hour and prices it for the cooling (K8), with dips, resets, gaps and a price's change handled and tested. `cave_laundry` knows the energy of each run but no price.

**Deliverables**

- **The file:** an optional `electricity` in `cave/costs.yaml`:
  - `devices`, a list: `id`, `name`, `energy` (a `total_increasing` counter in kWh or Wh), `max_power` (W, the bound of K8's plausibility, with K8's default margin of 1.5). An `id` is different from every room's, radiator's and other device's and from the reserved `home` and `base`, and no counter is named twice, the cooling's included;
  - `prices` or `price_entity`, in the form `cooling` has them. The two are separate: `cooling` keeps its own, and nothing is shared or moved between them.
- **The entities** per device and for all devices together, for the periods the cooling has: kWh, with `euros` where a price covers every hour, in the names' pattern `sensor.cave_costs_<id>_electricity_<period>`; and `sensor.cave_costs_electricity_price`, the price of this moment in EUR/kWh, unavailable without one and while the owner's `price_entity` is unavailable (the hourly figures keep the last price then, K12; a run that ends then has no euros, K14).
- **The storage:** a file of its own beside the cooling's, whose version stays. So a release before this one still reads the cooling's.
- **The laundry:** an optional `price_entity` in `cave/laundry.yaml`: a `sensor`, `number` or `input_number` with the unit EUR/kWh. The validator refuses the system's own entities everywhere else; `sensor.cave_costs_electricity_price` is the one exception, and only for this key (section 17.4). A run that ended, done or stopped, then has the attributes `euros` and, without them, `not_priced` with the reason; the message and the card name the euros.
- **The view:** a part "Electricity" on "Costs" with a line per device, dearest first, and their sum. The basic charge of the contract and the cooling, which has its own part, are left out, and the view says so. The last run stays on the laundry's card, which a home without costs has too; earlier runs are in Home Assistant's history of the machine's sensor.

**Rules**

- **K12 One way to count.** Devices use K8's code, not a copy of it: the same bound, held hours, dips, resets, and a price entity's last value holding until the next. The cooling's figures stay as they are, to the digit. A plug's counter measures, so a device's kind is `read` from the start: it has no `verified`, and K2 says so.
- **K13 No price, no euros.** An hour before the first price, or outside every range, gives kWh only. A missing price never counts as zero.
- **K14 A run is priced at its end,** at the price of that moment. With a price that changes within the run it is an approximation, and the reference says so; the hourly figures are the exact ones. A run once priced does not change when a price is corrected later. A price entity that is unavailable at that moment, or a run whose energy is unknown, gives no euros: the reason is in the attribute, and the message is the one of today ("energy not known" where that is so).
- **K15 The laundry does not depend on the costs.** Without `price_entity`, or while it is unavailable, detection, messages and buttons are exactly as before.
- **K16 It says what it does not know.** The sum is named "measured devices", never "the flat's electricity".

**Acceptance**

- The tests of K8 run over a device as well: dip, reset, an outage of a day, a spike beyond the bound, a price that changes at midnight, one that starts in the middle of a month and a price entity that is gone for a day, the change to summer time.
- The cooling's golden figures are unchanged, with its own prices and without.
- A run with a price, without one, with an unknown energy, with a negative price and with a price entity that disappears during the run each give the message of K13 and K14, in both languages.
- A restart in the middle of a run prices it at its end. A release before this one, installed over the new storage, still has the cooling's history.
- A home without `electricity` has no new entity and unchanged golden files. A `costs.yaml` and a `laundry.yaml` of the release before are accepted unchanged.
- The demo has a dryer with a price; the view is checked in the real browser; `make check` and the pipeline are green.

**The owner's checklist:** the working price from his contract in the file; one run of the dryer compared with the counter in the plug's own page.

**Paths:**
- **Own:** none beside the two integrations, `custom_components/cave_costs/` and `custom_components/cave_laundry/`, and their tests.
- **Shared:** `tools/render_dashboard.py` with its golden files, `sim/demo/`, concept sections 15.6 (K2 too), 15.8, 15.9, 17.3 and 17.4, the costs' and the laundry's guides and references, and this file.

**Open question for the owner:** the working price of his electricity contract in euros per kWh, needed only for his file.
