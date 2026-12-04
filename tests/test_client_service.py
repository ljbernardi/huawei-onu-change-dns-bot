import base64

import pytest
import requests
import responses

from onu_dns_bot import service
from onu_dns_bot.client import HuaweiONUClient
from onu_dns_bot.config import Credential
from onu_dns_bot.exceptions import LoginFailed
from tests.conftest import BASE, HOST, FakeONU


def run(rsps, profile, creds, session, apply=False, **onu_kw):
    onu = FakeONU(rsps, profile, **onu_kw).install()
    res = service.process_host(HOST, creds, profile, apply=apply, session=session,
                               schemes=("http",), sleep=lambda s: None)
    return onu, res


# ----------------------------------------------------------------- login
def test_tenta_credenciais_em_ordem_ate_a_terceira(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session)
    assert [a["UserName"] for a in onu.login_attempts] == ["user1", "user2", "user3"]
    assert res.credencial == 3


def test_senha_enviada_em_base64_com_token(rsps, profile, creds, session):
    onu, _ = run(rsps, profile, creds[2:], session)
    form = onu.login_attempts[0]
    assert base64.b64decode(form["PassWord"]).decode() == "senha3"
    assert form["x.X_HW_Token"] == "token-abc"


def test_nenhuma_credencial_valida(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, valid=("x", "y"))
    assert res.status == service.FALHA_LOGIN
    assert onu.logout_calls == 0


def test_bloqueio_aguarda_e_tenta_novamente(rsps, profile, creds, session):
    esperas = []
    onu = FakeONU(rsps, profile, valid=("user1", "senha1"), locked_first=1).install()
    client = HuaweiONUClient(HOST, profile, schemes=("http",), session=session)
    client.detect_scheme()
    assert client.login_any(creds, lock_max_wait=65, sleep=esperas.append) == 0
    assert esperas == [62]


def test_bloqueio_longo_aborta(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, locked_first=5)
    assert res.status == service.BLOQUEADO


# -------------------------------------------------------------- conexão
def test_fallback_http_para_https(rsps, profile, session):
    rsps.add(responses.GET, f"http://{HOST}/", body=requests.ConnectionError("recusado"))
    rsps.add(responses.GET, f"https://{HOST}/", body="<title>HG8145V5</title> Huawei")
    client = HuaweiONUClient(HOST, profile, session=session)
    assert client.detect_scheme() == "https"


def test_sem_resposta(rsps, profile, creds, session):
    rsps.add(responses.GET, f"http://{HOST}/", body=requests.ConnectTimeout())
    rsps.add(responses.GET, f"https://{HOST}/", body=requests.ConnectTimeout())
    res = service.process_host(HOST, creds, profile, session=session)
    assert res.status == service.FALHA_CONEXAO


# ------------------------------------------------------------------- DNS
@pytest.mark.parametrize("lan, wan, esperado", [
    ([], ["1.1.1.1"], "automatico"),
    (["1.1.1.1"], ["1.1.1.1"], "limpar"),   # igual ao da WAN também é limpo (regra Vero)
    (["8.8.8.8"], ["1.1.1.1"], "limpar"),
    (["1.1.1.2", "1.1.1.1"], ["1.1.1.1", "1.1.1.2"], "limpar"),
])
def test_decide(lan, wan, esperado):
    assert service.decide(lan, wan) == esperado


def test_dry_run_nao_grava(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=False)
    assert res.status == service.SERA_ALTERADO
    assert res.dns_antes == ["8.8.8.8", "8.8.4.4"]
    assert res.dns_wan == ["177.10.0.53", "177.10.0.54"]
    assert onu.set_calls == []
    assert onu.logout_calls == 1


def test_aplicar_limpa_dns_manual_e_confirma(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=True)
    assert res.status == service.ALTERADO
    form = onu.set_calls[0]["form"]
    assert form["x.DNSServers"] == ""  # campo enviado vazio = automático
    assert form["x.X_HW_Token"] == "tok-pagina-123"
    assert "x=InternetGatewayDevice.LANDevice.1.LANHostConfigManagement" in onu.set_calls[0]["url"]
    assert res.dns_antes == ["8.8.8.8", "8.8.4.4"]
    assert res.dns_depois == []
    assert onu.logout_calls == 1


def test_lan_automatico_nao_grava(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=True, lan_html="lan_dns_auto.html")
    assert res.status == service.OK_AUTOMATICO
    assert onu.set_calls == []


def test_dns_manual_igual_ao_da_wan_tambem_e_limpo(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=True, lan_html="lan_dns_wan.html")
    assert res.status == service.ALTERADO
    assert res.dns_depois == []


def test_gravacao_nao_confirmada(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=True, lan_after_set="lan_dns_manual.html")
    assert res.status == service.FALHA_APLICAR
    assert onu.logout_calls == 1


def test_set_http_500(rsps, profile, creds, session):
    onu, res = run(rsps, profile, creds, session, apply=True, set_status=500)
    assert res.status == service.FALHA_APLICAR


def test_credencial_nao_expoe_senha():
    assert "segredo" not in repr(Credential("root", "segredo"))
