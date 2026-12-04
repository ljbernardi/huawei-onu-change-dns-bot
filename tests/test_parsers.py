import pytest

from onu_dns_bot import parsers
from onu_dns_bot.exceptions import ParseError
from tests.conftest import fixture


def test_split_dns_filtra_invalidos_e_duplicados():
    assert parsers.split_dns("8.8.8.8, 8.8.4.4,8.8.8.8, 0.0.0.0, lixo, 999.1.1.1") == ["8.8.8.8", "8.8.4.4"]
    assert parsers.split_dns("") == []
    assert parsers.split_dns(None) == []


def test_parse_js_args_com_aspas_virgulas_e_aninhamento():
    js = """new WanIP("a,b", 'c', fn(1,2), "d\\x2ee")"""
    args = parsers.parse_js_args(js, js.index("(") + 1)
    assert args == ["a,b", "c", "fn(1,2)", "d.e"]


def test_wan_dns_pega_internet_conectada_e_ignora_tr069(profile):
    assert parsers.parse_wan_dns(fixture("wan_list.html"), profile) == ["177.10.0.53", "177.10.0.54"]


def test_wan_dns_por_indice_configurado(profile):
    p = profile.with_overrides(wan_dns_arg_index=7)
    assert parsers.parse_wan_dns(fixture("wan_list.html"), p) == ["177.10.0.53", "177.10.0.54"]


def test_wan_dns_sem_internet_conectada_gera_parse_error(profile):
    html = fixture("wan_list.html").replace('"Connected"', '"Disconnected"')
    with pytest.raises(ParseError):
        parsers.parse_wan_dns(html, profile)


@pytest.mark.parametrize("arquivo, esperado", [
    ("lan_dns_manual.html", ["8.8.8.8", "8.8.4.4"]),
    ("lan_dns_auto.html", []),
    ("lan_dns_pri_sec.html", ["1.1.1.1", "1.0.0.1"]),
])
def test_lan_dns(profile, arquivo, esperado):
    assert parsers.parse_lan_dns(fixture(arquivo), profile) == esperado


def test_lan_dns_campo_ausente_gera_parse_error(profile):
    with pytest.raises(ParseError):
        parsers.parse_lan_dns("<html>sem nada</html>", profile)


def test_token_da_pagina():
    assert parsers.extract_page_token(fixture("lan_dns_manual.html")) == "tok-pagina-123"
    assert parsers.extract_page_token('<input value="xyz" id="hwonttoken">') == "xyz"
    assert parsers.extract_page_token("<html></html>") is None


def test_deteccao_login_e_bloqueio(profile):
    assert parsers.is_login_page(fixture("login.html"), profile)
    assert not parsers.is_login_page(fixture("index.html"), profile)
    assert parsers.parse_lock_seconds(fixture("login.html"), profile) == 0
    assert parsers.parse_lock_seconds(fixture("login_bloqueado.html"), profile) == 60
