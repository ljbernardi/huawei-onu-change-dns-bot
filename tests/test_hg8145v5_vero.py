"""Testes com páginas REAIS de HG8145V5 (CfgMode BRAZILVERO) e acesso https://IP:80."""

import ssl

import responses

from onu_dns_bot import parsers, service
from onu_dns_bot.client import HuaweiONUClient, legacy_ssl_context, split_host_port
from onu_dns_bot.config import extract_ip, read_targets
from onu_dns_bot.profiles import DEFAULT_PROFILE, get_profile
from tests.conftest import HOST, FakeONU, real

VERO = get_profile("hg8145v5_vero")
VERO_BASE = f"https://{HOST}:80"


# ------------------------------------------------------- páginas reais
def test_login_real_e_huawei_e_tem_modelo():
    html = real("login.html")
    assert parsers.is_huawei(html, VERO)
    assert parsers.parse_product_name(html, VERO) == "HG8145V5"
    assert parsers.is_login_page(html, VERO)
    assert parsers.parse_lock_seconds(html, VERO) == 0


def test_login_real_bloqueado():
    html = (real("login.html").replace("var LockLeftTime = '0';", "var LockLeftTime = '45';")
            .replace("var LoginTimes = '0';", "var LoginTimes = '3';"))
    assert parsers.parse_lock_seconds(html, VERO) == 45


def test_index_real_nao_e_pagina_de_login():
    assert not parsers.is_login_page(real("index.html"), VERO)


# --------------------------------------------------------- acesso :80
def test_perfil_vero_e_o_padrao_e_usa_https_porta_80():
    assert DEFAULT_PROFILE == "hg8145v5_vero"
    c = HuaweiONUClient(HOST, VERO)
    assert c.schemes == ("https",)
    assert c._base("https") == "https://10.0.0.1:80"


def test_porta_explicita_no_host_sobrepoe_perfil():
    assert split_host_port("10.0.0.1:8443", 80) == ("10.0.0.1", 8443)
    assert split_host_port("10.0.0.1", 80) == ("10.0.0.1", 80)
    assert split_host_port("10.0.0.1", None) == ("10.0.0.1", None)


def test_contexto_tls_legado_aceita_certificado_autoassinado():
    ctx = legacy_ssl_context()
    assert ctx.verify_mode == ssl.CERT_NONE
    assert ctx.check_hostname is False


def test_fluxo_completo_https_porta_80(rsps, creds, session):
    vero = VERO.with_overrides(lan_dns_write_method="http")  # caminho HTTP neste teste
    onu = FakeONU(rsps, vero, base=VERO_BASE, home_html=real("index.html")).install()
    res = service.process_host(HOST, creds, vero, apply=True, session=session,
                               sleep=lambda s: None, cliente="cliente_teste", login_method="http")
    assert res.status == service.ALTERADO
    assert res.esquema == "https"
    assert res.modelo == "HG8145V5"
    assert res.cliente == "cliente_teste"
    assert all(c.request.url.startswith(VERO_BASE) for c in rsps.calls)
    assert onu.login_attempts[0]["Language"] == "english"


def test_equipamento_nao_huawei_nao_gasta_credencial(rsps, creds, session):
    onu = FakeONU(rsps, VERO, base=VERO_BASE,
                  root_html="<html><title>F670L</title>ZTE Corporation</html>").install()
    res = service.process_host(HOST, creds, VERO, session=session)
    assert res.status == service.NAO_HUAWEI
    assert onu.login_attempts == []


# ---------------------------------------------------------- planilha
def test_extract_ip():
    assert extract_ip("177.137.57.244(Radius)") == "177.137.57.244"
    assert extract_ip(" 100.127.25.144 ") == "100.127.25.144"
    assert extract_ip(None) is None
    assert extract_ip("sem ip") is None
    assert extract_ip("999.1.1.1") is None


