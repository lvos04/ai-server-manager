"""Logische momentopname van de eigen Hub. Het bundelschema bevat uitsluitend benoemde tabellen en velden."""

from __future__ import annotations

import hashlib
import ipaddress
import re
import uuid
from datetime import datetime
from typing import Any, cast

from sqlalchemy import Column, DateTime, String, Uuid, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Session

from hub import audit
from hub.backup import overdrachtsleutels as sleutels
from hub.backup.bundelformaat import ongeldig
from hub.config import Settings
from hub.errors import HubError
from hub.firststart import setup_pending
from hub.models import (
    AdapterLink,
    AlertRule,
    AuditEvent,
    Base,
    CatalogApp,
    Decision,
    HubSetting,
    LogEntry,
    LoginAttempt,
    MonitorSource,
    NotificationChannel,
    OidcConfig,
    OidcIdentity,
    Service,
    User,
    WorkerHeartbeat,
)
from hub.onboarding.catalog import BY_ID, D10_VAST, D03Waarde
from hub.security import Role, has_usable_password
from hub.timeutil import utcnow
from hub.vault import make_ref

VERSIE = 1
HERKOPPELEN = "herkoppelen"
REDEN = "opnieuw_koppelen_nodig"

# Versie 1 is een positieve lijst. Nieuwe databasekolommen komen nooit vanzelf in een bundel.
VELDEN: dict[type[Base], str] = {
    HubSetting: "sleutel waarde gewijzigd_op gewijzigd_door",
    OidcConfig: "id client_id scopes groepen_claim rolkoppelingen sessie_minuten",
    AlertRule: "id standaard_sleutel naam metriek onderwerp_type onderwerp_id bron operator drempel herstel_drempel "
    "duur_s herstel_duur_s ernst herhaal_na_s kanalen ingeschakeld gedempt_tot aangemaakt_door aangemaakt_op "
    "bijgewerkt_door bijgewerkt_op version",
    MonitorSource: "id soort naam identiteit opties koppelingen aangemaakt_door aangemaakt_op "
    "bijgewerkt_door bijgewerkt_op version",
    NotificationChannel: "id soort naam min_ernst stille_uren max_per_venster venster_s aangemaakt_door aangemaakt_op "
    "bijgewerkt_door bijgewerkt_op version",
    User: "id username display_name password_hash role disabled created_at updated_at version break_glass "
    "totp_secret_ref totp_confirmed_at totp_last_step break_glass_session_minutes break_glass_rotation_required "
    "break_glass_reconfirmed_at break_glass_last_used_at auth_bron",
    OidcIdentity: "id issuer sub user_id gebruikersnaam groepen laatste_login_op ingetrokken_op aangemaakt_op",
    AuditEvent: "id at actor_type actor_id action target_type target_id details trace_id ketting_nr prev_hash hash",
    Decision: "id titel wat_vastleggen gate status waarde schema_versie bewijs reden waarde_bron laatste_meting "
    "ingevuld_door ingevuld_op getest_door getest_op version updated_at",
    Service: "id app_id version enrolled_at truenas_app_name truenas_app_name_confirmed_by "
    "truenas_app_name_confirmed_at",
    CatalogApp: "id runtime_id naam app_id adaptertype soort installatiewijze catalogus image_repository image_tag "
    "image_digest images image_historie eerst_gezien laatst_gezien created_at updated_at version",
    AdapterLink: "id app_id ingevoerd_op version",
}
GROEPEN: dict[str, tuple[type[Base], ...]] = {
    "configuratie": (HubSetting, OidcConfig, MonitorSource, NotificationChannel, AlertRule),
    "gebruikers_en_rollen": (User, OidcIdentity),
    "besluiten": (Decision,),
    "diensten": (Service,),
    "appcatalogus": (CatalogApp,),
    "koppelingen": (AdapterLink,),
    "auditspoor": (AuditEvent,),
}
WIJZIGING = {
    "configuratie": "Instellingen overnemen. SSO, meldingskanalen en monitorbronnen vragen een nieuwe koppeling.",
    "gebruikers_en_rollen": "Gebruikers, rollen en noodtoegang overnemen. Iedere gebruiker meldt zich opnieuw aan.",
    "besluiten": "Besluiten overnemen en D03 met het opgegeven doeladres invullen.",
    "diensten": "Diensten op app-ID registreren met status opnieuw koppelen nodig.",
    "appcatalogus": "Apps en hun logische relaties bewaren. Aanwezigheid opnieuw meten op de doelhost.",
    "koppelingen": "Adapters op logische appnaam herstellen. Adres en credential opnieuw bevestigen.",
    "auditspoor": "De oorspronkelijke auditrijen en kettingkop controleren en één herstelhandeling toevoegen.",
    "hub_sleutels": "Hub-identiteit, ondertekeningssleutels, kluissleutel en lokale noodtoegang overnemen.",
}
EXTRA = {CatalogApp: {"dienst_app_id"}, AdapterLink: {"catalogusnaam"}}
AUTOMATISCH = {LoginAttempt.__tablename__, LogEntry.__tablename__, WorkerHeartbeat.__tablename__}
# Dit zijn afgeleide meetcaches, geen beheerinstellingen.
MEETCACHES = {"backup.appmetingen", "backup.extern.storingen"}


