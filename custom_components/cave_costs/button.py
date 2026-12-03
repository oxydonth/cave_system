"""The form on the costs view: record, correct or confirm (concept section 15.3, rule K3).

Each button acts on the radiator chosen in ``select.cave_costs_reading_radiator`` through the
same checks as the services; a value that is refused fails the press with the reason, which
the dashboard shows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .entity import CostsEntity, planned_for
from .services import answer

if TYPE_CHECKING:
    from .runtime import CostsConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CostsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    runtime = entry.runtime_data
    async_add_entities(FormButton(runtime, planned) for planned in planned_for(runtime, "button"))


class FormButton(CostsEntity, ButtonEntity):
    """Record the form's value, correct the newest reading with it, or confirm a held one."""

    async def async_press(self) -> None:
        runtime = self.runtime
        if self.planned.what == "calculate":
            runtime.async_calculate(runtime.calculator_question())
            return
        radiator = runtime.form_radiator
        if radiator is None:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_radiator")
        what = self.planned.what
        if what == "confirm_reading":
            answer(await runtime.async_confirm(radiator))
            return
        value, reference = runtime.form_value, runtime.form_reference
        if what == "record_reading":
            if value is None:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_value")
            outcome = await runtime.async_record(radiator, value, reference_value=reference)
        else:
            if value is None and reference is None:
                raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_value")
            outcome = await runtime.async_correct(radiator, value=value, reference_value=reference)
        answer(outcome)
        runtime.form_value = None
        runtime.form_reference = None
        runtime.refresh()
