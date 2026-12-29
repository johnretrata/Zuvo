"""Janela que mostra o conteúdo de uma pasta de nuvem ou playlist para a pessoa marcar o que quer baixar."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHeaderView, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from ..core.formatos import tamanho
from ..core.idioma import tr
from ..core.nuvens import LIMITE_PASTA
from .base import botao, linha


class Escolher(QDialog):
    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.filhos = item.dados.get("filhos", [])
        self.setWindowTitle(tr("Escolher arquivos"))
        self.resize(760, 560)
        titulo = QLabel(item.nome)
        titulo.setTextFormat(Qt.PlainText)
        titulo.setObjectName("titulo")
        titulo.setWordWrap(True)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText(tr("Procurar pelo nome"))
        self.busca.setClearButtonEnabled(True)
        self.busca.textChanged.connect(self._filtrar)
        self.arvore = QTreeWidget()
        self.arvore.setHeaderLabels([tr("NOME"), tr("TAMANHO")])
        self.arvore.header().setStretchLastSection(False)
        self.arvore.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.arvore.setColumnWidth(1, 110)
        self.arvore.setUniformRowHeights(True)
        self.lb = QLabel()
        self.lb.setObjectName("rotulo")
        self.b_baixar = botao(tr("Baixar marcados"), self.accept, primario=True)
        self.b_baixar.setAutoDefault(False)
        aviso = QLabel()
        aviso.setObjectName("rotulo")
        aviso.setWordWrap(True)
        if any(d.get("dados", {}).get("sem_conta") for d in self.filhos):
            aviso.setText(tr("Sem a sua conta, o Dropbox só entrega a pasta inteira. Para escolher os arquivos, conecte o Dropbox "
                             "em Nuvens e cole o link de novo."))
        elif len(self.filhos) >= LIMITE_PASTA:
            aviso.setText(tr("A pasta é muito grande: a lista mostra só os primeiros {n} arquivos.", n=len(self.filhos)))
        aviso.setVisible(bool(aviso.text()))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(titulo)
        lay.addWidget(aviso)
        marcar, desmarcar = botao(tr("Marcar tudo"), lambda: self._marcar(True)), botao(tr("Desmarcar"), lambda: self._marcar(False))
        cancelar = botao(tr("Agora não"), self.reject, tr("A pasta continua na lista para você escolher depois."))
        for b in (marcar, desmarcar, cancelar):
            b.setAutoDefault(False)
        lay.addLayout(linha(self.busca, marcar, desmarcar))
        lay.addWidget(self.arvore, 1)
        lay.addLayout(linha(self.lb, None, cancelar, self.b_baixar))

        self._folhas = []
        self._encher()
        self._espera = QTimer(self)   # marcar uma pasta avisa uma vez por arquivo: conta só no fim
        self._espera.setSingleShot(True)
        self._espera.timeout.connect(self._contar)
        self.arvore.itemChanged.connect(lambda *_: self._espera.start(0))
        self._contar()

    def _encher(self):
        nos, topo = {}, []

        def pasta(caminho):
            if caminho not in nos:
                antes, _, nome = caminho.rpartition("/")
                no = QTreeWidgetItem(["📁  " + nome, ""])
                no.setFlags(no.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
                no.setCheckState(0, Qt.Unchecked)
                nos[caminho] = no
                pasta(antes).addChild(no) if antes else topo.append(no)
            return nos[caminho]
        for d in self.filhos:   # as pastas primeiro, para ficarem acima dos arquivos
            if d.get("subpasta"):
                pasta(d["subpasta"])
        for d in self.filhos:
            no = QTreeWidgetItem([d["nome"], tamanho(d["tamanho"]) if d.get("tamanho") else ""])
            no.setFlags(no.flags() | Qt.ItemIsUserCheckable)
            no.setCheckState(0, Qt.Unchecked)
            no.setToolTip(0, d["nome"])
            pasta(d["subpasta"]).addChild(no) if d.get("subpasta") else topo.append(no)
            self._folhas.append((no, d))
        self.arvore.addTopLevelItems(topo)
        for no in topo:
            no.setExpanded(True)

    def _filtrar(self, texto):
        busca = texto.strip().lower()
        visiveis = set()
        for no, d in self._folhas:
            mostra = busca in f"{d.get('subpasta') or ''}/{d['nome']}".lower()
            no.setHidden(not mostra)
            pai = no.parent()
            while pai:
                if mostra:
                    visiveis.add(id(pai))
                pai = pai.parent()
        pastas = {}
        for no, _ in self._folhas:
            pai = no.parent()
            while pai and id(pai) not in pastas:
                pastas[id(pai)] = pai
                pai = pai.parent()
        for chave, no in pastas.items():
            no.setHidden(chave not in visiveis)
            if busca:
                no.setExpanded(True)

    def _marcar(self, sim):
        """Só o que está à vista na busca."""
        for no, _ in self._folhas:
            if not no.isHidden():
                no.setCheckState(0, Qt.Checked if sim else Qt.Unchecked)

    def escolhidos(self) -> list[dict]:
        return [d for no, d in self._folhas if no.checkState(0) == Qt.Checked]

    def _contar(self):
        marcados = self.escolhidos()
        total = sum(d.get("tamanho") or 0 for d in marcados)
        self.lb.setText(tr("{n} de {total} marcados", n=len(marcados), total=len(self.filhos))
                        + (f" · {tamanho(total)}" if total else ""))
        self.b_baixar.setEnabled(bool(marcados))
