"""Rechtenmatrix over ÁLLE routes van de Hub-API (contract §4; 03_RISICO_AUTONOMIE: autorisatie op elke route).

- Elke route moet in ``MATRIX`` staan: een nieuwe route zonder expliciete rechtenkeuze laat deze test falen.
- Zonder aanmelding → 401 ``unauthorized`` op elke niet-publieke route (nooit "open bij fout").
- Een rol onder het minimum → 403 ``forbidden``; een service-token op een gebruikersroute → 403; een gebruikerssessie
  op een dienstroute → 401.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from conftest import dienstheaders, idem, login_as, make_user

pytestmark = pytest.mark.integration

PUBLIC = "public"
SERVICE = "service"
VIEWER_OR_SERVICE = "viewer_or_service"
RANK = {"kind": 0, "viewer": 1, "operator": 2, "admin": 3}

MATRIX: dict[tuple[str, str], str] = {
    ("GET", "/healthz"): PUBLIC,
    ("GET", "/readyz"): PUBLIC,
    ("GET", "/"): PUBLIC,
    ("GET", "/api/v1/setup/status"): PUBLIC,
    ("POST", "/api/v1/setup/admin"): PUBLIC,
    ("POST", "/api/v1/auth/login"): PUBLIC,
    ("GET", "/api/v1/auth/jwks"): PUBLIC,
    ("GET", "/api/v1/auth/key-rotations"): PUBLIC,
    ("POST", "/api/v1/auth/key-rotations"): "admin",
    ("POST", "/api/v1/auth/break-glass/login"): PUBLIC,
    ("GET", "/api/v1/auth/oidc/beschikbaar"): PUBLIC,
    ("GET", "/api/v1/auth/oidc/login"): PUBLIC,
    ("GET", "/api/v1/auth/oidc/callback"): PUBLIC,
    ("GET", "/api/v1/auth/oidc"): "admin",
    ("PUT", "/api/v1/auth/oidc"): "admin",
    ("POST", "/api/v1/auth/oidc/discover"): "admin",
    ("POST", "/api/v1/auth/oidc/test"): "admin",
    ("POST", "/api/v1/auth/oidc/inschakelen"): "admin",
    ("GET", "/api/v1/sessions"): "admin",
    ("POST", "/api/v1/users/{user_id}/sessions/revoke"): "admin",
    ("GET", "/api/v1/sso/status"): "admin",
    ("GET", "/api/v1/auth/keyset"): "viewer",
    ("GET", "/api/v1/auth/break-glass"): "admin",
    ("POST", "/api/v1/auth/break-glass/setup"): "admin",
    ("POST", "/api/v1/auth/break-glass/rotate"): "admin",
    ("POST", "/api/v1/auth/break-glass/confirm"): "admin",
    ("POST", "/api/v1/auth/break-glass/selftest"): "admin",
    ("PUT", "/api/v1/auth/break-glass/cgnat"): "admin",
    ("POST", "/api/v1/services/enroll"): PUBLIC,
    ("POST", "/api/v1/auth/logout"): "kind",
    ("GET", "/api/v1/auth/me"): "kind",
    ("POST", "/api/v1/auth/password"): "kind",
    ("POST", "/api/v1/auth/service-jwt"): "kind",
    ("GET", "/api/v1/auth/sessions"): "kind",
    ("POST", "/api/v1/auth/sessions/{session_id}/revoke"): "kind",
    ("GET", "/api/v1/audit"): "admin",
    ("GET", "/api/v1/audit/verify"): "admin",
    ("GET", "/api/v1/ai/providers"): "viewer",
    ("GET", "/api/v1/ai/audit"): "admin",
    ("GET", "/api/v1/ai/kennis/{incident_id}"): "viewer",
    ("POST", "/api/v1/ai/chat"): "viewer",
    ("POST", "/api/v1/ai/diagnose"): "operator",
    ("POST", "/api/v1/ai/plan"): "operator",
    ("PUT", "/api/v1/apps/{app_id}/updateproef"): "admin",
    ("POST", "/api/v1/ai/updateplan/{app_id}"): "operator",
    ("POST", "/api/v1/ai/flowconcept"): "operator",
    ("GET", "/api/v1/ai/flowconcept/{concept_id}/zandbak"): "operator",
    ("GET", "/api/v1/ai/veiligheidsrapport"): "viewer",
    ("GET", "/api/v1/ai/aanbevelingen"): "admin",
    ("GET", "/api/v1/ai/feedback/{incident_id}"): "admin",
    ("PUT", "/api/v1/ai/feedback/{incident_id}"): "admin",
    ("DELETE", "/api/v1/ai/feedback/{incident_id}"): "admin",
    ("GET", "/api/v1/incidents"): "viewer",
    ("GET", "/api/v1/incidents/samenvatting"): "viewer",
    ("GET", "/api/v1/incidents/downloadketen/{wanted_id}"): "viewer",
    ("GET", "/api/v1/policy"): "viewer",
    ("GET", "/api/v1/actions/noodstop"): "viewer",
    ("PUT", "/api/v1/actions/noodstop"): "admin",
    ("POST", "/api/v1/actions"): "operator",
    ("GET", "/api/v1/actions"): "viewer",
    ("GET", "/api/v1/actions/{request_id}"): "viewer",
    ("POST", "/api/v1/actions/{request_id}/approve"): "admin",
    ("POST", "/api/v1/actions/{request_id}/reject"): "admin",
    ("POST", "/api/v1/actions/{request_id}/execute"): "operator",
    ("POST", "/api/v1/actions/{request_id}/reconcile"): "operator",
    ("GET", "/api/v1/incidents/{incident_id}"): "viewer",
    ("GET", "/api/v1/incidents/{incident_id}/events"): "viewer",
    ("GET", "/api/v1/incidents/{incident_id}/bewijs"): "viewer",
    ("POST", "/api/v1/incidents/{incident_id}/erkennen"): "operator",
    ("POST", "/api/v1/incidents/{incident_id}/snooze"): "operator",
    ("POST", "/api/v1/incidents/{incident_id}/oplossen"): "operator",
    ("POST", "/api/v1/incidents/{incident_id}/notities"): "operator",
    ("GET", "/api/v1/incidents/{incident_id}/supportbundel"): "operator",
    ("GET", "/api/v1/incidents/{incident_id}/onderzoek"): "operator",
    ("POST", "/api/v1/incidents/{incident_id}/herstel-voorstellen"): "operator",
    ("POST", "/api/v1/incidents/{incident_id}/veilige-modus"): "operator",
    ("GET", "/api/v1/runbooks"): "viewer",
    ("GET", "/api/v1/runbooks/{runbook_id}"): "viewer",
    ("POST", "/api/v1/logs"): SERVICE,
    ("POST", "/api/v1/executor/secret-claims"): SERVICE,
    ("GET", "/api/v1/logs"): "operator",
    ("GET", "/api/v1/logs/bronnen"): "operator",
    ("GET", "/api/v1/apps"): "viewer",
    ("GET", "/api/v1/catalog/availability"): SERVICE,
    ("GET", "/api/v1/catalog/model-apps"): "viewer",
    ("POST", "/api/v1/catalog/plans/install"): "operator",
    ("GET", "/api/v1/catalog/plans/{plan_id}"): "viewer",
    ("POST", "/api/v1/catalog/plans/{plan_id}/steps/{step_id}/propose"): "operator",
    ("GET", "/api/v1/updatecentrum/apps"): "viewer",
    ("GET", "/api/v1/updatecentrum/apps/{app}"): "viewer",
    ("POST", "/api/v1/updatecentrum/apps/{app}/updateplan"): "operator",
    ("POST", "/api/v1/updatecentrum/apps/{app}/terugzetplan"): "operator",
    ("POST", "/api/v1/updatecentrum/apps/{app}/uitval"): "operator",
    ("POST", "/api/v1/apps/discover"): "operator",
    ("GET", "/api/v1/apps/{app_uuid}"): "viewer",
    ("PUT", "/api/v1/adapterkoppelingen/{link_id}/mso-actiesleutel"): "admin",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/mso-wijzigingen"): "admin",
    ("GET", "/api/v1/actions/{request_id}/open-in-mso"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen"): "kind",
    ("GET", "/api/v1/adapterkoppelingen/my-house"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen/jelly-leon/registraties"): "admin",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/jelly-leon/bibliotheek"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/jelly-leon/items"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/jelly-leon/ondertitels"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/jelly-leon/evidence/{bewijs_id}"): "viewer",
    ("POST", "/api/v1/adapterkoppelingen"): "admin",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}"): "kind",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/huis"): "viewer",
    ("GET", "/api/v1/adapterkoppelingen/{link_id}/mediaguard"): VIEWER_OR_SERVICE,
    ("PATCH", "/api/v1/adapterkoppelingen/{link_id}"): "admin",
    ("DELETE", "/api/v1/adapterkoppelingen/{link_id}"): "admin",
    ("POST", "/api/v1/adapterkoppelingen/{link_id}/test"): "admin",
    ("PUT", "/api/v1/adapterkoppelingen/{link_id}/poolleesrecht"): "admin",
    ("GET", "/api/v1/monitoring/sources"): "operator",
    ("POST", "/api/v1/monitoring/sources"): "admin",
    ("GET", "/api/v1/monitoring/sources/{source_id}"): "operator",
    ("PATCH", "/api/v1/monitoring/sources/{source_id}"): "admin",
    ("POST", "/api/v1/monitoring/sources/{source_id}/test"): "admin",
    ("POST", "/api/v1/monitoring/poll"): "operator",
    ("GET", "/api/v1/monitoring/health"): "viewer",
    ("POST", "/api/v1/monitoring/heartbeat"): SERVICE,
    ("GET", "/api/v1/monitoring/status"): "viewer",
    ("GET", "/api/v1/monitoring/coverage"): "viewer",
    ("GET", "/api/v1/monitoring/out-of-band"): "viewer",
    ("POST", "/api/v1/monitoring/out-of-band/bevestiging"): "admin",
    ("GET", "/api/v1/monitoring/monitorplan"): "operator",
    ("GET", "/api/v1/monitoring/voorspellingen"): "viewer",
    ("POST", "/api/v1/monitoring/voorspellingen/onterecht"): "admin",
    ("POST", "/api/v1/monitoring/monitorplan/{app_id}/bevestiging"): "admin",
    ("POST", "/api/v1/monitoring/monitorplan/{app_id}/bevestiging/intrekken"): "admin",
    ("GET", "/api/v1/observability/nas"): VIEWER_OR_SERVICE,
    ("GET", "/api/v1/kosten"): "viewer",
    ("GET", "/api/v1/kosten/budget"): "viewer",
    ("PUT", "/api/v1/kosten/budget"): "admin",
    # S-P5-57: elke rol, ook kind; de zoekdienst beslist met de doorgegeven gebruikerscontext wat iemand ziet.
    ("GET", "/api/v1/zoeken"): "kind",
    ("GET", "/api/v1/zoeken/antwoord"): "kind",
    # S-P5-58: bronnen lezen mag elke rol (de dienst beslist); toestemming, intrekken en herindexeren minstens operator.
    ("GET", "/api/v1/zoeken/bronnen"): "kind",
    ("GET", "/api/v1/zoeken/bronnen/toestemmingstekst"): "kind",
    ("GET", "/api/v1/zoeken/bronnen/{bron}/runs"): "kind",
    ("GET", "/api/v1/zoeken/privacy"): "kind",
    ("POST", "/api/v1/zoeken/bronnen/{bron}/toestemming"): "operator",
    ("POST", "/api/v1/zoeken/bronnen/{bron}/intrekken"): "operator",
    ("POST", "/api/v1/zoeken/bronnen/{bron}/herindexeren"): "operator",
    # S-P5-56: netwerk lezen vanaf viewer (kind nooit); markeren en voorstellen minstens operator.
    ("GET", "/api/v1/netwerk/apparaten"): "viewer",
    ("GET", "/api/v1/netwerk/apparaten/{apparaat}/historie"): "viewer",
    ("GET", "/api/v1/netwerk/dns"): "viewer",
    ("GET", "/api/v1/netwerk/verkeer"): "viewer",
    ("GET", "/api/v1/netwerk/vpn"): "viewer",
    ("GET", "/api/v1/netwerk/tunnels"): "viewer",
    ("GET", "/api/v1/netwerk/bevindingen"): "viewer",
    ("POST", "/api/v1/netwerk/dns/voorstellen"): "operator",
    ("POST", "/api/v1/netwerk/bevindingen/{bevinding}/markering"): "operator",
    ("POST", "/api/v1/netwerk/bevindingen/{bevinding}/voorstellen"): "operator",
    # S-P5-59: spraak in de chat; vanaf viewer (kind nooit), de zoekdienst beslist verder over eigenaarschap.
    ("GET", "/api/v1/spraak/status"): "viewer",
    ("GET", "/api/v1/spraak/sessies"): "viewer",
    ("GET", "/api/v1/spraak/sessies/{sessie}/transcripten"): "viewer",
    ("GET", "/api/v1/spraak/toestemmingen"): "viewer",
    ("POST", "/api/v1/spraak/sessies"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/beeindigen"): "viewer",
    ("DELETE", "/api/v1/spraak/sessies/{sessie}"): "viewer",
    ("DELETE", "/api/v1/spraak/sessies/{sessie}/transcripten"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/beurten"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/spraakbeurten"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/transcripten/{transcript}/bevestigen"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/transcripten/{transcript}/intentie"): "viewer",
    ("POST", "/api/v1/spraak/sessies/{sessie}/transcripten/{transcript}/uitspraak"): "viewer",
    ("POST", "/api/v1/spraak/toestemmingen"): "viewer",
    ("POST", "/api/v1/spraak/toestemmingen/{toestemming}/intrekken"): "viewer",
    # S-P5-60: forkregister alleen lezen; kind nooit.
    ("GET", "/api/v1/forks"): "viewer",
    ("GET", "/api/v1/forks/{sleutel}"): "viewer",
    ("GET", "/api/v1/forks/{sleutel}/voorstel"): "viewer",
    # S-P5-61: verwijder- en verhuisplan alleen lezen; kind nooit.
    ("GET", "/api/v1/verwijderen/{naam}/verwijderplan"): "viewer",
    ("GET", "/api/v1/verwijderen/{naam}/verhuisplan"): "viewer",
    ("GET", "/api/v1/metrics/series"): VIEWER_OR_SERVICE,
    ("GET", "/api/v1/metrics/query"): VIEWER_OR_SERVICE,
    ("GET", "/api/v1/alerts"): "viewer",
    ("POST", "/api/v1/alerts/{alert_id}/snooze"): "operator",
    ("GET", "/api/v1/alerts/rules"): "viewer",
    ("POST", "/api/v1/alerts/rules"): "admin",
    ("PATCH", "/api/v1/alerts/rules/{rule_id}"): "admin",
    ("POST", "/api/v1/alerts/rules/{rule_id}/snooze"): "operator",
    ("GET", "/api/v1/notifications"): "operator",
    ("POST", "/api/v1/notifications"): "operator",
    ("GET", "/api/v1/notifications/channels"): "operator",
    ("POST", "/api/v1/notifications/channels"): "admin",
    ("PATCH", "/api/v1/notifications/channels/{channel_id}"): "admin",
    ("POST", "/api/v1/notifications/channels/{channel_id}/test"): "admin",
    ("GET", "/api/v1/users"): "admin",
    ("POST", "/api/v1/users"): "admin",
    ("PATCH", "/api/v1/users/{user_id}"): "admin",
    ("POST", "/api/v1/backups/draagbaar/export"): "admin",
    ("GET", "/api/v1/backups/draagbaar/export/{job_id}"): "admin",
    ("POST", "/api/v1/backups/draagbaar/proefherstel"): "admin",
    ("POST", "/api/v1/backups/draagbaar/herstel"): "admin",
    ("GET", "/api/v1/backups/coverage"): "viewer",
    ("GET", "/api/v1/backups/restore-tests"): "viewer",
    ("POST", "/api/v1/backups/restore-tests"): "admin",
    ("GET", "/api/v1/backups/self"): "viewer",
    ("GET", "/api/v1/backups/extern"): "viewer",
    ("GET", "/api/v1/backups/herstelpunten"): "viewer",
    ("POST", "/api/v1/backups/herstelpunten/{herstelpunt_id}/hersteltest"): "admin",
    ("GET", "/api/v1/backups/rampenscenario"): "viewer",
    ("POST", "/api/v1/backups/self"): "admin",
    ("POST", "/api/v1/backups/self/{backup_id}/verify"): "operator",
    ("GET", "/api/v1/backups/snapshot-policy/proposal"): "viewer",
    ("GET", "/api/v1/decisions"): "viewer",
    ("GET", "/api/v1/decisions/{decision_id}"): "viewer",
    ("POST", "/api/v1/decisions/{decision_id}/bewijs"): "admin",
    ("POST", "/api/v1/decisions/{decision_id}/meting"): "operator",
    ("POST", "/api/v1/decisions/{decision_id}/status"): "admin",
    ("PUT", "/api/v1/decisions/{decision_id}/waarde"): "admin",
    ("GET", "/api/v1/events"): "viewer",
    ("POST", "/api/v1/events/inbox"): SERVICE,
    ("GET", "/api/v1/gates"): "viewer",
    ("GET", "/api/v1/gates/{gate_id}"): "viewer",
    ("GET", "/api/v1/inventory"): "viewer",
    ("POST", "/api/v1/inventory/refresh"): "operator",
    ("GET", "/api/v1/inventory/{soort}"): "viewer",
    ("GET", "/api/v1/inventory/pools"): VIEWER_OR_SERVICE,
    ("GET", "/api/v1/jobs"): "viewer",
    ("GET", "/api/v1/jobs/{job_id}"): "viewer",
    ("GET", "/api/v1/registry/services"): "viewer",
    ("GET", "/api/v1/services"): "operator",
    ("POST", "/api/v1/services/enrollment-tokens"): "admin",
    ("POST", "/api/v1/services/pairing-codes"): "admin",
    ("POST", "/api/v1/services/self/rotate"): SERVICE,
    ("GET", "/api/v1/services/self"): SERVICE,
    ("POST", "/api/v1/services/{service_id}/unlink"): "admin",
    ("GET", "/api/v1/services/{service_id}/koppelstatus"): "operator",
    ("PUT", "/api/v1/services/{service_id}/truenas-app"): "admin",
    ("POST", "/api/v1/services/{service_id}/revoke"): "admin",
    ("POST", "/api/v1/services/{service_id}/rotate"): "admin",
    ("GET", "/api/v1/truenas"): "viewer",
    ("PUT", "/api/v1/truenas/api-key"): "admin",
    ("POST", "/api/v1/truenas/test"): "operator",
    ("POST", "/api/v1/truenas/tls/trust"): "admin",
    ("POST", "/api/v1/truenas/tls/untrust"): "admin",
    ("GET", "/connector/v1/discover"): VIEWER_OR_SERVICE,
    ("GET", "/connector/v1/health"): VIEWER_OR_SERVICE,
    ("GET", "/connector/v1/items"): VIEWER_OR_SERVICE,
    # Contract 1.3 §4.4: geen dienstscope voor de outbox en het bewijs van de Hub → alleen gebruikers.
    ("GET", "/connector/v1/events"): "viewer",
    ("GET", "/connector/v1/evidence/{evidence_id}"): "viewer",
    ("POST", "/connector/v1/propose"): VIEWER_OR_SERVICE,
    ("POST", "/connector/v1/apply"): VIEWER_OR_SERVICE,
    ("POST", "/connector/v1/rollback"): VIEWER_OR_SERVICE,
}

PATH_VALUES = {
    "wanted_id": "42",
    "decision_id": "D03",
    "soort": "datasets",  # De letterlijke poolroute heeft haar eigen rechtenrij.
    "gate_id": "deploy",
    "evidence_id": "onbekend",
}


def _routes(app: Any) -> set[tuple[str, str]]:
    """Alle routes uit het OpenAPI-schema (bron van waarheid, ook voor geneste routers) plus de statuspagina ``/``
    (``include_in_schema=False``). Ingebouwde documentatieroutes van FastAPI tellen niet mee."""
    out = {(m.upper(), path) for path, ops in app.openapi()["paths"].items() for m in ops}
    out.add(("GET", "/"))
    return out


def test_geen_verborgen_routes_buiten_het_schema(client: Any) -> None:
    """Routes die niet in het schema staan zouden de matrix ontlopen: alleen ``/`` en de docs zijn verborgen."""
    for path in ("/", "/api/openapi.json", "/api/docs"):
        assert client.get(path).status_code == 200
    assert client.get("/docs").status_code == 404 and client.get("/redoc").status_code == 404


def _url(path: str) -> str:
    for name, value in PATH_VALUES.items():
        path = path.replace("{" + name + "}", value)
    while "{" in path:
        start, end = path.index("{"), path.index("}")
        path = path[:start] + str(uuid.uuid4()) + path[end + 1 :]
    return path


def _call(client: Any, method: str, path: str, headers: dict[str, str] | None = None) -> Any:
    h = {**idem(), **(headers or {})}
    kwargs: dict[str, Any] = {"headers": h}
    if method in ("POST", "PUT", "PATCH"):
        kwargs["json"] = {}
    if path == "/connector/v1/items":
        path += "?type=decision"
    elif path.endswith("/jelly-leon/items"):
        path += "?type=backups"
    return client.request(method, _url(path), **kwargs)


def test_elke_route_staat_in_de_rechtenmatrix(app: Any) -> None:
    routes = _routes(app)
    missing = sorted(routes - set(MATRIX))
    stale = sorted(set(MATRIX) - routes)
    assert not missing, f"routes zonder expliciete rechtenkeuze in MATRIX: {missing}"
    assert not stale, f"MATRIX noemt routes die niet (meer) bestaan: {stale}"


def test_zonder_aanmelding_401_op_elke_niet_publieke_route(client: Any) -> None:
    for (method, path), need in sorted(MATRIX.items()):
        if need == PUBLIC:
            continue
        r = _call(client, method, path)
        assert r.status_code == 401, f"{method} {path}: {r.status_code} {r.text[:200]}"
        body = r.json()
        assert body["code"] == "unauthorized" and body["trace_id"], f"{method} {path}: {body}"
    # Een vervalst/ingetrokken service-token opent ook niets.
    for (method, path), need in sorted(MATRIX.items()):
        if need == PUBLIC:
            continue
        r = _call(client, method, path, {"Authorization": "Bearer svc_vervalst-token"})
        assert r.status_code == 401, f"{method} {path} met vervalst token: {r.status_code}"


def test_rol_onder_minimum_krijgt_403_en_dienst_versus_gebruiker(admin: Any, app: Any) -> None:
    for role in ("kind", "viewer", "operator"):
        make_user(admin, f"rol-{role}", role)
    clients = {role: login_as(app, f"rol-{role}") for role in ("kind", "viewer", "operator")}
    clients["admin"] = admin
    svc_headers = dienstheaders(admin, "home-control-hub")

    for (method, path), need in sorted(MATRIX.items()):
        if need == PUBLIC:
            continue
        for role, c in clients.items():
            if need == SERVICE:
                denied, expect = True, 401  # gebruikerssessie op een dienstroute
            elif need == VIEWER_OR_SERVICE:
                denied, expect = RANK[role] < RANK["viewer"], 403
            else:
                denied, expect = RANK[role] < RANK[need], 403
            if not denied:
                continue
            r = _call(c, method, path)
            assert r.status_code == expect, f"{role} → {method} {path}: {r.status_code} {r.text[:200]}"
            assert r.json()["code"] in ("forbidden", "unauthorized")
        if need not in (SERVICE, VIEWER_OR_SERVICE):
            # Een service-token is geen gebruiker: gebruikersroutes (ook 'kind') blijven dicht.
            r = _call(admin, method, path, svc_headers)
            assert r.status_code == 403, f"service-token → {method} {path}: {r.status_code} {r.text[:200]}"

    # Positieve controle (alleen lezen, zonder bijwerkingen): de minimale rol komt erdoor.
    for (method, path), need in sorted(MATRIX.items()):
        if method != "GET" or need in (PUBLIC, SERVICE):
            continue
        role = "viewer" if need == VIEWER_OR_SERVICE else need
        r = _call(clients[role], method, path)
        assert r.status_code not in (401, 403), f"{role} → {method} {path}: {r.status_code} {r.text[:200]}"
    for path in ("/connector/v1/discover", "/connector/v1/health"):
        assert _call(admin, "GET", path, svc_headers).status_code == 200
    # §4.4: besluiten alleen met besluiten.lezen (aan geen enkele dienst toegekend) → 403 scope_ontbreekt.
    r = _call(admin, "GET", "/connector/v1/items", svc_headers)
    assert r.status_code == 403 and r.json()["code"] == "scope_ontbreekt"


def test_vaste_scopes_per_dienst(admin: Any, app: Any) -> None:
    """C1.3-ASM-07: inventaris.lezen voor appstore-en-fork en jelly-leon-platform; home-control-hub niet; besluiten en
    backup.self voor geen enkele dienst. Een 403 scope_ontbreekt is geen intrekking: het token blijft geldig."""

    asf = dienstheaders(admin, "appstore-en-fork")
    jlp = dienstheaders(admin, "jelly-leon-platform")
    hch = dienstheaders(admin, "home-control-hub")
    path = "/api/v1/catalog/availability?train=stable&app=ix-app&version=1.4.8"
    for hdr in (jlp, hch):
        assert admin.get(path, headers=hdr).json()["beschikbaar"] == "onbekend"
    r = admin.get(path, headers=asf)
    assert r.status_code == 403 and r.json()["code"] == "scope_ontbreekt"
    assert r.json()["details"] == {"vereiste_scope": "catalogus.lezen"}
    for hdr in (asf, jlp):
        assert admin.get("/api/v1/apps", headers=hdr).status_code == 200
        r = admin.get(f"/api/v1/apps/{uuid.uuid4()}", headers=hdr)
        assert r.status_code == 404  # leesrecht, maar de app bestaat niet
    r = admin.get("/api/v1/apps", headers=hch)
    assert r.status_code == 403 and r.json()["code"] == "scope_ontbreekt"
    assert r.json()["details"]["vereiste_scope"] == "inventaris.lezen"
    for hdr in (asf, jlp, hch):
        for kind in ("decision", "backup.self"):
            r = admin.get(f"/connector/v1/items?type={kind}", headers=hdr)
            assert r.status_code == 403 and r.json()["code"] == "scope_ontbreekt", kind
        assert admin.get("/connector/v1/events", headers=hdr).json()["code"] == "scope_ontbreekt"
        assert admin.get("/api/v1/services/self", headers=hdr).status_code == 200  # nooit een intrekking
    # De beheerder ziet de scopes per dienst in de Hub-UI.
    items = {i["app_id"]: i for i in admin.get("/api/v1/services").json()["items"]}
    assert items["appstore-en-fork"]["scopes"] == ["inventaris.lezen"]
    assert items["jelly-leon-platform"]["scopes"] == ["catalogus.lezen", "inventaris.lezen"]
    assert items["home-control-hub"]["scopes"] == ["catalogus.lezen", "werklast.lezen"]


def test_werklast_alleen_voor_actieve_dienst_en_vier_leesroutes(admin: Any, app: Any) -> None:
    from fastapi.testclient import TestClient

    paden = (
        "/api/v1/observability/nas",
        "/api/v1/metrics/series",
        "/api/v1/metrics/query?series=1",
        f"/api/v1/adapterkoppelingen/{uuid.uuid4()}/mediaguard",
    )
    ander = dienstheaders(admin, "jelly-leon-platform")
    with TestClient(app, base_url="https://testserver", headers=dienstheaders(admin, "home-control-hub")) as dienst:
        leeg = dienst.get("/api/v1/observability/nas").json()
        assert leeg["items"] == [] and set(leeg["onbekend"]) == {
            "cpu.gebruik",
            "geheugen.beschikbaar_pct",
            "gpu.gebruik",
        }
        for pad in paden:
            r = admin.get(pad, headers=ander)
            assert r.status_code == 403 and r.json()["details"] == {"vereiste_scope": "werklast.lezen"}
            for methode in ("POST", "PUT", "PATCH", "DELETE"):
                assert dienst.request(methode, pad).status_code == 405
        for pad in ("/api/v1/inventory/pools", "/api/v1/adapterkoppelingen", "/api/v1/audit"):
            assert dienst.get(pad).status_code == 403
        assert dienst.post("/api/v1/inventory/refresh", headers=idem()).status_code == 403
        registratie = dienst.get("/api/v1/services/self").json()["service_id"]
        assert admin.post(f"/api/v1/services/{registratie}/revoke", headers=idem()).status_code == 200
        for pad in paden:
            r = dienst.get(pad)
            assert r.status_code == 401 and r.json()["details"] == {"reason": "revoked"}
