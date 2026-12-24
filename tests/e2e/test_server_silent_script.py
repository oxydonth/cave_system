"""The plug's script ``shelly/server-silent.js`` (work package 99) against a played plug.

The script runs unchanged but for the values at its top, in the browser the cards' tests use
(``test_cards_browser.py``: skipped without one, unless ``CAVE_E2E`` is set). ``PLUG`` plays what
the script may use of a Shelly: its clock and timers, its Wi-Fi, HTTP calls and the script's
storage, with the firmware's limits of five timers and five open calls. Any other method, such as
one that switches the relay, is an error there. A browser's JavaScript is not the plug's: what the
plug's lacks is looked for in ``tests/shelly/``, and the dry run of ``docs/server-silent.md`` is the
proof on the plug.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from playwright.sync_api import Browser, Page

from tests.e2e.test_cards_browser import browser

__all__ = ["browser"]

SCRIPT = Path(__file__).resolve().parents[2] / "shelly" / "server-silent.js"
SERVER = "http://192.0.2.10:8123"
NTFY = "https://ntfy.example/a-secret-topic"
ROUND = 180
MINUTE = 60

PLUG = """
window.plug = {
  now: 0, timers: [], open: 0, most: 0, calls: [], posts: [], log: [], stored: {}, writes: 0,
  wifi: 'got ip', server: 'up', internet: 'up', delay: 0.2, broken: false, running: 0,
  died: null,
  boot(source) {
    const life = ++this.running;
    this.timers = []; this.open = 0;
    const plug = this;
    const alive = (f) => (...args) => {
      if (life !== plug.running) return;
      try { f(...args); } catch (e) { plug.died = String(e); plug.running++; }
    };
    const later = (seconds, f) => plug.timers.push({at: plug.now + seconds, f: alive(f)});
    let ticking = 0;
    const booted = this.now;
    const Timer = {set(ms, repeat, f) {
      if (repeat) throw new Error('the harness plays one-shot timers only');
      if (++ticking > 5) throw new Error('too many timers');
      later(ms / 1000, () => { ticking--; f(); });
    }};
    const Script = {storage: {
      getItem: (k) => k in plug.stored ? plug.stored[k] : null,
      setItem: (k, v) => {
        if (typeof v !== 'string' || k.length > 16) throw new Error('storage takes strings');
        plug.stored[k] = v; plug.writes++;
      },
    }};
    const Shelly = {
      getUptimeMs: () => Math.round((plug.now - booted) * 1000),
      getComponentStatus: (name) => {
        if (name !== 'wifi') throw new Error('not for this script: ' + name);
        return {status: plug.wifi};
      },
      call(method, params, callback, userdata) {
        if (method !== 'HTTP.GET' && method !== 'HTTP.Request')
          throw new Error('not for this script: ' + method);
        if (plug.broken) throw new Error('this call cannot be made');
        if (plug.open >= 5) throw new Error('Too many calls in progress');
        plug.open++; plug.most = Math.max(plug.most, plug.open);
        plug.calls.push({method, at: plug.now, ...params});
        const post = method === 'HTTP.Request';
        const how = post ? plug.internet : plug.server;
        const end = (seconds, result, code, text) => later(seconds, () => {
          plug.open--; callback(result, code, text, userdata);
        });
        if (how === 'never') return;
        const slow = /^slow (\\d+)$/.exec(how);
        if (how === 'down') return end(params.timeout, undefined, -104, 'no answer ' + params.url);
        if (/^\\d+$/.test(how))
          return end(plug.delay, {code: +how, body: '{"message":"x"}'}, 0, null);
        if (how === 'other') return end(plug.delay, {code: 200, body: '<html>Router</html>'}, 0);
        if (how === 'empty') return end(plug.delay, {code: 200}, 0);
        const wait = slow ? +slow[1] : plug.delay;
        if (post) {
          plug.posts.push({at: plug.now, title: params.headers.Title, body: params.body,
                           priority: params.headers.Priority});
          return end(wait, {code: 200, body: '{}'}, 0, null);
        }
        const page = params.url.endsWith('/auth/providers');
        end(wait, page ? {code: 200, body: '{"providers":[{"name":"x"}]}'} : {code: 404}, 0, null);
      },
    };
    const console = {log: (...words) => plug.log.push(words.join(' '))};
    alive(new Function('Shelly', 'Timer', 'Script', 'console', source))(
      Shelly, Timer, Script, console);
  },
  run(seconds) {
    const end = this.now + seconds;
    for (;;) {
      this.timers.sort((a, b) => a.at - b.at);
      if (!this.timers.length || this.timers[0].at > end) break;
      const next = this.timers.shift();
      this.now = next.at; next.f();
    }
    this.now = end;
  },
};
"""


def source(server: str = SERVER, ntfy: str = NTFY, test: bool = False) -> str:
    text = SCRIPT.read_text(encoding="utf-8")
    for name, value in (
        ("SERVER", f'"{server}"'),
        ("NTFY", f'"{ntfy}"'),
        ("TEST", "true" if test else "false"),
    ):
        text, found = re.subn(rf"^var {name} = .*;$", f"var {name} = {value};", text, flags=re.M)
        assert found == 1
    return text


class Plug:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.limit = 3  # two questions and a message at once, of the firmware's five
        page.evaluate(PLUG)

    def boot(self, text: str | None = None) -> None:
        self.page.evaluate("s => plug.boot(s)", text or source())

    def run(self, seconds: float) -> None:
        self.page.evaluate("s => plug.run(s)", seconds)

    def set(self, **values: Any) -> None:
        self.page.evaluate("v => { Object.assign(plug, v); }", values)

    def get(self, name: str) -> Any:
        return self.page.evaluate("n => plug[n]", name)

    @property
    def titles(self) -> list[str]:
        return [post["title"] for post in self.get("posts")]

    @property
    def bodies(self) -> list[str]:
        return [post["body"] for post in self.get("posts")]


@pytest.fixture
def plug(browser: Browser) -> Iterator[Plug]:
    page = browser.new_page()
    played = Plug(page)
    yield played
    assert played.get("died") is None
    assert played.get("most") <= played.limit
    page.close()


def test_a_server_that_answers_brings_no_message_and_no_write(plug: Plug) -> None:
    plug.boot()
    plug.run(24 * 3600)

    assert plug.titles == []
    assert plug.get("writes") == 0
    calls = plug.get("calls")
    assert len(calls) == 24 * 3600 / ROUND + 1
    assert {call["url"] for call in calls} == {SERVER + "/auth/providers"}
    assert plug.get("most") == 1


def test_six_misses_say_nothing_and_begin_anew_after_an_answer(plug: Plug) -> None:
    plug.boot()
    for _ in range(3):
        plug.run(ROUND - 1)
        plug.set(server="down")
        plug.run(6 * ROUND)
        plug.set(server="up")
        plug.run(ROUND)

    assert plug.titles == []


def test_the_seventh_miss_sends_one_message_and_the_answer_one_more(plug: Plug) -> None:
    plug.boot()
    plug.run(10 * ROUND + 1)
    died = plug.get("now")
    plug.set(server="down")
    plug.run(6 * ROUND + 100)
    assert plug.titles == []
    plug.run(ROUND)
    assert plug.titles == ["Server silent"]
    assert 18 * MINUTE <= plug.get("posts")[0]["at"] - died <= 21 * MINUTE + 15
    assert "has not answered for about 18 min" in plug.bodies[0]
    assert plug.get("posts")[0]["priority"] == "high"

    plug.run(12 * 3600)
    assert plug.titles == ["Server silent"]

    plug.set(server="up")
    plug.run(3600)
    assert plug.titles == ["Server silent", "Server is back"]
    assert plug.bodies[1] == "The server answers again, after about 741 min."
    assert plug.get("writes") == 2

    plug.set(server="down")  # a second outage is told like the first
    plug.run(3600)
    assert plug.titles == ["Server silent", "Server is back", "Server silent"]


@pytest.mark.parametrize("wrong", ["401", "404", "500", "503", "other", "empty"])
def test_only_home_assistants_own_answer_counts(plug: Plug, wrong: str) -> None:
    """An error page, or another device that has taken the server's address, is no answer."""
    plug.boot()
    plug.set(server=wrong)
    plug.run(3600)

    assert plug.titles == ["Server silent"]


