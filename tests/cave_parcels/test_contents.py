"""What is in a parcel (concept section 19.3, P11): the forms read, the cleaning of a stranger's
text, what a record keeps and which text a line shows. Every name and item is invented."""

# ruff: noqa: RUF001 (the typographic quotes are the messages's own)

from __future__ import annotations

import time
from dataclasses import replace
from datetime import date, timedelta

import pytest

from custom_components.cave_parcels.contents import MAX_TEXT, Contents, clean, from_stored
from custom_components.cave_parcels.ledger import (
    Key,
    Record,
    apply,
    detailed,
    lines,
    sweep,
    text_keys,
)
from custom_components.cave_parcels.parser import Report, parse

from . import messages as m

TODAY = m.SENT.date()


def read(mail: m.Mail, *, plain: bool = True) -> Report:
    report = parse(
        mail.sender, mail.subject, mail.text, mail.sent, m.ZONE, details=True, plain=plain
    )
    assert report is not None, mail.subject
    return report


def contents(mail: m.Mail) -> Contents | None:
    return read(mail).contents


def amazon(subject: str) -> Contents | None:
    return contents(replace(m.AMAZON_DISPATCHED, subject=subject))


@pytest.mark.parametrize(
    ("subject", "item", "pieces", "more"),
    [
        ("Dispatched: ‘Blue Lamp...’", "Blue Lamp...", None, None),
        ('Out for delivery: "Blue Lamp"', "Blue Lamp", None, None),
        ("Delivered: 'Blue Lamp'", "Blue Lamp", None, None),
        ("Versendet: “Blaue Lampe”", "Blaue Lampe", None, None),
        ("In Zustellung: „Blaue Lampe“", "Blaue Lampe", None, None),
        ("Geliefert: ‚Blaue Lampe‘", "Blaue Lampe", None, None),
        ("Zugestellt: «Blaue Lampe»", "Blaue Lampe", None, None),
        ("Dispatched: 2 ‘Blue Lamp’", "Blue Lamp", 2, None),
        ("Dispatched: ‘Blue Lamp’ and 1 more item", "Blue Lamp", None, 1),
        ('Dispatched: 3 "Blue Lamp" and 2 more items', "Blue Lamp", 3, 2),
        ("Dispatched: ‘Men’s Shoe Brush’ and 1 more item", "Men’s Shoe Brush", None, 1),
        ("Dispatched: ‘Boys’ Lamp’", "Boys’ Lamp", None, None),
        # A rest of another form gives the item without a number of further ones.
        ("Versendet: „Blaue Lampe“ und 1 weiterer Artikel", "Blaue Lampe", None, None),
        ("Versendet: „Blaue Lampe“ (Ersatz)", "Blaue Lampe", None, None),
        ("Dispatched: ‘Blue Lamp’ and 1 more item.", "Blue Lamp", None, 1),
    ],
)
def test_amazons_item(subject: str, item: str, pieces: int | None, more: int | None) -> None:
    assert amazon(subject) == Contents(item=item, pieces=pieces, more=more)


