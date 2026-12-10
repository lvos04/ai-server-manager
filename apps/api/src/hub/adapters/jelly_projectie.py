"""Projecteer alleen vaste tellingen, meettijden en ondoorzichtige plugin-ID's (JL4)."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import datetime
from ipaddress import ip_address
from typing import Any

from pydantic import ValidationError

from hub.events.envelope import EventEnvelope
from hub.outbound import OutboundError
from hub.timeutil import iso

# De sleutel bepaalt zowel het toegestane itemtype als zijn numerieke velden.
TELLINGEN = {
    "watch_together_stats": (
        "active_groups participants followers vpn_participants external_participants "
        "transcoding_participants p95_drift_ms_24h laggard_events_24h"
    ),
    "recommender_status": "libraries_without_order",
    "recommender_evaluation": "",
    "subtitle_coverage": "total with_nl without_nl unknown",
    "subtitle_translation": "revision score",
    "quality_summary": "bevindingen onderdrukt scans files_known",
    "quality_finding": "",
    "device": "devices inactive",
    "playback_stats": "sessies actief direct_play direct_stream transcodes hardware_transcodes",
    "gpu_lane": "live mediaguard capaciteit",
    "segment_coverage": "episodes with_intro with_outro with_recap review_open backlog backlog_estimate_days",
    "segment_review": "count review_open",
    "backups": "opslag_bytes migratiekopieen",
}
GETALLEN = {kind: frozenset(names.split()) for kind, names in TELLINGEN.items()}
VLAGGEN = {
    "watch_together_stats": {"decorator_active"},
    "quality_finding": {"onderdrukt", "has_evidence"},
}
GENESTE_TELLINGEN = {
    ("quality_summary", "open"): {"hoog", "middel", "aanwijzing", "onbekend"},
    ("quality_summary", "coverage"): {"level0_pct", "level1_pct", "level1_5_pct", "level2_pct", "level3_pct"},
}
VASTE_WAARDEN = {
    ("recommender_status", "status"): {"healthy", "degraded", "down", "unknown"},
    ("watch_together_stats", "decorator_status"): {"healthy", "degraded", "down", "unknown"},
    ("segment_coverage", "backlog_estimate_kind"): {"schatting"},
    ("quality_summary", "validation"): {"niet_gevalideerd_nas"},
    ("quality_finding", "ernst"): {"info", "waarschuwing", "fout"},
    ("quality_finding", "severity"): {"hoog", "middel", "aanwijzing", "onbekend"},
    ("subtitle_translation", "origin"): {"machine_translation", "sync_copy"},
    # BeoordelingController._statussen in de plugin (S-P5-107).
    ("subtitle_translation", "status"): {
        "concept",
        "te_beoordelen",
        "goedgekeurd",
        "gepubliceerd",
        "afgekeurd",
        "verborgen",
    },
    ("backups", "dekking"): {"onbekend"},
    ("gpu_lane", "stand"): {"ok", "full", "unknown"},
    ("gpu_lane", "topologie"): {"two_gpu", "a310_only", "uhd770_only", "single_other", "none", "onbekend"},
}
# B03-069: apparaatklasse, rol en venster zijn vaste woorden; nooit een naam of vrije tekst van een apparaat.
for _soort in ("device", "playback_stats"):
    VASTE_WAARDEN[(_soort, "device_class")] = {"tv", "browser", "mobile", "desktop", "other", "unknown"}
    VASTE_WAARDEN[(_soort, "role")] = {
        "jelly_leon_web",
        "jelly_leon_app",
        "official_app_serverweb",
        "stock_native",
        "unknown",
    }
VASTE_WAARDEN[("playback_stats", "window")] = {"24h"}
TIJDEN = {
    "created_at",
    "updated_at",
    "measured_at",
    "gevonden_op",
    "laatst_gezien",
    "laatste_scan",
    "laatste_migratiekopie",
    "last_run_utc",
    "finished_at",
    "first_seen_at",
    "last_seen_at",
    "start_utc",
    "end_utc",
}
EVAL_ID = re.compile(r"eval-[0-9]{14}-[0-9a-f]{8}")
IDS = {"id", "finding_id", "evidence_id", "library_id", "translation_id", "series_id", "run_id"}
OPAQUE = re.compile(r"(?:o_[0-9a-f]{32}|(?:f|scan)-[0-9]{1,19}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})")
VASTE_IDS = {
    "watch_together_stats": {"watch_together_stats"},
    "playback_stats": {"laatste_24u"},
    "gpu_lane": {"a310_class", "uhd770_class", "gpu", "cpu"},
    "quality_summary": {"totaal"},
    "recommender_status": {"recommendations"},
    "backups": {"core", "quality", "devices", "segments", "subtitles", "recommendations", "watchtogether"},
}
GEVOELIG = {
    "title",
    "titel",
    "name",
    "naam",
    "path",
    "pad",
    "filename",
    "bestandsnaam",
    "filepath",
    "ip",
    "ipv4",
    "ipv6",
    "address",
    "adres",
    "hostname",
    "email",
    "mail",
    "url",
    "uri",
    "token",
    "password",
    "username",
    "location",
    "log",
    "logs",
    "thumbnail",
    "thumbnails",
}
SAMENGESTELD = (
    "title",
    "titel",
    "name",
    "naam",
    "path",
    "pad",
    "address",
    "adres",
    "url",
    "itemid",
    "mediaid",
    "userid",
    "deviceip",
    "ipaddr",
    "logexcerpt",
)
EVENT_TELLINGEN = frozenset(
    ["bestanden", "bevindingen", "duur_s", "participants", "active_groups", "count", "total", "jobs", "slots"]
)


# Alleen vaste woorden gaan als ernst/reden door; al het andere valt weg (geen vrije tekst in de Hub).
EVENT_ERNST = frozenset({"kritiek", "hoog", "middel", "laag", "info"})
EVENT_SEVERITY = frozenset(
    {"critical", "kritiek", "info", "high", "hoog", "warning", "waarschuwing", "medium", "middel", "low", "laag"}
)
EVENT_REDENEN = frozenset(
    [
        "playback_active",
        "mediaguard_cpu_lane",
        "outside_window",
        "daily_budget_used",
        "emergency_stop",
        "storage_breaker",
        "mass_orphans",
        "manual",
        "dependency_missing",
        "mediaguard_unknown",
        "media_mount_writable",
        "drift",
        "laggard",
        "follower_lost",
        "decorator_inactive",
        "external_not_allowed",
        "kid_vpn_mix",
        "not_invited",
    ]
)


# Vaste codes van een bevinding (type, categorie, status, dekking, reden): kleine letters, cijfers, punt en streepje.
CODE = re.compile(r"[a-z0-9][a-z0-9_.]{0,47}")
CODES = {("quality_finding", k) for k in ("status", "coverage_level", "reason_code")} | {
    ("recommender_status", "reason_code")
}
# Echte bevindingstypen en categorieën van de plugin (Detectie.cs, Detectie.Niveau3.cs); al het andere wordt null.
BEVINDING_TYPEN = frozenset(
    {
        "storage_read_error", "container_error", "truncated", "decode_error", "timestamp_irregular",
        "silent_track", "channel_silent", "audio_shorter_than_video", "audio_dropout", "audio_clipping",
        "black_segment", "frozen_segment", "not_checkable", "subtitle_language_unknown",
        "subtitle_language_mismatch", "subtitle_wrong_version", "subtitle_framerate_drift", "subtitle_offset",
    }
)  # fmt: skip
BEVINDING_CATEGORIEEN = frozenset({"video", "audio", "opslag", "ondertitel", "taal"})
TOEGESTAAN = {("quality_finding", "type"): BEVINDING_TYPEN, ("quality_finding", "category"): BEVINDING_CATEGORIEEN}
DETECTOR_NAAM = re.compile(r"quality\.(?:0|1|1\.5|2|3|inventory|structure|full|subtitles|sample)")
DETECTOR_VERSIE = re.compile(r"[0-9]{1,4}")
SLEUTEL = re.compile(r"[a-z][a-z0-9_]{0,39}")


def onjuist() -> OutboundError:
    return OutboundError("bron_antwoord_ongeldig")


# (ouder, sleutel) die de plugin echt levert en waar "name" een technische code is, geen naam van iemand of iets.
# Alleen voor deze itemtypen; `embeddings.model_name` mag alleen `null` zijn (zie `embeddings`).
TOEGESTANE_SLEUTELS = {("embeddings", "model_name"), ("baseline_best", "name")}
SLEUTELTYPEN = {"recommender_status", "recommender_evaluation"}


def controleer_inhoud(value: Any, depth: int = 0, ouder: str = "", soort: str = "") -> None:
    if depth > 24:
        raise onjuist()
    if isinstance(value, dict):
        for key, child in value.items():
            if soort in SLEUTELTYPEN and (ouder, key) in TOEGESTANE_SLEUTELS:
                controleer_inhoud(child, depth + 1, key, soort)
                continue
            woorden = re.sub(r"([a-z])([A-Z])", r"\1_\2", key).lower()
            delen = re.findall(r"[a-z0-9]+", woorden)
            if GEVOELIG.intersection(delen) or "".join(delen).endswith(SAMENGESTELD):
                raise OutboundError("bron_privacyveld")
            controleer_inhoud(child, depth + 1, key, soort)
    elif isinstance(value, list):
        for entry in value:
            controleer_inhoud(entry, depth + 1, ouder, soort)
    elif isinstance(value, str):
        if "/" in value or "\\" in value:
            raise OutboundError("bron_privacyveld")
        try:
            ip_address(value)
        except ValueError:
            return
        raise OutboundError("bron_privacyveld")


def tijd(value: Any) -> datetime:
    if not isinstance(value, str) or len(value) > 40:
        raise onjuist()
    try:
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is not None:
            return moment
    except ValueError:
        pass
    raise onjuist()


def cursor(value: Any) -> str | None:
    if value is None or (isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,17})", value)):
        return value
    raise onjuist()


def getal(value: Any, *, negatief: bool = False) -> int | float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not -(2**63) < value < 2**63
        or not math.isfinite(value)
    ):
        raise onjuist()
    if value < 0 and not negatief:
        raise onjuist()
    return value


CLAIMS = {"aantoonbaar_beter", "beter_dan_standaardinstelling", "functioneel_synthetisch", "niet_aangetoond"}


def aantal_of_klein(value: Any) -> int | float | str:
    """Gebruikersaantal van de plugin: een getal, of `lt_3` als er te weinig zijn om te tonen."""
    return value if value == "lt_3" else getal(value)


def fractie(value: Any) -> int | float:
    getal_waarde = getal(value)
    if getal_waarde > 1:
        raise onjuist()
    return getal_waarde


def model(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise onjuist()
    out: dict[str, Any] = {}
    for naam in ("items", "last_rebuild_ms", "pss_delta_mib"):
        if naam in value:
            out[naam] = None if value[naam] is None else getal(value[naam], negatief=naam == "pss_delta_mib")
    for naam in ("users_warm", "users_cold"):
        if naam in value:
            out[naam] = None if value[naam] is None else aantal_of_klein(value[naam])
    if "trained_at" in value:
        out["trained_at"] = None if value["trained_at"] is None else iso(tijd(value["trained_at"]))
    return out


def embeddings(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("mode") not in {"off", "on"}:
        raise onjuist()
    if value.get("status") not in {"off", "healthy", "degraded", "down", "unknown"}:
        raise onjuist()
    if value.get("model_name") is not None:  # de plugin levert altijd null; geen open tekst doorlaten
        raise onjuist()
    return {"mode": value["mode"], "status": value["status"], "model_name": None}


def evaluatie(value: Any) -> dict[str, Any] | None:
    """Eén offline-evaluatierun: alleen aggregaten, een vaste claim en een run-ID; nooit een gebruiker of item."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise onjuist()
    basis = value.get("baseline_best", {}).get("ndcg10") if isinstance(value.get("baseline_best"), dict) else None
    if not isinstance(value.get("run_id"), str) or not EVAL_ID.fullmatch(value["run_id"]):
        raise onjuist()
    if value.get("dataset") != "local_holdout" or value.get("claim") not in CLAIMS:
        raise onjuist()
    return {
        "run_id": value["run_id"],
        "dataset": "local_holdout",
        "finished_at": iso(tijd(value.get("finished_at"))),
        "ndcg10": fractie(value.get("ndcg10")),
        "recall10": fractie(value.get("recall10")),
        "baseline_best_ndcg10": fractie(basis if basis is not None else value.get("baseline_best_ndcg10")),
        "users": aantal_of_klein(value.get("users")),
        "claim": value["claim"],
    }