def _d03(adres: D03Waarde | None) -> dict[str, Any]:
    return {
        "status": "Ingevuld" if adres else "Open",
        "waarde": adres.model_dump() if adres else None,
        "bewijs": [],
        "laatste_meting": None,
        "reden": "",
        "getest_op": None,
        "getest_door": None,
        "ingevuld_op": utcnow() if adres else None,
        "ingevuld_door": "herstelbeheerder" if adres else None,
        "waarde_bron": "gebruiker" if adres else None,
    }


def _rij(obj: Base) -> dict[str, Any]:
    out = {}
    for veld in VELDEN[type(obj)].split():
        waarde = getattr(obj, veld)
        if isinstance(waarde, datetime):
            waarde = waarde.isoformat()
        elif isinstance(waarde, uuid.UUID):
            waarde = str(waarde)
        out[veld] = waarde
    return out


def momentopname(db: Session, settings: Settings) -> dict[str, Any]:
    controle = audit.verify(db, settings.data_dir)
    if controle["status"] != "intact":
        raise kettingfout()
    materiaal = sleutels.exporteer(db, settings.secrets_dir)
    diensten = {s.id: s.app_id for s in db.scalars(select(Service))}
    apps = {c.id: c.runtime_id for c in db.scalars(select(CatalogApp))}
    onderdelen: dict[str, Any] = {}
    nood = {}
    for naam, tabellen in GROEPEN.items():
        deel: dict[str, Any] = {"schema_version": VERSIE}
        for tabel in tabellen:
            rijen = []
            for obj in db.scalars(select(tabel)):
                rij = _rij(obj)
                if isinstance(obj, HubSetting) and obj.sleutel in {sleutels.ONTVANGST, *MEETCACHES}:
                    continue
                if isinstance(obj, Decision) and obj.id == "D03":
                    rij.update(_d03(None))
                if isinstance(obj, CatalogApp):
                    rij["dienst_app_id"] = diensten[obj.service_id] if obj.service_id else None
                if isinstance(obj, AdapterLink):
                    rij["catalogusnaam"] = apps[obj.catalog_app_id]
                if isinstance(obj, User) and obj.totp_secret_ref:
                    if not obj.break_glass or obj.totp_secret_ref != make_ref("auth", f"break-glass-totp-{obj.id}"):
                        raise ongeldig()
                    waarde = materiaal.vault().get(db, obj.totp_secret_ref)
                    if waarde is None:
                        raise HubError(422, "noodtoegang_onleesbaar", "De kluisrij van het noodaccount ontbreekt.")
                    nood[obj.totp_secret_ref] = waarde
                rijen.append(rij)
            deel[tabel.__tablename__] = rijen
        onderdelen[naam] = deel
    onderdelen["auditspoor"]["kop"] = controle["kop"]
    onderdelen["hub_sleutels"] = {"schema_version": VERSIE, "materiaal": materiaal.model_dump(), "noodtoegang": nood}
    return {"schema_version": VERSIE, "onderdelen": onderdelen}


def kettingfout() -> HubError:
    return HubError(422, "auditketting_verbroken", "Het auditspoor is onderbroken of de kettingkop wijkt af.")