@pytest.mark.parametrize(
    "subject",
    [
        "Dispatched: Blue Lamp",  # no quote
        "Dispatched: ‘Blue Lamp",  # not closed
        "Dispatched: ‘Boys’ Lamp",  # the only closing quote is an apostrophe
        "Dispatched: Blue Lamp’",  # not opened
        "Dispatched: ‘’",
        "Dispatched: two ‘Blue Lamp’",  # something else in front
        "Dispatched: „Blaue Lampe'",  # closed by another kind
        # A second quoted part can name who got the parcel: no item at all.
        'Delivered: "Blue Lamp" left with "Max Muster, Musterstr. 1"',
        "Versendet: „Blaue Lampe“ an „Max Muster“",
        "Dispatched: ‘Blue Lamp’ to ‘Max Muster’",
        'Versendet: „Blaue Lampe“ für Max Muster, "Musterstr. 1"',
        'Delivered: "Blue Lamp", "Max Muster"',
        "Zugestellt: «Blaue Lampe» an Max «Muster»",
        "Dispatched: 'Kids' 'Night' Lamp'",
        'Dispatched: "27" Monitor"',
        # Without a blank beside the inner quotes.
        "Zugestellt: „Blaue Lampe“, Empfänger:„Max Muster“",
        'Delivered: "Blue Lamp"/"Max Muster"',
        'Delivered: "Blue Lamp","Max Muster"',
        "Zugestellt: „Blaue Lampe“(„Max Muster“)",
        "Zugestellt: «Blaue Lampe»/«Max Muster»",
        "Delivered: ‘Blue Lamp’/‘Max Muster’",
        "Delivered: 'Blue Lamp'/'Max Muster'",
        # The inner quotes in their full-width form.
        "Delivered: ‘Blue Lamp to \N{FULLWIDTH QUOTATION MARK}Max’",
        "Delivered: ‘Blue Lamp to \N{FULLWIDTH APOSTROPHE}Max’",
    ],
)
def test_a_broken_amazon_subject_is_unknown(subject: str) -> None:
    assert amazon(subject) is None


@pytest.mark.parametrize(
    ("mail", "sender"),
    [
        (m.DPD_ANNOUNCED, "Beispiel GmbH"),
        (m.DPD_ANNOUNCED.changed("Beispiel GmbH", "Muster-Versand (NL)"), "Muster-Versand (NL)"),
        (m.HERMES_ANNOUNCED, "Beispielshop"),
        (m.HERMES_ANNOUNCED.changed("Beispielshop", "A-B Versand (NL)"), "A-B Versand (NL)"),
        (m.HERMES_NEIGHBOUR, "Beispielshop"),
        (m.HERMES_LATER, "Beispielshop"),
        (m.HERMES_TODAY, "Beispielshop"),  # from the text: the subject names nobody
        (m.DHL_SOON, "Beispielshop"),
        (m.DHL_LATER, "Beispielshop"),
        (m.UPS_TOMORROW, "EXAMPLE SPA"),
        (m.UPS_LATER, "EXAMPLE LTD"),
    ],
)
def test_the_sender_of_the_other_carriers(mail: m.Mail, sender: str) -> None:
    assert contents(mail) == Contents(sender=sender)


@pytest.mark.parametrize(
    "mail",
    [
        m.DPD_ANNOUNCED.changed("Versender & Paketnummer:", "Absender & Paketnummer:"),
        m.DPD_ANNOUNCED.changed("Beispiel GmbH\n", ""),
        m.HERMES_AGAIN,
        m.HERMES_TODAY.changed("von *Beispielshop* ist", "von ist"),
        m.HERMES_TODAY.changed("deine Sendung von *Beispielshop*", "deine Sendung"),
        m.DHL_LATER.changed("Ihre Beispielshop Sendung", "Ihre Sendung"),
        m.DHL_LATER.changed("Ihre Beispielshop Sendung", "die Beispielshop Sendung"),
        m.UPS_TOMORROW.changed("From *EXAMPLE SPA*", "From"),
        m.UPS_TOMORROW.changed("From *EXAMPLE SPA*", "Sent from EXAMPLE SPA"),
        m.UPS_TOMORROW.changed("From *EXAMPLE SPA*", "From " + "a " * 200),
        m.UPS_NOTICE,
    ],
    ids=lambda mail: mail.subject[:30],
)
def test_without_its_form_the_sender_is_unknown(mail: m.Mail) -> None:
    assert contents(mail) is None


# A changed wording of a carrier must not put the recipient into the sender: invented names.
_WHO = "Max Muster, Musterstr. 1, 12345 Musterstadt"
_HERMES_LINE = "deine Sendung von *Beispielshop* ist unterwegs"
_DPD_LINES = "Versender & Paketnummer:\nBeispiel GmbH\n"
_UPS_LINE = "From *EXAMPLE SPA*"


def _hermes(written: str) -> m.Mail:
    """A message whose subject names nobody: the sender can only come from the text."""
    return m.HERMES_TODAY.changed(_HERMES_LINE, written)


