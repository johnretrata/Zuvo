"""Contas do Google Drive, OneDrive e Dropbox: conectar e escolher arquivos da própria conta."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QLabel, QMessageBox, QPushButton, QTreeWidget, QTreeWidgetItem

from ..core import ferramentas, links, tema
from ..core.formatos import tamanho
from ..core.idioma import tr
from ..core.nuvens import contas, filho_da_conta
from .base import AvisoFerramentas, Segundo, Tela, botao, cartao, linha

TIPOS = (links.DRIVE, links.ONEDRIVE, links.DROPBOX)


class Nuvens(Tela):
    NOME = tr("Nuvens")
    ICONE = "nuvem"
    DESCRICAO = tr("Links públicos funcionam sem conta: cole em Downloads. Conecte a sua conta para baixar links privados, "
                   "pastas do Google Drive e os seus próprios arquivos.")

    def montar(self):
        self.tipo = None
        self._ocupado = False
        self._carregada = False
        self.aviso = AvisoFerramentas()
        self.aviso.mudou.connect(self.verificar)
        self.raiz.addWidget(self.aviso)
        self.lb, self.b_conta, self.b_ver = {}, {}, {}
        partes = []
        for tipo in TIPOS:
            self.lb[tipo] = QLabel()
            self.b_conta[tipo] = botao(tr("Conectar"), lambda t=tipo: self._conta(t))
            self.b_ver[tipo] = QPushButton(tr("Ver arquivos"))
            self.b_ver[tipo].clicked.connect(lambda _=0, t=tipo: self._ver(t))
            nome = QLabel(f"<b>{links.NOMES[tipo]}</b>")
            nome.setFixedWidth(110)
            partes.append(linha(nome, self.lb[tipo], None, self.b_ver[tipo], self.b_conta[tipo]))
        self.raiz.addWidget(cartao(*partes))
        self.lb_status = QLabel()
        self.lb_status.setObjectName("rotulo")
        self.lb_status.setWordWrap(True)
        self.raiz.addWidget(self.lb_status)
        self.arvore = QTreeWidget()
        self.arvore.setHeaderLabels([tr("NOME"), tr("TAMANHO")])
        self.arvore.header().setStretchLastSection(False)
        self.arvore.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.arvore.setColumnWidth(1, 120)
        self.arvore.itemExpanded.connect(self._expandir)
        self.arvore.itemChanged.connect(lambda *_: self._botoes())
        self.raiz.addWidget(self.arvore, 1)
        self.b_baixar = botao(tr("Baixar marcados"), self._baixar, primario=True)
        self.raiz.addLayout(linha(None, self.b_baixar))
        self._botoes()

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._carregada:
            self._carregada = True
            self.verificar()

    # ------------------------------------------------------------ contas
    def verificar(self):
        self.aviso.precisar(["rclone"])
        if not ferramentas.localizar("rclone"):
            self._mostrar({})
            return
        self._rodar(lambda _: {t: (2 if contas.pode_escrever(t) else 1) if contas.conectada(t) else 0 for t in TIPOS}, self._mostrar)

    def _mostrar(self, conectadas):
        self.conectadas = conectadas
        self._botoes()

    def _botoes(self):
        tem = bool(ferramentas.localizar("rclone"))
        conectadas = getattr(self, "conectadas", {})
        for t in TIPOS:
            ok = conectadas.get(t)
            leitura = tr("só leitura") if ok == 1 else tr("leitura e escrita")
            self.lb[t].setToolTip("" if ok != 2 or t == links.DROPBOX else tr(
                "O app só lê, mas esta conta foi conectada com permissão de escrita.\nPara reduzir: Desconectar e Conectar de novo."))
            self.lb[t].setText(f"<span style='color:{tema.OK}'>● {tr('Conectada')}</span>"
                               f"<span style='color:{tema.TEXTO_SUAVE}'> · {leitura}</span>" if ok
                               else f"<span style='color:{tema.TEXTO_SUAVE}'>○ {tr('Não conectada')}</span>")
            self.b_conta[t].setText(tr("Desconectar") if ok else tr("Conectar"))
            self.b_conta[t].setEnabled(tem and not self._ocupado)
            self.b_ver[t].setEnabled(bool(ok) and not self._ocupado)
        self.b_baixar.setEnabled(not self._ocupado and any(True for _ in self._marcados()))

    def _rodar(self, funcao, depois, texto=""):
        self._ocupado = True
        self.lb_status.setText(texto)
        self._botoes()

        def fim(r):
            self._ocupado = False
            self.lb_status.setText("")
            depois(r)
            self._botoes()

        def erro(e):
            self._ocupado = False
            self.lb_status.setText(tr("Não deu certo: ") + e)
            self._botoes()
        t = Segundo(funcao)
        t.pronto.connect(fim)
        t.falhou.connect(erro)
        t.start()

    def _conta(self, tipo):
        if getattr(self, "conectadas", {}).get(tipo):
            if QMessageBox.question(self, tr("Desconectar"), tr(
                    "Desconectar a conta do {nome} deste computador?\nO EditBox e outros programas que usam o rclone também "
                    "perdem esta conexão.", nome=links.NOMES[tipo])) != QMessageBox.Yes:
                return
            if self.tipo == tipo:
                self.arvore.clear()
            self._rodar(lambda _: contas.desconectar(tipo), lambda _: self.verificar())
            return
        if tipo == links.DROPBOX and QMessageBox.question(self, tr("Conectar"), tr(
                "O Dropbox vai mostrar um pedido de leitura e escrita: o rclone, que faz o login, não oferece só leitura.\n"
                "O app apenas lê e baixa: nunca altera nem apaga nada na sua conta. Continuar?")) != QMessageBox.Yes:
            return
        self._rodar(lambda _: contas.conectar(tipo), lambda _: self.verificar(),
                    tr("O navegador vai abrir: entre na sua conta e clique em permitir. Esperando…"))

    # ------------------------------------------------------------ arquivos
    def _ver(self, tipo):
        self.tipo = tipo
        self.arvore.clear()
        self._rodar(lambda _: contas.listar(tipo, ""), lambda itens: self._encher(self.arvore.invisibleRootItem(), itens),
                    tr("Lendo os arquivos do {nome}…", nome=links.NOMES[tipo]))

    def _encher(self, pai, itens):
        self.arvore.blockSignals(True)
        pai.takeChildren()
        for d in itens:
            n = QTreeWidgetItem(pai, [("📁  " if d["pasta"] else "") + d["nome"], "" if d["pasta"] else tamanho(d["tamanho"])])
            n.setData(0, Qt.UserRole, d)
            n.setFlags(n.flags() | Qt.ItemIsUserCheckable)
            n.setCheckState(0, Qt.Checked if pai.checkState(0) == Qt.Checked and pai is not self.arvore.invisibleRootItem()
                            else Qt.Unchecked)
            if d["pasta"]:
                QTreeWidgetItem(n, [tr("Abrindo…")])
        self.arvore.blockSignals(False)

    def _expandir(self, no):
        d = no.data(0, Qt.UserRole)
        if not d or d.get("lida") or self._ocupado:
            return
        tipo = self.tipo
        d["lida"] = True
        no.setData(0, Qt.UserRole, d)
        self._rodar(lambda _: contas.listar(tipo, d["caminho"]), lambda itens: self._encher(no, itens), tr("Lendo a pasta…"))

    def _marcados(self, pai=None):
        """Itens marcados; dentro de uma pasta marcada não olha os filhos (ela já baixa inteira)."""
        pai = pai or self.arvore.invisibleRootItem()
        for n in range(pai.childCount()):
            no = pai.child(n)
            d = no.data(0, Qt.UserRole)
            if not d:
                continue
            if no.checkState(0) == Qt.Checked:
                yield d
            elif d["pasta"]:
                yield from self._marcados(no)

    def _baixar(self):
        marcados, tipo = list(self._marcados()), self.tipo

        def trabalho(_):
            itens = []
            for d in marcados:
                itens += contas.listar_tudo(tipo, d["caminho"]) if d["pasta"] else [d]
            return [filho_da_conta(tipo, i) for i in itens]

        def pronto(filhos):
            self.fila.adicionar_filhos(filhos)
            self.arvore.blockSignals(True)
            for d in range(self.arvore.topLevelItemCount()):
                self._desmarcar(self.arvore.topLevelItem(d))
            self.arvore.blockSignals(False)
            self.lb_status.setText(tr("{n} arquivo(s) foram para a fila.", n=len(filhos)))
        self._rodar(trabalho, pronto, tr("Preparando a lista…"))

    def _desmarcar(self, no):
        if no.data(0, Qt.UserRole):
            no.setCheckState(0, Qt.Unchecked)
        for n in range(no.childCount()):
            self._desmarcar(no.child(n))
