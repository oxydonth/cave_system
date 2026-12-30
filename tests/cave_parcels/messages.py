"""Carriers' messages written by hand after the structure of real ones (concept section 19.3, P9).

Every value is invented: numbers, shops, names and dates. The messages are dated Monday,
13 April 2026. Texts are as Home Assistant returns the plain-text part: links in ``<...>``, bold
as ``*...*``, many blank lines, invisible characters in Amazon's preheader.
"""

# ruff: noqa: RUF001 (the typographic quotes are the messages's own)

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Berlin")
SENT = datetime(2026, 4, 13, 9, 30, tzinfo=ZONE)

DHL = "paketankuendigung@dhl.de"
DHL_DONE = "zustellung@dhl.de"
DHL_LIVE = "livetracking@dhl.de"
HERMES = "noreply@paketankuendigung.myhermes.de"
DPD = "noreply@service.dpd.de"
UPS = "pkginfo@ups.com"
UPS_DONE = "mcinfo@ups.com"
AMAZON = "shipment-tracking@amazon.de"
SHIPPED = "versandbestaetigung@amazon.de"
UPDATE = "order-update@amazon.de"

DHL_NUMBER = "JJD000000000000000001"
HERMES_NUMBER = "H1000000000000000001"
HERMES_SHORT = "10000000000001"
DPD_NUMBER = "01000000000001"
UPS_NUMBER = "1Z0000000000000001"
UPS_OTHER = "1Z0000000000000002"
ORDER = "000-0000000-0000001"
PREHEADER = "͏ ‌ ­ " * 20


@dataclass(frozen=True)
class Mail:
    sender: str
    subject: str
    text: str
    sent: datetime = SENT

    def changed(self, old: str, new: str) -> Mail:
        assert old in self.text or old in self.subject, old
        return replace(
            self, subject=self.subject.replace(old, new), text=self.text.replace(old, new)
        )


_LANGUAGES = "Deutsch ▾ English Türkçe Polski\n\n"


def _dhl_tail(number: str = DHL_NUMBER) -> str:
    return f"\n\n...\n\nIhre Sendungsnummer\n{number}\nSendung verfolgen <https://dhl.invalid/t?n=9999999999999999>\n"


DHL_ANNOUNCED = Mail(
    DHL,
    "Ihre Amazon Sendung ist unterwegs",
    _LANGUAGES + "Hallo,\n\nIhre *Amazon* Sendung ist unterwegs und wird Ihnen voraussichtlich\n"
    "*— am Dienstag, den 14.04. —*\nzugestellt." + _dhl_tail(),
)
DHL_TODAY = Mail(
    DHL,
    "Ihre Amazon Sendung kommt heute",
    _LANGUAGES + "Ihre Amazon Sendung wird Ihnen *heute* durch Ihre Brief- und\n"
    "Paketzustellkraft zugestellt." + _dhl_tail(),
)
DHL_SOON = Mail(
    DHL,
    "Ihre Beispielshop Sendung wird gleich zugestellt",
    _LANGUAGES + "Ihre Sendung wird in Kürze zugestellt." + _dhl_tail(),
)
DHL_TO_SHOP = Mail(
    DHL,
    "Ihre Beispielshop Sendung befindet sich auf dem Weg in eine Filiale",
    _LANGUAGES + "Ihre Sendung ist unterwegs." + _dhl_tail(),
)
DHL_LATER = Mail(
    DHL,
    "Es tut uns leid - Ihre Beispielshop Sendung verspätet sich",
    _LANGUAGES + "Ihr neuer voraussichtlicher Zustelltag ist *Mittwoch, der 15.04.*\n"
    "Wir bitten um Entschuldigung." + _dhl_tail(),
)
DHL_DELIVERED = Mail(
    DHL_DONE,
    "Ihre Amazon Sendung liegt am gewünschten Ablageort",
    _LANGUAGES + "Ihre Sendung liegt am Ablageort." + _dhl_tail(),
)
DHL_LETTERBOX = Mail(
    DHL_DONE,
    "Ihre Beispielshop Sendung wurde im Briefkasten zugestellt",
    _LANGUAGES + "Ihre *Beispielshop *Sendung ist angekommen.\n"
    "Wir haben sie in Ihrem *Briefkasten *zugestellt." + _dhl_tail(),
)
DHL_TRACKED = Mail(
    DHL_LIVE,
    "Ihre Beispielshop Sendung kommt heute - Jetzt Live verfolgen...",
    _LANGUAGES + '<p style="color:#1a1a1a;">Ihre Beispielshop Sendung wird Ihnen <br><strong>'
    "heute zwischen 14:10 - 15:40 Uhr</strong><br> durch Ihre Brief- und Paketzustellkraft "
    "zugestellt.</p>" + _dhl_tail(),
)