def _dpd(written: str) -> m.Mail:
    return m.DPD_ANNOUNCED.changed(_DPD_LINES, written)


def _ups(written: str) -> m.Mail:
    return m.UPS_TOMORROW.changed(_UPS_LINE, written)


@pytest.mark.parametrize(
    "mail",
    [
        # Across the end of a sentence or of a line, and into a greeting.
        _hermes(f"deine Sendung von Beispielshop.\n\nHallo {_WHO}, sie ist unterwegs"),
        _hermes("deine Sendung von Beispielshop\n\nHallo Max Muster, sie ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Hallo Max Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop\nist unterwegs"),
        _hermes("deine Sendung von Beispiel\nshop ist unterwegs"),
        _hermes("deine Sendung von Beispielshop. Sie ist unterwegs"),
        _hermes("deine Sendung von Beispielshop, die ist unterwegs"),
        _hermes("deine Sendung von Beispielshop für Max Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop an Max Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Empfänger Max Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Recipient Max Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Musterweg 7 ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Musterstraße ist unterwegs"),
        _hermes("deine Sendung von Beispielshop 12345 Musterstadt ist unterwegs"),
        _hermes("deine Sendung von Beispielshop max@muster.invalid ist unterwegs"),
        _hermes("deine Sendung von " + "Beispiel " * 8 + "ist unterwegs"),
        # DPD: only the one line between the label and the number.
        _dpd(f"Versender & Paketnummer:\nBeispiel GmbH\nEmpfänger: {_WHO}\n"),
        _dpd(f"Versender & Paketnummer:\nEmpfänger: {_WHO}\n"),
        _dpd("Versender & Paketnummer:\nBeispiel GmbH\nMax Muster\n"),
        _dpd("Versender & Paketnummer: Beispiel GmbH\n"),
        _dpd("Versender & Paketnummer:\nHerrn Max Muster\n"),
        _dpd("Versender & Paketnummer:\nMusterstraße\n"),
        # UPS: a line that is the sender's and nothing else.
        _ups("From tomorrow on we deliver to Max Muster"),
        _ups("From Tomorrow On We Deliver To Max Muster"),
        _ups("From Monday"),
        _ups("From EXAMPLE SPA to Max Muster"),
        _ups("From EXAMPLE SPA for you"),
        _ups("From EXAMPLE SPA, Musterstr. 1"),
        _ups("From EXAMPLE SPA 12345 Musterstadt"),
        _ups("From Example Shop delivered to Max Muster"),
        _ups("From the desk of Max Muster"),
        # A link with a line end in it must not join the two lines.
        _hermes("deine Sendung von Beispiel <http://x.invalid/\ny> ist unterwegs"),
        # A label with something else on its line is not the label.
        _dpd("Versender & Paketnummer: siehe unten\nBeispiel GmbH\n"),
        _ups("From EXAMPLE SPA with love"),
        _ups("From Alpha Beta Gamma Delta Epsilon Zeta Eta"),
        _ups("Shipped From EXAMPLE SPA"),
        # Who took it, and words of the recipient.
        _hermes("deine Sendung von Beispielshop bei Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop zu Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop nach Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop deinem Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Nachbarin Muster ist unterwegs"),
        _hermes("deine Sendung von 7 Musterweg ist unterwegs"),
        # One word of the net each, with nothing else that would refuse it.
        _hermes("deine Sendung von Beispielshop max@muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Address Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Adresse Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop c/o Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop D-12345 ist unterwegs"),
        _hermes("deine Sendung von Beispielshop to Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop for Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop du Muster ist unterwegs"),
        _hermes("deine Sendung von Beispielshop dich ist unterwegs"),
        _hermes("deine Sendung von Beispielshop dir ist unterwegs"),
        _hermes("deine Sendung von Beispielshop you ist unterwegs"),
        _hermes("deine Sendung von Beispielshop we ist unterwegs"),
        _hermes("deine Sendung von Beispielshop wir ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Muster str ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Mustergasse ist unterwegs"),
        _hermes("deine Sendung von Beispielshop Musterallee ist unterwegs"),
        # Dates and times.
        _ups("From 14 April"),
        _ups("From 2 PM"),
        _ups("From 2pm"),
        _ups("From Next Monday"),
        _ups("From 14/04"),
        _ups("From Mid April"),
        _ups("From Today"),
        _ups("From Your Shop"),
        _ups("From Next Week"),
        # A line longer than any name's is not looked at.
        _hermes("deine Sendung von Beispielshop ist unterwegs " + "x " * 150),
    ],
    ids=range(68),
)
def test_a_changed_wording_gives_no_sender_and_no_part_of_one(mail: m.Mail) -> None:
    assert contents(mail) is None


