"""Alleen-lezenadapter voor een bevestigde Jelly Leon-installatie (contract §2.3, JL4)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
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
from hub.models import AdapterLink, InboxEvent
from hub.timeutil import iso, utcnow
from hub.truenas.connection import current_target
from hub.vault import Vault, make_ref

APP_ID = "jelly-leon"
MAX_PAGE = 200
# shortcut: 25 pagina's × 200 = 5000 rijen per itemtype; daarboven onbekend. Ophogen als een bibliotheek dat haalt.
MAX_ONDERTITEL_PAGINAS = 25
MOTORSTANDEN = ("uit", "beschikbaar", "onbereikbaar", "geweigerd")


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
        or beleid.get("IsDisabled") is not False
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


def _paginering(after: str | None, limit: int) -> dict[str, str | int]:
    if not 1 <= limit <= MAX_PAGE:
        raise projectie.onjuist()
    params: dict[str, str | int] = {"limit": limit}
    if after is not None:
        projectie.cursor(after)
        params["cursor"] = after
    return params


def _meting(status: basis.Status, tijden: list[datetime], max_age_s: int) -> basis.Measurement:
    nu = utcnow()
    if max(tijden) > nu:
        return basis.Measurement(status="unknown", reason_code="meettijd_onbekend")
    return basis.fresh_measurement(
        basis.Measurement(status=status, observed_at=min(tijden)), now=nu, max_age_s=max_age_s
    )


def _slechtste(metingen: list[dict[str, Any]]) -> dict[str, Any]:
    """De eerste ongezonde meting; anders de oudste (een gezonde meting heeft altijd een meettijd)."""
    slecht = [m for m in metingen if m["status"] != "healthy"]
    return slecht[0] if slecht else min(metingen, key=lambda m: m["observed_at"])


class Adapter:
    def __init__(self, db: Session, settings: Settings, link: AdapterLink, keys: KeyRing):
        self.db, self.settings, self.link, self.keys = db, settings, link, keys

    def _get(self, pad: str, query: Mapping[str, str | int] | None = None) -> dict[str, Any]:
        if pad not in {
            "/connector/v1/discover",
            "/connector/v1/health",
            "/connector/v1/items",
            "/connector/v1/events",
        } and not re.fullmatch(
            r"/connector/v1/evidence/(?:o_[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})", pad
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
        if result.status == 401 and (
            result.reason == "not_linked" or (result.body or {}).get("reason") == "not_linked"
        ):
            raise outbound.OutboundError("not_linked")
        if result.status == 403:
            raise outbound.OutboundError("forbidden")
        if result.status == 501 and result.code == "capability_unavailable":
            raise outbound.OutboundError("capability_unavailable")
        if result.status != 200 or result.body is None:
            raise projectie.onjuist()
        return result.body

    def discover(self) -> dict[str, Any]:
        data = self._get("/connector/v1/discover")
        projectie.controleer_inhoud(data)
        if data.get("app_id") != APP_ID or data.get("schema_version") != "1.0":
            raise projectie.onjuist()
        mogelijkheden, rechten = data.get("capabilities"), data.get("permissions")
        grenzen = data.get("limits")
        if not isinstance(mogelijkheden, list) or not isinstance(rechten, list) or not isinstance(grenzen, dict):
            raise projectie.onjuist()
        if "read" not in mogelijkheden:
            raise outbound.OutboundError("capability_unavailable")
        leeftijden = grenzen.get("max_age_s")
        if not isinstance(leeftijden, dict):
            raise projectie.onjuist()
        toegelaten = {"health:read", "events:read", *(f"items:{soort}:read" for soort in projectie.GETALLEN)}
        leesrechten = sorted(recht for recht in toegelaten if recht in rechten)
        ttl = {}
        for soort in ("health", *projectie.GETALLEN):
            recht = "health:read" if soort == "health" else f"items:{soort}:read"
            if recht in leesrechten:
                leeftijd = leeftijden.get(soort)
                if type(leeftijd) is not int or leeftijd <= 0:
                    raise projectie.onjuist()
                ttl[soort] = min(leeftijd, basis.MAX_AGE_S)
        versie = data.get("source_version")
        return {
            "app_id": APP_ID,
            "schema_version": "1.0",
            "source_version": versie
            if isinstance(versie, str) and re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,8}){2}-jl\.[0-9]{1,8}", versie)
            else None,
            "capabilities": ["read"],
            "permissions": leesrechten,
            "limits": {"max_age_s": ttl},
            "timestamp_utc": iso(projectie.tijd(data.get("timestamp_utc"))),
        }

    def health(self) -> basis.Measurement:
        try:
            ttl = self.discover()["limits"]["max_age_s"]
            if "health" not in ttl:
                raise outbound.OutboundError("capability_unavailable")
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
            return _meting(status, tijden, ttl["health"])
        except outbound.OutboundError as exc:
            if exc.reason == "forbidden":
                raise
            return basis.Measurement(status="unknown", reason_code=exc.reason)

    def _page(self, route: str, params: dict[str, str | int]) -> dict[str, Any]:
        data = self._get(route, params)
        projectie.controleer_inhoud(data, soort=str(params.get("type", "")))
        if (
            not isinstance(data.get("items"), list)
            or len(data["items"]) > int(params["limit"])
            or "next_cursor" not in data
        ):
            raise projectie.onjuist()
        projectie.cursor(data["next_cursor"])
        return data

    def items(self, item_type: str, *, cursor: str | None = None, limit: int = 50) -> dict[str, Any]:
        if item_type not in projectie.GETALLEN:
            raise outbound.OutboundError("capability_unavailable")
        params = _paginering(cursor, limit)
        ttl = self.discover()["limits"]["max_age_s"]
        if item_type not in ttl:
            raise outbound.OutboundError("capability_unavailable")
        data = self._page("/connector/v1/items", {"type": item_type, **params})
        if data.get("type") != item_type:
            raise projectie.onjuist()
        items = [projectie.projecteer(row, item_type) for row in data["items"]]
        times = [projectie.tijd(data.get("observed_at"))]
        times.extend(projectie.tijd(row["observed_at"]) for row in items if row.get("observed_at") is not None)
        meting = (
            basis.Measurement(status="unknown", reason_code="meettijd_onbekend")
            if any("observed_at" in row and row["observed_at"] is None for row in items)
            else _meting("healthy", times, ttl[item_type])
        )
        return {
            "type": item_type,
            "items": items,
            "next_cursor": data["next_cursor"],
            "meting": meting.model_dump(mode="json"),
        }

    def _alle(self, soort: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Alle pagina's van één itemtype; de slechtste of oudste meting telt. Te veel pagina's is geen telling."""
        rijen: list[dict[str, Any]] = []
        metingen: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(MAX_ONDERTITEL_PAGINAS):
            pagina = self.items(soort, cursor=cursor, limit=MAX_PAGE)
            rijen += pagina["items"]
            metingen.append(pagina["meting"])
            if (cursor := pagina["next_cursor"]) is None:
                return rijen, _slechtste(metingen)
        raise outbound.OutboundError("te_veel_items")

    def ondertitels(self) -> dict[str, Any]:
        """Kaart Nederlandse ondertitels (S-P5-62): alleen aantallen en de laatst gemelde motorstand; nooit tekst."""
        dekking_rijen, meting_dekking = self._alle("subtitle_coverage")
        vertalingen, meting_vertaling = self._alle("subtitle_translation")
        velden = ("total", "with_nl", "without_nl", "unknown")
        dekking: dict[str, Any] | None = None
        if dekking_rijen:
            if any(r.get(v) is None for r in dekking_rijen for v in velden):
                raise projectie.onjuist()
            dekking = {v: sum(r[v] for r in dekking_rijen) for v in velden}
            tijden = [r["measured_at"] for r in dekking_rijen if r.get("measured_at") is not None]
            dekking["measured_at"] = min(tijden) if len(tijden) == len(dekking_rijen) else None
            dekking["bibliotheken"] = len(dekking_rijen)
        if any("status" not in r for r in vertalingen):
            raise projectie.onjuist()
        meting = _slechtste([meting_dekking, meting_vertaling])
        return {
            "dekking": dekking,
            "beoordeling": {
                "wacht": sum(r["status"] == "te_beoordelen" for r in vertalingen),
                "vertalingen": len(vertalingen),
            },
            "motor": self._motor(),
            "meting": meting,
        }

    def _motor(self) -> dict[str, Any]:
        """Laatst gemelde motorstand uit de inbox (event `media.subtitle_engine.changed`); geen melding is onbekend."""
        laatste = self.db.scalars(
            select(InboxEvent)
            .where(
                InboxEvent.source_app == APP_ID,
                InboxEvent.received_from_service == self.link.id,
                InboxEvent.event_type == "media.subtitle_engine.changed",
            )
            .order_by(InboxEvent.timestamp_utc.desc(), InboxEvent.seq.desc())
            .limit(1)
        ).first()
        if laatste is None:
            return {"stand": "onbekend", "motor": None, "gemeld_op": None, "reden": "geen_melding"}
        stand, motor = laatste.payload.get("state"), laatste.payload.get("engine")
        return {
            "stand": stand if stand in MOTORSTANDEN else "onbekend",
            "motor": motor if motor in ("mt_app", "ollama", "none") else None,
            "gemeld_op": iso(laatste.timestamp_utc),
            "reden": None if stand in MOTORSTANDEN else "stand_onbekend",
        }

    def evidence(self, bewijs_id: str) -> dict[str, Any]:
        data = self._get(f"/connector/v1/evidence/{bewijs_id}")
        return projectie.evidence(projectie.controleer_bewijs(data), bewijs_id)

    def poll(self) -> int:
        """De aanroeper houdt de koppelrij vergrendeld en commit cursor en inbox samen."""
        before = self.link.jelly_event_cursor
        page = self._page("/connector/v1/events", _paginering(before, 100))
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
    ids = db.scalars(
        select(AdapterLink.id).where(AdapterLink.app_id == APP_ID, AdapterLink.basis_url != "").order_by(AdapterLink.id)
    ).all()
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