def test_read_targets_xlsx(tmp_path):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["Login", "MAC", "IP", "Vendor"])
    ws.append(["cli1", "843e-92a7-b937", "100.127.25.144", None])
    ws.append(["cli2", "645e-10fa-f96f", "177.137.57.244(Radius)", None])
    ws.append(["cli3", "aaaa-bbbb-cccc", None, None])
    ws.append(["cli4", "aaaa-bbbb-dddd", "100.127.25.144", None])
    ws.append([None, None, None, None])
    f = tmp_path / "clientes.xlsx"
    wb.save(f)

    r = read_targets(f)
    assert [(t.host, t.cliente) for t in r.targets] == [
        ("100.127.25.144", "cli1"), ("177.137.57.244", "cli2")]
    assert r.ignorados == [(4, "")]
    assert r.duplicados == 1


def test_read_targets_coluna_inexistente(tmp_path):
    import pytest
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Login", "Endereco"])
    f = tmp_path / "x.xlsx"
    wb.save(f)
    with pytest.raises(ValueError, match="coluna 'IP'"):
        read_targets(f)


# ------------------------------------------- páginas reais de WAN/DHCP (T-101)
# Trechos com a MESMA estrutura capturada em 186.250.39.30 (2026-12-01), sem dados de cliente.
_DHCPMAIN = ('var MainDhcpRange = new Array(new dhcpmainst("InternetGatewayDevice.LANDevice.1.'
             'LANHostConfigManagement","1","172\\x2e31\\x2e255\\x2e100","172\\x2e31\\x2e255\\x2e250",'
             '"86400","1","","","","","","","","","","",{main},"0",{servers},"0"),null);')


def _lan(main='""', servers='""'):
    return "<script>" + _DHCPMAIN.format(main=main, servers=servers) + "</script>"


def test_lan_dns_hg8145v5_automatico():
    assert parsers.parse_lan_dns(_lan(), VERO) == []


def test_lan_dns_hg8145v5_manual_maindns():
    html = _lan(main='"8\\x2e8\\x2e8\\x2e8\\x2c1\\x2e1\\x2e1\\x2e1"')
    assert parsers.parse_lan_dns(html, VERO) == ["8.8.8.8", "1.1.1.1"]


def test_lan_dns_hg8145v5_usa_dnsservers_se_maindns_vazio():
    assert parsers.parse_lan_dns(_lan(servers='"9.9.9.9"'), VERO) == ["9.9.9.9"]


def test_wan_dns_hg8145v5_pppoe_internet():
    html = ('<script>new WanPPP("InternetGatewayDevice.WANDevice.1.WANConnectionDevice.1.'
            'WANPPPConnection.1","1_INTERNET_R_VID_10","Connected","10\\x2e10\\x2e10\\x2e10'
            '\\x2c10\\x2e10\\x2e11\\x2e11");</script>')
    assert parsers.parse_wan_dns(html, VERO) == ["10.10.10.10", "10.10.11.11"]


def test_aplicar_bloqueado_se_perfil_nao_validado(rsps, creds, session):
    """Perfil com lan_dns_write_validated=False nunca grava (proteção para firmwares novos)."""
    vero = VERO.with_overrides(lan_dns_write_validated=False)
    onu = FakeONU(rsps, vero, base=VERO_BASE, home_html=real("index.html")).install()
    res = service.process_host(HOST, creds, vero, apply=True, session=session,
                               sleep=lambda s: None, login_method="http")
    assert res.status == service.FALHA_APLICAR
    assert "não validada" in res.mensagem
    assert onu.set_calls == []


def test_escrita_http_vero_usa_z_e_x_hw_dnslist(rsps, creds, session):
    vero = VERO.with_overrides(lan_dns_write_method="http")
    onu = FakeONU(rsps, vero, base=VERO_BASE, home_html=real("index.html")).install()
    service.process_host(HOST, creds, vero, apply=True, session=session,
                         sleep=lambda s: None, login_method="http")
    call = onu.set_calls[0]
    assert "?z=InternetGatewayDevice.LANDevice.1.LANHostConfigManagement&" in call["url"]
    assert call["form"]["z.X_HW_DNSList"] == ""  # vazio = automático