@pytest.mark.parametrize(
    "written",
    [
        "Hallo Max Muster",
        "Dear Max Muster",
        "Liebe Erika Muster",
        "Beispielshop. Hallo",
        "Beispiel.example GmbH",
        "Muster GmbH, Berlin",
        "Ｈａｌｌｏ Max Muster",  # full-width letters read the same
    ],
)
def test_the_second_net_holds_in_a_subject_too(written: str) -> None:
    for mail in (m.HERMES_ANNOUNCED, m.DHL_SOON):
        assert read(mail.changed("Beispielshop", written)).contents is None


@pytest.mark.parametrize(
    ("mail", "sender"),
    [
        (_hermes("deine Sendung von Beispielshop ist unterwegs\nHallo Max Muster"), "Beispielshop"),
        (_hermes("deine Sendung von Beispiel & Co <http://x.invalid/y> ist da"), "Beispiel & Co"),
        (_dpd("Versender & Paketnummer:\n\n  Beispiel GmbH  \n\n"), "Beispiel GmbH"),
        (_ups("From eBay Muster-Shop & Sohn"), "eBay Muster-Shop & Sohn"),
        (m.HERMES_TODAY.changed("Beispielshop", "3Muster"), "3Muster"),
        (
            replace(m.HERMES_TODAY, subject="Deine Sendung von Musterladen kommt heute."),
            "Musterladen",
        ),
    ],
    ids=["hermes", "hermes-link", "dpd", "ups", "digit-in-name", "kommt"],
)
def test_a_name_on_its_own_line_is_read(mail: m.Mail, sender: str) -> None:
    assert contents(mail) == Contents(sender=sender)


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("Beispiel GmbH & Co. KG", "Beispiel GmbH & Co. KG"),
        ("Beispiel GmbH & Co. KGaA", "Beispiel GmbH & Co. KGaA"),
        ("Beispiel GmbH & Co. OHG", "Beispiel GmbH & Co. OHG"),
        ("Beispiel AG & Co. KG", "Beispiel AG & Co. KG"),
        ("Beispiel & Co.", "Beispiel & Co."),
        ("Beispiel e.K.", "Beispiel e.K."),
        ("Beispiel e.K", "Beispiel e.K."),
        ("Beispiel e.V.", "Beispiel e.V."),
        ("Example Inc.", "Example Inc."),
        ("Example, INC.", "Example Inc."),
        ("Example Ltd.", "Example Ltd."),
        ("Example Co., Ltd.", "Example Co., Ltd."),
        ("Esempio S.p.A.", "Esempio S.p.A."),
        ("Esempio S.r.l.", "Esempio S.r.l."),
        ("Exemple S.A.S.", "Exemple S.A.S."),
        ("Voorbeeld B.V.", "Voorbeeld B.V."),
        ("Przyklad Sp. z o.o.", "Przyklad Sp. z o.o."),
    ],
)
def test_a_legal_form_at_the_end_is_kept(written: str, shown: str) -> None:
    mails = (
        replace(m.HERMES_TODAY, subject=f"Deine Sendung von {written} kommt heute."),
        _hermes(f"deine Sendung von {written} ist unterwegs"),
        _dpd(f"Versender & Paketnummer:\n{written}\n"),
        _ups(f"From {written}"),
    )
    for mail in mails:
        assert contents(mail) == Contents(sender=shown), mail.text


