"""Todo texto da tela tem tradução, e trocar o idioma reabre o app no idioma escolhido."""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from PySide6.QtWidgets import QMessageBox

from baixador import APP_SLOGAN
from baixador.core import ferramentas, links, motor_video
from baixador.core.config import config
from baixador.core.fila import ERRO, ESPERA, Item
from baixador.core.idioma import IDIOMA
from baixador.core.traducoes import EN, ES, TEXTOS
from test_janela import janela  # noqa: F401  (fixture)

RAIZ = Path(__file__).parents[1]
MARCAS = {"Google Drive", "OneDrive", "Dropbox", "Torrent"}


def _usados() -> set[str]:
    """Textos literais de tr("..."), as fases dos downloads e as listas traduzidas na hora de mostrar."""
    achados = {APP_SLOGAN, *motor_video.FORMATOS.values(), *links.NOMES.values(), *ferramentas.PARA_QUE.values(),
               "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"} - MARCAS
    for arquivo in (RAIZ / "baixador").rglob("*.py"):
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Call) and getattr(no.func, "id", "") == "tr" and isinstance(no.args[0], ast.Constant):
                achados.add(no.args[0].value)
            elif isinstance(no, ast.Assign) and "fase" in ast.unparse(no.targets[0]):
                achados |= {c.value for c in ast.walk(no.value) if isinstance(c, ast.Constant) and isinstance(c.value, str)
                            and c.value}
    return achados


def test_tudo_traduzido():
    usados = _usados()
    assert usados - set(EN) == set(), "falta em traducoes.py"
    assert set(EN) - usados == set(), "sobrou em traducoes.py"
    assert len(EN) == len(ES) == len(TEXTOS)


def test_marcadores_iguais():
    for pt, en, es in TEXTOS:
        for outro in (en, es):
            assert outro.strip() and sorted(re.findall(r"\{\w+\}|<[^>]+>|\n", pt)) == sorted(
                re.findall(r"\{\w+\}|<[^>]+>|\n", outro)), pt
            assert (pt[0].isspace(), pt[-1].isspace()) == (outro[0].isspace(), outro[-1].isspace()), pt


@pytest.mark.parametrize("idioma, menu, sim, tam, falta", [
    ("", "Downloads|Histórico|Nuvens|Configurações|Sobre", "Sim", "1,5 KB de 2,0 KB", "Falta o yt-dlp"),
    ("en", "Downloads|History|Clouds|Settings|About", "Yes", "1.5 KB of 2.0 KB", "yt-dlp is missing"),
    ("es", "Descargas|Historial|Nubes|Configuración|Acerca de", "Sí", "1,5 KB de 2,0 KB", "Falta yt-dlp")])
def test_app_em_cada_idioma(tmp_path, idioma, menu, sim, tam, falta):
    codigo = f"""
import sys
from baixador import app
from baixador.core import ferramentas, formatos, motor_video, tarefa
from baixador.core.banco import Banco
from baixador.core.fila import Fila
from PySide6.QtWidgets import QMessageBox
a = app.criar_app(["t"])
j = app.Janela(Fila(Banco()))
assert "|".join(j.menu.item(n).text().strip() for n in range(5)) == {menu!r}
assert j.cb_idioma.currentData() == {idioma or 'pt'!r}
c = QMessageBox(QMessageBox.Question, "", "", QMessageBox.Yes | QMessageBox.No)
assert c.button(QMessageBox.Yes).text().replace("&", "") == {sim!r}, c.button(QMessageBox.Yes).text()
assert formatos.texto_tamanho(1536, 2048) == {tam!r}
ferramentas.localizar = lambda n: None
t = motor_video.TarefaVideo("https://youtu.be/x", {str(tmp_path)!r}, "k")
t._corpo()
assert t.falta and t.erro.startswith({falta!r}), t.erro
j.sair()
"""
    (tmp_path / "config.json").write_text('{"buscar_atualizacoes": false, "fechar_acao": "sair"%s}'
                                          % (f', "idioma": "{idioma}"' if idioma else ""))
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "BAIXADOR_DADOS": str(tmp_path), "PYTHONUTF8": "1"})
    assert r.returncode == 0, r.stderr


def _escolher(j, idioma):
    j.cb_idioma.setCurrentIndex(j.cb_idioma.findData(idioma))


def test_trocar_idioma_fecha_para_reabrir(janela, monkeypatch):  # noqa: F811
    fechou = []
    monkeypatch.setattr(janela, "sair", lambda: fechou.append(1))
    _escolher(janela, "en")
    assert config.get("idioma") == "en" and fechou and janela.reiniciar
    monkeypatch.undo()


def test_trocar_idioma_nao_interrompe_download(janela, monkeypatch):  # noqa: F811
    avisos = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a: avisos.append(a[2]))
    monkeypatch.setitem(janela.fila.tarefas, "x", object())
    _escolher(janela, "es")
    assert avisos and not janela.reiniciar and janela.isVisible() and config.get("idioma") == "es"
    _escolher(janela, IDIOMA)   # mudou de ideia
    assert config.get("idioma") == IDIOMA and len(avisos) == 1
    monkeypatch.undo()


def test_falta_de_programa_tenta_de_novo_em_qualquer_idioma(janela):  # noqa: F811
    itens = [Item("https://a.com/1", estado=ERRO, erro="yt-dlp is missing.", falta=True),
             Item("https://a.com/2", estado=ERRO, erro="Falta o yt-dlp."),   # guardado por uma versão anterior
             Item("https://a.com/3", estado=ERRO, erro="File not found (404).")]
    janela.fila.adicionar(itens)
    janela.downloads._tentar_de_novo()
    assert [i.estado for i in itens] == [ESPERA, ESPERA, ERRO]


@pytest.mark.skipif(sys.platform == "win32", reason="lê /proc")
def test_reabre_de_verdade(tmp_path):
    """O app antigo sai por completo antes, senão o novo entregaria a vez para ele e fecharia."""
    (tmp_path / "config.json").write_text(   # sem dias permitidos: nada sai para a internet
        '{"buscar_atualizacoes": false, "fechar_acao": "sair", "agenda_ligada": true, "agenda_dias": []}')
    codigo = """
import sys
sys.argv = ["main.py", "https://a.com/x.zip"]
from PySide6.QtCore import QTimer
from baixador import app
mostrar = app.Janela.show
def show(j):
    mostrar(j)
    QTimer.singleShot(500, lambda: j.cb_idioma.setCurrentIndex(1))
app.Janela.show = show
app.main()
"""
    from test_fila import ate
    env = {**os.environ, "BAIXADOR_DADOS": str(tmp_path)}
    novos = []

    def procurar():
        for p in Path("/proc").glob("[0-9]*"):
            try:
                if str(tmp_path).encode() in (p / "environ").read_bytes() and b"main.py" in (p / "cmdline").read_bytes():
                    novos[:] = [(int(p.name), (p / "cmdline").read_bytes())]
                    return True
            except OSError:
                continue
        return False
    try:
        assert subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=env, timeout=30).returncode == 0
        ate(procurar, 10)
        import time
        time.sleep(3)   # se tivesse achado o antigo aberto, já teria saído
        assert procurar() and b"a.com" not in novos[0][1]   # e não adiciona de novo o link da primeira abertura
    finally:
        if procurar():
            os.kill(novos[0][0], 9)