GENESTE_PROJECTIES = {
    ("recommender_status", "model"): model,
    ("recommender_status", "embeddings"): embeddings,
    ("recommender_status", "last_evaluation"): evaluatie,
}


def evaluatierij(row: dict[str, Any]) -> dict[str, Any]:
    uit = evaluatie(row)
    if uit is None or row.get("id") not in (None, uit["run_id"]):
        raise onjuist()
    uit["id"] = uit["run_id"]
    if row.get("observed_at") is not None:
        uit["observed_at"] = iso(tijd(row["observed_at"]))
    return uit


def projecteer(row: Any, soort: str) -> dict[str, Any]:
    if not isinstance(row, dict):
        raise onjuist()
    if soort == "recommender_evaluation":
        return evaluatierij(row)
    out: dict[str, Any] = {}
    for k, v in row.items():
        if (project := GENESTE_PROJECTIES.get((soort, k))) is not None:
            out[k] = project(v)
        elif k in IDS:
            if v is not None and (
                not isinstance(v, str) or not (OPAQUE.fullmatch(v) or (k == "id" and v in VASTE_IDS.get(soort, set())))
            ):
                raise onjuist()
            out[k] = v
        elif k in TIJDEN or k == "observed_at":
            out[k] = iso(tijd(v)) if v is not None else None
        elif (velden := GENESTE_TELLINGEN.get((soort, k))) is not None:
            if not isinstance(v, dict):
                raise onjuist()
            out[k] = {
                naam: getal(aantal) if aantal is not None else None for naam, aantal in v.items() if naam in velden
            }
        elif (waarden := VASTE_WAARDEN.get((soort, k))) is not None:
            if not isinstance(v, str) or v not in waarden:
                raise onjuist()
            out[k] = v
        elif (soort, k) in TOEGESTAAN:
            if v is not None and not isinstance(v, str):
                raise onjuist()
            out[k] = v if v in TOEGESTAAN[(soort, k)] else None
        elif (soort, k) in CODES:
            if v is None:
                out[k] = None
            elif isinstance(v, str) and CODE.fullmatch(v):
                out[k] = v
            else:
                raise onjuist()
        elif soort == "quality_finding" and k == "ranges":
            out[k] = vensters(v)
        elif soort == "quality_finding" and k == "verification":
            out[k] = verificatie(v)
        elif k in GETALLEN.get(soort, ()):
            out[k] = getal(v) if v is not None else None
        elif k in VLAGGEN.get(soort, ()):
            if type(v) is not bool:
                raise onjuist()
            out[k] = v
    return out


