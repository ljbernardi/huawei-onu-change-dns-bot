"""T-118: a release automática depende da versão igual nos arquivos e da seção no CHANGELOG."""
import subprocess
import sys
from pathlib import Path

from onu_dns_bot import __version__

RAIZ = Path(__file__).resolve().parent.parent


def rodar(*args):
    return subprocess.run([sys.executable, str(RAIZ / "scripts/release_notes.py"), *args],
                          capture_output=True, text=True, encoding="utf-8")


def test_t118_versao_em_dia_e_com_notas():
    r = rodar("--check")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == __version__


def test_t118_notas_da_versao_e_versao_inexistente():
    r = rodar()
    assert r.returncode == 0 and f"onu-dns-bot-{__version__}-instalador.zip" in r.stdout
    assert rodar("9.9.9").returncode == 1