HERMES_ANNOUNCED = Mail(
    HERMES,
    "Deine Hermes Sendung von Beispielshop ist auf dem Weg",
    "deine Sendung von *Beispielshop* ist unterwegs und wird in Kürze im\n"
    "*PaketShop* *Kiosk Muster* hinterlegt.\n\n...\n\nVoraussichtlich abholbereit am\n"
    "Dienstag, 14.04.2026\n\n...\n\nSendungsnummer " + HERMES_NUMBER + "\n\n...\n\n"
    "*Öffnungszeiten*\nMo. - So. 06:00 - 22:00\n",
)
HERMES_TODAY = Mail(
    HERMES,
    "Deine Sendung kommt heute.",
    "deine Sendung von *Beispielshop* ist unterwegs und wird dir heute zugestellt.\n"
    "Voraussichtliche Zustellung am\nMontag, 13.04.2026\nzwischen 14:00 und 16:00 Uhr\n\n...\n"
    "Sendungsnummer " + HERMES_SHORT + "\n",
)
HERMES_TO_SHOP = Mail(
    HERMES,
    "Deine Sendung wird in Kürze im Paketshop hinterlegt.",
    "deine Sendung von Beispielshop ist auf dem Weg zum PaketShop Kiosk Muster und liegt in\n"
    "Kürze zur Abholung bereit.\n\nVoraussichtlich abholbereit am\n\nDienstag, 14.04.2026 ab "
    "13:00 Uhr\n\n...\nSendungsnummer " + HERMES_NUMBER + "\n\nÖffnungszeiten\n"
    "Mo. - Sa.\n08:00 - 19:00\n",
)
HERMES_AT_THE_DOOR = Mail(
    HERMES,
    "Erfolgreiche Haustürzustellung",
    "deine Sendung von Beispielshop wurde erfolgreich an der Haustür zugestellt.\n\n...\n"
    "Sendungsnummer " + HERMES_SHORT + "\n",
)
HERMES_NEIGHBOUR = Mail(
    HERMES,
    "Dein Hermes Paket von Beispielshop liegt bei deinem Nachbarn.",
    "deine Sendung von Beispielshop wurde zugestellt und liegt ab sofort bei deinem Nachbarn\n"
    "zur Abholung bereit.\nZustellung beim Nachbarn\nMAX MUSTER\n\n...\n"
    "Sendungsnummer " + HERMES_SHORT + "\n",
)
HERMES_LATER = Mail(
    HERMES,
    "Wichtige Information zur Zustellung deiner Hermes Sendung von Beispielshop.",
    "Deine Sendung von Beispielshop dauert etwas länger. Weitere Informationen folgen.\n\n"
    "wir schaffen es heute leider nicht. Deine Sendung wird voraussichtlich Mittwoch zugestellt."
    "\n\nNeuer Zustelltermin am\n\nMittwoch, 15.04.2026\n\n...\n"
    "Sendungsnummer " + HERMES_NUMBER + "\n",
)
HERMES_READY = Mail(
    HERMES,
    "Deine Hermes Sendung liegt im PaketShop zur Abholung bereit.",
    "deine Sendung liegt bereit.\nSendungsnummer " + HERMES_NUMBER + "\n\nÖffnungszeiten\n"
    "Mo. - So. 06:00 - 22:00\n",
)
HERMES_AGAIN = Mail(
    HERMES,
    "Erneuter Zustellversuch für deine Sendung",
    "Wir versuchen es noch einmal.\nSendungsnummer " + HERMES_NUMBER,
)

_DPD_FOOTER = "\nEmpfänger:\nMax Muster\n12345 Musterstadt\n\nHRB 00000 Musterstraße 1\n"
_DPD_SENDER = f"Versender & Paketnummer:\nBeispiel GmbH\n{DPD_NUMBER}\n"
DPD_ANNOUNCED = Mail(
    DPD,
    "Bald ist Ihr DPD Paket da",
    "Ihre Sendung stellen wir in 1-2 Werktagen zu.\n" + _DPD_SENDER + _DPD_FOOTER,
)
DPD_NEXT_DAY = Mail(
    DPD,
    "Bald ist Ihr DPD Paket da",
    "Ihre Sendung stellen wir am nächsten Werktag zu.\n" + _DPD_SENDER + _DPD_FOOTER,
)
DPD_TO_SHOP = Mail(
    DPD,
    "In 1-2 Werktagen stellen wir Ihr DPD Paket zu",
    "Ihr Paket ist auf dem Weg zum Pickup Paketshop / Station.\n" + _DPD_SENDER + _DPD_FOOTER,
)
DPD_READY = Mail(
    DPD,
    "Im Pickup Paketshop wartet Ihr DPD Paket auf Sie",
    "Ihre Sendung haben wir an folgenden Pickup Paketshop zugestellt.\n"
    + _DPD_SENDER
    + "Öffnungszeiten:\nMontag\n10:00-18:00\n",
)
DPD_TODAY = Mail(
    DPD,
    "Zwischen 14:00 und 16:00 Uhr kommt Ihr DPD Paket",
    "Ihr Paket kommt heute zwischen 14:00 und 16:00 Uhr.\n" + _DPD_SENDER + _DPD_FOOTER,
)
DPD_DELIVERED = Mail(DPD, "Ihr Paket ist da!", "Geschafft.\n" + _DPD_SENDER)
DPD_FAILED = Mail(
    DPD, "Leider konnte Ihr DPD Paket nicht zugestellt werden", "Schade.\n" + _DPD_SENDER
)

