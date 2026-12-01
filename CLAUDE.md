# CLAUDE.md: ai-server-manager (de Hub)

Algemene regels: de CLAUDE.md van de werkmap (repo orchestrator).

## Wat dit is

De Hub van het platform: centrale web-UI en beheer-API, AI-beheer met risicobeleid en executor, monitoring en
incidenten, back-up en herstel. Eigenaar van het platformcontract (nu 1.4) en van Peil (ontwerptaal). Python 3.12,
FastAPI, SQLAlchemy/Alembic, PostgreSQL 16; web in Next.js. Verwar niet met `home-control-hub` (een integratiedienst).

## Mappen

- `apps/api` (pakket `hub`: `routers`, `actions`, `adapters`, `backup`, `onboarding`, `events`, `monitoring`, `ai`),
  `apps/executor` (enige met de TrueNAS-schrijfsleutel), `apps/policy` (risicobeleid), `apps/web`.
- `tests/` (gedeelde helpers, `e2e`, `interop`, `upgrade`, `fakes`), `tools/`, `policy/catalogus.yaml` (bevat `ASF_COMMIT`).
- `deploy/` (`allinone`, `executor`, `manifest`), `design/ontwerptaal/` (Peil, bron), `docs/` (`adr`, `openapi`,
  `platform-v2/PLATFORM_CONTRACTEN.md` en conformiteitslijsten, `security`, `RUNBOOKS.md`).

## Commando's (zoals de CI, `.forgejo/workflows/ci.yml`)

Met `BIN="$(dirname "$(command -v python)")"` achter elke `make` in een eigen venv (`make venv`):
- `make lint` (ruff check en format --check in api, executor, policy), `make type` (mypy strict).
- `make test` (alles), `make test-unit`, `make test-integration`, `make test-e2e`; `make test-veiligheid`
  (`HUB_TEST_REQUIRE_PG=1`); `make openapi-check`; `python -m hub migrate` (Alembic).
- `pip-audit --strict -r apps/api/requirements.lock -r apps/executor/requirements.lock`.
- Web (`apps/web`): `make web-lint`, `web-test`, `web-build`, `web-e2e`, `web-review` (Peil-ontwerpreview), `web-audit`.
- Manifesten: `jl-manifest validate --strict` op de pin `ASF_COMMIT` uit `policy/catalogus.yaml`.

## Zwaar (stackslot)

De volledige `pytest` (~4500 tests, CI-limiet 75 min), `make test-integration` en `test-e2e` (eigen PostgreSQL),
`make test-veiligheid`, `web-build`, `web-e2e`, `web-review`, `make images`/`smoke` (docker). Alles via
`.lokaal/stackslot nice -n 10 <cmd>`. Lint, mypy en gerichte unit-tests zijn licht.

## Interfaces (deel 2 van het projectoverzicht)

- **Contract en Peil: deze repo is de bron.** Kopieën staan in alle andere repos (negen met een 1.3-kopie,
  MediaGuard met een eerdere 1.4-kopie). Nooit een kopie lokaal bijwerken; overnemen is een orchestratiestap.
- **Hub-API voor eigen diensten:** `POST /api/v1/services/enroll`, `GET /api/v1/services/self`,
  `POST /api/v1/services/self/rotate`, `POST /api/v1/events/inbox`; de Hub roept diensten aan op `/connector/v1/*`,
  `/healthz`, `/readyz`. Afnemers: home-control-hub, appstore-en-fork, jelly-leon-platform, zoeken-en-persoonlijke-ai.
  MediaGuard leest `GET /api/v1/inventory/pools`.
- **Adapters voor bestaande apps** (`apps/api/src/hub/adapters/`): MediaGuard, MSO, my_house, Jelly Leon; alleen
  gescopete sleutels, Emby alleen `GET`; schrijven alleen via goedkeuringsroute met `preview_hash` en `Idempotency-Key`.
- **Pins in de CI:** gepinde commits van my_house (job `woning`), jelly-leon-platform (`planner`, `keten`),
  media-source-optimizer (`mso`), appstore-en-fork (`keten`), plus `ASF_COMMIT` voor de validator. Een nieuwe pin is
  een orchestratiestap (skill `contractkopie-pins`). De validatorkopie in `apps/api/src/hub/catalog/asf/BRON.json`
  moet bytegelijk zijn aan de pin.
- Wijziging van contract, Hub-API, poorten of OpenAPI raakt andere repos: meld het, wijzig niets daarbuiten.

## Valkuilen

- De executor bewaart de TrueNAS-schrijfsleutel (`naslink.save_key` in `apps/executor/src/executor/app.py`): risicovol.
- Eerste start met setupcode: de setup-hash gaat pas weg als setup klaar is (`hub/firststart.py`).
- Rechten/ACL op `postgres/`, `secrets/`, `backups/`: de Hub wacht bij een fout (preset Apps zonder Strip ACL),
  zie `deploy/allinone/supervisor.py` en de skill `truenas-custom-app-acl`.
- Back-uprotatie verwijdert oude back-ups (`hub/backup/selfbackup.py`); verwijderopties naar TrueNAS moeten
  volumes behouden (`remove_ix_volumes: False` in `hub/actions/preview.py`).
- OpenAPI-drift: na een API-wijziging `make openapi` draaien en het resultaat meecommitten.
- CI leest privébronnen met het geheim `BRON_LEESTOKEN`; nooit tonen. Twee images: Hub en executor.
- Niets op een echte NAS gevalideerd; alleen simulators (fake TrueNAS).

## CI-belasting (.forgejo/workflows/ci.yml)

- Een push naar `ccr-*` of een andere taakbranch draait alleen de snelle jobs: `python` (ruff, mypy, pytest,
  migraties, OpenAPI-drift, pip-audit), `web-snel` (eslint, tsc, vitest), `mso`, `excel`, `manifest` en `veiligheid`.
- De zware jobs (`web` met build en Playwright, `woning`, `planner`, `keten`, `images` met rooktest) draaien
  bij een PR, een push naar `main` of `hotfix-*`, tags en `workflow_dispatch`.
- Afvinkroute: definitief afvinken op ccr vereist een groene `workflow_dispatch`-run met de volledige set, of de
  groene PR. Start: `.lokaal/forgejo/ci.sh start ai-server-manager ccr-c133d7a0-kuz1cv ci.yml`, daarna
  `VOLLEDIG=1 .lokaal/forgejo/ci.sh wacht ai-server-manager <getoonde tip-sha>`. Nooit `release.yml` dispatchen.
  Een groene run van alleen de snelle jobs is geen afvinkbewijs; een handmatige run wordt nooit afgebroken.
- Commits die alleen bestanden uit `paths-ignore` raken, starten geen CI. Docs die tests lezen (o.a.
  `docs/platform-v2`, `docs/adr`, `docs/openapi`, `docs/RUNBOOKS.md`) staan daar bewust niet in.
- `[skip ci]` alleen bij een commit zonder code- of configwijziging.