@pytest.mark.parametrize(
    "written",
    [
        "Beispiel GmbH & Co. KG Max Muster",
        "Shop. Hallo Max Muster e.K.",
        "Shop für Max Muster Inc.",
        "Max, Inc. Muster",
        "Shop Inc. e.K.",
        "Hallo Max, Inc.",
        "Inc.",
        # Letters that only look like those of a form: no text, and the parcel stays in the list.
        "Shop \N{LATIN SMALL LETTER DOTLESS I}nc.",
        "Shop \N{LATIN SMALL LETTER LONG S}.p.A.",
        ", Ltd.",
    ],
)
def test_a_legal_form_opens_no_door(written: str) -> None:
    for mail in (
        _hermes(f"deine Sendung von {written} ist unterwegs"),
        _dpd(f"Versender & Paketnummer:\n{written}\n"),
        _ups(f"From {written}"),
    ):
        assert contents(mail) is None, mail.text


def test_html_alone_gives_no_sender_from_the_text() -> None:
    for mail in (m.DPD_ANNOUNCED, m.HERMES_TODAY, m.UPS_TOMORROW):
        assert read(mail, plain=False).contents is None
        lines_as_html = "<p>" + mail.text.replace("\n", "</p><p>") + "</p>"
        assert read(replace(mail, text=lines_as_html)).contents is None
    # The subject is a line of its own whatever the text is.
    assert read(m.HERMES_ANNOUNCED, plain=False).contents == Contents(sender="Beispielshop")


def test_ups_reads_its_line_from_the_plain_text_alone() -> None:
    html = replace(
        m.UPS_TOMORROW, text=f"<html><body>\nFrom EXAMPLE SPA\n</body></html> {m.UPS_OTHER}"
    )
    assert read(html).contents is None
    assert read(m.UPS_TOMORROW, plain=False).contents is None  # decoded from the HTML part
    # An HTML part without any tag the parser knows: only ``plain`` tells.
    bare = replace(m.UPS_TOMORROW, text=f"<b>x</b>\nFrom EXAMPLE SPA\n{m.UPS_OTHER}")
    assert read(bare).contents == Contents(sender="EXAMPLE SPA")
    assert read(bare, plain=False).contents is None


def test_a_carrier_that_names_amazon_takes_no_sender_from_the_message() -> None:
    report = read(m.DHL_ANNOUNCED)
    assert report.amazon
    assert report.contents is None


def test_without_details_nothing_is_taken_out() -> None:
    for mail in (m.AMAZON_DISPATCHED, m.DPD_ANNOUNCED, m.HERMES_ANNOUNCED, m.UPS_TOMORROW):
        report = parse(mail.sender, mail.subject, mail.text, mail.sent, m.ZONE)
        assert report is not None
        assert report.contents is None


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        ("a\x00b\x07c", "abc"),
        ("‮evil‬ ⁦lamp⁩‏", "evil lamp"),
        ("zero​width⁠ and ﻿ tags\U000e0041", "zerowidth and tags"),
        ("lone \udcff surrogate", "lone surrogate"),
        ("  many \n\t lines  again ", "many lines again"),
        ("z" + "̖" * 40 + "a", "z̖̖a"),
        ("<b>bold</b> [x](javascript:alert(1))", "<b>bold</b> [x](javascript:alert(1))"),
        ("{{ states('person.alex') }}", "{{ states('person.alex') }}"),
        ("L" * 80, "L" * 80),
        ("L" * 81, "L" * 79 + "…"),
        ("L" * 10_000, "L" * 79 + "…"),
    ],
)
def test_a_strangers_text_is_cleaned(written: str, shown: str) -> None:
    assert clean(written) == shown


