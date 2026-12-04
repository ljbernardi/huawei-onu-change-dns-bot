import csv

import pytest

from onu_dns_bot import cli
from onu_dns_bot.config import load_credentials, read_hosts
from onu_dns_bot.service import ALTERADO, Result


def test_read_hosts(tmp_path):
    f = tmp_path / "hosts.txt"
    f.write_text("# lista\n10.0.0.1\n\n10.0.0.2  # comentário\n10.0.0.1\n", encoding="utf-8")
    assert read_hosts(f) == ["10.0.0.1", "10.0.0.2"]


def test_load_credentials(tmp_path, monkeypatch):
    for i in (1, 2, 3):
        monkeypatch.delenv(f"ONU_CRED_{i}_USER", raising=False)
        monkeypatch.delenv(f"ONU_CRED_{i}_PASS", raising=False)
    env = tmp_path / ".env"
    env.write_text("ONU_CRED_1_USER=a\nONU_CRED_1_PASS=1\nONU_CRED_3_USER=c\nONU_CRED_3_PASS=3\n")
    creds = load_credentials(env)
    assert [c.user for c in creds] == ["a", "c"]


def test_load_credentials_vazio(tmp_path, monkeypatch):
    for i in (1, 2, 3):
        monkeypatch.delenv(f"ONU_CRED_{i}_USER", raising=False)
    with pytest.raises(ValueError):
        load_credentials(tmp_path / "nao_existe.env")


def test_relatorio_csv_sem_senha(tmp_path):
    r = Result(host="10.0.0.1", status=ALTERADO, credencial=2,
               dns_wan=["1.1.1.1"], dns_antes=["8.8.8.8"], dns_depois=["1.1.1.1"])
    out = tmp_path / "r.csv"
    cli.write_report([r], out)
    rows = list(csv.DictReader(out.open(encoding="utf-8"), delimiter=";"))
    assert rows[0]["credencial"] == "2"
    assert rows[0]["dns_antes"] == "8.8.8.8"
    assert "senha" not in out.read_text(encoding="utf-8").lower()


def test_dry_run_e_padrao():
    args = cli.build_parser().parse_args(["executar", "--hosts", "h.txt"])
    assert args.aplicar is False


def test_env_padrao_vem_do_instalador(monkeypatch):
    """O lançador do instalador define ONU_BOT_ENV com o .env da pasta de instalação."""
    from onu_dns_bot import cli

    monkeypatch.setenv("ONU_BOT_ENV", r"C:\onu-dns-bot\.env")
    args = cli.build_parser().parse_args(["executar", "--hosts", "x.txt"])
    assert args.env == r"C:\onu-dns-bot\.env"
    args = cli.build_parser().parse_args(["--env", "outro.env", "executar", "--hosts", "x.txt"])
    assert args.env == "outro.env"


def test_versao(capsys):
    import pytest
    from onu_dns_bot import __version__, cli

    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--version"])
    assert __version__ in capsys.readouterr().out
