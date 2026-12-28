"""Simulador de ONU Huawei com `responses` (sem rede real)."""

from __future__ import annotations

import base64
from pathlib import Path
from urllib.parse import parse_qs

import pytest
import requests
import responses

from onu_dns_bot.config import Credential
from onu_dns_bot.profiles import get_profile

FIXTURES = Path(__file__).parent / "fixtures" / "sintetico"
HOST = "10.0.0.1"
BASE = f"http://{HOST}"


REAL = Path(__file__).parent / "fixtures" / "hg8145v5_vero"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def real(name: str) -> str:
    """Páginas reais de HG8145V5 (Vero), anonimizadas."""
    return (REAL / name).read_text(encoding="utf-8")


@pytest.fixture
def profile():
    # O perfil genérico real não grava (BUG-017); os testes do caminho HTTP de gravação
    # liberam a escrita explicitamente, como um perfil validado faria.
    return get_profile("huawei_padrao").with_overrides(lan_dns_write_validated=True)


@pytest.fixture
def creds():
    return [Credential("user1", "senha1"), Credential("user2", "senha2"), Credential("user3", "senha3")]


class FakeONU:
    """Registra rotas que imitam o fluxo HTTP de uma ONU Huawei."""

    def __init__(self, rsps: responses.RequestsMock, profile, valid=("user3", "senha3"),
                 lan_html="lan_dns_manual.html", lan_after_set="lan_dns_auto.html",
                 token_body="\ufefftoken-abc", locked_first=0, set_status=200, base=BASE,
                 root_html=None, home_html=None, fail_html=None):
        self.rsps, self.p, self.base = rsps, profile, base
        self.root_html = root_html or real("login.html")
        self.home_html = home_html or fixture("index.html")
        self.fail_html = fail_html or fixture("login.html")
        self.valid = valid
        self.lan_html, self.lan_after_set = lan_html, lan_after_set
        self.token_body = token_body
        self.locked_remaining = locked_first
        self.set_status = set_status
        self.login_attempts: list[dict] = []
        self.set_calls: list[dict] = []
        self.logout_calls = 0
        self.dns_written = False
        self.logged = False

    def install(self):
        r, p, BASE = self.rsps, self.p, self.base
        r.add(responses.GET, f"{BASE}/", body=self.root_html)
        r.add(responses.POST, BASE + p.token_path, body=self.token_body)
        r.add_callback(responses.POST, BASE + p.login_path, callback=self._login)
        r.add_callback(responses.GET, BASE + p.home_path, callback=self._home)
        r.add(responses.GET, BASE + p.wan_status_path, body=fixture("wan_list.html"))
        r.add_callback(responses.GET, BASE + p.lan_dns_page_path, callback=self._lan)
        r.add_callback(responses.POST, BASE + p.lan_dns_set_path, callback=self._set)
        r.add_callback(responses.POST, BASE + "/logout.cgi", callback=self._logout)
        return self

    def _login(self, req):
        form = {k: v[0] for k, v in parse_qs(req.body).items()}
        self.login_attempts.append(form)
        if self.locked_remaining:
            self.locked_remaining -= 1
            return 200, {}, fixture("login_bloqueado.html")
        pwd = base64.b64decode(form.get("PassWord", "")).decode()
        if (form.get("UserName"), pwd) == self.valid:
            self.logged = True
            return 200, {"Set-Cookie": "Cookie=sid=abc123:Language:portuguese:id=1; path=/"}, \
                "<script>window.location='/index.asp';</script>"
        return 200, {}, self.fail_html

    def _home(self, req):
        return 200, {}, self.home_html if self.logged else fixture("login.html")

    def _lan(self, req):
        page = self.lan_after_set if self.dns_written else self.lan_html
        return 200, {}, page if page.lstrip().startswith("<") else fixture(page)  # HTML direto ou nome

    def _set(self, req):
        form = {k: v[0] for k, v in parse_qs(req.body, keep_blank_values=True).items()}
        self.set_calls.append({"url": req.url, "form": form})
        if self.set_status == 200:
            self.dns_written = True
        return self.set_status, {}, "ok"

    def _logout(self, req):
        self.logout_calls += 1
        return 200, {}, "bye"


@pytest.fixture
def rsps():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as r:
        yield r


@pytest.fixture
def session():
    return requests.Session()


@pytest.fixture(autouse=True)
def sem_espera_real(monkeypatch):
    """Pausas entre credenciais/bloqueios não devem atrasar a suíte."""
    monkeypatch.setattr("onu_dns_bot.client.time.sleep", lambda s: None)


@pytest.fixture(autouse=True)
def sem_chromium_real(monkeypatch):
    """Nenhum teste abre o Chromium de verdade; quem precisa simula com monkeypatch."""
    from onu_dns_bot import browser_login

    def proibido(*a, **k):
        raise AssertionError("teste tentou abrir o Chromium real; simule com monkeypatch")

    monkeypatch.setattr(browser_login, "chromium_login", proibido)
    monkeypatch.setattr(browser_login, "chromium_set_lan_dns", proibido)
