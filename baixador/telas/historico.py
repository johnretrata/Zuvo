"""Tudo o que já foi baixado (ou falhou), com busca."""

import os
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QLineEdit, QMessageBox, QTableWidget, QTableWidgetItem

from ..core import links, tema
from ..core.fila import Item
from ..core.formatos import tamanho
from ..core.idioma import tr
from .base import ALINHA, Tela, botao, linha, mostrar_no_explorer


class Historico(Tela):
    NOME = tr("Histórico")
    ICONE = "historico"
    DESCRICAO = tr("Os downloads que terminaram ou falharam. Apagar daqui não apaga os arquivos.")

    def montar(self):
        self.linhas = []
        self.ed = QLineEdit()
        self.ed.setPlaceholderText(tr("Buscar por nome ou link…"))
        self._espera = QTimer(self, singleShot=True, interval=250)
        self._espera.timeout.connect(self.atualizar)
        self.ed.textChanged.connect(lambda _: self._espera.start())
        self.raiz.addWidget(self.ed)
        self.t = QTableWidget(0, 5)
        self.t.setHorizontalHeaderLabels([tr("QUANDO"), tr("NOME"), tr("TIPO"), tr("TAMANHO"), tr("RESULTADO")])
        self.t.horizontalHeader().setDefaultAlignment(ALINHA)
        self.t.horizontalHeader().setHighlightSections(False)
        self.t.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for n, l in ((0, 130), (2, 110), (3, 100), (4, 220)):
            self.t.setColumnWidth(n, l)
        self.t.verticalHeader().hide()
        self.t.verticalHeader().setDefaultSectionSize(36)
        self.t.setShowGrid(False)
        self.t.setAlternatingRowColors(True)
        self.t.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.t.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.t.setWordWrap(False)
        self.t.doubleClicked.connect(lambda _: self._mostrar())
        self.raiz.addWidget(self.t, 1)
        self.raiz.addLayout(linha(botao(tr("Mostrar na pasta"), self._mostrar), botao(tr("Baixar de novo"), self._de_novo), None,
                                  botao(tr("Apagar selecionados"), self._apagar), botao(tr("Limpar histórico"), self._limpar)))
        self.fila.terminou.connect(lambda _: self.isVisible() and self.atualizar())
        self.fila.falhou.connect(lambda _: self.isVisible() and self.atualizar())

    def showEvent(self, ev):
        super().showEvent(ev)
        self.atualizar()

    def atualizar(self):
        self.linhas = self.fila.banco.historico(self.ed.text().strip())
        self.t.setRowCount(len(self.linhas))
        for r, h in enumerate(self.linhas):
            ok = h["resultado"] == "ok"
            textos = [datetime.fromtimestamp(h["quando"]).strftime(tr("%d/%m/%Y %H:%M")), h["nome"],
                      tr(links.NOMES.get(h["tipo"], "")), tamanho(h["tamanho"]) if h["tamanho"] else "",
                      tr("Pronto ✓") if ok else tr("Erro: ") + (h["erro"] or "").split("\n")[0]]
            for c, texto in enumerate(textos):
                cel = QTableWidgetItem(texto)
                cel.setToolTip(h["link"] if c == 1 else h["erro"] or "" if c == 4 else "")
                cel.setForeground(QColor((tema.OK if ok else tema.ERRO) if c == 4 else tema.TEXTO if c == 1 else tema.TEXTO_SUAVE))
                self.t.setItem(r, c, cel)

    def _selecionados(self):
        return [self.linhas[r] for r in sorted({x.row() for x in self.t.selectionModel().selectedRows()})]

    def _mostrar(self):
        for h in self._selecionados()[:1]:
            if h["arquivo"] and os.path.exists(h["arquivo"]):
                mostrar_no_explorer(h["arquivo"])
            elif h["resultado"] == "ok":
                QMessageBox.information(self, tr("Histórico"), tr("O arquivo não está mais na pasta em que foi salvo."))

    def _de_novo(self):
        validos = [h for h in self._selecionados() if links.extrair(h["link"]) == [h["link"]]]
        if validos:
            self.fila.adicionar([Item(h["link"], links.classificar(h["link"])) for h in validos])
        elif self._selecionados():
            QMessageBox.information(self, tr("Histórico"), tr("Este item veio da sua conta: baixe de novo pela tela Nuvens."))

    def _apagar(self):
        self.fila.banco.apagar_historico([h["n"] for h in self._selecionados()])
        self.atualizar()

    def _limpar(self):
        if self.linhas and QMessageBox.question(self, tr("Limpar histórico"), tr(
                "Apagar todo o histórico? Os arquivos no computador não são apagados.")) == QMessageBox.Yes:
            self.fila.banco.apagar_historico()
            self.atualizar()
