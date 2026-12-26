# WP110 — The TV goes off when everybody leaves

**State:** built on 26 December 2026. One pull request. Not yet seen on a real TV.

**Depends on:** 66, 82

**Reads:** 5.18, 5.19, 18.3, 23.2, 23.3

**Implementer:** Sonnet 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a TV switched off while somebody watches, a TV switched on by the off key, and any change in a home without the field. **Why this level:** One optional key and one automation on top of rules that exist

**Goal.** A TV that was left on is switched off when everybody leaves, by the system instead of an automation made by hand.

**Decided by the owner on 26 December 2026:** always turn off the TV when leaving.

**Decisions** (with what was rejected):

- `off_when_leaving` in `tv.yaml`, default off. Rejected: on for every home with a TV, which would change a home that asked for nothing.
- The moments are the lamps' (B3), made by the same function. Rejected: the occupancy sensor alone, which "Leaving now" and a holiday do not change.
- The automation only presses `input_button.cave_tv_off`. Rejected: a call of `media_player.turn_off` of its own, a second place that would have to guard the toggle key (F1).
- Only the change to away. Rejected: B3's second part, a TV that comes back `on` while the home is away, which could switch off a TV somebody without a phone has just switched on.

**Acceptance**

1. Without the key, or with `false`, the generated files are the same as before.
2. Each of the three changes switches a TV that is `on` off with one key.
3. A change from `unavailable` or `unknown`, a start, a reload and a TV that is not `on` send no key.
4. Together with the end of the music (F11) it is still one key.
