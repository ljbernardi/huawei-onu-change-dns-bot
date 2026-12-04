"""Login via Chromium (BUG-010) — o navegador é simulado; o teste real foi feito
contra uma ONU falsa HTTPS com o Chrome de verdade (ver TAREFAS.md)."""

import pytest

from onu_dns_bot import browser_login, service
from onu_dns_bot.browser_login import BrowserLoginResult
from onu_dns_bot.client import HuaweiONUClient
from onu_dns_bot.exceptions import LoginFailed, LoginLocked, MissingDependency
from onu_dns_bot.profiles import get_profile
from tests.conftest import HOST, FakeONU, real

VERO = get_profile("hg8145v5_vero")
BASE = f"https://{HOST}:80"


def _pagina(login_times="0", lock_left="0"):
    return (real("login.html").replace("var LoginTimes = '0';", f"var LoginTimes = '{login_times}';")
            .replace("var LockLeftTime = '0';", f"var LockLeftTime = '{lock_left}';"))


@pytest.fixture
def fake_chromium(monkeypatch):
    """Substitui o Chromium: aceita só user1/senha1 e marca a FakeONU como logada."""
    state = {"onu": None, "calls": []}

    def fake(base_url, user, password, logged_in_markers=("Logout",), timeout=20, headless=True):
        state["calls"].append({"user": user, "headless": headless})
        if (user, password) == ("user1", "senha1"):
            state["onu"].logged = True
            return BrowserLoginResult(True, real("index.html"), base_url + "/index.asp", "UA-Chromium",
                                      [{"name": "Cookie", "value": "sid=abc:Language:english:id=1", "path": "/"}])
        return BrowserLoginResult(False, _pagina(login_times=str(len(state["calls"]))), base_url + "/")

    monkeypatch.setattr(browser_login, "chromium_login", fake)
    return state


def test_perfil_vero_usa_chromium_por_padrao():
    assert VERO.login_method == "chromium"
    assert get_profile("huawei_padrao").login_method == "http"


def test_login_chromium_reaproveita_cookies_e_user_agent(rsps, session, fake_chromium):
    onu = FakeONU(rsps, VERO, base=BASE, home_html=real("index.html")).install()
    fake_chromium["onu"] = onu
    from onu_dns_bot.config import Credential

    c = HuaweiONUClient(HOST, VERO, session=session)
    c.detect_scheme()
    c.login(Credential("user1", "senha1"))
    assert session.headers["User-Agent"] == "UA-Chromium"
    assert any(ck.name == "Cookie" and "sid=" in ck.value for ck in session.cookies)
    assert onu.login_attempts == []  # nada de login.cgi por HTTP
    assert fake_chromium["calls"][0]["headless"] is True


def test_login_chromium_senha_errada_informa_motivo(rsps, session, fake_chromium, creds):
    fake_chromium["onu"] = FakeONU(rsps, VERO, base=BASE).install()
    c = HuaweiONUClient(HOST, VERO, session=session)
    c.detect_scheme()
    with pytest.raises(LoginFailed, match="erro 1 de 3"):
        c.login(creds[1])


def test_login_chromium_bloqueio(rsps, session, monkeypatch, creds):
    FakeONU(rsps, VERO, base=BASE).install()
    monkeypatch.setattr(browser_login, "chromium_login",
                        lambda *a, **k: BrowserLoginResult(False, _pagina("3", "40"), BASE + "/"))
    c = HuaweiONUClient(HOST, VERO, session=session)
    c.detect_scheme()
    with pytest.raises(LoginLocked) as exc:
        c.login(creds[0])
    assert exc.value.seconds == 40


def test_sessao_do_chromium_recusada_fora_do_navegador(rsps, session, monkeypatch, creds):
    FakeONU(rsps, VERO, base=BASE).install()  # home sem login -> tela de login
    monkeypatch.setattr(browser_login, "chromium_login",
                        lambda *a, **k: BrowserLoginResult(True, "Logout", BASE + "/index.asp", "UA", []))
    c = HuaweiONUClient(HOST, VERO, session=session)
    c.detect_scheme()
    with pytest.raises(LoginFailed, match="fora do navegador"):
        c.login(creds[0])


