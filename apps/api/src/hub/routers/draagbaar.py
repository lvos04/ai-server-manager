"""Beheerroutes voor draagbare Hub-bundels (B01-012)."""

from __future__ import annotations

import base64
import hashlib
import uuid
from datetime import timedelta
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie, APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from sqlalchemy import select

from hub import audit
from hub.backup import bundeljob, draagbaar
from hub.backup.bundelformaat import ongeldig, ontsleutel
from hub.backup.overdrachtsleutels import ONTVANGST
from hub.deps import DB, SESSION_COOKIE, Admin, Idem, Principal, SettingsDep, optional_principal, require_user
from hub.errors import ErrorResponse, HubError
from hub.firststart import mark_setup_completed, verify_setup_code
from hub.models import HubSetting, Job, User, WebSession
from hub.onboarding.catalog import D03Waarde
from hub.routers.auth import _rate_check, client_ip
from hub.security import Role, record_failure
from hub.timeutil import utcnow

router = APIRouter(
    prefix="/api/v1/backups/draagbaar",
    tags=["back-up en herstel"],
    dependencies=[Depends(APIKeyCookie(name=SESSION_COOKIE, scheme_name="HubSessie", auto_error=False))],
    responses={c: {"model": ErrorResponse} for c in (400, 401, 403, 404, 409, 413, 422, 429)},
)
VENSTER = timedelta(minutes=5)


class ExportIn(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    wachtzin: SecretStr = Field(min_length=12, max_length=512)


class BundelIn(ExportIn):
    bundel: str | None = Field(default=None, description="Base64 van het gedownloade .hub-bestand.")
    bestand_id: uuid.UUID | None = Field(
        default=None, description="Voor een lokaal geplaatst privébestand in backups/invoer."
    )

    @model_validator(mode="after")
    def een_bron(self) -> Self:
        if (self.bundel is None) == (self.bestand_id is None):
            raise ValueError("Geef één bundel of één bestand-ID op.")
        return self


class HerstelIn(BundelIn):
    doeladres: D03Waarde


class ExportJob(BaseModel):
    job_id: uuid.UUID


class Onderdeel(BaseModel):
    aanwezig: bool
    leesbaar: bool
    schema_version: int | None
    aantal: int
    wijziging: str


class Proefplan(BaseModel):
    schema_version: int
    herstelbaar: bool
    onderdelen: dict[str, Onderdeel]
    keyset_fingerprint: str | None
    uitkomst: Literal["toepasbaar", "ongeldig", "doel_niet_leeg", "al_hersteld"]
    doel_leeg: bool
    doeladres_nodig: bool


class Herstelresultaat(BaseModel):
    status: Literal["hersteld", "al_hersteld"]
    keyset_fingerprint: str


SESSIE_CSRF = {"parameters": [{"in": "header", "name": "X-CSRF-Token", "required": True, "schema": {"type": "string"}}]}
HERSTEL_CSRF = {
    "parameters": [
        {
            "in": "header",
            "name": "X-CSRF-Token",
            "required": False,
            "schema": {"type": "string"},
            "description": "Verplicht bij aanmelding met een sessiecookie.",
        }
    ]
}


def _recent(db: DB, principal: Principal) -> Principal:
    beheer = require_user(Role.admin)(principal)
    sessie = db.get(WebSession, beheer.session_id)
    if sessie is None or sessie.created_at < utcnow() - VENSTER:
        raise HubError(403, "recente_aanmelding_nodig", "Meld u opnieuw aan als beheerder (maximaal vijf minuten).")
    return beheer


def recent(db: DB, principal: Admin) -> Principal:
    return _recent(db, principal)


def herstelbeheer(
    request: Request,
    db: DB,
    settings: SettingsDep,
    principal: Annotated[Principal | None, Depends(optional_principal)],
    setupcode: Annotated[
        str | None,
        Depends(
            APIKeyHeader(
                name="X-Hub-Setupcode",
                scheme_name="EersteStart",
                description="Eerste-startcode voor een verse beheeraanmelding op de lege doelhost.",
                auto_error=False,
            )
        ),
    ],
) -> Principal:
    if principal is not None:
        return _recent(db, principal)
    if setupcode is None:
        raise HubError(401, "unauthorized", "Meld u aan als beheerder.")
    sleutel = f"setup:{client_ip(request)}"
    _rate_check(db, sleutel, settings)
    if db.scalar(select(User.id).limit(1)) is not None or not verify_setup_code(settings.secrets_dir, setupcode):
        record_failure(db, sleutel)
        db.commit()
        raise HubError(401, "unauthorized", "De eerste-startcode is ongeldig of verlopen.")
    return Principal("user", "eerste-start", "eerste-start", role=Role.admin)


Recent = Annotated[Principal, Depends(recent)]
Herstelbeheer = Annotated[Principal, Depends(herstelbeheer)]


def _lees(body: BundelIn, settings: SettingsDep) -> tuple[bytes, draagbaar.Ingelezen]:
    if body.bestand_id is not None:
        data = bundeljob.lees_bestand(settings.backups_dir / "invoer" / f"{body.bestand_id}.hub")
    else:
        try:
            data = base64.b64decode(body.bundel or "", validate=True)
        except ValueError:
            raise ongeldig() from None
    return data, draagbaar.Ingelezen(ontsleutel(data, body.wachtzin.get_secret_value()))


@router.post(
    "/export",
    status_code=202,
    response_model=ExportJob,
    openapi_extra=SESSIE_CSRF,
    summary="Start een versleutelde export met een recente beheeraanmelding",
)
def export(
    body: ExportIn,
    request: Request,
    achtergrond: BackgroundTasks,
    db: DB,
    settings: SettingsDep,
    beheer: Recent,
    idem: Idem,
) -> JSONResponse:
    if replay := idem.replay():
        return replay
    job = Job(kind=bundeljob.SOORT, status="running", started_at=utcnow(), requested_by=beheer.name)
    db.add(job)
    db.flush()
    audit.record(
        db,
        actor_type="user",
        actor_id=beheer.name,
        action="backup.draagbaar_aangevraagd",
        target_type="job",
        target_id=str(job.id),
    )
    antwoord = idem.save(202, {"job_id": str(job.id)})
    achtergrond.add_task(
        bundeljob.uitvoeren, request.app.state.sessionmaker, settings, job.id, body.wachtzin.get_secret_value()
    )
    return antwoord


@router.get(
    "/export/{job_id}",
    summary="Haal het versleutelde bundelbestand op",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}}}},
)
def downloaden(job_id: uuid.UUID, db: DB, settings: SettingsDep, _: Recent) -> Response:
    job = db.get(Job, job_id)
    if job is None or job.kind != bundeljob.SOORT:
        raise HubError(404, "not_found", "Exportjob niet gevonden.")
    if job.status != "done":
        raise HubError(
            409, "bundel_niet_beschikbaar", "De export is nog niet beschikbaar.", {"status": job.status, **job.result}
        )
    return Response(
        bundeljob.lees_bestand(bundeljob.bestand(settings, job_id)),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{job_id}.hub"', "Cache-Control": "no-store"},
    )


