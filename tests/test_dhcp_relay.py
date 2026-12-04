"""T-021: 'Enable DHCP Relay' precisa estar marcado ao limpar o DNS da LAN.

Página de DHCP com a estrutura real da HG8145V5/HG8120C (Vero):
dhcpmainst(domain, enable, startip, endip, leasetime, l2relayenable, ..., MainDNS[16], ..., DNSServers[18], ...)
"""

import csv

import pytest

from onu_dns_bot import browser_login, parsers, service
from onu_dns_bot.browser_login import BrowserApplyResult
from onu_dns_bot.cli import write_report
from onu_dns_bot.profiles import get_profile
from tests.conftest import HOST, FakeONU, real

VERO = get_profile("hg8145v5_vero")
VERO_HTTP = VERO.with_overrides(lan_dns_write_method="http")
BASE = f"https://{HOST}:80"


def lan_page(relay="0", dns=""):
    dns_js = dns.replace(".", "\\x2e").replace(",", "\\x2c")
    return ('<script>var MainDhcpRange = new Array(new dhcpmainst("InternetGatewayDevice.LANDevice.1.'
            f'LANHostConfigManagement","1","192\\x2e168\\x2e1\\x2e100","192\\x2e168\\x2e1\\x2e199","14400","{relay}",'
            f'"","","","","","","","","","","{dns_js}","0","","0"),null);</script>')


def run(rsps, session, creds, profile, apply, antes, depois=None):
    onu = FakeONU(rsps, profile, valid=("user1", "senha1"), base=BASE, home_html=real("index.html"),
                  lan_html=antes, lan_after_set=depois or lan_page("1")).install()
    res = service.process_host(HOST, creds, profile, apply=apply, session=session,
                               sleep=lambda s: None, login_method="http")
    return onu, res


# ------------------------------------------------------------------ leitura
@pytest.mark.parametrize("valor, esperado", [("1", True), ("0", False)])
def test_le_dhcp_relay(valor, esperado):
    assert parsers.parse_lan_dhcp_relay(lan_page(valor), VERO) is esperado


def test_relay_desconhecido_em_perfil_sem_mapeamento():
    assert parsers.parse_lan_dhcp_relay(lan_page("1"), get_profile("huawei_padrao")) is None
    assert parsers.parse_lan_dhcp_relay("<html>sem dhcpmainst</html>", VERO) is None


# ------------------------------------------------------------------ dry-run
def test_dry_run_avisa_que_vai_marcar_relay(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, False, lan_page("0", "186.250.39.2,177.137.56.2"))
    assert res.status == service.SERA_ALTERADO
    assert res.relay_antes is False
    assert "DHCP Relay será marcado" in res.mensagem
    assert onu.set_calls == []


def test_t113_dns_vazio_com_relay_desmarcado_marca_relay(rsps, session, creds):
    """T-113: Relay desmarcado é corrigido mesmo com o DNS já em automático."""
    onu, res = run(rsps, session, creds, VERO_HTTP, True, lan_page("0", ""), lan_page("1", ""))
    assert res.status == service.ALTERADO
    form = onu.set_calls[0]["form"]
    assert form["z.X_HW_DHCPL2RelayEnable"] == "1"
    assert form["z.X_HW_DNSList"] == ""  # DNS continua vazio
    assert (res.relay_antes, res.relay_depois) == (False, True)
    assert "DHCP Relay marcado" in res.mensagem


def test_t113_dry_run_dns_vazio_com_relay_desmarcado(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, False, lan_page("0", ""))
    assert res.status == service.SERA_ALTERADO
    assert "DHCP Relay será marcado" in res.mensagem
    assert onu.set_calls == []


def test_t113_dns_vazio_e_relay_marcado_nao_altera(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, True, lan_page("1", ""))
    assert res.status == service.OK_AUTOMATICO
    assert onu.set_calls == []


