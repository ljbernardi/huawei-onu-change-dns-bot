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


# ------------------------------------------------------------------ T-114
@pytest.mark.parametrize("args", [
    ["executar", "--hosts", "h.txt", "--workers", "0"],
    ["executar", "--hosts", "h.txt", "--workers", "51"],
    ["executar", "--hosts", "h.txt", "--limite", "-1"],
    ["executar", "--hosts", "h.txt", "--workers", "dois"],
    ["--timeout", "0", "executar", "--hosts", "h.txt"],
    ["--timeout", "abc", "executar", "--hosts", "h.txt"],
    ["--porta", "70000", "executar", "--hosts", "h.txt"],
    ["--porta", "0", "executar", "--hosts", "h.txt"],
    ["--esquemas", "ftp", "executar", "--hosts", "h.txt"],
    ["--esquemas", ",", "executar", "--hosts", "h.txt"],
    ["capturar", "--host", "10.0.0.1", "--credencial", "-1"],
])
def test_t114_cli_recusa_valores_invalidos(args, capsys):
    """Valores inválidos param na CLI com mensagem clara, antes de abrir o lote."""
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(args)
    assert exc.value.code == 2
    err = capsys.readouterr().err
    assert any(m in err for m in ("fora da faixa", "inválido", "não é um número")), err


def test_t114_cli_aceita_valores_validos():
    a = cli.build_parser().parse_args(["--timeout", "20", "--porta", "8443", "--esquemas", "HTTPS, http,https",
                                       "executar", "--hosts", "h.txt", "--workers", "5", "--limite", "0"])
    assert (a.timeout, a.porta, a.esquemas, a.workers, a.limite) == (20.0, 8443, "https,http", 5, 0)


def test_t115_planilha_fechada_mesmo_com_erro(tmp_path, monkeypatch):
    """Cabeçalho errado ou planilha vazia não deixam o arquivo aberto (lock no Windows)."""
    import openpyxl
    from onu_dns_bot.config import read_targets

    fechados = []
    original = openpyxl.load_workbook

    def carregar(*a, **k):
        wb = original(*a, **k)
        fechar = wb.close
        wb.close = lambda: (fechados.append(True), fechar())
        return wb

    monkeypatch.setattr(openpyxl, "load_workbook", carregar)
    sem_coluna = tmp_path / "a.xlsx"
    wb = openpyxl.Workbook(); wb.active.append(["Endereco", "Login"]); wb.active.append(["10.0.0.1", "x"])
    wb.save(sem_coluna)
    vazia = tmp_path / "b.xlsx"
    openpyxl.Workbook().save(vazia)
    with pytest.raises(ValueError, match="coluna 'IP'"):
        read_targets(sem_coluna)
    with pytest.raises(ValueError, match="vazia|coluna"):
        read_targets(vazia)
    assert len(fechados) == 2


def test_t116_aplicar_com_perfil_nao_validado_para_antes_do_lote(tmp_path, monkeypatch, capsys):
    """--aplicar com perfil sem validação não lê credenciais nem abre ONU nenhuma."""
    hosts = tmp_path / "h.txt"
    hosts.write_text("10.0.0.1\n", encoding="utf-8")
    chamado = []
    monkeypatch.setattr(cli, "process_host", lambda *a, **k: chamado.append(a))
    monkeypatch.setattr(cli, "load_credentials", lambda *a, **k: chamado.append("creds") or [])
    args = cli.build_parser().parse_args(["--perfil", "huawei_padrao", "--logs", str(tmp_path / "l"),
                                          "executar", "--hosts", str(hosts), "--aplicar"])
    assert cli.cmd_executar(args) == 2
    assert chamado == []
    out = capsys.readouterr().out
    assert "--aplicar recusado" in out and "hg8145v5_vero" in out


def test_t117_resumo_avisa_dns_em_formato_nao_reconhecido(tmp_path, monkeypatch, capsys):
    hosts = tmp_path / "h.txt"
    hosts.write_text("10.0.0.1\n10.0.0.2\n", encoding="utf-8")

    def falso(host, *a, **k):
        r = Result(host=host)
        if host == "10.0.0.1":
            r.status, r.mensagem = "FALHA_PARSE", "valor de DNS da LAN não reconhecido: 'dns.x'"
        else:
            r.status = "OK_AUTOMATICO"
        return r

    monkeypatch.setattr(cli, "process_host", falso)
    monkeypatch.setattr(cli, "load_credentials", lambda *a, **k: [])
    args = cli.build_parser().parse_args(["--logs", str(tmp_path / "l"), "executar", "--hosts", str(hosts),
                                          "--saida", str(tmp_path / "r")])
    cli.cmd_executar(args)
    out = capsys.readouterr().out
    assert "ATENÇÃO: 1 ONU(s) com DNS da LAN em formato não reconhecido (ex.: 10.0.0.1)" in out