def vensters(waarde: Any) -> list[dict[str, int | float]]:
    """Tijdvensters: alleen `start_s` en `end_s` als getal. De plugin geeft er tot 50; we tonen de eerste vijf."""
    if not isinstance(waarde, list) or len(waarde) > 50:
        raise onjuist()
    uit = []
    for v in waarde[:5]:
        if not isinstance(v, dict):
            raise onjuist()
        uit.append({k: getal(v[k]) for k in ("start_s", "end_s") if k in v})
    return uit


def verificatie(waarde: Any) -> dict[str, Any]:
    if not isinstance(waarde, dict) or type(waarde.get("reproduced")) is not bool:
        raise onjuist()
    return {"reproduced": waarde["reproduced"], "runs": getal(waarde.get("runs"))}


def meetwaarden(waarde: Any) -> dict[str, int | float | bool]:
    """Alleen getallen en waarheidswaarden onder een veilige sleutel; tekst (een logregel) valt weg."""
    if not isinstance(waarde, dict):
        raise onjuist()
    return {
        k: v if type(v) is bool else getal(v, negatief=True)
        for k, v in waarde.items()
        if SLEUTEL.fullmatch(k) and (type(v) is bool or isinstance(v, (int, float)))
    }


def controleer_bewijs(row: dict[str, Any]) -> dict[str, Any]:
    """Privacycontrole van bewijs; `detector.name` is een detectorcode, geen naam van persoon of bestand."""
    detector = row.get("detector")
    if isinstance(detector, dict) and "name" in detector:
        row = {**row, "detector": {**{k: v for k, v in detector.items() if k != "name"}, "code": detector["name"]}}
    controleer_inhoud(row)
    return row


