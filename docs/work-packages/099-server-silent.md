# WP99 — The server is silent

**State:** built (#299) on 24 December 2026; not tried on a plug yet. One pull request.

**Depends on:** 64

**Implementer:** Opus 5.6, medium. **Reviewer:** Opus 5.6, medium, who looks for a false alarm, for a way to end in silence, and for anything that could switch the plug. **Why this level:** A script on a plug nobody watches: a false alarm at night is ignored the next time, and a script that stops says nothing

**Waits for:** work package 64 (the plug and its guide). Merged.

**Goal.** A message on the phone when the server is off, frozen or off the network. `cave watch` cannot tell that, since it runs on the server.

**Decided by the owner on 24 December 2026:** a script on the Shelly plug of a lamp. Not on a machine's plug, which must never be cut (L1).

**The other ways, in short**

- **A FRITZ!Box** has no message for an ordinary network device that goes offline. The detour over a routine that the server keeps switching off is a hack: hours late, and it changes the settings of the box that runs the thermostats. Sources in [server-silent.md](../server-silent.md#why-the-plug-and-not-the-fritzbox).
- **A service outside** that expects a regular sign of life would also tell of a power cut and a lost internet connection, which the plug cannot. ntfy can do that itself: a [scheduled message that the server keeps postponing](https://docs.ntfy.sh/publish/#updating-scheduled-notifications). It could be added to `cave watch` later; the two do not exclude each other.

**Built**

- `shelly/server-silent.js`, pasted by hand on the plug's page; its two values are filled in there and never in the repository. Nothing on the server changes, and `cave` does not know of it: it has no password for the plug.
- The guide [server-silent.md](../server-silent.md); one exception in rule B2 (concept section 18.3).

**Rules**

- **Z1 The question** is `GET /auth/providers`, which every login page asks: no login, no token on the plug, nothing newly open on the server. Its text must be Home Assistant's.
- **Z2 Seven misses in a row,** three minutes apart, so 18 to 21 minutes: later than `cave watch` (15), and long enough for the update and a restart. An answer that comes after its round is a miss. While the plug knows that it has no Wi-Fi, nothing counts.
- **Z3 One message for an outage, one when it is over.** What was told is stored on the plug and outlives its restart. An unsent message is tried again at every round; if the server is back first, one message says both.
- **Z4 It only asks and tells.** Two calls, `HTTP.GET` and `HTTP.Request`, no handler, no setting.
- **Z5 The addresses stay on the plug.** No console line and no message holds one, nor the text of an error.
- **Z6 The dry run** plays an outage with a page that does not exist, so the whole way is proven without stopping the server. Left on, it is repeated at each start, and the plug watches all the same.

**Acceptance**

- In a browser's JavaScript against a played plug: six misses, the seventh, the answer; the internet down before, during and after; a restart of the plug at each point; a power cut; late answers, answers that never come, error pages and a foreign device; the dry run passed and not passed. Each rule taken out of the script fails a test.
- Without a browser: only the two calls, no word that switches or sets, no address, nothing the plug's JavaScript lacks. Home Assistant of the pinned version answers the question without a login.
- **On the plug, by the owner:** the guide's install and dry run, the lamp and the remote as before, `mem_free` noted. Until then the script is not proven on the firmware.

**Paths:**
- **Own:** `shelly/`, `docs/server-silent.md`, `tests/shelly/`, `tests/e2e/test_server_silent_script.py`.
- **Shared:** `.github/workflows/e2e.yml` (one test file more), `tests/e2e/conftest.py` (its text), `tests/docs/test_documentation.py` (the new directory), concept sections 4.3 and 18.3, `docs/lamps.md`, `docs/operations.md`, `README.md` and this file.

**Open questions for the owner**

1. Is the message at 18 to 21 minutes right? *Default: yes; `MISSES` in the script changes it, not below 6.*
2. Is ntfy's own watch wanted as well, for a power cut and a lost internet connection? *Default: not now.*
