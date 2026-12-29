import os
import subprocess
import sys
import time

import pytest
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from baixador import app as modulo
from baixador.core import links
from baixador.core.banco import Banco
from baixador.core.config import PADROES, config
from baixador.core.fila import ERRO, ESPERA, PAUSADO, PRONTO, Fila, Item
from test_fila import ate


@pytest.fixture
def janela(tmp_path):
    a = QApplication.instance() or modulo.criar_app(["t"])
    config._dados = dict(PADROES, pasta_saida=str(tmp_path / "d"), buscar_atualizacoes=False, fechar_acao="sair")
    f = Fila(Banco(tmp_path / "t.db"))
    f._timer.stop()
    f.no_horario = lambda: False   # nada sai para a internet nos testes
    j = modulo.Janela(f)
    j.show()
    a.processEvents()
    yield j
    j.sair()


def test_adicionar_colando(janela):
    d = janela.downloads
    d.ed.setPlainText("https://a.com/x.zip\nhttps://youtu.be/abc nada")
    d._adicionar()
    assert [i.tipo for i in janela.fila.itens] == [links.DIRETO, links.VIDEO]
    assert d.ed.toPlainText() == "" and d.tabela.modelo.rowCount() == 2
    assert d.aviso.isVisibleTo(d) == bool(d.aviso.nomes)


def test_area_de_transferencia(janela):
    c = QApplication.clipboard()
    d = janela.downloads
    for texto, mostra in (("https://g1.globo.com/materia", False), ("olha https://a.com/x.zip", True)):
        c.setText(texto)
        janela._ultimo_clipe = ""
        dono = type(c).ownsClipboard
        try:
            type(c).ownsClipboard = lambda self: False
            janela._clipe_mudou()
        finally:
            type(c).ownsClipboard = dono
        assert d.clipe.isVisibleTo(d) == mostra
    d._aceitar_clipe()
    assert [i.link for i in janela.fila.itens] == ["https://a.com/x.zip"] and not d.clipe.isVisibleTo(d)


def test_arrastar(janela, tmp_path):
    (tmp_path / "s.url").write_text("[InternetShortcut]\nURL=https://a.com/x.zip\n")
    (tmp_path / "l.txt").write_text("https://b.com/1.zip\nhttps://b.com/2.zip")
    (tmp_path / "t.torrent").write_bytes(b"d")
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(tmp_path / n)) for n in ("s.url", "l.txt", "t.torrent")] + [QUrl("https://c.com/3.zip")])
    achados, torrents = janela._ler_soltos(m)
    assert achados == ["https://a.com/x.zip", "https://b.com/1.zip", "https://b.com/2.zip", "https://c.com/3.zip"]
    assert torrents == [str(tmp_path / "t.torrent")]


def test_reordenar_mantem_selecao(janela):
    f, t = janela.fila, janela.downloads.tabela
    f.adicionar([Item(f"https://a.com/{n}.zip") for n in range(4)])
    t.selectRow(3)
    m = t.modelo.mimeData([t.modelo.index(3, 0)])
    t.modelo.dropMimeData(m, None, 1, 0, t.modelo.index(-1, -1))
    assert [i.nome for i in f.itens] == ["0.zip", "3.zip", "1.zip", "2.zip"]
    assert [i.nome for i in t.selecionados()] == ["3.zip"]


def test_botoes_e_pausa(janela):
    f, d = janela.fila, janela.downloads
    f.adicionar([Item("https://a.com/1.zip"), Item("https://a.com/2.zip", estado=PRONTO, arquivo="/x"), Item("https://a.com/3.zip", estado=ERRO, erro="x")])
    d.b_pausar.click()
    assert [i.estado for i in f.itens] == [PAUSADO, PRONTO, ERRO] and not d.b_pausar.isEnabled()
    d.b_continuar.click()
    assert [i.estado for i in f.itens] == [ESPERA, PRONTO, ESPERA]
    d._limpar()
    assert len(f.itens) == 2


def test_historico_e_avisos(janela, monkeypatch):
    avisos = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, *a: avisos.append(a[:2]))
    janela.fila.banco.registrar(time.time(), "50%_a.zip", "https://a.com/a.zip", links.DIRETO, 10, "/x", "ok")
    janela.fila.banco.registrar(time.time(), "b.zip", "https://a.com/b.zip", links.DIRETO, 0, "", "erro", "caiu")
    h = janela.telas[1]
    h.atualizar()
    assert h.t.rowCount() == 2
    h.ed.setText("50%_")
    h.atualizar()
    assert h.t.rowCount() == 1
    janela.fila.terminou.emit(Item("https://a.com/a.zip", nome="a.zip", arquivo="/x"))
    assert avisos == [("Download pronto", "a.zip")]


def test_segunda_abertura_manda_o_link(tmp_path):
    env = {**os.environ, "BAIXADOR_DADOS": str(tmp_path / "dados"), "QT_QPA_PLATFORM": "offscreen"}
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    (tmp_path / "dados").mkdir()
    (tmp_path / "dados" / "config.json").write_text('{"buscar_atualizacoes": false, "agenda_ligada": true, "agenda_dias": []}')
    p = subprocess.Popen([sys.executable, "main.py"], cwd=raiz, env=env)
    try:
        time.sleep(4)
        assert p.poll() is None
        r = subprocess.run([sys.executable, "main.py", "https://a.com/x.zip"], cwd=raiz, env=env, timeout=15)
        assert r.returncode == 0

        def chegou():
            b = Banco(tmp_path / "dados" / "dados.db")
            itens = b.ler_fila()
            b.fechar()
            return [i["link"] for i in itens] == ["https://a.com/x.zip"]
        ate(chegou, 10)
        assert p.poll() is None
    finally:
        p.kill()