def evidence(row: dict[str, Any], bewijs_id: str) -> dict[str, Any]:
    """Bewijs: tijdvensters, meetwaarden, detector en verificatie; nooit tekst, pad, titel of beeld."""
    if row.get("id", row.get("evidence_id")) != bewijs_id:
        raise onjuist()
    detector = row.get("detector", {})
    if not isinstance(detector, dict):
        raise onjuist()
    naam, versie = detector.get("code", detector.get("name")), detector.get("version")
    # Buiten de pluginlijst wordt de waarde null: een foute server kan hier geen bestandsnaam of titel kwijt.
    naam = naam if isinstance(naam, str) and DETECTOR_NAAM.fullmatch(naam) else None
    versie = versie if isinstance(versie, str) and DETECTOR_VERSIE.fullmatch(versie) else None
    out = projecteer({k: row[k] for k in ("id", "finding_id", "observed_at", "created_at") if k in row}, "evidence")
    out["id"] = bewijs_id
    out["windows"] = vensters(row.get("windows", []))
    out["measurements"] = meetwaarden(row.get("measurements", {}))
    out["detector"] = {"name": naam, "version": versie, "thresholds": meetwaarden(detector.get("thresholds", {}))}
    if "verification" in row:
        out["verification"] = verificatie(row["verification"])
    return out


