"""Alleen-lezenadapter voor een bevestigde Jelly Leon-installatie (contract §2.3, JL4)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from hub import outbound, servicecalls
from hub.adapters import basis
from hub.adapters import jelly_projectie as projectie
from hub.adapters.binding import confirmed_binding
from hub.config import Settings
from hub.events.envelope import accept
from hub.keys import KeyRing
from hub.models import AdapterLink
from hub.truenas.connection import current_target
from hub.vault import Vault, make_ref

APP_ID = "jelly-leon"
MAX_PAGE = 200


def _binding(db: Session, settings: Settings, link: AdapterLink) -> outbound.OutboundPolicy:
    if link.app_id != APP_ID or not confirmed_binding(db, settings, link, current_target(db)):
        raise outbound.OutboundError("doelbinding")
    return basis.bound_policy(link, settings.outbound_policy())


def _jellyfin(db: Session, settings: Settings, link: AdapterLink, pad: str, token: str) -> dict[str, Any]:
    if pad not in ("/Users/Me", "/Items/Counts") or not re.fullmatch(r"[a-zA-Z0-9._~-]{8,512}", token):
        raise outbound.OutboundError("bron_credential_geweigerd")
    response = outbound.request(
        basis.validate_base_url(link.basis_url),
        "GET",
        pad,
        policy=_binding(db, settings, link),
        headers={"Authorization": f'MediaBrowser Token="{token}"'},
        max_bytes=basis.MAX_RESPONSE_BYTES,
    )
    if response.status in (401, 403):
        raise outbound.OutboundError("bron_credential_geweigerd")
    body = response.json()
    if response.status != 200 or not isinstance(body, dict):
        raise projectie.onjuist()
    return body


def controleer_gebruiker(db: Session, settings: Settings, link: AdapterLink, token: str) -> None:
    me = _jellyfin(db, settings, link, "/Users/Me", token)
    try:
        geldig = isinstance(me.get("Id"), str) and UUID(me["Id"]).int != 0
    except ValueError:
        geldig = False
    beleid = me.get("Policy")
    if (
        not geldig
        or not isinstance(beleid, dict)
        or beleid.get("IsAdministrator") is not False
        or beleid.get("IsDisabled", False) is not False
    ):
        raise outbound.OutboundError("bron_recht_ongeldig")


def bibliotheek(db: Session, settings: Settings, link: AdapterLink, vault: Vault) -> dict[str, int]:
    _binding(db, settings, link)
    if link.geheim_ref != make_ref("adapters", f"{APP_ID}.{link.id}"):
        raise outbound.OutboundError("doelbinding")
    token = vault.get(db, link.geheim_ref)
    if not token:
        raise outbound.OutboundError("bron_credential_geweigerd")
    controleer_gebruiker(db, settings, link, token)
    data = _jellyfin(db, settings, link, "/Items/Counts", token)
    counts = {k: v for k, v in data.items() if k in {"MovieCount", "SeriesCount", "EpisodeCount", "SongCount"}}
    if not counts or any(type(v) is not int or not 0 <= v < 2**63 for v in counts.values()):
        raise projectie.onjuist()
    return counts


class Adapter:
    def __init__(self, db: Session, settings: Settings, link: AdapterLink, keys: KeyRing):
        self.db, self.settings, self.link, self.keys = db, settings, link, keys

    def _get(self, pad: str, query: Mapping[str, str | int] | None = None) -> dict[str, Any]:
        if pad not in {"/connector/v1/health", "/connector/v1/items", "/connector/v1/events"} and not re.fullmatch(
            r"/connector/v1/evidence/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", pad
        ):
            raise outbound.OutboundError("capability_unavailable")
        policy = _binding(self.db, self.settings, self.link)
        jwt, _ = self.keys.issue_hub_service_jwt(audience=APP_ID, service_id=str(self.link.id))
        try:
            result = servicecalls.call(
                self.link.basis_url,
                "GET",
                pad + ("?" + urlencode(query) if query else ""),
                bearer=jwt,
                adapter_link=self.link,
                extra_ca_file=policy.extra_ca_file,
                connect_timeout=policy.connect_timeout,
                read_timeout=policy.read_timeout,
            )
        except servicecalls.ServiceCallError as exc:
            raise outbound.OutboundError(exc.reason) from None
        if result.status == 401 and result.reason == "not_linked":
            raise outbound.OutboundError("not_linked")
        if result.status == 403:
            raise outbound.OutboundError("forbidden")
        if result.status == 501 and result.code == "capability_unavailable":
            raise outbound.OutboundError("capability_unavailable")
        if result.status != 200 or result.body is None:
            raise projectie.onjuist()
        return result.body

    def health(self) -> basis.Measurement:
        try:
            data = self._get("/connector/v1/health")
            rangorde = ("healthy", "unknown", "degraded", "down")
            checks = data.get("checks")
            if data.get("status") not in rangorde or not isinstance(checks, list) or not checks:
                raise projectie.onjuist()
            tijden = [projectie.tijd(data.get("observed_at"))]
            status = data["status"]
            for check in checks:
                if not isinstance(check, dict) or check.get("status") not in rangorde:
                    raise projectie.onjuist()
                tijden.append(projectie.tijd(check.get("observed_at")))
                status = max((status, check["status"]), key=rangorde.index)
            return basis.fresh_measurement(basis.Measurement(status=status, observed_at=min(tijden)))
        except outbound.OutboundError as exc:
            if exc.reason == "forbidden":
                raise
            return basis.Measurement(status="unknown", reason_code=exc.reason)

    def _page(self, route: str, params: dict[str, str | int], after: str | None, limit: int) -> dict[str, Any]:
        if not 1 <= limit <= MAX_PAGE:
            raise projectie.onjuist()
        if after is not None:
            projectie.cursor(after)
            params["cursor"] = after
        data = self._get(route, {**params, "limit": limit})
        projectie.controleer_inhoud(data)
        if not isinstance(data.get("items"), list) or len(data["items"]) > limit or "next_cursor" not in data:
            raise projectie.onjuist()
        projectie.cursor(data["next_cursor"])
        return data

    def items(self, item_type: str, *, cursor: str | None = None, limit: int = 50) -> dict[str, Any]:
        if item_type not in projectie.GETALLEN:
            raise outbound.OutboundError("capability_unavailable")
        data = self._page("/connector/v1/items", {"type": item_type}, cursor, limit)
        if data.get("type") != item_type:
            raise projectie.onjuist()
        items = [projectie.projecteer(row, item_type) for row in data["items"]]
        times = [projectie.tijd(data.get("observed_at"))]
        times.extend(projectie.tijd(row["observed_at"]) for row in items if row.get("observed_at") is not None)
        meting = basis.fresh_measurement(basis.Measurement(status="healthy", observed_at=min(times)))
        return {
            "type": item_type,
            "items": items,
            "next_cursor": data["next_cursor"],
            "meting": meting.model_dump(mode="json"),
        }

    def evidence(self, bewijs_id: UUID) -> dict[str, Any]:
        data = self._get(f"/connector/v1/evidence/{bewijs_id}")
        projectie.controleer_inhoud(data)
        return projectie.evidence(data, str(bewijs_id))

    def poll(self) -> int:
        """De aanroeper houdt de koppelrij vergrendeld en commit cursor en inbox samen."""
        before = self.link.jelly_event_cursor
        page = self._page("/connector/v1/events", {}, before, 100)
        after = page["next_cursor"]
        if page["items"]:
            if after is None or int(after) <= int(before or "0"):
                raise projectie.onjuist()
        elif after != before:
            raise projectie.onjuist()
        count = 0
        for row in page["items"]:
            state, stored = accept(self.db, projectie.event(row), service_id=self.link.id)
            if state == "conflict" or stored.received_from_service != self.link.id:
                raise outbound.OutboundError("event_conflict")
            count += state == "accepted"
        self.link.jelly_event_cursor = after
        return count


def poll_links(db: Session, settings: Settings, keys: KeyRing) -> dict[str, int]:
    ids = db.scalars(select(AdapterLink.id).where(AdapterLink.app_id == APP_ID).order_by(AdapterLink.id)).all()
    nieuw = mislukt = 0
    for link_id in ids:
        link = db.scalar(select(AdapterLink).where(AdapterLink.id == link_id).with_for_update(skip_locked=True))
        if link is None:
            continue
        try:
            with db.begin_nested():
                count = Adapter(db, settings, link, keys).poll()
        except outbound.OutboundError as exc:
            if link.laatste_fout != exc.reason or link.observed_at is not None:
                link.laatste_fout, link.laatste_status, link.observed_at = exc.reason, None, None
                link.version += 1
            mislukt += 1
        else:
            nieuw += count
            # Een eventpagina bewijst alleen dat het contact werkt. Gezondheid komt van de aparte bronmeting.
            if link.laatste_fout is not None:
                link.laatste_fout, link.laatste_status, link.observed_at = None, None, None
                link.version += 1
        db.flush()
    return {"nieuw": nieuw, "mislukt": mislukt}