@pytest.mark.parametrize(
    "written",
    [
        "",
        " \n ",
        "‮​",
        "see http://x.invalid",
        "ftp://x",
        "go to WWW.x.invalid",
        "ww‍w.x.invalid",  # the invisible character goes first
        "a" * 200 + " https://x.invalid",  # behind the cut
        "go to ｗｗｗ．x．invalid",  # full-width letters and dot
        "see http：//x.invalid",
    ],
)
def test_a_text_with_an_address_or_with_nothing_is_dropped(written: str) -> None:
    assert clean(written) is None


def test_the_parser_cleans_and_cuts() -> None:
    found = amazon("Dispatched: ‘‮Blue <br> Lamp\x00 " + "x" * 200 + "’")
    assert found is not None
    assert found.item is not None
    assert len(found.item) == MAX_TEXT
    assert found.item.startswith("Blue")
    assert "<br>" not in found.item  # the message's markup is stripped as everywhere
    assert amazon("Dispatched: ‘see www.x.invalid’") is None


def test_a_long_line_costs_no_time() -> None:
    # A sender can be forged: a line of a megabyte of blanks must not keep the server busy.
    text = "From a" + " " * 1_000_000 + "b\n" + m.UPS_TOMORROW.text
    assert contents(replace(m.UPS_TOMORROW, text=text)) == Contents(sender="EXAMPLE SPA")


def test_many_lines_of_blanks_cost_no_time() -> None:
    # Each line is short enough to be read. With a pattern whose time grows with the square of the
    # blanks this message takes about ten seconds, in which Home Assistant would stand still.
    text = ("From A" + " " * 285 + "b\n") * 1_700 + m.UPS_TOMORROW.text
    began = time.process_time()
    assert contents(replace(m.UPS_TOMORROW, text=text)) == Contents(sender="EXAMPLE SPA")
    assert time.process_time() - began < 2


def test_blanks_before_a_legal_form_are_joined() -> None:
    mail = m.UPS_TOMORROW.changed("EXAMPLE SPA", "EXAMPLE ,  \t Inc.")
    assert contents(mail) == Contents(sender="EXAMPLE Inc.")


@pytest.mark.parametrize(
    "stored",
    [
        None,
        "Blue Lamp",
        ["Blue Lamp"],
        {},
        {"item": 7, "sender": ["x"]},
        {"item": "http://x.invalid"},
    ],
)
def test_a_stored_field_that_cannot_be_read_is_no_text(stored: object) -> None:
    assert from_stored(stored) is None


def test_a_stored_text_is_cleaned_again() -> None:
    found = from_stored({"item": "‮Lamp\x00" + "x" * 200, "pieces": "2", "more": True})
    assert found is not None
    assert found.item is not None
    assert found.item.startswith("Lampx")
    assert len(found.item) == MAX_TEXT
    assert (found.pieces, found.more) == (None, None)


def _records(*mails: m.Mail) -> dict[Key, Record]:
    records: dict[Key, Record] = {}
    for mail in mails:
        apply(records, read(mail))
    return records


ORDER_2 = "000-0000000-0000002"
DHL_2 = "JJD000000000000000002"


def _amazon_mail(item: str, order: str = m.ORDER, *, hours: int = 0) -> m.Mail:
    mail = m.AMAZON_DISPATCHED.changed(m.ORDER, order)
    return replace(mail, subject=f"Dispatched: ‘{item}’", sent=m.SENT + timedelta(hours=hours))


def _dhl(number: str = m.DHL_NUMBER, *, hours: int = 1) -> m.Mail:
    mail = m.DHL_ANNOUNCED.changed(m.DHL_NUMBER, number)
    return replace(mail, sent=m.SENT + timedelta(hours=hours))


def told(records: dict[Key, Record], today: date = TODAY) -> list[tuple[object, ...]]:
    return [
        (line["carrier"], line["item"], line["sender"], line["maybe"])
        for line in detailed(records, today, b"")
    ]


def test_one_amazon_and_one_dhl_parcel_are_one_sure_line() -> None:
    records = _records(_amazon_mail("Blue Lamp"), _dhl())
    assert told(records) == [("dhl", "Blue Lamp", "Amazon", False)]


