// "The server is silent" (work package 99, guide: docs/server-silent.md).
// Runs on a Shelly plug (written for firmware 2.2.2, Matter off). Every 3 minutes it asks the server whether
// Home Assistant answers. After 7 misses in a row (18 to 21 minutes) it sends one message to
// ntfy, and one more when the server answers again. It switches nothing and sets nothing.

// ---- Fill in these two and keep the quotes. NTFY is a secret: whoever knows it reads along.
var SERVER = "http://CHANGE-ME:8123";
var NTFY = "https://ntfy.sh/CHANGE-ME";
// true: each start begins with a dry run, two messages marked TEST. Set it to false afterwards.
// To change anything here: Stop, change, Save, Start.
var TEST = true;
// ----

var EVERY = 180;   // seconds between two questions
var MISSES = 7;    // unanswered in a row before the message
var PAGE = "/auth/providers";   // what Home Assistant's login page asks, without a login

var test = 0;          // 1: dry run, plays an outage; 2: dry run, asks the server; 0: watches
var misses = 0;
var since = null;      // uptime of the first miss, null when it is not known
var minutes = null;    // how long the outage lasted
var down = false;      // the outage's message was delivered (kept over a restart of the plug)
var owed = null;       // message not delivered yet: "down", "up", or "was" (down and up in one)
var questions = 0;     // questions whose answer is still to come
var stuck = 0;         // rounds in a row in which two questions were still open
var asked = 0;         // number of the newest question
var sending = 0;       // rounds a message has been under way

function say(text) {
  console.log("server-silent: " + text);
}

function lasted() {
  if (since === null) return null;
  return Math.max(1, Math.round((Shelly.getUptimeMs() - since) / 60000));
}

function body(what) {
  var time = what === "down" ? lasted() : minutes;
  var about = time === null ? "" : " about " + time + " min";
  if (what === "down") {
    return "The server has not answered" + (about ? " for" + about : "") +
      ". It is off, hangs, is not on the network, or Home Assistant does not run.";
  }
  if (what === "up") return "The server answers again" + (about ? ", after" + about : "") + ".";
  return "The server did not answer for" + about +
    " and answers again. This could not be sent earlier.";
}

function keep(value) {
  down = value;
  if (test > 0) return;
  try {
    Script.storage.setItem("down", value ? "1" : "0");
  } catch (e) {
    say("Not stored: after a restart of the plug a message may come twice.");
  }
}

function delivered(what) {
  say("Message delivered: " + what + ".");
  if (what === "down") {
    keep(true);
    if (owed === "was") owed = "up";    // it came back while the message was under way
  }
  if (what === "up") keep(false);
  if (owed === what) owed = null;
  if (test === 1) {
    test = 2;
    misses = 0;
    say("Dry run, part 2: asking the server.");
  } else if (test === 2 && what === "up") {
    test = 0;
    keep(false);
    say("DRY RUN PASSED. Watching now. Next: Stop, set TEST to false, Save, Start.");
  }
}

function sent(result, error, message, what) {
  sending = 0;
  if (error === 0 && result && result.code >= 200 && result.code < 300) {
    delivered(what);
  } else {
    // Numbers only: the error's text could hold the address.
    say("Message not delivered (error " + error + ", HTTP " + (result ? result.code : "-") +
      "). Tried again at the next question.");
  }
}

function send() {
  if (owed === null) return;
  if (sending > 0 && sending < 3) {   // give up on a sending that never ends
    sending++;
    return;
  }
  sending = 1;
  try {
    Shelly.call("HTTP.Request", {
      method: "POST",
      url: NTFY,
      timeout: 15,
      headers: {
        "Title": (test ? "TEST: " : "") + (owed === "down" ? "Server silent" : "Server is back"),
        "Priority": owed === "down" ? "high" : "default",
        "Content-Type": "text/plain"
      },
      body: (test ? "Only a test. " : "") + body(owed)
    }, sent, owed);
  } catch (e) {
    sending = 0;
    say("The plug could not send now. Tried again at the next question.");
  }
}

function answers() {
  say("The server answers.");
  if (misses > 0 && (down || owed === "down")) minutes = lasted();
  if (down) owed = "up";
  else if (owed === "down") owed = "was";
  misses = 0;
  since = null;
}

function silent(why) {
  misses++;
  if (misses === 1 && !down) since = Shelly.getUptimeMs();
  say("No answer, " + misses + " in a row (" + why + "). Message after " + MISSES + ".");
  if (misses < MISSES) return;
  if (test === 2) {
    say("DRY RUN NOT PASSED: no answer at SERVER. Stop, correct it, Save, Start.");
    test = 0;
    down = false;
    misses = 0;
    return;
  }
  owed = down ? null : "down";
}

function answered(result, error, message, number) {
  if (questions > 0) questions--;
  if (number !== asked) return;    // too late: its round was counted as a miss
  asked++;
  // The text tells Home Assistant from another device that has taken the server's address.
  if (error === 0 && result && result.code === 200 && result.body &&
      result.body.indexOf('"providers"') >= 0) {
    answers();
  } else {
    silent("error " + error + ", HTTP " + (result ? result.code : "-"));
  }
  send();
}

function ask() {
  var wifi = Shelly.getComponentStatus("wifi");
  if (wifi && wifi.status !== "got ip") {
    say("The plug itself is not on the Wi-Fi: not counted.");
    return;
  }
  if (questions > 0) {
    silent("the last question is still open");
    asked++;
    send();
    if (questions > 1) {           // never more than two open
      stuck++;
      if (stuck < 10) return;
      questions = 0;               // half an hour: their answers are lost, so ask anew
    }
  }
  stuck = 0;
  questions++;
  try {
    Shelly.call("HTTP.GET", {
      url: SERVER + (test === 1 ? "/dry-run-no-such-page" : PAGE),
      timeout: 10
    }, answered, asked);
  } catch (e) {
    questions--;
    silent("the plug could not ask");
    send();
  }
}

function round() {
  Timer.set((test ? 5 : EVERY) * 1000, false, round);
  ask();
}

function start() {
  if (SERVER.indexOf("CHANGE-ME") >= 0 || NTFY.indexOf("CHANGE-ME") >= 0) {
    say("STOPPED: fill in SERVER and NTFY at the top. Stop, change, Save, Start.");
    return;
  }
  down = Script.storage.getItem("down") === "1";
  if (TEST) {
    test = 1;
    down = false;
    say("Dry run, part 1: playing a silent server. Two messages follow within a few minutes.");
  } else {
    say("Watching, a question every " + EVERY / 60 + " minutes.");
  }
  round();
}

start();