@router.post(
    "/proefherstel",
    response_model=Proefplan,
    openapi_extra=HERSTEL_CSRF,
    summary="Controleer de bundel en toon de verwachte wijzigingen",
)
def proefherstel(body: BundelIn, db: DB, settings: SettingsDep, _: Herstelbeheer, idem: Idem) -> dict[str, Any]:
    data, bundel = _lees(body, settings)
    leeg = draagbaar.eerste_start(db, settings)
    ontvangst = db.get(HubSetting, ONTVANGST)
    herhaald = ontvangst is not None and ontvangst.waarde.get("bundel_sha256") == hashlib.sha256(data).hexdigest()
    plan = bundel.plan()
    if bundel.fout:
        uitkomst = "ongeldig"
    elif herhaald:
        uitkomst = "al_hersteld"
        for onderdeel in plan["onderdelen"].values():
            onderdeel["wijziging"] = "Deze bundel is al verwerkt."
    else:
        uitkomst = "toepasbaar" if leeg else "doel_niet_leeg"
    return {
        **plan,
        "uitkomst": uitkomst,
        "herstelbaar": uitkomst in ("toepasbaar", "al_hersteld"),
        "doel_leeg": leeg,
        "doeladres_nodig": uitkomst == "toepasbaar",
    }


@router.post(
    "/herstel",
    response_model=Herstelresultaat,
    openapi_extra=HERSTEL_CSRF,
    summary="Herstel de bundel eenmalig op een lege eerste-start-Hub",
)
def herstel(body: HerstelIn, db: DB, settings: SettingsDep, beheer: Herstelbeheer, idem: Idem) -> JSONResponse:
    data, bundel = _lees(body, settings)
    if replay := idem.replay():
        return replay
    toegepast = draagbaar.herstel(db, settings, bundel, data, body.doeladres, beheer.name)
    antwoord = {
        "status": "hersteld" if toegepast else "al_hersteld",
        "keyset_fingerprint": bundel.plan()["keyset_fingerprint"],
    }
    if toegepast:
        respons = idem.save(200, antwoord)
        mark_setup_completed(settings.secrets_dir)
        return respons
    return JSONResponse(antwoord)
