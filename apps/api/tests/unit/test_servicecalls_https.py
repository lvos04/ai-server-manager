"""De dienst-JWT mag pas over een geverifieerde verbinding naar het bevestigde adres."""

import secrets
from pathlib import Path

import pytest
from fakes.fake_http import Reply
from fakes.fake_jelly_leon import pluginserver

from hub import outbound, servicecalls
from hub.models import AdapterLink


def test_onbevestigd_of_ander_doel_geen_verzoek(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pluginserver(tmp_path) as plugin:
        link = AdapterLink(basis_url=plugin.url, peer_addresses=[plugin.peer])
        args = {"bearer": secrets.token_urlsafe()}

        def lees(url: str, bound: AdapterLink | None) -> None:
            servicecalls.call(url, "GET", "/lees", adapter_link=bound, **args)

        with pytest.raises(servicecalls.ServiceCallError, match="doelbinding_ontbreekt"):
            lees(plugin.url, None)
        with pytest.raises(servicecalls.ServiceCallError, match="doelbinding_ontbreekt"):
            lees(plugin.url, link)
        link.bevestigde_installatie = "bevestigd"
        with pytest.raises(servicecalls.ServiceCallError, match="doelbinding_gewijzigd"):
            lees(plugin.url.replace("plugin.", "andere."), link)
        with pytest.raises(servicecalls.ServiceCallError, match="https_verplicht"):
            lees(plugin.url.replace("https:", "http:"), link)
        monkeypatch.setattr(outbound, "resolve_peer_addresses", lambda *_: frozenset({"gewijzigd"}))
        with pytest.raises(servicecalls.ServiceCallError, match="doelbinding_gewijzigd"):
            lees(plugin.url, link)
        assert plugin.verzoeken == []


def test_certificaat_redirect_en_geverifieerde_aanroep(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pluginserver(tmp_path) as plugin:
        # Alleen DNS is gesimuleerd. Socket, hostnaamcontrole, CA-keten en HTTP zijn echt.
        monkeypatch.setattr(outbound, "resolve_peer_addresses", lambda *_: frozenset({plugin.peer}))
        link = AdapterLink(basis_url=plugin.url, peer_addresses=[plugin.peer], bevestigde_installatie="bevestigd")
        bearer = secrets.token_urlsafe()

        def lees(ca: Path | None) -> servicecalls.CallResult:
            return servicecalls.call(link.basis_url, "GET", "/lees", adapter_link=link, bearer=bearer, extra_ca_file=ca)

        with pytest.raises(servicecalls.ServiceCallError, match="tls_fout"):
            lees(None)
        link.basis_url = plugin.url.replace("plugin.", "andere.")
        with pytest.raises(servicecalls.ServiceCallError, match="tls_fout"):
            lees(plugin.ca)
        assert plugin.verzoeken == []
        link.basis_url = plugin.url
        plugin.antwoord = lambda *_: Reply(302, {}, {"Location": plugin.url.replace("plugin.", "andere.")})
        with pytest.raises(servicecalls.ServiceCallError, match="redirect_niet_gevolgd"):
            lees(plugin.ca)
        assert plugin.verzoeken == [("GET", "/lees")]
        plugin.antwoord = lambda _pad, auth: Reply(200 if auth == f"Bearer {bearer}" else 401, {"gelezen": True})
        result = lees(plugin.ca)
        assert (result.status, result.body) == (200, {"gelezen": True})
