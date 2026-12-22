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
DHL_DELIVERED = Mail(
    DHL_DONE,
    "Ihre Amazon Sendung liegt am gewünschten Ablageort",
    _LANGUAGES + "Ihre Sendung liegt am Ablageort." + _dhl_tail(),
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
AMAZON_OUT = Mail(
    AMAZON,
    "Out for delivery: ‘Example item...’ and 1 more item",
    _amazon_text("Arriving today 2 pm - 4 pm"),
)
AMAZON_DELIVERED = Mail(UPDATE, "Delivered: ‘Example item...’", _amazon_text("Your package"))
AMAZON_GERMAN = Mail(AMAZON, "In Zustellung: „Beispielartikel“", _amazon_text("Zustellung heute"))
