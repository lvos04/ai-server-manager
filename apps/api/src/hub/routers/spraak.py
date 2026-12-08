"""Spraak in de chat (S-P5-59; B15-001..B15-007, EX49): Hub-routes naar de echte ``/voice/v1`` van de zoekdienst.

Zelfde patroon als ``routers/zoekbronnen.py``: per aanroep een nieuwe gebruikers-JWT (aud
``zoeken-en-persoonlijke-ai``), via ``servicecalls`` (geen redirects, korte timeouts), ``Idempotency-Key``
doorgegeven en audit op schrijfroutes. De browser praat nooit rechtstreeks met de dienst. De algemene 1 MiB-grens
(contract §5) geldt vóór routering en is niet verruimd: audio past erbinnen of krijgt ``413``. Audio en uitspraak
worden doorgegeven en nergens bewaard (ook niet in het idempotentie- of auditspoor). Een dienst die niet gekoppeld
of bereikbaar is, of ``501 capability_unavailable`` geeft (BG-06: spraakherkenning), levert ``status: "onbekend"``
met reden en de Nederlandse melding van de dienst.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from hub import audit, servicecalls
from hub.deps import DB, Idem, Principal, SettingsDep, Viewer, get_keyring
from hub.errors import HubError
from hub.keys import KeyRing
from hub.routers.zoekbronnen import _aanroep, _onbekend
from hub.timeutil import iso, utcnow

router = APIRouter(prefix="/api/v1/spraak", tags=["spraak"])
KeyRingDep = Annotated[KeyRing, Depends(get_keyring)]
V = "/voice/v1"


class Sessie(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=120)
    input_mode: Literal["text", "push_to_talk"] = "text"
    ttl_s: int = Field(default=3600, ge=60, le=8 * 3600)


class Beurt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)


class Toestemming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    device_id: str = Field(min_length=1, max_length=120)
    kind: Literal["microphone", "stt_processing", "transcript_retention", "download"]
    consent_text_version: str = Field(min_length=1, max_length=40)
    bevestiging: Literal[True]
    expires_at: AwareDatetime | None = None


TEKSTVELDEN = frozenset({"text", "answer", "citations", "message_nl"})


def _zonder_tekst(x: Any) -> Any:
    """Transcript- en antwoordtekst komt nooit in ``idempotency_record`` (B15-005/006): dat zou een wissen overleven."""
    if isinstance(x, dict):
        return {k: _zonder_tekst(v) for k, v in x.items() if k not in TEKSTVELDEN}
    return [_zonder_tekst(v) for v in x] if isinstance(x, list) else x


def _melding(res: servicecalls.CallResult, standaard: str) -> str:
    m = res.body.get("message") if isinstance(res.body, dict) else None
    return m[:300] if isinstance(m, str) and m else standaard


def _vertaal(res: dict[str, Any] | servicecalls.CallResult, *, schrijven: bool) -> dict[str, Any]:
    if isinstance(res, dict):
        return res
    if res.status in (200, 201, 202) and res.body is not None:
        return {"status": "ok", "resultaat": res.body, "observed_at": iso(utcnow())}
    code = res.code or "conflict"
    if res.status in (501, 503) and res.code in (
        "capability_unavailable",
        "dependency_unavailable",
        "engine_unavailable",
    ):
        return _onbekend(
            res.code, detail=res.reason, melding_nl=_melding(res, "Spraak is niet beschikbaar. Typ je vraag.")
        )
    if res.status in (401, 403):
        if res.status == 403 and res.code == "toestemming_ontbreekt":
            raise HubError(403, code, _melding(res, "Voor spraak is toestemming nodig. Typen kan altijd."))
        if schrijven:
            raise HubError(403, "forbidden", "De spraakdienst weigert deze handeling voor jouw rol.")
        return _onbekend("leesrecht_geweigerd")
    if res.status == 404:
        raise HubError(404, "not_found", "Deze sessie of dit onderdeel bestaat niet of is niet van jou.")
    if res.status == 409:
        raise HubError(409, code, _melding(res, "De spraakdienst kan dit nu niet uitvoeren."))
    if res.status == 422:
        raise HubError(422, "validation_error", "De spraakdienst weigert deze invoer.")
    if res.status == 429:
        raise HubError(429, "rate_limited", "Te veel aanvragen achter elkaar. Probeer het zo opnieuw.")
    return _onbekend("spraak_niet_beschikbaar", detail=f"http_{res.status}")


def _lees(db: DB, settings: SettingsDep, keyring: KeyRing, gebruiker: Principal, pad: str) -> dict[str, Any]:
    return _vertaal(_aanroep(db, settings, keyring, gebruiker, "GET", pad), schrijven=False)


def _schrijf(
    db: DB, settings: SettingsDep, keyring: KeyRing, gebruiker: Principal, idem: Idem, methode: str, pad: str,
    actie: str, doel: str, *, body: dict[str, Any] | None = None, raw: bytes | None = None, ctype: str | None = None,
) -> Any:  # fmt: skip
    if (replay := idem.replay()) is not None:
        return replay
    uitkomst = _vertaal(
        _aanroep(
            db, settings, keyring, gebruiker, methode, pad,
            body=body, sleutel=str(idem.key), raw_body=raw, content_type=ctype,
        ),
        schrijven=True,
    )  # fmt: skip
    if uitkomst["status"] != "ok":
        return uitkomst  # er is niets gebeurd: geen audit en geen bewaard antwoord
    # nooit tekst of audio in het auditspoor (B15-006)
    audit.record(
        db, actor_type="user", actor_id=gebruiker.name, action=actie, target_type="spraak", target_id=doel, details={}
    )
    idem.save(200, _zonder_tekst(uitkomst))  # een herhaling geeft dus alleen de niet-gevoelige velden terug
    return JSONResponse(uitkomst)


@router.get("/status", summary="Welke spraakfuncties zijn beschikbaar (typen, spraak, uitspraak)")
def status(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"{V}/status")


@router.get("/sessies", summary="Eigen spraaksessies")
def sessies(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"{V}/sessions")


@router.get("/sessies/{sessie}/transcripten", summary="Transcripten van een eigen sessie")
def transcripten(sessie: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> Any:
    return _lees(db, settings, keyring, gebruiker, f"{V}/sessions/{sessie}/transcripts")


@router.get("/toestemmingen", summary="Eigen toestemmingen (microfoon, spraakverwerking, opnamegeschiedenis)")
def toestemmingen(db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep) -> dict[str, Any]:
    return _lees(db, settings, keyring, gebruiker, f"{V}/consents")


@router.post("/sessies", summary="Sessie starten (getypt of push-to-talk, met verlooptijd)")
def start_sessie(
    body: Sessie, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions", "spraak.sessie_gestart", "sessie",
        body=body.model_dump(),
    )  # fmt: skip


@router.post("/sessies/{sessie}/beeindigen", summary="Sessie beëindigen")
def beeindig(
    sessie: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions/{sessie}/end", "spraak.sessie_beeindigd",
        str(sessie), body={},
    )  # fmt: skip


@router.delete("/sessies/{sessie}", summary="Eigen sessie verwijderen (transcripten gaan mee)")
def verwijder_sessie(
    sessie: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "DELETE", f"{V}/sessions/{sessie}", "spraak.sessie_verwijderd",
        str(sessie),
    )  # fmt: skip


@router.delete("/sessies/{sessie}/transcripten", summary="Transcripten van een eigen sessie wissen")
def wis_transcripten(
    sessie: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "DELETE", f"{V}/sessions/{sessie}/transcripts",
        "spraak.transcripten_gewist", str(sessie),
    )  # fmt: skip


@router.post("/sessies/{sessie}/beurten", summary="Getypte beurt (altijd beschikbaar)")
def beurt(
    sessie: uuid.UUID, body: Beurt, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions/{sessie}/turns", "spraak.beurt_getypt",
        str(sessie), body=body.model_dump(),
    )  # fmt: skip


@router.post(
    "/sessies/{sessie}/spraakbeurten", summary="Spraakbeurt: audio wordt doorgegeven, nooit bewaard (BG-06: 501)"
)
async def spraakbeurt(
    sessie: uuid.UUID,
    request: Request,
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if not ctype.startswith("audio/"):
        raise HubError(422, "validation_error", "Een spraakbeurt is audio (Content-Type audio/…).")
    audio = await request.body()  # de 1 MiB-grens is al vóór routering afgedwongen
    if not audio:
        raise HubError(422, "validation_error", "Er is geen audio meegestuurd.")
    return await run_in_threadpool(
        lambda: _schrijf(
            db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions/{sessie}/speech-turns",
            "spraak.spraakbeurt", str(sessie), raw=audio, ctype=ctype,
        )
    )  # fmt: skip


@router.post("/sessies/{sessie}/transcripten/{transcript}/bevestigen", summary="Herkende tekst bevestigen (EX49)")
def bevestig(
    sessie: uuid.UUID,
    transcript: uuid.UUID,
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions/{sessie}/transcripts/{transcript}/confirm",
        "spraak.transcript_bevestigd", str(sessie), body={},
    )  # fmt: skip


@router.post(
    "/sessies/{sessie}/transcripten/{transcript}/intentie",
    summary="Intentie bepalen: leesvraag of hoogstens een voorstel met de gewone goedkeuring (nooit uitvoeren)",
)
def intentie(
    sessie: uuid.UUID,
    transcript: uuid.UUID,
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/sessions/{sessie}/transcripts/{transcript}/intent",
        "spraak.intentie_bepaald", str(sessie), body={},
    )  # fmt: skip


@router.post(
    "/sessies/{sessie}/transcripten/{transcript}/uitspraak",
    summary="Uitspraak van een antwoord (audio/wav, alleen op verzoek, nooit bewaard)",
    responses={200: {"content": {"audio/wav": {}}}},
)
async def uitspraak(
    sessie: uuid.UUID,
    transcript: uuid.UUID,
    db: DB,
    settings: SettingsDep,
    gebruiker: Viewer,
    keyring: KeyRingDep,
    idem: Idem,
) -> Any:
    """Bewust niet via ``idem.save``: dat zou de audio bewaren. De sleutel gaat wel mee naar de dienst."""
    res = await run_in_threadpool(
        _aanroep, db, settings, keyring, gebruiker, "POST",
        f"{V}/sessions/{sessie}/transcripts/{transcript}/speech", body={}, sleutel=str(idem.key),
    )  # fmt: skip
    if (
        isinstance(res, servicecalls.CallResult)
        and res.status == 200
        and res.headers.get("content-type", "").startswith("audio/")
    ):
        audit.record(
            db, actor_type="user", actor_id=gebruiker.name, action="spraak.uitspraak", target_type="spraak",
            target_id=str(sessie), details={},
        )  # fmt: skip
        db.commit()
        return Response(res.raw, media_type="audio/wav", headers={"Cache-Control": "no-store"})
    uitkomst = _vertaal(res, schrijven=True)
    return uitkomst if uitkomst["status"] != "ok" else _onbekend("uitspraak_niet_beschikbaar")


@router.post("/toestemmingen", summary="Toestemming geven voor dit apparaat (opt-in)")
def geef_toestemming(
    body: Toestemming, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/consents", "spraak.toestemming_gegeven", body.kind,
        body=body.model_dump(mode="json"),
    )  # fmt: skip


@router.post("/toestemmingen/{toestemming}/intrekken", summary="Toestemming intrekken")
def trek_in(
    toestemming: uuid.UUID, db: DB, settings: SettingsDep, gebruiker: Viewer, keyring: KeyRingDep, idem: Idem
) -> Any:
    return _schrijf(
        db, settings, keyring, gebruiker, idem, "POST", f"{V}/consents/{toestemming}/revoke",
        "spraak.toestemming_ingetrokken", str(toestemming), body={},
    )  # fmt: skip
