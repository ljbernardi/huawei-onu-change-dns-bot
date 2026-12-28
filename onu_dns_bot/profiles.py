"""Perfis de firmware.

A interface web das ONUs Huawei muda entre modelos/firmwares. Tudo que é
específico de firmware (caminhos, campos, padrões de parse) fica aqui, para
que um modelo novo seja suportado criando um perfil — sem mexer na lógica.

ATENÇÃO: o perfil "huawei_padrao" foi montado a partir do padrão conhecido
das HG8245H/HG8145V5/EG8145V5 e PRECISA ser validado com páginas reais
capturadas (`python -m onu_dns_bot capturar ...`). Veja TAREFAS.md.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Profile:
    name: str

    # Acesso
    default_schemes: tuple[str, ...] = ("http", "https")
    default_port: int | None = None  # None = porta padrão do esquema
    legacy_tls: bool = True  # aceita cifras/renegociação antigas das ONUs
    vendor_regex: str = r"Huawei|GetRandCount\.asp|\b[HE]G8\d{3}"
    product_regex: str = r"var\s+ProductName\s*=\s*['\"]([^'\"]+)['\"]"

    # Login
    token_path: str = "/asp/GetRandCount.asp"
    login_path: str = "/login.cgi"
    logout_path: str = "/logout.cgi?RequestFile=html/logout.html"
    home_path: str = "/index.asp"
    language: str = "portuguese"
    password_encoding: str = "base64"  # "base64" | "plain"
    login_form_markers: tuple[str, ...] = ("txt_Password", "loginbutton")
    # Textos que só existem na home LOGADA. Vazio = confia só no cookie 'sid'.
    # Na HG8145V5 sem sessão o /index.asp devolve um redirecionamento curto
    # (não a tela de login), então o cookie sozinho não prova o login (BUG-008).
    logged_in_markers: tuple[str, ...] = ()
    # "http": login direto por requests. "chromium": abre o Chromium (Playwright),
    # executa o JS da própria tela de login e reaproveita os cookies (BUG-010).
    login_method: str = "http"
    lock_regex: str = r"LockLeftTime\s*=\s*['\"]?(\d+)"

    # WAN (leitura do DNS recebido pela conexão de internet)
    wan_status_path: str = "/html/bbsp/common/wan_list.asp"
    wan_name_filter: str = "INTERNET"
    # Posição do argumento DNS no construtor JS da WAN. None = heurística
    # (primeiro argumento com 2+ IPs separados por vírgula).
    wan_dns_arg_index: int | None = None

    # LAN / DHCP server (DNS entregue aos clientes — onde fica o "manual")
    lan_dns_page_path: str = "/html/bbsp/dhcpservercfg/dhcp2.asp"
    lan_dns_set_path: str = "/html/bbsp/dhcpservercfg/set.cgi"
    lan_dns_object: str = "InternetGatewayDevice.LANDevice.1.LANHostConfigManagement"
    lan_dns_request_file: str = "html/bbsp/dhcpservercfg/dhcp2.asp"
    lan_dns_field: str = "x.DNSServers"
    lan_dns_patterns: tuple[str, ...] = field(
        default_factory=lambda: (
            r"""\bDNSServers\b['"]?\s*[:=]\s*['"]([^'"]*)['"]""",
            r"""var\s+(?:Pri|Sec|Primary|Secondary)\w*Dns\w*\s*=\s*['"]([^'"]*)['"]""",
        )
    )

    # Leitura via construtor JS (ex.: HG8145V5 'new dhcpmainst(...)'). Vazio = usa lan_dns_patterns.
    lan_dns_ctor: str = ""
    lan_dns_arg_indexes: tuple[int, ...] = ()  # posições a tentar em ordem (ex.: MainDNS, DNSServers)
    lan_dns_param: str = "x"                   # letra do objeto na URL do set.cgi (?x=... / ?z=...)
    # Só grava (--aplicar) se o caminho de escrita deste perfil já foi validado em ONU real.
    # Bloqueado por padrão (BUG-017): perfil novo/genérico nunca grava sem validação.
    lan_dns_write_validated: bool = False
    # "http": POST direto no set.cgi. "chromium": preenche a tela de DHCP da ONU e clica em Aplicar.
    lan_dns_write_method: str = "http"
    # DHCP Relay ("Enable DHCP Relay"): precisa estar marcado ao limpar o DNS (T-021).
    lan_relay_arg_index: int | None = None  # posição do l2relayenable no construtor da LAN
    lan_relay_checkbox: str = ""            # seletor do checkbox na tela (gravação via Chromium)
    lan_relay_field: str = ""               # campo do set.cgi (gravação via HTTP)
    # Botão Aplicar da tela de DHCP: o id muda conforme o firmware (BUG-015).
    # HG8145V5 BRAZILVERO: btnApply_ex; firmwares COMMON/COMMONEBG: btnApply.
    lan_apply_button: str = "#btnApply_ex, #btnApply"

    def with_overrides(self, **kwargs) -> "Profile":
        return replace(self, **kwargs)


PROFILES: dict[str, Profile] = {
    "huawei_padrao": Profile(name="huawei_padrao"),
    # Validado com páginas reais (login/index) de HG8145V5, CfgMode BRAZILVERO:
    # acesso https://IP:80, idioma english, bloqueio após 3 erros por 60s.
    # Login confirmado no navegador em 2026-12-01 (186.250.39.30): mesmo formulário do robô.
    "hg8145v5_vero": Profile(
        name="hg8145v5_vero",
        default_schemes=("https",),
        default_port=80,
        language="english",
        logged_in_markers=("Logout",),
        # Login por HTTP puro é recusado nesta ONU com a senha certa; no navegador funciona.
        login_method="chromium",
        # Validado com páginas reais de 186.250.39.30 em 2026-12-01 (T-101):
        # WAN: wan_list.asp, 'new WanPPP(...)' INTERNET Connected com DNS "pri,sec".
        # LAN: dhcp2.asp, 'new dhcpmainst(...)' arg 16 = MainDNS, arg 18 = DNSServers
        #      (vazio = automático). O form da página grava em z.X_HW_DNSList.
        lan_dns_ctor="dhcpmainst",
        lan_dns_arg_indexes=(16, 18),
        lan_dns_param="z",
        lan_dns_field="z.X_HW_DNSList",
        # Gravação pela própria tela (dnsMainPri/dnsMainSec + Aplicar); o JS da ONU monta o set.cgi.
        lan_dns_write_method="chromium",
        lan_dns_write_validated=True,  # validado em ONUs reais (BRAZILVERO, COMMON, COMMONEBG) em 04/12
        # dhcpmainst(domain, enable, startip, endip, leasetime, l2relayenable, ...): arg 5.
        # Checkbox 'dhcpL2relay' -> z.X_HW_DHCPL2RelayEnable (visto na HG8145V5 e na HG8120C).
        lan_relay_arg_index=5,
        lan_relay_checkbox="#dhcpL2relay",
        lan_relay_field="z.X_HW_DHCPL2RelayEnable",
    ),
}

DEFAULT_PROFILE = "hg8145v5_vero"


def get_profile(name: str) -> Profile:
    try:
        return PROFILES[name]
    except KeyError:
        raise ValueError(
            f"Perfil '{name}' não existe. Disponíveis: {', '.join(PROFILES)}"
        ) from None