def _woord(*waarden: str) -> Callable[[Any], Any]:
    """Vast woord of niets: andere tekst (bijvoorbeeld een titel) valt weg, de rest van het event blijft (geschoond)."""
    return lambda v: v if isinstance(v, str) and v in waarden else None


def _opaak(v: Any) -> str:
    if not isinstance(v, str) or not OPAQUE.fullmatch(v):
        raise onjuist()
    return v


def _codes(*waarden: str) -> Callable[[Any], Any]:
    def lijst(v: Any) -> list[str]:
        if not isinstance(v, list) or len(v) > 16:
            raise onjuist()
        return [c for c in v if isinstance(c, str) and c in waarden]

    return lijst


# S-P5-62: ondertitelevents (B03 §10.10/F3.5.5, plugin @ S-P5-107). Per veld de controle; `None` = veld weglaten.
_REVIEW_REDENEN = (
    "score_band",
    "feedback_drempel",
    "spoorkeuze_zou_verschuiven",
    # shortcut: pluginreden mislukte kalibratie ontbreekt (woordregel), valt weg als onbekend; opnemen na hernoemen.
    "kalibratie_niet_toegestaan",
    "auto_publish_uit",
    "video_onbekend",
    "vermoedelijke_knip",
)
_BLOKKADES = (
    "herkomst",
    "structuurfout",
    "lege_cues",
    "onvertaald",
    "onder_afkeurgrens",
    "bron_onleesbaar",
    "beheerder",
    "vertaling_ongeldig",
    *_REVIEW_REDENEN,
)
ONDERTITEL_VELDEN: dict[str, Callable[[Any], Any]] = {
    "translation_id": _opaak,
    "pair": _woord("en-nl"),
    "score": getal,
    "revision": getal,
    "cues_changed": getal,
    "failed": getal,
    "orphan_count": getal,
    "offset_ms": lambda v: getal(v, negatief=True),
    "framerate_factor": getal,
    "status": _woord(*VASTE_WAARDEN[("subtitle_translation", "status")]),
    "reason_code": _woord(*_REVIEW_REDENEN, "orphan_surge", "breaker"),
    "blockers": _codes(*_BLOKKADES),
    "scope": _woord("item", "series", "library", "server"),
    # MtVertaalClient.StandAsync: availability en engine; model-ID's zijn vrije tekst en worden nooit bewaard.
    "state": _woord("uit", "beschikbaar", "onbereikbaar", "geweigerd"),
    "engine": _woord("mt_app", "ollama", "none"),
    "model_ids": lambda _: None,
}
ONDERTITEL_EVENTS = {
    "media.subtitle.translated": {"translation_id", "pair", "score", "status", "revision"},
    "media.subtitle.synced": {"translation_id", "offset_ms", "framerate_factor"},
    "media.subtitle.review_requested": {"translation_id", "score", "reason_code"},
    "media.subtitle.corrected": {"translation_id", "revision", "cues_changed"},
    "media.subtitle.rejected": {"translation_id", "blockers"},
    "media.subtitle.superseded": {"translation_id"},
    "media.subtitle.depublished": {"scope", "failed"},  # `count` is een algemene telling
    "media.subtitle_engine.changed": {"state", "engine", "model_ids"},
    "media.subtitle_store.frozen": {"reason_code", "orphan_count"},
}
# Wat elk event mag dragen naast zijn eigen velden (zie `event`).
ALGEMENE_VELDEN = EVENT_TELLINGEN | {"hardware", "breaker", "ernst", "severity", "reason", "first_at"}
# Vaste entity-ID's van de ondertitelmodule: de motor en het bereik van een depublicatie; nooit een item-ID.
ONDERTITEL_ENTITEITEN = {"engine", "item", "series", "library", "server"}


