"""One message gives at most one report (concept section 19.3, P3 to P5). No Home Assistant."""

import re
from datetime import date, datetime, time, timedelta

import pytest

from custom_components.cave_parcels.parser import MAX_SOURCE, Report, mention, normalise, parse

from . import messages as m

TODAY = date(2026, 4, 13)
TOMORROW = date(2026, 4, 14)
LATER = date(2026, 4, 15)


def read(mail: m.Mail) -> Report | None:
    return parse(mail.sender, mail.subject, mail.text, mail.sent, m.ZONE)


def told(mail: m.Mail) -> tuple[object, ...]:
    report = read(mail)
    assert report is not None, mail.subject
    return (
        report.carrier,
        report.status,
        report.day,
        report.day_latest,
        report.start,
        report.until,
    )


@pytest.mark.parametrize(
    ("mail", "expected"),
    [
        (m.DHL_ANNOUNCED, ("dhl", "announced", TOMORROW, None, None, None)),
        (m.DHL_TODAY, ("dhl", "out_for_delivery", TODAY, None, None, None)),
        (m.DHL_DELIVERED, ("dhl", "delivered", None, None, None, None)),
        (m.DHL_LETTERBOX, ("dhl", "delivered", None, None, None, None)),
        (m.DHL_TRACKED, ("dhl", "out_for_delivery", TODAY, None, time(14, 10), time(15, 40))),
        (m.HERMES_ANNOUNCED, ("hermes", "announced", TOMORROW, None, None, None)),
        (m.HERMES_TODAY, ("hermes", "out_for_delivery", TODAY, None, time(14), time(16))),
        (m.HERMES_READY, ("hermes", "ready_for_pickup", None, None, None, None)),
        (m.HERMES_AGAIN, ("hermes", "not_delivered", None, None, None, None)),
        (m.DPD_ANNOUNCED, ("dpd", "announced", TOMORROW, date(2026, 4, 15), None, None)),
        (m.DPD_TODAY, ("dpd", "out_for_delivery", TODAY, None, time(14), time(16))),
        (m.DPD_DELIVERED, ("dpd", "delivered", None, None, None, None)),
        (m.DPD_FAILED, ("dpd", "not_delivered", None, None, None, None)),
        (m.UPS_NOTICE, ("ups", "announced", TOMORROW, None, None, time(12))),
        (m.UPS_TOMORROW, ("ups", "announced", TOMORROW, None, time(9), time(13))),
        (m.UPS_DELIVERED, ("ups", "delivered", None, None, None, None)),
        (m.AMAZON_DISPATCHED, ("amazon", "announced", TOMORROW, None, None, None)),
        (m.AMAZON_WEEKDAY, ("amazon", "announced", date(2026, 4, 16), None, None, None)),
        (m.AMAZON_DATE, ("amazon", "announced", date(2026, 4, 28), None, None, None)),
        (
            m.AMAZON_DATES,
            ("amazon", "announced", date(2026, 4, 28), date(2026, 5, 2), None, None),
        ),
        (m.AMAZON_OUT, ("amazon", "out_for_delivery", TODAY, None, time(14), time(16))),
        (m.AMAZON_DELIVERED, ("amazon", "delivered", None, None, None, None)),
        (m.AMAZON_GERMAN, ("amazon", "out_for_delivery", TODAY, None, None, None)),
        (
            m.AMAZON_GERMAN_WINDOW,
            ("amazon", "out_for_delivery", TODAY, None, time(13, 30), time(16, 30)),
        ),
        (m.DHL_SOON, ("dhl", "out_for_delivery", TODAY, None, None, None)),
        (m.DHL_TO_SHOP, ("dhl", "announced", None, None, None, None)),
        (m.DHL_LATER, ("dhl", "announced", LATER, None, None, None)),
        (m.HERMES_TO_SHOP, ("hermes", "announced", TOMORROW, None, None, None)),
        (m.HERMES_AT_THE_DOOR, ("hermes", "delivered", None, None, None, None)),
        (m.HERMES_NEIGHBOUR, ("hermes", "delivered", None, None, None, None)),
        (m.HERMES_LATER, ("hermes", "announced", LATER, None, None, None)),
        (m.DPD_NEXT_DAY, ("dpd", "announced", TOMORROW, None, None, None)),
        (m.DPD_TO_SHOP, ("dpd", "announced", TOMORROW, date(2026, 4, 15), None, None)),
        (m.DPD_READY, ("dpd", "ready_for_pickup", None, None, None, None)),
        (m.UPS_LATER, ("ups", "announced", LATER, None, time(14), time(18))),
        (m.UPS_LATER_GERMAN, ("ups", "announced", LATER, None, None, None)),
        (m.UPS_UNCLEAR, ("ups", "announced", None, None, None, None)),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_each_kind_of_message(mail: m.Mail, expected: tuple[object, ...]) -> None:
    assert told(mail) == expected


@pytest.mark.parametrize(
    ("mail", "number"),
    [
        (m.DHL_ANNOUNCED, m.DHL_NUMBER),
        (m.HERMES_ANNOUNCED, m.HERMES_NUMBER),
        (m.HERMES_TODAY, m.HERMES_SHORT),
        (m.DPD_ANNOUNCED, m.DPD_NUMBER),
        (m.UPS_NOTICE, m.UPS_NUMBER),
        (m.UPS_TOMORROW, m.UPS_OTHER),
        (m.AMAZON_OUT, m.ORDER),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_the_number_is_the_parcels(mail: m.Mail, number: str) -> None:
    report = read(mail)
    assert report is not None
    assert report.number == number


@pytest.mark.parametrize(
    ("mail", "old", "new"),
    [
        (m.DHL_ANNOUNCED, "Dienstag", "Mittwoch"),  # the weekday disagrees
        (m.DHL_ANNOUNCED, "14.04.", "04.14."),  # month first
        (m.HERMES_ANNOUNCED, "Dienstag, 14.04.2026", "Freitag, 14.04.2026"),
        (m.HERMES_ANNOUNCED, "14.04.2026", "2026.04.14"),
        (m.UPS_NOTICE, "Dienstag, 14/04/2026", "Montag, 14/04/2026"),
        (m.UPS_TOMORROW, "14/04/2026", "04/14/2026"),
        (m.DPD_ANNOUNCED, "in 1-2 Werktagen", "bald"),
        (m.AMAZON_OUT, "Arriving today 2 pm - 4 pm", "Arriving soon 2 pm - 4 pm"),
        (m.AMAZON_DATE, "28 April", "31 April"),  # no such day
        (m.AMAZON_DATE, "28 April", "28 June"),  # too far ahead
        (m.AMAZON_DATE, "28 April", "April 28"),  # month first
        (m.AMAZON_DATE, "28 April", "28 April - soon"),
        (m.AMAZON_DATES, "2 May", "27 April"),  # the last day before the first
        (m.AMAZON_DATES, "2 May", "31 April"),
    ],
)
def test_a_changed_part_leaves_the_day_unknown(mail: m.Mail, old: str, new: str) -> None:
    report = read(mail.changed(old, new))
    assert report is not None
    assert (report.day, report.day_latest, report.start) == (None, None, None)


@pytest.mark.parametrize(
    ("mail", "old", "new"),
    [
        (m.HERMES_TODAY, "zwischen 14:00 und 16:00 Uhr", "zwischen 14:00 Uhr"),
        (m.HERMES_TODAY, "zwischen 14:00 und 16:00 Uhr", "zwischen 16:00 und 14:00 Uhr"),
        (m.HERMES_TODAY, "zwischen 14:00 und 16:00 Uhr", "zwischen 14:00 und 26:00 Uhr"),
        (m.DPD_TODAY, "heute zwischen 14:00 und 16:00 Uhr", "heute"),
        (m.AMAZON_OUT, "2 pm - 4 pm", "2 - 4"),
        (m.AMAZON_OUT, "2 pm - 4 pm", "14 pm - 16 pm"),
    ],
)
def test_a_missing_or_wrong_time_leaves_the_window_unknown(
    mail: m.Mail, old: str, new: str
) -> None:
    report = read(mail.changed(old, new))
    assert report is not None
    assert report.day == TODAY
    assert (report.start, report.until) == (None, None)


def test_a_shops_opening_hours_are_no_window() -> None:
    for mail in (m.HERMES_ANNOUNCED, m.HERMES_READY):
        report = read(mail)
        assert report is not None
        assert (report.start, report.until) == (None, None)


def test_noon_and_midnight_on_the_12_hour_clock() -> None:
    report = read(m.AMAZON_OUT.changed("2 pm - 4 pm", "12 pm - 2 pm"))
    assert report is not None
    assert (report.start, report.until) == (time(12), time(14))


@pytest.mark.parametrize(
    ("written", "day", "latest"),
    [
        ("Arriving Sunday", date(2026, 4, 19), None),
        ("Arriving Thursday, 30 April", date(2026, 4, 30), None),
        ("Arriving Thursday 30 April 2026", date(2026, 4, 30), None),
        ("Arriving 28 April to 2 May", date(2026, 4, 28), date(2026, 5, 2)),
        ("Arriving 28 April 2026 - 2 May 2026", date(2026, 4, 28), date(2026, 5, 2)),
        ("Arriving Tuesday, 28 April \u2014 Saturday, 2 May", date(2026, 4, 28), date(2026, 5, 2)),
        ("Arriving 28 April \u2212 2 May", date(2026, 4, 28), date(2026, 5, 2)),
        ("Arriving 28 April Max \u2013 Example Town", date(2026, 4, 28), None),
        ("Arriving Thursday Max \u2013 Example Town", date(2026, 4, 16), None),
        ("Ankunft 28. April bis 2. Mai", date(2026, 4, 28), date(2026, 5, 2)),
        ("Ankunft Donnerstag", date(2026, 4, 16), None),
        ("Ankunft 28. April", date(2026, 4, 28), None),
        ("Zustellung: 28. April \u2013 2. Mai", date(2026, 4, 28), date(2026, 5, 2)),
    ],
)
def test_the_days_amazon_writes(written: str, day: date, latest: date | None) -> None:
    report = read(m.AMAZON_DATE.changed("Arriving 28 April", written))
    assert report is not None
    assert (report.day, report.day_latest) == (day, latest)


@pytest.mark.parametrize(
    "written",
    [
        "Arriving Monday",  # sent on a Monday: today, or in a week
        "Arriving Friday, 30 April",  # a Thursday
        "Arriving Thursday, April 30",
        "Arriving Thursday - Saturday",
        "Arriving Thursday to Saturday",
        "Arriving Thursday - 30 April",
        "Ankunft Donnerstag bis Samstag",
        "Ankunft Donnerstag oder Freitag",
        "Arriving 28 April 2027",
        "Arriving 28 April - 28 April",
        "Arriving 28 April - 2 May - 4 May",
        "Arriving 28 April - Saturday",
        "Arriving 28 April, 29 April",
        "Arriving 28 - 30 April",
        "Ankunft Donnerstag, den 30. April",
        "Ankunft Donnerstag den 30. April",
        "Ankunft Donnerstag, 30.04.",
        "Ankunft Donnerstag 30.04.2026",
        "Ankunft Donnerstag nächster Woche",
        "Arriving Thursday next week",
        "Arriving Thursday 2027",
        "Arriving Thursday: 30 April",
        "Arriving Thursday. 30 April",
        "Arriving Thursday Friday",
        "Arriving Thursday April",
        "Arriving Thursday, 30 Apr",
        "Arriving Thursday Apr 30",
        "Arriving Thursday 30th April",
        "Arriving Thursday (30 April)",
        "Arriving Thursday 30/04",
        "Arriving Thursday/Friday",
        "Arriving Thursday & Friday",
        "Arriving Thursday through Saturday",
        "Arriving 28 April & 2 May",
        "Arriving 28 April - 10 May",  # the last day is too far ahead
        "Arriving \u017faturday",  # a letter that only looks like an "s"
        "Arriving 28 Augu\u017ft",
    ],
)
def test_what_is_not_clearly_a_day_of_amazons_stays_unknown(written: str) -> None:
    report = read(m.AMAZON_DATE.changed("Arriving 28 April", written))
    assert report is not None
    assert (report.status, report.day, report.day_latest) == ("announced", None, None)


@pytest.mark.parametrize(
    ("month", "names"),
    [
        (1, ("January", "Januar")),
        (2, ("February", "Februar")),
        (3, ("March", "März")),
        (4, ("April",)),
        (5, ("May", "Mai")),
        (6, ("June", "Juni")),
        (7, ("July", "Juli")),
        (8, ("August",)),
        (9, ("September",)),
        (10, ("October", "Oktober")),
        (11, ("November",)),
        (12, ("December", "Dezember")),
    ],
)
def test_the_months_names(month: int, names: tuple[str, ...]) -> None:
    for name in names:
        mail = m.AMAZON_DATE.changed("28 April", f"20 {name}")
        sent = datetime(2026, month, 10, 9, 0, tzinfo=m.ZONE)
        report = parse(mail.sender, mail.subject, mail.text, sent, m.ZONE)
        assert report is not None
        assert report.day == date(2026, month, 20), name


def test_the_first_day_amazon_writes_counts() -> None:
    footer = "\nZustellung Montag bis Samstag. Zustellung Freitag."
    text = m.AMAZON_DATE.text + footer
    report = parse(m.AMAZON_DATE.sender, m.AMAZON_DATE.subject, text, m.SENT, m.ZONE)
    assert report is not None
    assert (report.day, report.day_latest) == (date(2026, 4, 28), None)


@pytest.mark.parametrize(
    "window", ["2 pm - 4 pm", "2pm - 4pm", "2:00 pm - 4:00 pm", "14:00 - 16:00"]
)
def test_a_weekday_with_a_window(window: str) -> None:
    mail = m.AMAZON_OUT.changed("Arriving today 2 pm - 4 pm", f"Arriving Thursday {window}")
    report = read(mail)
    assert report is not None
    assert (report.day, report.start, report.until) == (date(2026, 4, 16), time(14), time(16))


def test_a_date_of_amazons_over_the_turn_of_the_year() -> None:
    mail = m.AMAZON_DATE.changed("28 April", "30 December - 2 January")
    sent = datetime(2026, 12, 23, 13, 0, tzinfo=m.ZONE)
    report = parse(mail.sender, mail.subject, mail.text, sent, m.ZONE)
    assert report is not None
    assert (report.day, report.day_latest) == (date(2026, 12, 30), date(2027, 1, 2))


def test_the_status_of_amazon_comes_from_the_subject_only() -> None:
    assert read(m.AMAZON_OUT.changed("Out for delivery: ", "Your order: ")) is None


@pytest.mark.parametrize(
    "mail",
    [
        m.DHL_ANNOUNCED,
        m.HERMES_ANNOUNCED,
        m.DPD_ANNOUNCED,
        m.UPS_NOTICE,
        m.AMAZON_OUT,
    ],
    ids=lambda mail: mail.subject,
)
def test_only_a_listed_sender_is_read(mail: m.Mail) -> None:
    for sender in ("someone@example.org", f"x{mail.sender}", mail.sender + ".example.org"):
        assert parse(sender, mail.subject, mail.text, mail.sent, m.ZONE) is None


@pytest.mark.parametrize(
    ("mail", "number"),
    [
        (m.DHL_TODAY, m.DHL_NUMBER),
        (m.HERMES_TODAY, m.HERMES_SHORT),
        (m.DPD_TODAY, m.DPD_NUMBER),
        (m.UPS_TOMORROW, m.UPS_OTHER),
        (m.AMAZON_OUT, m.ORDER),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_a_message_without_its_number_is_left_alone(mail: m.Mail, number: str) -> None:
    assert read(mail.changed(number, "")) is None


def test_a_text_is_read_up_to_its_limit_and_not_beyond() -> None:
    mail = m.HERMES_TODAY
    fits = " " * (MAX_SOURCE - len(mail.text)) + mail.text
    assert read(m.Mail(mail.sender, mail.subject, fits)) is not None
    assert read(m.Mail(mail.sender, mail.subject, " " * MAX_SOURCE + mail.text)) is None


def test_a_message_that_no_pattern_fits_is_left_alone() -> None:
    assert read(m.DHL_ANNOUNCED.changed("ist unterwegs", "hat ein Angebot")) is None


@pytest.mark.parametrize(
    ("mail", "expected"),
    [
        (m.DHL_ANNOUNCED, True),
        (m.HERMES_ANNOUNCED.changed("Beispielshop", "Amazon"), True),
        (m.DPD_ANNOUNCED.changed("Beispiel GmbH", "Amazon EU"), True),
        (m.UPS_TOMORROW.changed("EXAMPLE SPA", "Amazon"), True),
        (m.DPD_ANNOUNCED, False),
        (m.HERMES_ANNOUNCED, False),
        (m.UPS_TOMORROW, False),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_whether_the_sender_is_amazon(mail: m.Mail, expected: bool) -> None:
    report = read(mail)
    assert report is not None
    assert report.amazon is expected


@pytest.mark.parametrize(
    ("sent", "text", "expected"),
    [
        # Just before midnight, read at any later time: the message's own day.
        (datetime(2026, 4, 13, 23, 59, tzinfo=m.ZONE), None, date(2026, 4, 13)),
        # 22:30 UTC is already the next day in Berlin.
        (datetime.fromisoformat("2026-04-13T22:30:00+00:00"), None, date(2026, 4, 14)),
        (datetime(2026, 12, 31, 23, 0, tzinfo=m.ZONE), None, date(2026, 12, 31)),
        # The night the clock goes forward.
        (datetime(2026, 3, 29, 1, 30, tzinfo=m.ZONE), None, date(2026, 3, 29)),
        (datetime.fromisoformat("2026-10-24T22:30:00+00:00"), None, date(2026, 10, 25)),
    ],
)
def test_today_is_the_messages_day(sent: datetime, text: None, expected: date) -> None:
    report = parse(m.DHL_TODAY.sender, m.DHL_TODAY.subject, m.DHL_TODAY.text, sent, m.ZONE)
    assert report is not None
    assert report.day == expected


@pytest.mark.parametrize(
    ("sent", "written", "expected"),
    [
        (datetime(2026, 12, 30, 9, tzinfo=m.ZONE), "Samstag, den 02.01.", date(2027, 1, 2)),
        (datetime(2027, 1, 1, 9, tzinfo=m.ZONE), "Donnerstag, den 31.12.", date(2026, 12, 31)),
    ],
)
def test_a_day_without_a_year_is_the_nearest(sent: datetime, written: str, expected: date) -> None:
    mail = m.DHL_ANNOUNCED.changed("Dienstag, den 14.04.", written)
    report = parse(mail.sender, mail.subject, mail.text, sent, m.ZONE)
    assert report is not None
    assert report.day == expected


def test_a_day_far_from_its_message_is_unknown() -> None:
    mail = m.HERMES_ANNOUNCED.changed("Dienstag, 14.04.2026", "14.04.2099")
    report = read(mail)
    assert report is not None
    assert report.day is None


@pytest.mark.parametrize(
    ("sent", "first", "last"),
    [
        (date(2026, 4, 17), date(2026, 4, 18), date(2026, 4, 20)),  # Friday: Saturday, Monday
        (date(2026, 4, 18), date(2026, 4, 20), date(2026, 4, 21)),  # Saturday: Monday, Tuesday
    ],
)
def test_workdays_are_monday_to_saturday(sent: date, first: date, last: date) -> None:
    moment = datetime.combine(sent, time(9), tzinfo=m.ZONE)
    mail = m.DPD_ANNOUNCED
    report = parse(mail.sender, mail.subject, mail.text, moment, m.ZONE)
    assert report is not None
    assert (report.day, report.day_latest) == (first, last)


def test_a_moved_delivery_says_so() -> None:
    mail = m.DPD_ANNOUNCED.changed("Bald ist Ihr DPD Paket da", "Ihr DPD Paket wird verschoben")
    report = read(mail)
    assert report is not None
    assert (report.status, report.moved) == ("announced", True)


@pytest.mark.parametrize(
    ("mail", "moved"),
    [
        (m.DHL_LATER, True),
        (m.HERMES_LATER, True),
        (m.UPS_LATER, True),
        (m.UPS_LATER_GERMAN, True),
        (m.UPS_UNCLEAR, True),
        (m.DHL_ANNOUNCED, False),
        (m.HERMES_TO_SHOP, False),
        (m.UPS_TOMORROW, False),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_each_carriers_delay_is_a_moved_delivery(mail: m.Mail, moved: bool) -> None:
    report = read(mail)
    assert report is not None
    assert report.moved is moved


def test_important_information_that_names_no_delay_is_left_alone() -> None:
    mail = m.HERMES_LATER.changed("dauert etwas länger", "ist versichert")
    assert read(mail.changed("Neuer Zustelltermin am", "Bestellt am")) is None


@pytest.mark.parametrize("words", ["Neuer Zustelltermin am", "dauert etwas länger"])
def test_either_wording_of_hermes_is_a_delay(words: str) -> None:
    report = read(m.HERMES_LATER.changed(words, "Mitteilung"))
    assert report is not None
    assert (report.status, report.moved) == ("announced", True)


@pytest.mark.parametrize(
    "words", ["nicht", "leider nicht", "leider noch nicht", "voraussichtlich nicht mehr"]
)
@pytest.mark.parametrize("mail", [m.DHL_LATER, m.DHL_ANNOUNCED], ids=lambda mail: mail.subject)
def test_not_today_is_not_today(mail: m.Mail, words: str) -> None:
    mail = mail.changed("English", f"Ihre Sendung wird Ihnen heute {words} zugestellt.")
    report = read(mail)
    assert report is not None
    assert (report.status, report.day) == (
        "announced",
        LATER if mail.subject == m.DHL_LATER.subject else TOMORROW,
    )


@pytest.mark.parametrize(
    ("mail", "before", "old"),
    [
        (m.DHL_LATER, "Ihr neuer", "Sie kam voraussichtlich am Montag, den 13.04. an. "),
        (m.HERMES_LATER, "Neuer", "Die geplante Zustellung am Montag, 13.04.2026 entfällt. "),
        (m.HERMES_LATER, "Neuer", "Bisheriger Zustelltermin am Montag, 13.04.2026 "),
        (m.DHL_LATER, "Ihr neuer", "Ihr voraussichtlicher Zustelltag ist Montag, der 13.04. "),
        (m.UPS_LATER, "Rescheduled", "Scheduled Delivery Date: Monday 13/04/2026 "),
    ],
    ids=lambda value: value.subject if isinstance(value, m.Mail) else "",
)
def test_a_delay_that_names_the_old_day_too_gives_the_new_one(
    mail: m.Mail, before: str, old: str
) -> None:
    report = read(mail.changed(before, old + before))
    plain = read(mail)
    assert report is not None
    assert report == plain
    assert report.day == LATER


def test_a_delay_that_names_only_the_old_day_has_none() -> None:
    mail = m.HERMES_LATER.changed("Neuer Zustelltermin am", "Zustellung am")
    report = read(mail)
    assert report is not None
    assert (report.day, report.moved) == (None, True)


def test_a_new_day_of_ups_under_the_old_ones_label() -> None:
    mail = m.UPS_LATER.changed(
        "Rescheduled Delivery\n",
        "Scheduled Delivery Date: Monday 13/04/2026\nRescheduled Delivery Date: ",
    )
    assert told(mail) == told(m.UPS_LATER)
    mail = mail.changed(m.UPS_LATER.subject, "Your UPS delivery has been rescheduled")
    assert told(mail) == told(m.UPS_LATER)


def test_the_german_word_am_after_a_window_is_no_half_day() -> None:
    mail = m.UPS_LATER_GERMAN.changed(
        "15/04/2026", "15/04/2026 zwischen 09:00 und 13:00 Am Zustelltag"
    )
    assert told(mail)[2:] == (LATER, None, time(9), time(13))
    mail = m.AMAZON_GERMAN_WINDOW.changed("16:30", "16:30 Am Ziel")
    assert told(mail) == told(m.AMAZON_GERMAN_WINDOW)


def test_a_not_of_the_next_sentence_leaves_today() -> None:
    mail = m.DHL_TODAY.changed("Ihre Amazon Sendung kommt heute", "Ihre Sendung").changed(
        "*heute* durch Ihre Brief- und\nPaketzustellkraft zugestellt.",
        "heute zugestellt\nFalls nicht",
    )
    assert told(mail)[:3] == ("dhl", "out_for_delivery", TODAY)


def test_a_missed_window_of_hermes_is_not_the_new_days() -> None:
    mail = m.HERMES_LATER.changed("leider nicht.", "nicht zwischen 14:00 und 16:00 Uhr.")
    assert told(mail)[2:] == (LATER, None, None, None)
    mail = mail.changed("15.04.2026", "15.04.2026\nzwischen 10:00 und 12:00 Uhr")
    assert told(mail)[2:] == (LATER, None, time(10), time(12))


def test_figures_of_dpd_win_over_the_next_attempt() -> None:
    mail = m.DPD_ANNOUNCED.changed(
        "zu.\n", "zu. Sonst stellen wir am nächsten Werktag erneut zu.\n"
    )
    assert told(mail) == told(m.DPD_ANNOUNCED)


def test_a_late_delivery_is_no_delay() -> None:
    assert read(m.DHL_LATER.changed("verspätet sich", "wurde verspätet zugestellt")) is None


@pytest.mark.parametrize(
    ("words", "status"),
    [
        ("wurde zugestellt", "delivered"),
        ("ist zugestellt", "delivered"),
        ("wurde in Ihrem Briefkasten zugestellt", "delivered"),
        ("wurde in Ihren Briefkasten zugestellt", "delivered"),
        ("wurde bei Ihrem Nachbarn zugestellt", "delivered"),
        ("wurde bei einem Nachbarn zugestellt", "delivered"),
        ("wurde an Ihren Nachbarn zugestellt", "delivered"),
        ("wurde an einen Nachbarn zugestellt", "delivered"),
        ("wurde an der Haustür zugestellt", "delivered"),
        ("wurde vor Ihrer Wohnungstür zugestellt", "delivered"),
        ("wurde am Ablageort zugestellt", "delivered"),
        ("wurde am gewünschten Ablageort zugestellt", "delivered"),
        ("ist im Briefkasten zugestellt", "delivered"),
        ("wurde nicht zugestellt", "not_delivered"),
        ("wurde nicht im Briefkasten zugestellt", "not_delivered"),
        ("wurde im Briefkasten nicht zugestellt", "not_delivered"),
        # Not there yet.
        ("wird im Briefkasten zugestellt", None),
        ("ist in Kürze zugestellt", None),
        ("ist im Laufe des Tages zugestellt", None),
        ("wurde an DHL übergeben und wird zugestellt", None),
        ("wurde im Paketzentrum bearbeitet und wird zugestellt", None),
        ("ist in Zustellung und wird gleich zugestellt", "out_for_delivery"),
        ("ist im Zustellfahrzeug und wird gleich zugestellt", "out_for_delivery"),
        # Still to be fetched, or not here at all.
        ("wurde an eine Filiale zugestellt", None),
        ("wurde in einer unserer Filialen zugestellt", None),
        ("wurde in der Packstation 101 zugestellt", None),
        ("wurde an einen Abholpunkt zugestellt", None),
        ("wurde an den Absender zugestellt", None),
        ("wurde bei keinem Nachbarn zugestellt", None),
    ],
)
def test_where_dhl_left_a_parcel(words: str, status: str | None) -> None:
    report = read(m.DHL_LETTERBOX.changed("wurde im Briefkasten zugestellt", words))
    assert (report.status if report else None) == status


@pytest.mark.parametrize(
    ("words", "window"),
    [
        ("heute zwischen 09:10 - 10:40 Uhr am Ablageort", (time(9, 10), time(10, 40))),
        ("heute zwischen 09:10 \u2013 10:40 Uhr", (time(9, 10), time(10, 40))),
        ("heute zwischen 09:10 und 10:40 Uhr", (time(9, 10), time(10, 40))),
        ("heute zwischen 09:10 bis 10:40 Uhr", (time(9, 10), time(10, 40))),
        ("heute, Filiale offen zwischen 09:10 - 10:40 Uhr", (None, None)),
        ("morgen zwischen 09:10 - 10:40 Uhr", (None, None)),
    ],
)
def test_the_window_of_dhl(words: str, window: tuple[time | None, time | None]) -> None:
    mail = m.DHL_TRACKED.changed("heute zwischen 14:10 - 15:40 Uhr", words)
    assert told(mail) == ("dhl", "out_for_delivery", TODAY, None, *window)


def test_a_window_of_dhl_that_cannot_be_is_none() -> None:
    mail = m.DHL_TRACKED.changed("14:10 - 15:40", "15:40 - 14:10")
    assert told(mail)[1:] == ("out_for_delivery", TODAY, None, None, None)


def test_a_rescheduled_parcel_in_a_footer_of_ups_is_no_delay() -> None:
    assert read(m.UPS_UNCLEAR.changed("Delivery Status Update", "Access Point")) is None


def test_the_expected_day_of_ups_in_german() -> None:
    mail = m.UPS_LATER_GERMAN.changed("Geplantes Zustelldatum", "Voraussichtliches Zustelldatum")
    assert told(mail) == told(m.UPS_LATER_GERMAN)


def test_a_neighbour_who_keeps_the_parcel_ready_has_it() -> None:
    mail = m.HERMES_NEIGHBOUR.changed("deinem Nachbarn.", "deinem Nachbarn zur Abholung bereit.")
    assert told(mail)[1] == "delivered"


@pytest.mark.parametrize("window", ["16:30 - 13:30", "13:30 - 26:30", "13:30", "1:30 - 4:30 pm"])
def test_a_wrong_german_window_of_amazon_is_unknown(window: str) -> None:
    mail = m.AMAZON_GERMAN_WINDOW.changed("13:30 - 16:30", window)
    assert told(mail)[2:] == (TODAY, None, None, None)


def test_a_time_after_the_day_that_is_no_window_of_ups() -> None:
    for other in ("Office hours 08:00 - 19:00", "1:00 - 4:00 PM"):
        mail = m.UPS_LATER.changed("14:00 - 18:00", other)
        assert told(mail)[2:] == (LATER, None, None, None)


def test_html_is_read_without_tags_styles_and_scripts() -> None:
    html = (
        "<html><head><style>.a{color:red} 2 pm - 4 pm</style>"
        "<script>Sendungsnummer JJD999999999999999999</script></head><body><table><tr><td>"
        "Ihre Amazon Sendung wird Ihnen <b>heute</b> zugestellt.</td></tr><tr><td>Ihre "
        f"Sendungsnummer</td><td>{m.DHL_NUMBER}</td></tr></table></body></html>"
    )
    report = parse(m.DHL, "Ihre Sendung", html, m.SENT, m.ZONE)
    assert report is not None
    assert (report.number, report.status, report.day) == (
        m.DHL_NUMBER,
        "out_for_delivery",
        TODAY,
    )


def test_a_style_sheet_longer_than_the_limit_is_stripped_before_the_cut() -> None:
    html = f"<html><style>{'x{}' * 40000}</style><body>Wort</body></html>"
    assert normalise(html) == "Wort"


def test_only_so_much_is_read() -> None:
    assert len(normalise("wort " * 100_000)) == 64 * 1024


def test_nothing_but_the_vocabulary_leaves_the_parser() -> None:
    hostile = "<img src=x onerror=alert(1)>Evil"
    mail = m.HERMES_ANNOUNCED.changed("Beispielshop", hostile)
    report = read(mail)
    assert report is not None
    assert "Evil" not in repr(report)
    assert report.carrier in ("hermes",)


def test_a_message_of_one_megabyte() -> None:
    mail = m.DHL_TODAY
    text = mail.text + "Lorem ipsum " * 90_000
    report = parse(mail.sender, mail.subject, text, mail.sent + timedelta(), m.ZONE)
    assert report is not None
    assert report.status == "out_for_delivery"


def test_a_number_inside_a_link_is_not_the_parcels() -> None:
    mail = m.DPD_ANNOUNCED
    number = re.search(r"\d{14}", mail.text)
    assert number
    linked = mail.changed("Paketnummer", "Paketnummer <https://example.org/99999999999999>")
    report = parse(linked.sender, linked.subject, linked.text, linked.sent, m.ZONE)
    assert report
    assert report.number == number[0]


def test_workdays_the_wrong_way_round_give_no_day() -> None:
    mail = m.DPD_ANNOUNCED
    assert "1-2 Werktag" in mail.text
    wrong = mail.changed("1-2 Werktag", "2-1 Werktag")
    report = parse(wrong.sender, wrong.subject, wrong.text, wrong.sent, m.ZONE)
    assert report
    assert (report.day, report.day_latest) == (None, None)


@pytest.mark.parametrize(("ahead", "taken"), [(21, True), (22, False)])
def test_a_day_further_than_three_weeks_ahead_is_not_taken(ahead: int, taken: bool) -> None:
    day = TODAY + timedelta(days=ahead)
    weekday = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"][
        day.weekday()
    ]
    mail = m.DHL_ANNOUNCED.changed("Dienstag, den 14.04.", f"{weekday}, den {day:%d.%m.}")
    report = parse(mail.sender, mail.subject, mail.text, mail.sent, m.ZONE)
    assert report
    assert report.day == (day if taken else None)


# --- P13: a message not understood ---------------------------------------------------------------

DHL_2 = "JJD000000000000000002"


@pytest.mark.parametrize(
    ("sender", "subject", "text", "numbers"),
    [
        (m.DHL, "Neues", f"Ihre Sendungsnummer\n{m.DHL_NUMBER}", {m.DHL_NUMBER}),
        (m.DHL, "Neues", f"Ihre Sendung {m.DHL_NUMBER} liegt im Garten.", {m.DHL_NUMBER}),
        (m.DHL, f"Neues zu {m.DHL_NUMBER.lower()}", "Hallo", {m.DHL_NUMBER}),
        (m.DHL, "Neues", f"<p>{m.DHL_NUMBER}</p><p>{DHL_2}</p>", {m.DHL_NUMBER, DHL_2}),
        (m.HERMES, "Neues", f"Sendung {m.HERMES_NUMBER} im Garten", {m.HERMES_NUMBER}),
        (m.DPD, "Neues", f"Ihr Paket {m.DPD_NUMBER} im Garten", {m.DPD_NUMBER}),
        (m.UPS, "Neues", f"Paket {m.UPS_NUMBER} im Garten", {m.UPS_NUMBER}),
        (m.AMAZON, "Neues", f"Bestellung {m.ORDER} im Garten", {m.ORDER}),
        (m.DHL, "Neues", "Rufen Sie an: 0228 123456, PLZ 53113", None),
        ("shop@example.com", "Neues", f"Ihre Sendungsnummer {m.DHL_NUMBER}", None),
    ],
)
def test_the_parcels_a_message_names(
    sender: str, subject: str, text: str, numbers: set[str] | None
) -> None:
    found = mention(sender, subject, text, m.SENT)
    assert (set(found.numbers) if found else None) == numbers