def test_a_message_waits_for_the_internet(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server="down", internet="down")
    plug.run(5 * 3600)
    assert plug.titles == []
    plug.set(internet="up")
    plug.run(ROUND)

    assert plug.titles == ["Server silent"]
    # The outage's length when the message is sent, not when it was due.
    assert "for about 297 min" in plug.bodies[0]


def test_an_outage_that_ends_before_it_could_be_told_is_one_message(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server="down", internet="down")
    plug.run(3600)
    plug.set(server="up")
    plug.run(4 * 3600)
    assert plug.titles == []
    plug.set(internet="up")
    plug.run(3600)

    assert plug.titles == ["Server is back"]
    assert re.fullmatch(
        r"The server did not answer for about (59|60|61) min and answers again\."
        r" This could not be sent earlier\.",
        plug.bodies[0],
    )


def test_the_all_clear_waits_for_the_internet_and_keeps_the_length(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server="down")
    plug.run(3600)
    plug.set(server="up", internet="500")
    plug.run(4 * 3600)
    assert plug.titles == ["Server silent"]
    plug.set(internet="up")
    plug.run(3600)

    assert plug.titles == ["Server silent", "Server is back"]
    assert re.search(r"after about (59|60|61) min", plug.bodies[1])


@pytest.mark.parametrize("after", [ROUND, 10 * ROUND])
def test_a_restart_of_the_plug_during_an_outage_tells_it_once(plug: Plug, after: int) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server="down")
    plug.run(3600)
    assert plug.titles == ["Server silent"]
    plug.boot()
    plug.run(after)
    assert plug.titles == ["Server silent"]
    plug.set(server="up")
    plug.run(3600)

    # The length is not known to a plug that was restarted, so none is claimed.
    assert plug.bodies[1:] == ["The server answers again."]