def _waarde(kolom: Column[Any], waarde: Any) -> Any:
    if waarde is None:
        if kolom.nullable:
            return None
        raise ValueError
    if isinstance(kolom.type, DateTime):
        tijd = datetime.fromisoformat(waarde)
        if tijd.tzinfo is None:
            raise ValueError
        return tijd
    if isinstance(kolom.type, Uuid):
        return uuid.UUID(waarde)
    if isinstance(kolom.type, JSONB):
        verwacht = (
            list
            if kolom.name in {"rolkoppelingen", "kanalen", "groepen", "bewijs", "images", "image_historie"}
            else dict
        )
        if not isinstance(waarde, verwacht):
            raise ValueError
        return waarde
    if isinstance(kolom.type, String):
        if not isinstance(waarde, str) or (kolom.type.length and len(waarde) > kolom.type.length) or "\x00" in waarde:
            raise ValueError
    elif type(waarde) is not kolom.type.python_type:
        raise ValueError
    return waarde


def _logische_naam(waarde: str) -> None:
    if not isinstance(waarde, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", waarde):
        raise ValueError
    try:
        ipaddress.ip_address(waarde)
    except ValueError:
        return
    raise ValueError


def _tabel(tabel: type[Base], gegevens: Any) -> list[dict[str, Any]]:
    if not isinstance(gegevens, list):
        raise ValueError
    velden = VELDEN[tabel].split()
    verwacht = set(velden) | EXTRA.get(tabel, set())
    pk = next(iter(tabel.__table__.primary_key)).name
    rijen = []
    gezien = set()
    for raw in gegevens:
        if not isinstance(raw, dict) or raw.keys() != verwacht:
            raise ValueError
        rij = {v: _waarde(cast(Column[Any], tabel.__table__.c[v]), raw[v]) for v in velden}
        if rij[pk] in gezien:
            raise ValueError
        gezien.add(rij[pk])
        if tabel is HubSetting and rij["sleutel"] in {sleutels.ONTVANGST, *MEETCACHES}:
            raise ValueError
        if tabel is User:
            Role(rij["role"])
        if tabel is Decision and rij["id"] not in BY_ID:
            raise ValueError
        if tabel in (Service, AdapterLink, CatalogApp):
            _logische_naam(rij["runtime_id"] if tabel is CatalogApp else rij["app_id"])
        if tabel is Service and rij["truenas_app_name"] is not None:
            _logische_naam(rij["truenas_app_name"])
        for veld in EXTRA.get(tabel, set()):
            if raw[veld] is not None:
                _logische_naam(raw[veld])
            rij[veld] = raw[veld]
        rijen.append(rij)
    return rijen


def _auditkop(rijen: list[dict[str, Any]], kop: Any) -> None:
    vorige = audit.GENESIS
    for nr, rij in enumerate(sorted(rijen, key=lambda r: r["ketting_nr"]), 1):
        if rij["ketting_nr"] != nr or rij["prev_hash"] != vorige:
            raise kettingfout()
        canoniek = audit.canonical_v1(
            nr=nr,
            **{
                k: rij[k]
                for k in (
                    "at",
                    "actor_type",
                    "actor_id",
                    "action",
                    "target_type",
                    "target_id",
                    "details",
                    "trace_id",
                )
            },
        )
        vorige = audit.chain_hash(vorige, canoniek)
        if vorige != rij["hash"]:
            raise kettingfout()
    if kop != {"nr": len(rijen), "hash": vorige if rijen else None}:
        raise kettingfout()


class Ingelezen:
    def __init__(self, inhoud: dict[str, Any]) -> None:
        if type(inhoud.get("schema_version")) is not int or inhoud["schema_version"] != VERSIE:
            raise HubError(422, "bundelschema_onbekend", "Deze Hub ondersteunt de schemaversie van de bundel niet.")
        delen = inhoud.get("onderdelen")
        if not isinstance(delen, dict) or delen.keys() - WIJZIGING.keys():
            raise ongeldig()
        self.rijen: dict[type[Base], list[dict[str, Any]]] = {}
        self.overzicht = {}
        self.materiaal: sleutels.Sleutels | None = None
        self.nood: dict[str, str] = {}
        self.kop = {}
        self.fout: HubError | None = None
        for naam, wijziging in WIJZIGING.items():
            deel = delen.get(naam)
            schema = deel.get("schema_version") if isinstance(deel, dict) else None
            leesbaar, aantal = False, 0
            try:
                if not isinstance(deel, dict) or type(schema) is not int or schema != VERSIE:
                    raise ValueError
                if naam == "hub_sleutels":
                    self.materiaal = sleutels.Sleutels.model_validate(deel["materiaal"])
                    self.nood = deel["noodtoegang"]
                    if not isinstance(self.nood, dict) or not all(isinstance(w, str) and w for w in self.nood.values()):
                        raise ValueError
                    aantal = 4
                else:
                    for tabel in GROEPEN[naam]:
                        self.rijen[tabel] = _tabel(tabel, deel[tabel.__tablename__])
                        aantal += len(self.rijen[tabel])
                    if naam == "auditspoor":
                        self.kop = deel["kop"]
                        _auditkop(self.rijen[AuditEvent], self.kop)
                leesbaar = True
            except HubError as exc:
                self.fout = exc
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                self.fout = self.fout or ongeldig()
            self.overzicht[naam] = {
                "aanwezig": naam in delen,
                "leesbaar": leesbaar,
                "schema_version": schema if type(schema) is int else None,
                "aantal": aantal,
                "wijziging": wijziging,
            }
        if self.fout is None:
            self._relaties()

    def _relaties(self) -> None:
        diensten = {s["app_id"] for s in self.rijen[Service]}
        apps = {c["runtime_id"]: c["app_id"] for c in self.rijen[CatalogApp]}
        gebruikers = {u["id"] for u in self.rijen[User]}
        noodrefs = {
            make_ref("auth", f"break-glass-totp-{u['id']}")
            for u in self.rijen[User]
            if u["break_glass"] and u["totp_secret_ref"]
        }
        lokale_toegang = any(
            u["role"] == "admin"
            and not u["disabled"]
            and u["auth_bron"] == "lokaal"
            and has_usable_password(u["password_hash"])
            and (not u["break_glass"] or (u["totp_secret_ref"] in self.nood and u["totp_confirmed_at"]))
            for u in self.rijen[User]
        )
        toetsen = {
            "besluiten": {r["id"] for r in self.rijen[Decision]} == BY_ID.keys(),
            "diensten": len(diensten) == len(self.rijen[Service]),
            "appcatalogus": len(apps) == len(self.rijen[CatalogApp])
            and all(c["dienst_app_id"] is None or c["dienst_app_id"] in diensten for c in self.rijen[CatalogApp]),
            "koppelingen": all(
                k["catalogusnaam"] in apps and apps[k["catalogusnaam"]] == k["app_id"] for k in self.rijen[AdapterLink]
            )
            and len({k["catalogusnaam"] for k in self.rijen[AdapterLink]}) == len(self.rijen[AdapterLink]),
            "gebruikers_en_rollen": all(i["user_id"] in gebruikers for i in self.rijen[OidcIdentity])
            and len({u["username"] for u in self.rijen[User]}) == len(gebruikers)
            and lokale_toegang,
            "hub_sleutels": noodrefs == self.nood.keys()
            and all(
                not u["totp_secret_ref"]
                or (u["break_glass"] and u["totp_secret_ref"] == make_ref("auth", f"break-glass-totp-{u['id']}"))
                for u in self.rijen[User]
            ),
        }
        for naam, klopt in toetsen.items():
            if not klopt:
                self.overzicht[naam]["leesbaar"] = False
                self.fout = ongeldig()

    def plan(self) -> dict[str, Any]:
        return {
            "schema_version": VERSIE,
            "herstelbaar": self.fout is None,
            "onderdelen": self.overzicht,
            "keyset_fingerprint": self.materiaal.ring().keyset_fingerprint() if self.materiaal else None,
        }


def eerste_start(db: Session, settings: Settings) -> bool:
    if not setup_pending(settings.secrets_dir):
        return False
    for t in Base.metadata.tables.values():
        if t.name not in AUTOMATISCH | {Decision.__tablename__} and db.scalar(select(select(t).exists())):
            return False
    for d in db.scalars(select(Decision)):
        definitie = BY_ID.get(d.id)
        vast = d.id == "D10"
        if (
            definitie is None
            or (d.titel, d.wat_vastleggen, d.gate) != (definitie.titel, definitie.wat_vastleggen, definitie.gate)
            or d.version != 1
            or d.schema_versie != 1
            or d.bewijs
            or d.laatste_meting is not None
            or d.reden
            or d.getest_op is not None
            or d.getest_door is not None
            or d.status != ("Ingevuld" if vast else "Open")
            or d.waarde != (D10_VAST if vast else None)
            or d.waarde_bron != ("vast" if vast else None)
            or d.ingevuld_door != ("gebruiker (vast besluit)" if vast else None)
            or d.ingevuld_op != (d.updated_at if vast else None)
        ):
            return False
    return True


def herstel(db: Session, settings: Settings, bundel: Ingelezen, data: bytes, adres: D03Waarde, actor: str) -> bool:
    """Retourneer False bij een exacte herhaling. De aanroeper commit de volledige wijziging één keer."""
    from hub.routers.auth import SETUP_LOCK_KEY

    if bundel.fout:
        raise bundel.fout
    digest = hashlib.sha256(data).hexdigest()
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SETUP_LOCK_KEY})
    ontvangst = db.get(HubSetting, sleutels.ONTVANGST, populate_existing=True)
    if ontvangst and ontvangst.waarde["bundel_sha256"] == digest:
        if ontvangst.waarde["doeladres"] != adres.model_dump():
            raise HubError(409, "ander_hersteladres", "Deze bundel is al met een ander doeladres hersteld.")
        return False
    if not setup_pending(settings.secrets_dir):
        raise HubError(409, "hub_niet_leeg", "Herstel vereist een lege Hub in de eerste-starttoestand.")
    # Ook een gelijktijdige eerste setup, loginpoging of worker mag de leegtecontrole niet passeren.
    tabellen = sorted(t.name for t in Base.metadata.tables.values() if t.name not in AUTOMATISCH)
    db.execute(text("LOCK TABLE " + ", ".join(tabellen) + " IN SHARE ROW EXCLUSIVE MODE"))
    if not eerste_start(db, settings):
        raise HubError(409, "hub_niet_leeg", "Herstel vereist een lege Hub in de eerste-starttoestand.")
    assert bundel.materiaal
    waarde: dict[str, Any] = dict(bundel.materiaal.verzegel(settings.secrets_dir, digest))
    waarde["doeladres"] = adres.model_dump()
    db.add(HubSetting(sleutel=sleutels.ONTVANGST, waarde=waarde, gewijzigd_door=actor))
    diensten = {s["app_id"]: s["id"] for s in bundel.rijen[Service]}
    apps = {c["runtime_id"]: c["id"] for c in bundel.rijen[CatalogApp]}
    for tabellen_groep in GROEPEN.values():
        for tabel in tabellen_groep:
            for item in bundel.rijen[tabel]:
                rij = dict(item)
                if tabel is Decision:
                    if rij["id"] == "D03":
                        rij.update(_d03(adres))
                    db.merge(Decision(**rij))
                    continue
                if tabel is Service:
                    rij.update(status=HERKOPPELEN, enrolled_via="herstel")
                elif tabel is CatalogApp:
                    rij.update(service_id=diensten.get(rij.pop("dienst_app_id")), aanwezig=False)
                elif tabel is AdapterLink:
                    rij.update(
                        catalog_app_id=apps[rij.pop("catalogusnaam")],
                        basis_url="",
                        peer_addresses=[],
                        laatste4="",
                        laatste_fout=REDEN,
                        geheim_ref=make_ref("adapters", f"{rij['app_id']}.{rij['id']}"),
                    )
                elif tabel is MonitorSource:
                    rij.update(basis_url="", ingeschakeld=False, laatste_reden=REDEN)
                elif tabel is NotificationChannel:
                    rij.update(
                        basis_url="",
                        ingeschakeld=False,
                        laatste_reden=REDEN,
                        token_ref=make_ref("meldingen", str(rij["id"])),
                    )
                db.add(tabel(**rij))
            db.flush()
    for ref, geheim in bundel.nood.items():
        bundel.materiaal.vault().put(db, ref, geheim, actor=actor)
    result = audit.verify(db, settings.data_dir)
    if result["status"] != "intact" or result["kop"] != bundel.kop:
        raise kettingfout()
    volgende = max((r["id"] for r in bundel.rijen[AuditEvent]), default=0) + 1
    db.execute(text(f"ALTER TABLE audit_event ALTER COLUMN id RESTART WITH {volgende:d}"))
    audit.record(
        db,
        actor_type="user",
        actor_id=actor,
        action="backup.draagbaar_hersteld",
        details={"bundel_sha256": digest, "overgenomen_auditregels": result["gecontroleerd"]},
    )
    return True