@pytest.mark.parametrize("lan, relay, esperado", [
    ([], True, "automatico"), ([], None, "automatico"), ([], False, "marcar_relay"),
    (["8.8.8.8"], True, "limpar"), (["8.8.8.8"], False, "limpar"),
])
def test_t113_decide(lan, relay, esperado):
    assert service.decide(lan, ["1.1.1.1"], relay) == esperado


# ------------------------------------------------------------------ gravação HTTP
def test_aplicar_marca_relay_junto_com_a_limpeza(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, True, lan_page("0", "186.250.39.2,177.137.56.2"),
                   lan_page("1", ""))
    form = onu.set_calls[0]["form"]
    assert form["z.X_HW_DNSList"] == ""
    assert form["z.X_HW_DHCPL2RelayEnable"] == "1"
    assert res.status == service.ALTERADO
    assert (res.relay_antes, res.relay_depois) == (False, True)
    assert "DHCP Relay marcado" in res.mensagem


def test_relay_ja_marcado_nao_reenviado(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, True, lan_page("1", "8.8.8.8"), lan_page("1", ""))
    assert "z.X_HW_DHCPL2RelayEnable" not in onu.set_calls[0]["form"]
    assert res.status == service.ALTERADO


def test_relay_que_nao_fica_marcado_e_falha(rsps, session, creds):
    onu, res = run(rsps, session, creds, VERO_HTTP, True, lan_page("0", "8.8.8.8"), lan_page("0", ""))
    assert res.status == service.FALHA_APLICAR
    assert "DHCP Relay" in res.mensagem


# ------------------------------------------------------------------ gravação Chromium
@pytest.fixture
def fake_browser(monkeypatch):
    state = {"onu": None, "apply": []}

    def login(base_url, user, password, **kw):
        state["onu"].logged = True
        return BrowserLoginResult_ok(base_url)

    def apply(base_url, page_path, dns, cookies, user_agent="", timeout=30, headless=True, **kw):
        state["apply"].append({"dns": dns, "relay_field": kw.get("relay_field", "")})
        state["onu"].dns_written = True
        return BrowserApplyResult(True, "formulário de DHCP aplicado")

    monkeypatch.setattr(browser_login, "chromium_login", login)
    monkeypatch.setattr(browser_login, "chromium_set_lan_dns", apply)
    return state


def BrowserLoginResult_ok(base_url):
    return browser_login.BrowserLoginResult(
        True, real("index.html"), base_url + "/index.asp", "UA",
        [{"name": "Cookie", "value": "sid=abc:Language:english:id=1", "path": "/"}])


@pytest.mark.parametrize("relay_antes, seletor", [("0", "#dhcpL2relay"), ("1", "")])
def test_chromium_marca_relay_so_quando_desmarcado(rsps, session, creds, fake_browser, relay_antes, seletor):
    onu = FakeONU(rsps, VERO, base=BASE, home_html=real("index.html"),
                  lan_html=lan_page(relay_antes, "8.8.8.8"), lan_after_set=lan_page("1", "")).install()
    fake_browser["onu"] = onu
    res = service.process_host(HOST, creds, VERO, apply=True, session=session, sleep=lambda s: None)
    assert res.status == service.ALTERADO
    assert fake_browser["apply"][0] == {"dns": [], "relay_field": seletor}


# ------------------------------------------------------------------ relatório
def test_relatorio_tem_colunas_de_relay(tmp_path):
    r = service.Result(host=HOST, status=service.ALTERADO, relay_antes=False, relay_depois=True)
    out = tmp_path / "r.csv"
    write_report([r, service.Result(host="10.0.0.2")], out)
    linhas = list(csv.DictReader(out.open(encoding="utf-8-sig"), delimiter=";"))
    assert (linhas[0]["relay_antes"], linhas[0]["relay_depois"]) == ("nao", "sim")
    assert linhas[1]["relay_antes"] == ""
