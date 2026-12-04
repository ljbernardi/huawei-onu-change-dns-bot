"""Regra de negócio: processa uma ONU e devolve um resultado para o relatório."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Sequence

import requests

from .client import HuaweiONUClient
from .config import Credential
from .exceptions import (
    ApplyFailed,
    ConnectionFailed,
    LoginFailed,
    LoginIPRejected,
    LoginLocked,
    MissingDependency,
    NotHuawei,
    ParseError,
)
from .profiles import Profile

log = logging.getLogger(__name__)

# Status do relatório
OK_AUTOMATICO = "OK_AUTOMATICO"      # LAN sem DNS manual e DHCP Relay marcado — estado desejado
OK_JA_CORRETO = "OK_JA_CORRETO"      # (legado) não é mais gerado: DNS manual sempre é limpo
SERA_ALTERADO = "SERA_ALTERADO"      # dry-run: tem DNS manual e/ou DHCP Relay desmarcado
ALTERADO = "ALTERADO"                # DNS limpo e DHCP Relay marcado, confirmados na releitura
FALHA_CONEXAO = "FALHA_CONEXAO"
NAO_HUAWEI = "NAO_HUAWEI"          # respondeu, mas não é Huawei (nenhum login tentado)
FALHA_LOGIN = "FALHA_LOGIN"
BLOQUEADO = "BLOQUEADO"
IP_RECUSADO = "IP_RECUSADO"          # ONU não aceita login vindo do IP do robô
FALHA_PARSE = "FALHA_PARSE"
FALHA_APLICAR = "FALHA_APLICAR"
ERRO = "ERRO"

SUCCESS_STATUSES = {OK_AUTOMATICO, OK_JA_CORRETO, SERA_ALTERADO, ALTERADO}


@dataclass
class Result:
    host: str
    cliente: str = ""
    status: str = ERRO
    modelo: str = ""
    esquema: str = ""
    credencial: int | None = None  # índice 1..3 — nunca a senha
    dns_wan: list[str] = field(default_factory=list)
    dns_antes: list[str] = field(default_factory=list)
    dns_depois: list[str] = field(default_factory=list)
    relay_antes: bool | None = None   # 'Enable DHCP Relay' (None = não lido neste perfil)
    relay_depois: bool | None = None
    mensagem: str = ""
    data_hora: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    @property
    def sucesso(self) -> bool:
        return self.status in SUCCESS_STATUSES


def decide(lan_dns: list[str], wan_dns: list[str], relay: bool | None = None) -> str:
    """'automatico' | 'limpar' | 'marcar_relay'.

    T-113: 'Enable DHCP Relay' desmarcado também é corrigido, mesmo com o DNS já vazio
    ('marcar_relay'). relay=None (perfil sem essa informação) não força alteração.

    Regra Vero (2026-12-01): o DNS do servidor DHCP da LAN deve ficar VAZIO, para a
    ONU entregar aos clientes o DNS recebido na WAN. Qualquer DNS manual é limpo,
    inclusive um igual ao da WAN (ficaria fixo se a WAN mudar).
    """
    if lan_dns:
        return "limpar"
    return "marcar_relay" if relay is False else "automatico"


def process_host(
    host: str,
    credentials: Sequence[Credential],
    profile: Profile,
    apply: bool = False,
    timeout: float = 10,
    schemes: Sequence[str] | None = None,
    lock_max_wait: int = 65,
    session: requests.Session | None = None,
    sleep: Callable[[float], None] | None = None,
    port: int | None = None,
    cliente: str = "",
    login_method: str | None = None,
    show_browser: bool = False,
) -> Result:
    res = Result(host=host, cliente=cliente)
    client = HuaweiONUClient(host, profile, timeout=timeout, schemes=schemes, session=session, port=port,
                             login_method=login_method, show_browser=show_browser)
    logged_in = False
    try:
        res.esquema = client.detect_scheme()
        res.modelo = client.model
        res.credencial = client.login_any(credentials, lock_max_wait, sleep) + 1
        logged_in = True

        res.dns_wan = client.get_wan_dns()
        res.dns_antes, token = client.get_lan_dns()
        res.relay_antes = client.lan_relay
        action = decide(res.dns_antes, res.dns_wan, res.relay_antes)
        relay_off = res.relay_antes is False
        o_que = {"limpar": "DNS manual será limpo" + (" e DHCP Relay será marcado" if relay_off else ""),
                 "marcar_relay": "DHCP Relay será marcado (DNS já em automático)"}

        # A WAN precisa ter DNS (get_wan_dns falha antes, senão): só então é seguro
        # deixar a LAN em automático, repassando esse DNS aos clientes (BUG-003).
        if action == "automatico":
            res.status, res.mensagem = OK_AUTOMATICO, "DNS da LAN em automático (usa o da WAN)"
        elif not apply:
            res.status, res.mensagem = SERA_ALTERADO, f"dry-run: {o_que[action]} (use --aplicar)"
        else:
            # T-021: o DHCP Relay precisa estar marcado; é marcado no mesmo Aplicar.
            relay_suportado = bool(profile.lan_relay_checkbox or profile.lan_relay_field)
            client.set_lan_dns([], token, enable_relay=relay_suportado and res.relay_antes is not True)
            res.dns_depois, _ = client.get_lan_dns()
            res.relay_depois = client.lan_relay
            if res.dns_depois:
                raise ApplyFailed(f"após limpar, ONU ainda retornou {res.dns_depois}")
            if res.relay_depois is False:
                raise ApplyFailed("após aplicar, 'Enable DHCP Relay' continua desmarcado")
            res.status = ALTERADO
            if action == "marcar_relay":
                res.mensagem = "DHCP Relay marcado (DNS já estava em automático)"
            else:
                res.mensagem = "DNS manual limpo: LAN usa o DNS da WAN" + (
                    "; DHCP Relay marcado" if relay_off and res.relay_depois else "")
    except ConnectionFailed as exc:
        res.status, res.mensagem = FALHA_CONEXAO, str(exc)
    except NotHuawei as exc:
        res.status, res.mensagem = NAO_HUAWEI, str(exc)
    except LoginLocked as exc:
        res.status, res.mensagem = BLOQUEADO, str(exc)
    except MissingDependency as exc:
        res.status, res.mensagem = ERRO, str(exc)
    except LoginIPRejected as exc:
        res.status, res.mensagem = IP_RECUSADO, str(exc)
    except LoginFailed as exc:
        res.status, res.mensagem = FALHA_LOGIN, str(exc)
    except ParseError as exc:
        res.status, res.mensagem = FALHA_PARSE, str(exc)
    except ApplyFailed as exc:
        res.status, res.mensagem = FALHA_APLICAR, str(exc)
    except requests.RequestException as exc:
        res.status, res.mensagem = FALHA_CONEXAO, f"{type(exc).__name__} durante a sessão"
    except Exception as exc:  # noqa: BLE001 — uma ONU não pode derrubar o lote
        log.exception("%s: erro inesperado", host)
        res.status, res.mensagem = ERRO, f"{type(exc).__name__}: {exc}"
    finally:
        if logged_in:
            client.logout()  # Huawei aceita poucas sessões admin simultâneas
    log.info("%s: %s %s", host, res.status, res.mensagem)
    return res