def test_two_and_two_are_only_maybe() -> None:
    records = _records(
        _amazon_mail("Blue Lamp"),
        _amazon_mail("Red Pot", ORDER_2, hours=1),
        _dhl(hours=2),
        _dhl(DHL_2, hours=3),
    )
    assert [(item, maybe) for _, item, _, maybe in told(records)] == [
        ("Blue Lamp", True),
        ("Red Pot", True),
    ]


@pytest.mark.parametrize("second", ["amazon", "dhl"])
def test_a_second_candidate_on_either_side_makes_it_maybe(second: str) -> None:
    extra = _amazon_mail("Red Pot", ORDER_2, hours=2) if second == "amazon" else _dhl(DHL_2)
    records = _records(_amazon_mail("Blue Lamp"), _dhl(), extra)
    paired = [line for line in told(records) if line[0] == "dhl" and line[1] == "Blue Lamp"]
    assert [line[3] for line in paired] == [True]
    # The one without a pair is sure of what it says.
    assert [line[3] for line in told(records) if line not in paired] == [False]


def test_a_carriers_line_without_a_pair_says_amazon() -> None:
    assert told(_records(_dhl())) == [("dhl", None, "Amazon", False)]


def test_a_message_without_a_text_keeps_the_one_before_and_an_older_one_changes_nothing() -> None:
    first = m.DPD_ANNOUNCED
    later = replace(m.DPD_TODAY.changed("Beispiel GmbH\n", ""), sent=m.SENT + timedelta(hours=1))
    older = replace(
        m.DPD_ANNOUNCED.changed("Beispiel GmbH", "Older Shop"), sent=m.SENT - timedelta(hours=1)
    )
    records = _records(first, later, older)
    assert told(records) == [("dpd", None, "Beispiel GmbH", False)]
    records = _records(
        first,
        replace(m.DPD_TODAY.changed("Beispiel GmbH", "Newer Shop"), sent=m.SENT + timedelta(1)),
    )
    assert told(records) == [("dpd", None, "Newer Shop", False)]


def test_the_item_stays_while_the_carriers_parcel_waits_in_a_shop() -> None:
    waiting = replace(
        m.DHL_SOON.changed(
            "Beispielshop Sendung wird gleich zugestellt",
            "Amazon Sendung liegt zur Abholung bereit",
        ),
        sent=m.SENT + timedelta(hours=1),
    )
    records = _records(_amazon_mail("Blue Lamp"), waiting)
    later = TODAY + timedelta(days=8)  # Amazon's half is past its day and has left
    sweep(records, later, 3, m.ZONE)
    assert records[("amazon", m.ORDER)].left is not None
    assert told(records, later) == [("dhl", "Blue Lamp", "Amazon", False)]
    assert text_keys(records, later) == {("amazon", m.ORDER)}


def test_the_entitys_lines_never_hold_a_text() -> None:
    records = _records(_amazon_mail("Blue Lamp"), m.DPD_ANNOUNCED, _dhl())
    for line in lines(records, TODAY):
        assert set(line.to_dict()) == {
            *("carrier", "status", "day", "day_latest", "from", "until", "overdue", "unread"),
        }
    assert "Blue Lamp" not in repr(records)
    assert "Beispiel GmbH" not in repr(records)
    assert "Blue Lamp" not in repr(read(_amazon_mail("Blue Lamp")))


def test_a_record_with_and_without_contents_loads_and_an_older_release_reads_it() -> None:
    records = _records(_amazon_mail("Blue Lamp"))
    (record,) = records.values()
    stored = record.to_dict()
    assert stored["contents"]["item"] == "Blue Lamp"
    assert Record.from_dict(stored) == record
    before = {key: value for key, value in stored.items() if key != "contents"}
    assert Record.from_dict(before) == replace(record, contents=None)
    # The release before reads by name and drops what it does not know.
    assert set(before) == set(replace(record, contents=None).to_dict())
    for broken in ("x", 7, {"item": 7}, [1]):
        assert Record.from_dict(stored | {"contents": broken}) == replace(record, contents=None)