def test_escolher_arquivos_da_pasta(janela):
    from PySide6.QtCore import Qt

    from baixador.core.fila import ESCOLHER
    filhos = [{"link": "https://1drv.ms/f/x", "nome": n, "tipo": links.ONEDRIVE, "subpasta": p, "tamanho": 10, "dados": {"item": n}}
              for n, p in (("a.mp3", "Karaoke"), ("b.mp3", "Karaoke/Rock"), ("c.mp3", "Karaoke/Rock"), ("d.txt", "Karaoke/Letras"))]
    i = Item("https://1drv.ms/f/x", links.ONEDRIVE, "Karaoke", estado=ESCOLHER, dados={"filhos": filhos})
    d = janela.downloads
    janela.fila.adicionar([i])
    assert d.b_escolher.isVisibleTo(d)
    janela.fila.escolher.emit(i)
    e = d._dialogo
    assert e.isVisible() and not e.b_baixar.isEnabled() and not e.escolhidos()
    raiz = e.arvore.topLevelItem(0)
    rock = next(raiz.child(n) for n in range(raiz.childCount()) if "Rock" in raiz.child(n).text(0))
    rock.setCheckState(0, Qt.Checked)   # marcar a pasta marca o que está dentro
    assert [x["nome"] for x in e.escolhidos()] == ["b.mp3", "c.mp3"] and raiz.checkState(0) == Qt.PartiallyChecked
    ate(lambda: e.b_baixar.isEnabled())
    e.reject()   # "Agora não": continua na lista e não abre de novo sozinho
    ate(lambda: d._dialogo is None)
    QApplication.processEvents()
    assert janela.fila.itens == [i] and d._dialogo is None
    d._escolher()
    e = d._dialogo
    e.busca.setText("rock")
    e._marcar(True)
    e.busca.setText("b.mp3")
    e._marcar(False)
    e.accept()
    assert [(x.nome, x.dados["item"]) for x in janela.fila.itens] == [("c.mp3", "c.mp3")]
    assert janela.fila.itens[0].pasta.replace("\\", "/").endswith("Karaoke/Rock") and not d.b_escolher.isVisibleTo(d)


def test_atualizar_fecha_o_app_mesmo_com_a_bandeja(janela, monkeypatch):
    from baixador.core.atualizacao import Versao
    from baixador.telas import atualizar
    config._dados["fechar_acao"] = "bandeja"
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    abertos, fechou = [], []
    monkeypatch.setattr(atualizar.subprocess, "Popen", lambda cmd, **k: abertos.append(cmd))
    monkeypatch.setattr(janela.fila, "encerrar", lambda: fechou.append(1))
    atualizar.JanelaAtualizacao(Versao("9.0.0", "", "", "https://x/Zuvo-9.0.0-Instalador.exe"), janela)._instalar("x.exe")
    assert abertos == [["x.exe"]] and fechou


def test_escolher_abre_subpasta_so_quando_pedida(janela, monkeypatch):
    from PySide6.QtCore import Qt

    from baixador.core import nuvens
    from baixador.core.fila import ESCOLHER
    from baixador.telas.escolher import Escolher

    def d(nome, em, pasta=False):
        return {"link": "L", "nome": nome, "tipo": links.ONEDRIVE, "subpasta": em, "tamanho": 5, "pasta": pasta,
                "dados": {"abrir": {}, "caminho": f"{em}/{nome}"} if pasta else {"item": nome}}
    lidas = []

    def listar(x):
        lidas.append(x["nome"])
        if len(lidas) == 1:
            raise OSError("sem internet")
        return [d("a.mp3", "R/Pop"), d("Sub", "R/Pop", True)]
    monkeypatch.setattr(nuvens, "listar_dentro", listar)
    i = Item("L", links.ONEDRIVE, "R", estado=ESCOLHER, dados={"filhos": [d("solto.txt", "R"), d("Pop", "R", True), d("Axé", "R", True)]})
    e = Escolher(i)
    e.open()
    raiz = e.arvore.topLevelItem(0)
    axe, pop = raiz.child(0), raiz.child(1)
    assert "Axé" in axe.text(0) and not lidas
    pop.setCheckState(0, Qt.Checked)
    assert [x["nome"] for x in e.escolhidos()] == ["Pop"]   # marcada sem abrir: vai inteira
    pop.setExpanded(True)
    ate(lambda: e.aviso.isVisible())
    assert "sem internet" in e.aviso.text() and pop.childCount() == 0
    pop.setExpanded(True)
    ate(lambda: pop.childCount() == 2)
    assert [x["nome"] for x in e.escolhidos()] == ["Sub", "a.mp3"]   # abrir mantém a marca
    pop.child(1).setCheckState(0, Qt.Unchecked)
    assert [x["nome"] for x in e.escolhidos()] == ["Sub"] and pop.checkState(0) == Qt.PartiallyChecked
    e._marcar(True)
    assert raiz.checkState(0) == Qt.Checked and len(e.escolhidos()) == 4
    e.reject()