def ondertitel_payload(event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Onbekend ondertiteltype of veld buiten de witte lijst: geweigerd. Waarde buiten vaste woorden: geschoond."""
    velden = ONDERTITEL_EVENTS.get(event_type)
    if velden is None or not set(payload) <= velden | ALGEMENE_VELDEN:
        raise onjuist()
    uit = {k: ONDERTITEL_VELDEN[k](v) for k, v in payload.items() if k in velden}
    return {k: v for k, v in uit.items() if v is not None}


def event(row: Any) -> EventEnvelope:
    try:
        env = EventEnvelope.model_validate(row)
    except ValidationError:
        raise onjuist() from None
    ondertitel = env.event_type.startswith("media.subtitle")
    if (
        env.source_app != "jelly-leon"
        or not env.event_type.startswith("media.")
        or env.source_event_id != f"jl-{env.event_id}"
        or env.payload_ref is not None
        or not (
            OPAQUE.fullmatch(env.entity.id)
            or env.entity.id in {"core", "worker", "quality", "devices", "media", "jelly-leon"}
            or (ondertitel and env.entity.id in ONDERTITEL_ENTITEITEN)
        )
        or not (OPAQUE.fullmatch(env.actor.id) or (env.actor.type == "system" and env.actor.id == "jelly-leon"))
    ):
        raise onjuist()
    payload: dict[str, Any] = ondertitel_payload(env.event_type, env.payload) if ondertitel else {}
    payload |= {k: getal(v) for k, v in env.payload.items() if k in EVENT_TELLINGEN}
    for flag in ("hardware", "breaker"):
        if flag in env.payload:
            if type(env.payload[flag]) is not bool:
                raise onjuist()
            payload[flag] = env.payload[flag]
    for naam, toegestaan in (("ernst", EVENT_ERNST), ("severity", EVENT_SEVERITY), ("reason", EVENT_REDENEN)):
        waarde = env.payload.get(naam)
        if isinstance(waarde, str) and waarde in toegestaan:  # lijst of object is niet hashbaar: weglaten
            payload[naam] = waarde
    if env.payload.get("first_at") is not None:
        payload["first_at"] = iso(tijd(env.payload["first_at"]))
    return env.model_copy(update={"payload": payload})
