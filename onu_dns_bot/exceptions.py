"""Exceções do robô. Cada uma mapeia para um status no relatório."""


class OnuBotError(Exception):
    """Erro base do robô."""


class ConnectionFailed(OnuBotError):
    """ONU não respondeu em nenhum dos esquemas (HTTP/HTTPS)."""


class NotHuawei(OnuBotError):
    """O equipamento respondeu, mas não é uma ONU Huawei (não gasta credenciais)."""


class LoginFailed(OnuBotError):
    """Nenhuma das credenciais foi aceita."""


class LoginLocked(OnuBotError):
    """ONU bloqueou o login temporariamente por excesso de tentativas."""

    def __init__(self, seconds: int):
        super().__init__(f"login bloqueado por {seconds}s")
        self.seconds = seconds


class LoginIPRejected(OnuBotError):
    """A ONU recusa login vindo deste IP de origem (FailStat=2 na página de login).

    Não adianta tentar outras credenciais: o bloqueio é por IP, não por senha.
    """


class MissingDependency(OnuBotError):
    """Falta um componente opcional (ex.: Playwright/Chromium para login via navegador)."""


class ParseError(OnuBotError):
    """Não foi possível interpretar a página da ONU."""


class ApplyFailed(OnuBotError):
    """A alteração de DNS não foi aceita ou não foi confirmada."""
