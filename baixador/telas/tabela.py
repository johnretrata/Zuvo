"""Tabela da fila: um modelo só, sem um widget por linha, para continuar leve com milhares de itens."""

import time
from datetime import datetime

from PySide6.QtCore import QAbstractTableModel, QItemSelectionModel, QMimeData, QModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QStyle, QStyledItemDelegate, QTableView

from ..core import fila as f
from ..core import links, tema
from ..core.config import config
from ..core.formatos import tamanho, tempo, velocidade
from ..core.idioma import tr
from .base import ALINHA

NOME, TIPO, TAMANHO, PROGRESSO, STATUS, PRIORIDADE = range(6)
COLUNAS = [(tr("NOME"), 300), (tr("TIPO"), 100), (tr("TAMANHO"), 90), (tr("PROGRESSO"), 130), (tr("STATUS"), 230),
           (tr("PRIORIDADE"), 90)]
PRIORIDADES = {f.ALTA: tr("Alta"), f.NORMAL: tr("Normal"), f.BAIXA: tr("Baixa")}
MIME = "application/x-baixador-linhas"


def porcentagem(i):
    if i.estado == f.PRONTO:
        return 100
    return min(100, i.baixado * 100 / i.total) if i.total else None


def texto_status(i, no_horario=True) -> str:
    if i.estado == f.BAIXANDO:
        if i.fase:
            return tr(i.fase) + "…"
        partes = []
        if (p := porcentagem(i)) is not None:
            partes.append(f"{p:.0f}%")
        elif i.baixado:
            partes.append(tamanho(i.baixado))
        if i.velocidade:
            partes.append(velocidade(i.velocidade))
            if i.total and i.total > i.baixado:
                partes.append(tr("falta {t}", t=tempo((i.total - i.baixado) / i.velocidade)))
        return " · ".join(partes) or tr("Baixando…")
    if i.estado == f.PRONTO:
        return tr("Pronto ✓")
    if i.estado == f.ERRO:
        return tr("Erro: ") + i.erro.splitlines()[0]
    if i.estado == f.ESCOLHER:
        return tr("Escolha os arquivos ({n})", n=len(i.dados.get("filhos", [])))
    if i.estado == f.PAUSADO:
        return tr("Pausado") + (f" · {p:.0f}%" if (p := porcentagem(i)) else "")
    if i.quando > time.time():
        return tr("Agendado: ") + datetime.fromtimestamp(i.quando).strftime(tr("%d/%m %H:%M"))
    if not no_horario and not i.ja:
        return tr("Esperando o horário")
    return tr("Na fila")


class Modelo(QAbstractTableModel):
    def __init__(self, fila, parent=None):
        super().__init__(parent)
        self.fila = fila
        self._n = len(fila.itens)
        fila.lista_mudou.connect(self._recarregar)
        fila.itens_mudaram.connect(self._atualizar)

    def _recarregar(self):
        self.beginResetModel()
        self._n = len(self.fila.itens)
        self.endResetModel()

    def _atualizar(self):
        if self._n:
            self.dataChanged.emit(self.index(0, 0), self.index(self._n - 1, len(COLUNAS) - 1))

    def rowCount(self, pai=QModelIndex()):
        return 0 if pai.isValid() else self._n

    def columnCount(self, pai=QModelIndex()):
        return 0 if pai.isValid() else len(COLUNAS)

    def headerData(self, n, orientacao, papel=Qt.DisplayRole):
        if orientacao == Qt.Horizontal and papel == Qt.DisplayRole:
            return COLUNAS[n][0]
        if orientacao == Qt.Horizontal and papel == Qt.TextAlignmentRole:
            return int(ALINHA)
        return None

    def data(self, indice, papel=Qt.DisplayRole):
        if not indice.isValid() or indice.row() >= len(self.fila.itens):
            return None
        i, c = self.fila.itens[indice.row()], indice.column()
        if papel == Qt.DisplayRole:
            if c == NOME:
                return i.nome
            if c == TIPO:
                return tr(links.NOMES[i.tipo])
            if c == TAMANHO:
                return tamanho(i.total) if i.total else ""
            if c == STATUS:
                return texto_status(i, self.fila.no_horario())
            if c == PRIORIDADE:
                return PRIORIDADES[i.prioridade]
        elif papel == Qt.ForegroundRole:
            if c == STATUS:
                return QColor({f.PRONTO: tema.OK, f.ERRO: tema.ERRO, f.PAUSADO: tema.TEXTO_SUAVE,
                               f.ESCOLHER: tema.DESTAQUE}.get(i.estado, tema.TEXTO))
            if c in (TIPO, TAMANHO) or (c == PRIORIDADE and i.prioridade == f.NORMAL):
                return QColor(tema.TEXTO_SUAVE)
            if c == PRIORIDADE:
                return QColor(tema.DESTAQUE if i.prioridade == f.ALTA else tema.TEXTO_SUAVE)
        elif papel == Qt.ToolTipRole:
            if c == STATUS and i.erro:
                return i.erro
            if c == NOME:
                extra = tr("\nLimite: {v} KB/s", v=i.limite) if i.limite else ""
                extra += tr("\nEste site não permite continuar de onde parou.") if i.sem_retomada else ""
                return f"{i.nome}\n{i.link[:300]}\n{i.pasta}{extra}"
        elif papel == Qt.UserRole:
            return i
        return None

    # arrastar linhas para mudar a ordem
    def flags(self, indice):
        base = Qt.ItemIsEnabled | Qt.ItemIsSelectable
        return base | Qt.ItemIsDragEnabled if indice.isValid() else base | Qt.ItemIsDropEnabled

    def supportedDropActions(self):
        return Qt.MoveAction

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, indices):
        m = QMimeData()
        m.setData(MIME, ",".join(sorted({self.fila.itens[x.row()].id for x in indices})).encode())
        return m

    def dropMimeData(self, dados, acao, linha_, coluna, pai):
        if not dados.hasFormat(MIME):
            return False
        ids = set(bytes(dados.data(MIME)).decode().split(","))
        pos = linha_ if linha_ >= 0 else pai.row() if pai.isValid() else len(self.fila.itens)
        self.fila.mover([i for i in self.fila.itens if i.id in ids], pos)
        return False   # a própria fila já moveu: o Qt não precisa apagar as linhas antigas