def test_fluxo_completo_via_chromium(rsps, session, fake_chromium, creds):
    vero = VERO.with_overrides(lan_dns_write_method="http")
    onu = FakeONU(rsps, vero, base=BASE, home_html=real("index.html")).install()
    fake_chromium["onu"] = onu
    res = service.process_host(HOST, creds, vero, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.ALTERADO
    assert res.credencial == 1
    assert onu.logout_calls == 1


def test_sem_playwright_vira_erro_claro(rsps, session, monkeypatch, creds):
    FakeONU(rsps, VERO, base=BASE).install()

    def sem(*a, **k):
        raise MissingDependency("login via Chromium precisa do Playwright")

    monkeypatch.setattr(browser_login, "chromium_login", sem)
    res = service.process_host(HOST, creds, VERO, session=session, sleep=lambda s: None)
    assert res.status == service.ERRO
    assert "Playwright" in res.mensagem



# ------------------------------------------------ gravação do DNS via Chromium
@pytest.fixture
def fake_apply(monkeypatch):
    """Simula o Aplicar da tela de DHCP: a FakeONU passa a responder o DNS novo."""
    state = {"onu": None, "calls": [], "ok": True, "msg": "formulário de DHCP aplicado"}

    def fake(base_url, page_path, dns, cookies, user_agent="", timeout=30, headless=True, **kw):
        state["calls"].append({"page": page_path, "dns": dns, "cookies": [c["name"] for c in cookies],
                               "ua": user_agent})
        if state["ok"]:
            state["onu"].dns_written = True
        return browser_login.BrowserApplyResult(state["ok"], state["msg"])

    monkeypatch.setattr(browser_login, "chromium_set_lan_dns", fake)
    return state


def test_perfil_vero_grava_pelo_chromium():
    assert VERO.lan_dns_write_method == "chromium"
    assert VERO.lan_dns_write_validated is True


def test_gravacao_pelo_chromium_confirma_releitura(rsps, session, fake_chromium, fake_apply, creds):
    onu = FakeONU(rsps, VERO, base=BASE, home_html=real("index.html")).install()
    fake_chromium["onu"] = fake_apply["onu"] = onu
    res = service.process_host(HOST, creds, VERO, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.ALTERADO
    call = fake_apply["calls"][0]
    assert call["page"] == VERO.lan_dns_page_path
    assert call["dns"] == []  # campos apagados: LAN usa o DNS da WAN
    assert res.dns_depois == []
    assert "Cookie" in call["cookies"] and call["ua"] == "UA-Chromium"  # reaproveita a sessão
    assert onu.set_calls == []  # nada de set.cgi por HTTP
    assert onu.logout_calls == 1


def test_gravacao_pelo_chromium_recusada_vira_falha_aplicar(rsps, session, fake_chromium, fake_apply, creds):
    onu = FakeONU(rsps, VERO, base=BASE, home_html=real("index.html")).install()
    fake_chromium["onu"] = fake_apply["onu"] = onu
    fake_apply.update(ok=False, msg="ONU não aceitou a gravação: IP inválido")
    res = service.process_host(HOST, creds, VERO, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.FALHA_APLICAR
    assert "IP inválido" in res.mensagem
    assert onu.logout_calls == 1


def test_dry_run_nao_abre_chromium_para_gravar(rsps, session, fake_chromium, fake_apply, creds):
    onu = FakeONU(rsps, VERO, base=BASE, home_html=real("index.html")).install()
    fake_chromium["onu"] = fake_apply["onu"] = onu
    res = service.process_host(HOST, creds, VERO, apply=False, session=session, sleep=lambda s: None)
    assert res.status == service.SERA_ALTERADO
    assert fake_apply["calls"] == []
