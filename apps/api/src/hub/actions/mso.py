"""Gebonden goedkeuring en teruglezing via de MSO-API, uitvoering via de ondertekende eigenaarroute (§8)."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime
from typing import Any

from asm_policy.canonical import canonical_sha256
from cryptography.exceptions import InvalidTag
from sqlalchemy import select
from sqlalchemy.orm import Session

from hub import outbound
from hub.actions.doel import Doel
from hub.adapters import basis
from hub.config import Settings
from hub.errors import HubError
from hub.incidents.downloadketen import Bron, Bronfout
from hub.models import AdapterLink, VaultSecret
from hub.timeutil import utcnow
from hub.vault import Vault, VaultError, make_ref

APP_ID = basis.MSO_APP_ID
SAB = "mso.sabnzbd.server_limits"
QB = "mso.qbittorrent.speed_limits"
SLEUTEL = re.compile(r"mso_mk_[0-9a-f]{32}_[A-Za-z0-9_-]{43}", re.ASCII)
HASH = re.compile(r"sha256:[0-9a-f]{64}")
WIJZIGINGEN = "/api/v1/changes"
CONNECTOR_APPLY = "/connector/v1/apply"
LIMIETEN = {
    "up_limit": "Uploadlimiet",
    "dl_limit": "Downloadlimiet",
    "alt_up_limit": "Alternatieve uploadlimiet",
    "alt_dl_limit": "Alternatieve downloadlimiet",
}


def sleutelref(link_id: uuid.UUID) -> str:
    # Een eventuele oude leessleutel is nooit toestemming voor een schrijfpad.
    return make_ref("adapters", f"mso-acties.{link_id}")


def gewijzigd(correlaties: dict[str, str] | None = None) -> HubError:
    details = {"mso_correlation_ids": correlaties} if correlaties else {}
    return HubError(409, "preview_changed", "De wijziging in MSO is veranderd. Vraag een nieuw voorstel aan.", details)


def _ongeldig() -> HubError:
    return HubError(502, "mso_antwoord_ongeldig", "MSO gaf geen herkenbaar bewijs voor deze wijziging.")


def _veld(action_id: str, path: str) -> str | None:
    # Alleen instellingen van de twee actie-ID's uit de MSO-deltamatrix. Bronlabels blijven bij MSO.
    if action_id == SAB and (
        match := re.fullmatch(r"servers/([^\x00-\x1f\x7f\ud800-\udfff]+)/(priority|optional)", path)
    ):
        server = hashlib.sha256(match[1].encode()).hexdigest()[:12]
        naam = "Prioriteit" if match[2] == "priority" else "Optioneel"
        return f"{naam} · nieuwsserver {server}"
    if action_id == QB:
        if path.startswith("pref:"):
            return LIMIETEN.get(path.removeprefix("pref:"))
        if match := re.fullmatch(r"torrent:([0-9a-f]{32,64}):(up_limit|dl_limit)", path):
            return f"{LIMIETEN[match[2]]} · torrent {match[1][:12]}"
    return None


def projecteer(row: dict[str, Any], action_id: str) -> list[dict[str, Any]]:
    ops = row.get("ops")
    if row.get("target") != {SAB: "sabnzbd", QB: "qbittorrent"}.get(action_id) or not isinstance(ops, list) or not ops:
        raise HubError(403, "mso_actie_buiten_beleid", "Deze wijziging valt buiten de MSO-actielijst.")
    diff = []
    for op in ops:
        veld = _veld(action_id, op["path"]) if isinstance(op, dict) and isinstance(op.get("path"), str) else None
        if (
            not veld
            or type(op.get("before")) is not int
            or type(op.get("after")) is not int
            or any(op.get(k) for k in ("destructive", "irreversible", "one_way"))
        ):
            raise HubError(403, "mso_actie_buiten_beleid", "Deze wijziging valt buiten de MSO-actielijst.")
        diff.append({"veld": veld, "was": op["before"], "wordt": op["after"]})
    return diff


def _teruggelezen(op: dict[str, Any], aid: str) -> bool:
    gemeten, gevraagd = op.get("observed_after"), op["after"]
    begin = op.get("observed_before")
    try:
        meettijd = datetime.fromisoformat(op["checked_at"])
    except (KeyError, TypeError, ValueError):
        return False
    if (
        type(gemeten) is not int
        or type(gevraagd) is not int
        or type(begin) is not int
        or meettijd.tzinfo is None
        or begin not in (op["before"], gevraagd)
        or op.get("result") != ("al_ingesteld" if begin == gevraagd else "toegepast")
    ):
        return False
    if aid == SAB:
        return gemeten == gevraagd
    # Het broncontract vergelijkt qBittorrent-limieten in B/s, inclusief afronding op hele KiB/s.
    if min(gevraagd, gemeten) < -1:
        return False
    if min(gevraagd, gemeten) <= 0:
        return max(gevraagd, gemeten) <= 0
    return gemeten in (gevraagd, gevraagd // 1024 * 1024)


def _controleer_wijziging(row: dict[str, Any], cid: int, target: str, ph: str, status: str) -> None:
    if (
        type(row.get("id")) is not int
        or row["id"] != cid
        or row.get("target") != target
        or row.get("preview_hash") != ph
        or row.get("status") != status
    ):
        raise _ongeldig()


def teruglink(db: Session, settings: Settings, binding: dict[str, str], change_id: int) -> str:
    row = db.get(AdapterLink, uuid.UUID(binding["koppeling"]))
    if (
        row is None
        or row.app_id != APP_ID
        or str(row.catalog_app_id) != binding["instantie"]
        or canonical_sha256(row.basis_url) != binding["bestemming"]
    ):
        raise HubError(409, "mso_doelbinding_vervallen", "De oorspronkelijke MSO-bestemming is vervallen.")
    try:
        Bron(db, settings, APP_ID, row, None).controleer()
    except (Bronfout, outbound.OutboundError):
        raise HubError(409, "mso_doelbinding_vervallen", "De oorspronkelijke MSO-bestemming is vervallen.") from None
    return f"{row.basis_url}/automatisering?tab=wijzigingen&change={change_id}"


class Client:
    def __init__(self, db: Session, settings: Settings, vault: Vault, link_id: uuid.UUID | None):
        stmt = select(AdapterLink).where(AdapterLink.app_id == APP_ID)
        if link_id is not None:
            stmt = stmt.where(AdapterLink.id == link_id)
        rows = db.scalars(stmt.limit(2).with_for_update().execution_options(populate_existing=True)).all()
        if len(rows) != 1:
            raise HubError(409, "mso_koppeling_onbekend", "Kies één bevestigde MSO-koppeling voor deze wijziging.")
        self.link = rows[0]
        self.bron = Bron(db, settings, APP_ID, self.link, None)
        self._controleer()
        self.policy = basis.bound_policy(self.link, settings.outbound_policy())
        ref = sleutelref(self.link.id)
        meta = db.scalar(select(VaultSecret).where(VaultSecret.ref == ref))
        try:
            key = vault.get(db, ref) if meta else None
        except (ValueError, VaultError, InvalidTag):
            key = None
        if meta is None or key is None or not SLEUTEL.fullmatch(key):
            raise HubError(409, "mso_sleutel_ontbreekt", "Stel voor deze koppeling een MSO-actiesleutel in.")
        self._key = key
        self.binding = {
            "koppeling": str(self.link.id),
            "instantie": str(self.link.catalog_app_id),
            "revisie": meta.updated_at.isoformat(),
            "bestemming": canonical_sha256(self.link.basis_url),
        }
        self.correlaties: dict[str, str] = {}
        self.laatste_stap = ""

    def _controleer(self) -> None:
        try:
            self.bron.controleer()
        except (Bronfout, outbound.OutboundError):
            raise HubError(409, "mso_doelbinding_vervallen", "De bevestigde MSO-bestemming is gewijzigd.") from None

    def _vraag(
        self,
        stap: str,
        pad: str,
        *,
        key: uuid.UUID | None = None,
        json_body: dict[str, Any] | None = None,
        query: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        self._controleer()
        # De native API verwacht de machinesleutel. De connector authenticeert de Hub met de beleidshandtekening.
        headers = {} if pad == CONNECTOR_APPLY else {"X-Api-Key": self._key}
        if key is not None:
            headers["Idempotency-Key"] = str(key)
        self.laatste_stap = stap
        try:
            res = outbound.request(
                self.link.basis_url,
                "POST" if key else "GET",
                pad,
                policy=self.policy,
                headers=headers,
                query=query,
                json_body=json_body,
                max_bytes=1024 * 1024,
            )
        except outbound.OutboundError:
            raise HubError(502, "mso_onbereikbaar", "De Hub heeft geen antwoord van MSO ontvangen.") from None
        try:
            body = res.json()
        except RecursionError:
            body = None
        cid = res.headers.get("x-correlation-id") or (body.get("correlation_id") if isinstance(body, dict) else None)
        if isinstance(cid, str) and re.fullmatch(r"[0-9a-f]{12}", cid):
            self.correlaties[stap] = cid
        if res.status == 409 and isinstance(body, dict) and body.get("code") == "preview_changed":
            raise gewijzigd(self.correlaties)
        if pad == CONNECTOR_APPLY and (
            res.status in (401, 403)
            or (res.status == 422 and isinstance(body, dict) and body.get("code") == "validation_error")
        ):
            raise HubError(
                403, "mso_uitvoeringsverzoek_geweigerd", "MSO heeft het ondertekende uitvoeringsverzoek geweigerd."
            )
        if res.status in (401, 403):
            raise HubError(403, "mso_recht_geweigerd", "MSO weigert de machinesleutel of het vereiste recht.")
        if 400 <= res.status < 500:
            raise HubError(409, "mso_geweigerd", "MSO heeft het wijzigingsverzoek geweigerd.")
        if res.status != 200 or not isinstance(body, dict):
            raise _ongeldig()
        return body

    def previews(self) -> list[dict[str, Any]]:
        body = self._vraag("lijst", WIJZIGINGEN, query={"status": "preview", "limit": "500"})
        if not isinstance(body.get("items"), list):
            raise _ongeldig()
        items = []
        for row in body["items"]:
            if not isinstance(row, dict) or row.get("status") != "preview":
                raise _ongeldig()
            aid = SAB if row.get("target") == "sabnzbd" else QB
            try:
                projecteer(row, aid)
            except HubError:
                continue  # De lijst bevat ook voorstellen die uitsluitend in MSO thuishoren.
            cid, ph = row.get("id"), row.get("preview_hash")
            if type(cid) is not int or not 0 < cid < 2**53 or not isinstance(ph, str) or not HASH.fullmatch(ph):
                raise _ongeldig()
            items.append({"change_id": cid, "action_id": aid, "preview_hash": ph})
        return items

    def voorstel(self, aid: str, cid: int, verwacht: str) -> Doel:
        row = self._vraag("voorstel", f"{WIJZIGINGEN}/{cid}")
        if type(row.get("id")) is not int or row["id"] != cid:
            raise _ongeldig()
        if (
            row.get("status") != "preview"
            or row.get("preview_hash") != verwacht
            or row.get("resource_etag") != verwacht
        ):
            raise gewijzigd(self.correlaties)
        diff = projecteer(row, aid)
        return Doel(
            "eigenaar",
            APP_ID,
            verwacht,
            True,
            staat={"mso_binding": self.binding},
            eigenaar={"preview_hash": verwacht, "requires_backup": False, "diff": diff},
        )

    def uitvoeren(self, verzoek: dict[str, Any], geldig_tot: datetime, diff: list[dict[str, Any]]) -> dict[str, Any]:
        voorstel = verzoek["proposal"]
        aid, cid = voorstel["action_id"], voorstel["target"]["change_id"]
        ph = voorstel["parameters"]["expected_preview_hash"]
        nonce = uuid.UUID(verzoek["nonce"])
        pad = f"{WIJZIGINGEN}/{cid}"
        target = "sabnzbd" if aid == SAB else "qbittorrent"

        def schrijf(stap: str, route: str, body: dict[str, Any]) -> dict[str, Any]:
            if geldig_tot <= utcnow():
                raise HubError(
                    409, "mso_goedkeuring_verlopen", "De goedkeuring is verlopen. Vraag een nieuw voorstel aan."
                )
            return self._vraag(stap, route, key=uuid.uuid5(nonce, stap), json_body=body)

        akkoord = schrijf("approve", f"{pad}/approve", {"expected_preview_hash": ph})
        _controleer_wijziging(akkoord, cid, target, ph, "approved")
        uitvoering = schrijf("apply", CONNECTOR_APPLY, verzoek)
        row = self._vraag("readback", pad)
        _controleer_wijziging(row, cid, target, ph, "applied")
        if projecteer(row, aid) != diff:
            raise _ongeldig()
        ops = row["ops"]
        if not all(_teruggelezen(op, aid) for op in ops):
            raise _ongeldig()
        before_hash = canonical_sha256([op["observed_before"] for op in ops])
        after_hash = canonical_sha256([op["observed_after"] for op in ops])
        etag = row.get("resource_etag")
        readback = uitvoering.get("readback")
        if (
            type(uitvoering.get("change_id")) is not int
            or uitvoering["change_id"] != cid
            or uitvoering.get("status") != "applied"
            or uitvoering.get("preview_hash") != ph
            or not isinstance(etag, str)
            or not HASH.fullmatch(etag)
            or uitvoering.get("resource_etag") != etag
            or uitvoering.get("before_hash") != before_hash
            or uitvoering.get("after_hash") != after_hash
            or not isinstance(readback, dict)
            or readback.get("verified") is not True
            or readback.get("results") != [op["result"] for op in ops]
        ):
            raise _ongeldig()
        return {
            "code": "uitgevoerd",
            "methode": "mso.change.apply",
            "readback": {"change_id": cid, "status": "applied", "preview_hash": ph},
            "before_hash": before_hash,
            "after_hash": after_hash,
        }
