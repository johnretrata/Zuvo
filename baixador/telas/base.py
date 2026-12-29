"""Peças comuns das telas."""

import os
import subprocess
import sys

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..core import ferramentas
from ..core.formatos import texto_tamanho
from ..core.icones import desenhar_icone_ferramenta
from ..core.idioma import tr


class Tela(QWidget):
    NOME = ICONE = DESCRICAO = ""

    def __init__(self, fila, parent=None):
        super().__init__(parent)
        self.fila = fila
        self.raiz = QVBoxLayout(self)
        self.raiz.setContentsMargins(28, 24, 28, 20)
        self.raiz.setSpacing(12)
        icone = QLabel()
        pm = desenhar_icone_ferramenta(self.ICONE, 96)
        pm.setDevicePixelRatio(3)
        icone.setPixmap(pm)
        titulo = QLabel(self.NOME)
        titulo.setObjectName("titulo")
        cab = QHBoxLayout()
        cab.setSpacing(12)
        cab.addWidget(icone)
        cab.addWidget(titulo, 1)
        self.raiz.addLayout(cab)
        if self.DESCRICAO:
            sub = QLabel(self.DESCRICAO)
            sub.setObjectName("subtitulo")
            sub.setWordWrap(True)
            self.raiz.addWidget(sub)
        self.montar()

    def montar(self):
        raise NotImplementedError


def cartao(*partes, horizontal=False) -> QFrame:
    frame = QFrame()
    frame.setObjectName("cartao")
    lay = QHBoxLayout(frame) if horizontal else QVBoxLayout(frame)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    for p in partes:
        lay.addWidget(p) if isinstance(p, QWidget) else lay.addLayout(p)
    return frame


def rotulo(texto) -> QLabel:
    r = QLabel(texto)
    r.setObjectName("rotulo")
    return r


def botao(texto, funcao, dica="", primario=False) -> QPushButton:
    b = QPushButton(texto)
    b.clicked.connect(lambda *_: funcao())
    if dica:
        b.setToolTip(dica)
    if primario:
        b.setObjectName("primario")
    return b


def linha(*partes, espaco=10) -> QHBoxLayout:
    """Widgets lado a lado; None vira um espaço elástico."""
    lay = QHBoxLayout()
    lay.setSpacing(espaco)
    for p in partes:
        if p is None:
            lay.addStretch()
        elif isinstance(p, QWidget):
            lay.addWidget(p)
        else:
            lay.addLayout(p)
    return lay


class Segundo(QThread):
    """Roda uma função fora da tela. `pronto(resultado)` ou `falhou(texto)`."""

    pronto = Signal(object)
    falhou = Signal(str)
    andamento = Signal(str)
    _vivos = set()

    def __init__(self, funcao, dono: QObject | None = None):
        super().__init__()
        self._funcao = funcao
        Segundo._vivos.add(self)   # o Python não pode apagar a thread enquanto ela roda
        self.finished.connect(lambda: Segundo._vivos.discard(self))

    def run(self):
        try:
            self.pronto.emit(self._funcao(self))
        except Exception as e:
            self.falhou.emit(str(e))


class AvisoFerramentas(QFrame):
    """Faixa amarela quando falta um programa que a fila precisa, com botão para baixar."""

    mudou = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("aviso")
        self.nomes = []
        self._baixando = False
        self.txt = QLabel()
        self.txt.setWordWrap(True)
        self.btn = botao(tr("Baixar agora"), self._baixar, primario=True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.addWidget(self.txt, 1)
        lay.addWidget(self.btn)
        self.hide()

    def precisar(self, nomes):
        if self._baixando:
            return
        self.nomes = [n for n in nomes if not ferramentas.localizar(n)]
        self.setVisible(bool(self.nomes))
        if self.nomes:
            lista = ", ".join(f"<b>{n}</b> ({tr(ferramentas.PARA_QUE[n])}, ~{ferramentas.ORIGENS[n][2]})" for n in self.nomes)
            self.txt.setText(tr("Falta baixar: {lista}. Só na primeira vez, e nada é instalado no Windows.", lista=lista))

    def _baixar(self):
        nomes, self._baixando = list(self.nomes), True
        self.btn.setEnabled(False)

        def trabalho(t):
            for n in nomes:
                ferramentas.baixar(n, lambda p, feito, total, n=n: t.andamento.emit(
                    tr("Baixando {nome}… {p}%", nome=n, p=p) + " · " + texto_tamanho(feito, total)))
        t = Segundo(trabalho)
        t.andamento.connect(self.txt.setText)
        t.pronto.connect(lambda _: self._fim(""))
        t.falhou.connect(self._fim)
        t.start()

    def _fim(self, erro):
        self._baixando = False
        self.btn.setEnabled(True)
        self.precisar(self.nomes)
        if erro:
            self.txt.setText(tr("<b>Não deu certo:</b> {erro}<br>Verifique a internet ou o antivírus e tente de novo.",
                                erro=erro[:300].replace("<", "&lt;")))
            self.show()
        self.mudou.emit()


def mostrar_no_explorer(caminho):
    if sys.platform == "win32" and os.path.exists(caminho):
        subprocess.Popen(f'explorer /select,"{os.path.normpath(caminho)}"')
    else:
        abrir_pasta(caminho if os.path.isdir(caminho) else os.path.dirname(caminho))


def abrir_pasta(pasta):
    if os.path.isdir(pasta):
        QDesktopServices.openUrl(QUrl.fromLocalFile(pasta))


ALINHA = Qt.AlignLeft | Qt.AlignVCenter
