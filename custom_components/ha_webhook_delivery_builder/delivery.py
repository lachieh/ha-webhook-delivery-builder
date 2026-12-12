"""Render, schedule, and send requests for a delivery."""

import asyncio
import json
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from time import monotonic

from aiohttp import ClientError, ClientTimeout
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import TemplateError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from multidict import CIMultiDict

from .const import DOMAIN, RETRY_DELAYS


def _reject_constant(value: str) -> None:
    raise ValueError("JSON requires finite numeric literals")


def validate_json(body: str) -> str:
    """Check that the complete body is JSON without changing its encoding."""
    json.loads(body, parse_constant=_reject_constant)
    return body


def render_body(hass: HomeAssistant, source: str) -> str:
    """Render through Home Assistant without interpreting the rendered text."""
    return validate_json(Template(source, hass).async_render(parse_result=False))


@dataclass(frozen=True)
class DeliveryStatus:
    """Safe fields for the sensor and diagnostics."""

    status: int | str | None = None
    last_attempt: datetime | None = None
    last_success: datetime | None = None
    last_error: str | None = None
    response_time_ms: float | None = None


class Delivery:
    """Own a delivery's schedule and serialize its sends."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.signal = f"{DOMAIN}_{entry.entry_id}"
        self.status = DeliveryStatus()
        self._lock = asyncio.Lock()
        self._debounce_cancel = None
        self._automatic_task: asyncio.Task | None = None
        self._send_after_change = False
        self._session = async_get_clientsession(hass)
        data = self._data = entry.data
        self._headers = CIMultiDict(
            (header["name"], header["value"]) for header in data["headers"]
        )
        self._headers.setdefault("Content-Type", "application/json")
        self._timeout = ClientTimeout(total=data["timeout"])

    @callback
    def async_start(self) -> None:
        """Subscribe to the delivery's configured triggers."""
        self.entry.async_on_unload(
            async_track_time_interval(
                self.hass,
                self._scheduled,
                timedelta(seconds=self._data["interval"]),
            )
        )
        if entities := self._data["entities"]:
            self.entry.async_on_unload(
                async_track_state_change_event(self.hass, entities, self._state_changed)
            )
            self.entry.async_on_unload(self._cancel_debounce)

    @callback
    def _cancel_debounce(self) -> None:
        if self._debounce_cancel is not None:
            self._debounce_cancel()
            self._debounce_cancel = None

    @callback
    def _state_changed(self, event) -> None:
        self._cancel_debounce()
        self._debounce_cancel = async_call_later(
            self.hass, self._data["debounce"], self._debounced
        )

    @callback
    def _debounced(self, now: datetime) -> None:
        self._debounce_cancel = None
        self._send_after_change = True
        self._scheduled(now)

    @callback
    def _scheduled(self, now: datetime) -> None:
        if self._automatic_task is None or self._automatic_task.done():
            self._automatic_task = self.entry.async_create_background_task(
                self.hass, self._send_automatically(), f"{DOMAIN} delivery"
            )

    async def _send_automatically(self) -> None:
        self._send_after_change = False
        await self._send(None)
        while self._send_after_change:
            self._send_after_change = False
            await self._send(None)

    async def async_send(self, body: str | None = None) -> None:
        """Run a manual delivery as a task owned by the config entry."""
        await self.entry.async_create_background_task(
            self.hass, self._send(body), f"{DOMAIN} manual delivery"
        )

    async def _send(self, body: str | None) -> None:
        async with self._lock:
            if body is None:
                try:
                    body = render_body(self.hass, self._data["body_template"])
                except TemplateError, ValueError, RecursionError:
                    self._record(
                        dt_util.utcnow(),
                        "error",
                        "Body template did not produce valid JSON.",
                    )
                    return
            for delay in (*RETRY_DELAYS, None):
                retry = await self._attempt(body)
                if not retry or delay is None:
                    return
                await asyncio.sleep(delay)

    async def _attempt(self, body: str) -> bool:
        attempted_at = dt_util.utcnow()
        started = monotonic()
        try:
            async with self._session.request(
                self._data["method"],
                self._data["url"],
                headers=self._headers,
                data=body.encode(),
                timeout=self._timeout,
                allow_redirects=False,
            ) as response:
                code = response.status
        except TimeoutError:
            self._record(attempted_at, "error", "Request timed out.")
            return True
        except ClientError:
            self._record(attempted_at, "error", "HTTP request failed.")
            return True
        except ValueError, UnicodeError:
            self._record(attempted_at, "error", "Request could not be encoded.")
            return False

        elapsed_ms = round((monotonic() - started) * 1000, 2)
        error = (
            "Endpoint returned an unsuccessful status."
            if not 200 <= code < 300
            else None
        )
        self._record(attempted_at, code, error, elapsed_ms)
        return 500 <= code < 600

    @callback
    def _record(
        self,
        attempted_at: datetime,
        status: int | str,
        error: str | None,
        elapsed_ms: float | None = None,
    ) -> None:
        self.status = replace(
            self.status,
            status=status,
            last_attempt=attempted_at,
            last_success=dt_util.utcnow()
            if error is None
            else self.status.last_success,
            last_error=error,
            response_time_ms=elapsed_ms,
        )
        async_dispatcher_send(self.hass, self.signal)