def test_a_power_cut_of_the_home_is_no_outage(plug: Plug) -> None:
    """The plug is up first, then the router, then the server."""
    plug.set(wifi="disconnected", server="down", internet="down")
    plug.boot()
    plug.run(4 * MINUTE)
    plug.set(wifi="got ip", internet="up")
    plug.run(10 * MINUTE)
    plug.set(server="up")
    plug.run(3600)

    assert plug.titles == []


def test_the_plug_off_the_wifi_counts_nothing_and_forgets_nothing(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(wifi="connecting", server="down", internet="down")
    plug.run(24 * 3600)
    assert plug.titles == []
    assert len(plug.get("calls")) == 1
    plug.set(wifi="got ip", internet="up")
    plug.run(6 * ROUND)
    assert plug.titles == []
    plug.run(ROUND + 20)

    assert plug.titles == ["Server silent"]


def test_an_answer_slower_than_a_round_is_a_miss_and_never_counts_later(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server=f"slow {ROUND + 30}")
    plug.run(3600)
    assert plug.titles == ["Server silent"]
    plug.run(3600)
    assert plug.titles == ["Server silent"]
    plug.set(server="up")
    plug.run(3600)

    assert plug.titles == ["Server silent", "Server is back"]


def test_questions_that_never_end_do_not_pile_up(plug: Plug) -> None:
    plug.limit = 5
    plug.boot()
    plug.run(1)
    plug.set(server="never")
    plug.run(24 * 3600)

    assert plug.titles == ["Server silent"]
    # Half an hour with two open, then one more is asked: at most the firmware's five.
    assert plug.get("open") <= 5
    asked = [call["at"] for call in plug.get("calls") if call["method"] == "HTTP.GET"]
    assert asked[2] - asked[1] == ROUND
    assert asked[3] - asked[2] == 10 * ROUND


def test_two_lost_answers_do_not_blind_it(plug: Plug) -> None:
    plug.limit = 4  # the two lost ones keep their place
    plug.boot()
    plug.run(1)
    plug.set(server="never")
    plug.run(2 * ROUND)
    plug.set(server="up")
    plug.run(3600)
    assert plug.titles == ["Server silent", "Server is back"]
    asked = len(plug.get("calls"))
    plug.run(3600)

    assert len(plug.get("calls")) == asked + 3600 / ROUND
    assert len(plug.titles) == 2


def test_calls_the_plug_cannot_make_for_a_while_bring_no_false_alarm(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(broken=True)
    plug.run(3 * ROUND)
    plug.set(broken=False)
    plug.run(24 * 3600)

    assert plug.titles == []


def test_a_message_the_plug_could_not_send_goes_out_at_the_next_question(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(broken=True)
    plug.run(7 * ROUND)
    assert plug.titles == []
    plug.set(broken=False, server="down")
    plug.run(ROUND + 20)

    assert plug.titles == ["Server silent"]


def test_an_answer_after_ten_seconds_is_an_answer(plug: Plug) -> None:
    plug.boot()
    plug.set(server="slow 9")
    plug.run(24 * 3600)

    assert plug.titles == []


def test_a_message_that_is_never_acknowledged_is_tried_again(plug: Plug) -> None:
    plug.limit = 5  # what never ends keeps its place, up to the firmware's five
    plug.boot()
    plug.run(1)
    plug.set(server="down", internet="never")
    plug.run(3600 - ROUND)
    plug.set(internet="up")
    plug.run(3 * ROUND)

    assert plug.titles == ["Server silent"]


def test_a_server_that_comes_back_while_the_message_is_under_way(plug: Plug) -> None:
    plug.boot()
    plug.run(1)
    plug.set(server="down", internet=f"slow {ROUND + 20}")
    plug.run(7 * ROUND + 15)
    assert plug.titles == ["Server silent"]
    plug.set(server="up", internet="up")
    plug.run(3600)

    assert plug.titles == ["Server silent", "Server is back"]
    assert "answers again, after about" in plug.bodies[1]


def test_back_during_the_message_then_a_miss_does_not_claim_it_was_unsent(plug: Plug) -> None:
    """The first message arrives after the server is back, and the next question goes unanswered."""
    plug.boot()
    plug.run(1)
    plug.set(server="down", internet=f"slow {ROUND + 20}")
    plug.run(7 * ROUND + 15)
    plug.set(server="up")
    plug.run(ROUND)  # answered while the message is still under way
    plug.set(server="404", internet="up")
    plug.run(ROUND)

    assert plug.titles == ["Server silent", "Server is back"]
    assert plug.bodies[1].startswith("The server answers again, after about")


def test_the_dry_run_sends_both_messages_and_then_watches(plug: Plug) -> None:
    plug.boot(source(test=True))
    plug.run(2 * MINUTE)

    assert plug.titles == ["TEST: Server silent", "TEST: Server is back"]
    assert all(body.startswith("Only a test. ") for body in plug.bodies)
    assert any("DRY RUN PASSED" in line for line in plug.get("log"))
    # The outage is played with a page that does not exist; then the real one is asked.
    assert plug.get("calls")[0]["url"] == SERVER + "/dry-run-no-such-page"

    plug.run(3600)
    assert len(plug.titles) == 2
    plug.set(server="down")
    plug.run(3600)
    assert plug.titles[2:] == ["Server silent"]


def test_the_dry_run_does_not_pass_with_a_wrong_server_address(plug: Plug) -> None:
    plug.set(server="down")
    plug.boot(source(test=True))
    plug.run(5 * MINUTE)

    assert plug.titles == ["TEST: Server silent"]
    log = plug.get("log")
    assert any("DRY RUN NOT PASSED" in line for line in log)
    assert not any("DRY RUN PASSED" in line for line in log)
    plug.run(3600)  # left like this it watches all the same, so a power cut cannot blind it
    assert plug.titles == ["TEST: Server silent", "Server silent"]


def test_the_dry_run_does_not_pass_with_a_wrong_topic(plug: Plug) -> None:
    plug.set(internet="403")
    plug.boot(source(test=True))
    plug.run(10 * MINUTE)

    log = plug.get("log")
    assert any("Message not delivered (error 0, HTTP 403)" in line for line in log)
    assert not any("DRY RUN PASSED" in line for line in log)


def test_the_dry_run_clears_an_outage_told_before(plug: Plug) -> None:
    plug.boot()
    plug.set(server="down")
    plug.run(3600)
    plug.set(server="up")
    plug.boot(source(test=True))
    plug.run(2 * MINUTE)
    plug.boot()
    plug.run(3600)

    assert plug.titles == ["Server silent", "TEST: Server silent", "TEST: Server is back"]


@pytest.mark.parametrize("missing", ["server", "ntfy", "both"])
def test_without_its_values_it_says_so_and_asks_nothing(plug: Plug, missing: str) -> None:
    text = {
        "server": source(server="http://CHANGE-ME:8123"),
        "ntfy": source(ntfy="https://ntfy.sh/CHANGE-ME"),
        "both": SCRIPT.read_text(encoding="utf-8"),
    }[missing]
    plug.boot(text)
    plug.run(3600)

    assert plug.get("calls") == []
    assert ["STOPPED" in line for line in plug.get("log")] == [True]


def _all_states(plug: Plug) -> None:
    plug.boot(source(test=True))
    plug.run(3600)
    for server, internet in (("down", "down"), ("up", "down"), ("up", "404"), ("up", "up")):
        plug.set(server=server, internet=internet)
        plug.run(3600)
    plug.set(wifi="disconnected")
    plug.run(3600)


@pytest.mark.parametrize("secret", ["ntfy.example", "a-secret-topic", "192.0.2.10"])
def test_the_console_and_the_messages_never_hold_an_address(plug: Plug, secret: str) -> None:
    _all_states(plug)

    assert len(plug.get("log")) > 50
    assert plug.titles
    assert not [text for text in plug.get("log") + plug.bodies + plug.titles if secret in text]


def test_the_server_is_never_sent_the_topic_nor_ntfy_the_servers_address(plug: Plug) -> None:
    _all_states(plug)

    for call in plug.get("calls"):
        if call["method"] == "HTTP.GET":
            assert call["url"].startswith(SERVER + "/")
            assert set(call) == {"method", "at", "url", "timeout"}
        else:
            assert call["url"] == NTFY
            assert 0 < call["timeout"] <= 60
            assert "ssl_ca" not in call  # the plug's own list of authorities checks the receiver
