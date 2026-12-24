# WP96 — A dryer's short run

**State:** built (#294). One pull request.

**Depends on:** 55, 73, 84

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a message that claims a fault, and for one that comes twice. **Why this level:** Few lines, but it judges from power alone: a message that claims a fault where there is none teaches the household to ignore it, and a short run proves no fault

**Waits for:** work packages 55 (`cave_laundry`), 73 (the messages' language) and 84 (the list of runs, Y6). All are merged.

**Goal.** The household hears of a dryer that probably needs a look (door not shut, water container full, lint filter), so that the laundry is not found wet hours later.

**Why the length proves nothing.** Runs differ several times over in length by program, so no average is compared. A dryer with a moisture sensor ends after a few minutes when the laundry is dry already: typically when somebody starts it again after a finished run, to be sure. A broken-off run looks the same, so the message never says that it broke off, and is calm after a done run.

**The missing turn, considered and dropped.** A second rule was to doubt a longer run after which the drum did not turn (crease protection), on a machine seen turning before. A complete program can end without a single turn, so a missing turn says nothing about a fault, and the rule was not built.

**Built**

- The key `tell_short_run`, per machine, a dryer's only, off unless `true` (concept sections 17.3, L15, and 17.4).
- L15: a run below `min_run` whose dryer is still switched on is told once, with one of two texts by whether it began within an hour of the end of a done run. An hour covers somebody who comes when told, finds the load not quite dry and starts again; longer, it is as likely a new load. It stays no run and the machine idle, so no card claims "done" or "stopped".
- No change to the dashboard. Nothing switches or holds a machine (L1). The simulator is unchanged.

**Acceptance**

- A short run of a dryer that stays on is told once, to the recipients and the TV, `stop_after` after it stood still (with turns of the drum, later); the next run withdraws it; it is in no list of runs; soon after a done run it says probably dry, also after a restart.
- Switched off, started again in time, readings missing or a restart during it: nothing.
- Without the key nothing changes. With it, a `start_after` not longer than `refresh` is refused.
- A limit, from L3 (unchanged): before `min_run` each turn begins the waiting anew, so a dryer that turns after a short program can be told with too long a time, or as done. A dryer below `off_power` when the message is due is not told.

**The owner's checklist:** look at the plug's history for the drum's turns and see that `start_power` lies above their peak; set `off_power`; with a slow plug `start_after` above `refresh`; then `./cave apply`.

**Paths:** `custom_components/cave_laundry/`, `tests/cave_laundry/`, `tests/docs/test_documentation.py`, `tests/docs/test_tv_callers.py`, concept sections 17.3 and 17.4 (a contract change: a key), `docs/laundry.md`, `docs/messages.md`, `docs/operations.md`, `docs/dashboard-and-notifications.md` and this file.
