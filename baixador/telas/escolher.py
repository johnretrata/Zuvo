"""Janela que mostra o conteúdo de uma pasta de nuvem ou playlist para a pessoa marcar o que quer baixar.

As subpastas só são lidas quando a pessoa abre: uma pasta com milhares de arquivos aparece na hora. Uma subpasta marcada
sem abrir vai inteira para a fila, que lê o conteúdo dela.
"""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QDialog, QHeaderView, QLabel, QLineEdit, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from ..core import nuvens
from ..core.formatos import tamanho
from ..core.idioma import tr
from .base import Segundo, botao, linha

DADO = Qt.UserRole


class Escolher(QDialog):
    def __init__(self, item, parent=None):
        super().__init__(parent)
        filhos = item.dados.get("filhos", [])
        self._fechada = False
        self.finished.connect(self._ao_fechar)
        self.setWindowTitle(tr("Escolher arquivos"))
        self.resize(760, 560)
        titulo = QLabel(item.nome)
        titulo.setTextFormat(Qt.PlainText)
        titulo.setObjectName("titulo")
        titulo.setWordWrap(True)
        tem_pastas = any(d.get("pasta") for d in filhos)
        self.busca = QLineEdit()
        self.busca.setPlaceholderText(tr("Procurar nas pastas já abertas") if tem_pastas else tr("Procurar pelo nome"))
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
        self.aviso = QLabel()
        self.aviso.setTextFormat(Qt.PlainText)
        self.aviso.setObjectName("rotulo")
        self.aviso.setWordWrap(True)
        self.aviso.hide()
        if any(d.get("dados", {}).get("sem_conta") for d in filhos):
            self._avisar(tr("Sem a sua conta, o Dropbox só entrega a pasta inteira. Para escolher os arquivos, conecte o Dropbox "
                            "em Nuvens e cole o link de novo."))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)
        lay.addWidget(titulo)
        lay.addWidget(self.aviso)
        marcar, desmarcar = botao(tr("Marcar tudo"), lambda: self._marcar(True)), botao(tr("Desmarcar"), lambda: self._marcar(False))
        cancelar = botao(tr("Agora não"), self.reject, tr("A pasta continua na lista para você escolher depois."))
        for b in (marcar, desmarcar, cancelar, self.b_baixar):
            b.setAutoDefault(False)
        lay.addLayout(linha(self.busca, marcar, desmarcar))
        lay.addWidget(self.arvore, 1)
        lay.addLayout(linha(self.lb, None, cancelar, self.b_baixar))

        self._encher(filhos)
        self._espera = QTimer(self)   # marcar uma pasta avisa uma vez por arquivo: conta só no fim
        self._espera.setSingleShot(True)
        self._espera.timeout.connect(self._contar)
        self.arvore.itemChanged.connect(lambda *_: self._espera.start(0))
        self.arvore.itemExpanded.connect(self._abrir)
        self._contar()

    def _ao_fechar(self, _):
        self._fechada = True

    def _avisar(self, texto):
        self.aviso.setText(texto)
        self.aviso.setVisible(bool(texto))

    # ------------------------------------------------------------ montar a árvore
    @staticmethod
    def _no(d) -> QTreeWidgetItem:
        no = QTreeWidgetItem([("📁  " if d.get("pasta") else "") + d["nome"], tamanho(d["tamanho"]) if d.get("tamanho") else ""])
        no.setData(0, DADO, d)
        no.setFlags(no.flags() | Qt.ItemIsUserCheckable)
        no.setCheckState(0, Qt.Unchecked)
        no.setToolTip(0, d["nome"])
        if d.get("pasta"):
            no.setFlags(no.flags() | Qt.ItemIsAutoTristate)
            no.setChildIndicatorPolicy(QTreeWidgetItem.ShowIndicator)
        return no

    def _encher(self, filhos):
        """A primeira lista. Os nomes em 'subpasta' viram pastas já abertas."""
        nos, topo = {}, []

        def grupo(caminho):
            if caminho not in nos:
                antes, _, nome = caminho.rpartition("/")
                no = QTreeWidgetItem(["📁  " + nome, ""])
                no.setFlags(no.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
                no.setCheckState(0, Qt.Unchecked)
                nos[caminho] = no
                grupo(antes).addChild(no) if antes else topo.append(no)
            return nos[caminho]
        for d in filhos:   # as pastas primeiro, para ficarem acima dos arquivos
            if d.get("subpasta"):
                grupo(d["subpasta"])
        for d in _em_ordem(filhos):
            no = self._no(d)
            grupo(d["subpasta"]).addChild(no) if d.get("subpasta") else topo.append(no)
        self.arvore.addTopLevelItems(topo)
        for no in topo:
            no.setExpanded(True)

    # ------------------------------------------------------------ abrir uma subpasta
    def _abrir(self, no):
        d = no.data(0, DADO)
        if not d or not d.get("pasta") or no.data(1, DADO):   # coluna 1: já pediu
            return
        no.setData(1, DADO, True)
        no.setText(1, tr("Abrindo…"))
        self._avisar("")
        t = Segundo(lambda _: nuvens.listar_dentro(d))
        t.pronto.connect(lambda filhos: self._abriu(no, d, filhos))
        t.falhou.connect(lambda erro: self._nao_abriu(no, d, erro))
        t.start()

    def _abriu(self, no, d, filhos):
        if self._fechada:
            return
        marcado = no.checkState(0)
        no.setText(1, tamanho(d["tamanho"]) if d.get("tamanho") else "" if filhos else tr("Vazia"))
        if not filhos:
            no.setChildIndicatorPolicy(QTreeWidgetItem.DontShowIndicator)
            return
        novos = [self._no(f) for f in _em_ordem(filhos)]
        for n in novos:
            n.setCheckState(0, marcado)
        no.addChildren(novos)
        self._filtrar(self.busca.text(), abrir=False)
        self._espera.start(0)

    def _nao_abriu(self, no, d, erro):
        if self._fechada:
            return
        no.setData(1, DADO, None)   # fechar e abrir tenta de novo
        no.setText(1, "")
        no.setExpanded(False)
        self._avisar(tr("Não deu para abrir “{nome}”: {erro}", nome=d["nome"], erro=erro[:200]))

    # ------------------------------------------------------------ marcar e procurar
    def _folhas(self, pai=None):
        """Arquivos e subpastas ainda sem conteúdo na tela, como (nó, dados)."""
        pai = pai or self.arvore.invisibleRootItem()
        for n in range(pai.childCount()):
            no = pai.child(n)
            if no.childCount():
                yield from self._folhas(no)
            elif d := no.data(0, DADO):
                yield no, d

    def _filtrar(self, texto, abrir=True):
        busca = texto.strip().lower()

        def mostrar(no) -> bool:
            if no.childCount():
                visivel = any([mostrar(no.child(n)) for n in range(no.childCount())])
                if busca and visivel and abrir:
                    no.setExpanded(True)
            else:
                d = no.data(0, DADO) or {}
                visivel = busca in f"{d.get('subpasta') or ''}/{d.get('nome', '')}".lower()
            no.setHidden(not visivel)
            return visivel
        for n in range(self.arvore.topLevelItemCount()):
            mostrar(self.arvore.topLevelItem(n))

    def _marcar(self, sim):
        """Só o que está à vista na busca."""
        for no, _ in self._folhas():
            if not no.isHidden():
                no.setCheckState(0, Qt.Checked if sim else Qt.Unchecked)

    def escolhidos(self) -> list[dict]:
        return [d for no, d in self._folhas() if no.checkState(0) == Qt.Checked]

    def _contar(self):
        marcados = self.escolhidos()
        pastas = sum(bool(d.get("pasta")) for d in marcados)
        partes = [tr("{n} arquivo(s)", n=len(marcados) - pastas)] if len(marcados) > pastas or not pastas else []
        if pastas:
            partes.append(tr("{n} pasta(s) inteira(s)", n=pastas))
        texto = tr("Marcados: ") + tr(" e ").join(partes)
        if marcados and all(d.get("tamanho") for d in marcados):
            texto += f" · {tamanho(sum(d['tamanho'] for d in marcados))}"
        self.lb.setText(texto)
        self.b_baixar.setEnabled(bool(marcados))


def _em_ordem(filhos):
    """Pastas primeiro, em ordem alfabética; os arquivos ficam na ordem em que vieram (a da playlist, por exemplo)."""
    return sorted((d for d in filhos if d.get("pasta")), key=lambda d: d["nome"].lower()) + [d for d in filhos if not d.get("pasta")]