UPS_NOTICE = Mail(
    UPS,
    f"UPS Versandbenachrichtigung, Kontrollnummer {UPS_NUMBER}",
    "*Geplantes Zustelldatum: * Dienstag, 14/04/2026\n*Festlegungszeit: * 12:00\n...\n"
    f"*Kontrollnummer:* {UPS_NUMBER} <https://ups.invalid/x>\n...\n"
    "*Scheduled Delivery Date: * Tuesday, 14/04/2026\n*Commit Time: * 12:00\n",
)
UPS_TOMORROW = Mail(
    UPS,
    "UPS Update: Parcel Scheduled for Delivery Tomorrow",
    "Your parcel is arriving tomorrow.\nFrom *EXAMPLE SPA*\n...\nEstimated Delivery\n"
    f"Tuesday 14/04/2026\nbetween 09:00 - 13:00\n...\nUPS Standard\n{UPS_OTHER}\n",
)
UPS_LATER = Mail(
    UPS_DONE,
    "UPS Update: New Scheduled Delivery Date and Estimated Delivery Time",
    "Your delivery has been rescheduled.\nFrom EXAMPLE LTD\n...\nRescheduled Delivery\n"
    f"Wednesday 15/04/2026 14:00 - 18:00\n...\nUPS Standard\n{UPS_OTHER}\n",
)
UPS_LATER_GERMAN = Mail(
    UPS,
    f"UPS - Aktualisierung der geplanten Zustellung, Kontrollnummer {UPS_NUMBER}",
    "Das planmäßige Zustelldatum wurde geändert.\n\n"
    "Geplantes Zustelldatum: Mittwoch, 15/04/2026\n...\n"
    f"Kontrollnummer: {UPS_NUMBER}\n",
)
UPS_UNCLEAR = Mail(
    UPS_DONE,
    "UPS My Choice - Delivery Status Update",
    f"Your delivery is being rescheduled.\n...\nUPS Standard\n{UPS_OTHER}\n",
)
UPS_DELIVERED = Mail(UPS_DONE, "Your UPS Parcel was delivered", f"Done. {UPS_NUMBER}")

_PROGRESS = "Ordered\nDispatched\nOut for delivery\nDelivered\n"


def _amazon_text(day: str, order: str = ORDER) -> str:
    return (
        f"{PREHEADER}\n*Your Orders* ... Your package was dispatched!\n{_PROGRESS}{day}\n...\n"
        f"Order # ‫{order}\nTrack package\nExample item\nSold by Example Seller\n"
    )


AMAZON_DISPATCHED = Mail(
    SHIPPED, "Dispatched: ‘Example item...’", _amazon_text("Arriving tomorrow")
)
AMAZON_WEEKDAY = AMAZON_DISPATCHED.changed("Arriving tomorrow", "Arriving Thursday")
AMAZON_DATE = AMAZON_DISPATCHED.changed("Arriving tomorrow", "Arriving 28 April")
AMAZON_DATES = AMAZON_DISPATCHED.changed("Arriving tomorrow", "Arriving 28 April - 2 May")
AMAZON_OUT = Mail(
    AMAZON,
    "Out for delivery: ‘Example item...’ and 1 more item",
    _amazon_text("Arriving today 2 pm - 4 pm"),
)
AMAZON_DELIVERED = Mail(UPDATE, "Delivered: ‘Example item...’", _amazon_text("Your package"))
AMAZON_GERMAN = Mail(AMAZON, "In Zustellung: „Beispielartikel“", _amazon_text("Zustellung heute"))
AMAZON_GERMAN_WINDOW = Mail(
    AMAZON, "In Zustellung: „Beispielartikel“", _amazon_text("Zustellung heute 13:30 - 16:30")
)