class BarraProgresso(QStyledItemDelegate):
    def paint(self, p, opcao, indice):
        super().paint(p, opcao, indice)
        i = indice.data(Qt.UserRole)
        if not i:
            return
        r = QRectF(opcao.rect).adjusted(8, 0, -8, 0)
        r = QRectF(r.x(), r.center().y() - 4, r.width(), 8)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(tema.FUNDO))
        p.drawRoundedRect(r, 4, 4)
        pct = porcentagem(i)
        cor = QColor({f.PRONTO: tema.OK, f.ERRO: tema.ERRO, f.PAUSADO: tema.TEXTO_SUAVE}.get(i.estado, tema.DESTAQUE))
        p.setBrush(cor)
        if pct:
            p.drawRoundedRect(QRectF(r.x(), r.y(), max(8.0, r.width() * pct / 100), 8), 4, 4)
        elif i.estado == f.BAIXANDO:   # tamanho desconhecido: um trecho que anda
            largura = r.width() * 0.3
            pos = (time.monotonic() * 0.4) % 1 * (r.width() - largura)
            p.drawRoundedRect(QRectF(r.x() + pos, r.y(), largura, 8), 4, 4)
        p.restore()

    def initStyleOption(self, opcao, indice):
        super().initStyleOption(opcao, indice)
        opcao.state &= ~QStyle.State_HasFocus


class TabelaFila(QTableView):
    def __init__(self, fila, parent=None):
        super().__init__(parent)
        self.fila = fila
        self.modelo = Modelo(fila, self)
        self.setModel(self.modelo)
        self.setItemDelegateForColumn(PROGRESSO, BarraProgresso(self))
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(38)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setWordWrap(False)
        self.setTextElideMode(Qt.ElideRight)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDragDropOverwriteMode(False)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
        cab = self.horizontalHeader()
        cab.setHighlightSections(False)
        cab.setMinimumSectionSize(60)
        salvas = config.get("colunas_fila") or []
        for n, (_, larg) in enumerate(COLUNAS):
            cab.resizeSection(n, salvas[n] if len(salvas) == len(COLUNAS) else larg)
        cab.setSectionResizeMode(NOME, QHeaderView.Stretch)
        self._sel_antes = []
        self.modelo.modelAboutToBeReset.connect(self._guardar_selecao)
        self.modelo.modelReset.connect(self._devolver_selecao)

    def guardar_colunas(self):
        config.set("colunas_fila", [self.columnWidth(n) for n in range(len(COLUNAS))])

    def selecionados(self):
        linhas = sorted({x.row() for x in self.selectionModel().selectedRows()})
        return [self.fila.itens[r] for r in linhas if r < len(self.fila.itens)]

    def _guardar_selecao(self):
        # a fila já mudou aqui: guarda pelos ids que estavam selecionados
        self._sel_antes = getattr(self, "_ids_sel", [])

    def selectionChanged(self, novo, velho):
        super().selectionChanged(novo, velho)
        self._ids_sel = [i.id for i in self.selecionados()]

    def _devolver_selecao(self):
        ids = set(self._sel_antes)
        for r, i in enumerate(self.fila.itens):
            if i.id in ids:
                self.selectionModel().select(self.modelo.index(r, 0), QItemSelectionModel.Select | QItemSelectionModel.Rows)

    # links arrastados de fora vão para a janela; aqui só entram as linhas da própria tabela
    def dragEnterEvent(self, ev):
        super().dragEnterEvent(ev) if ev.mimeData().hasFormat(MIME) else ev.ignore()

    def dragMoveEvent(self, ev):
        super().dragMoveEvent(ev) if ev.mimeData().hasFormat(MIME) else ev.ignore()

    def dropEvent(self, ev):
        super().dropEvent(ev) if ev.mimeData().hasFormat(MIME) else ev.ignore()
