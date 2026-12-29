"""Tela principal: adicionar links e acompanhar a fila."""

import os

from PySide6.QtCore import QDateTime, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDateTimeEdit, QDialog, QDialogButtonBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QMenu, QMessageBox, QPlainTextEdit, QSpinBox, QVBoxLayout,
)

from ..core import fila as f
from ..core import links, tema
from ..core.config import config
from ..core.formatos import velocidade
from ..core.idioma import tr
from ..core.motor_video import FORMATOS
from .base import AvisoFerramentas, Tela, abrir_pasta, botao, cartao, linha, mostrar_no_explorer, rotulo
from .escolher import Escolher
from .tabela import PRIORIDADES, TabelaFila


class CampoLinks(QPlainTextEdit):
    """Enter adiciona; Shift+Enter quebra a linha. Links arrastados ficam com a janela."""

    enviar = Signal()

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(False)

    def keyPressEvent(self, ev):
        if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not ev.modifiers() & Qt.ShiftModifier:
            self.enviar.emit()
        else:
            super().keyPressEvent(ev)


class Downloads(Tela):
    NOME = tr("Downloads")
    ICONE = "baixar"
    DESCRICAO = tr("Cole ou arraste links de arquivos, vídeos, torrents, Google Drive, OneDrive e Dropbox.")

    def montar(self):
        self.aviso = AvisoFerramentas()
        self.aviso.mudou.connect(self._tentar_de_novo)
        self.raiz.addWidget(self.aviso)

        # link encontrado na área de transferência
        self.clipe = QFrame()
        self.clipe.setObjectName("clipe")
        self.lb_clipe = QLabel()
        self.lb_clipe.setTextFormat(Qt.PlainText)
        self._links_clipe = []
        lc = QHBoxLayout(self.clipe)
        lc.setContentsMargins(14, 8, 8, 8)
        lc.addWidget(self.lb_clipe, 1)
        lc.addWidget(botao(tr("Adicionar"), self._aceitar_clipe, primario=True))
        lc.addWidget(botao(tr("Ignorar"), self.clipe.hide))
        self.clipe.hide()
        self.raiz.addWidget(self.clipe)

        # adicionar
        self.ed = CampoLinks()
        self.ed.setPlaceholderText(tr("Cole aqui um ou vários links, um por linha."))
        self.ed.setFixedHeight(58)
        self.ed.enviar.connect(self._adicionar)
        self.cb_formato = QComboBox()
        for chave, nome in FORMATOS.items():
            self.cb_formato.addItem(tr(nome), chave)
        self.cb_formato.setCurrentIndex(max(0, self.cb_formato.findData(config.get("formato_video"))))
        self.cb_formato.currentIndexChanged.connect(lambda _: config.set("formato_video", self.cb_formato.currentData()))
        self.cb_prioridade = QComboBox()
        for n, nome in PRIORIDADES.items():
            self.cb_prioridade.addItem(nome, n)
        self.cb_prioridade.setCurrentIndex(1)
        self.ck_quando = QCheckBox(tr("Agendar para"))
        self.dt = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        self.dt.setDisplayFormat(tr("dd/MM HH:mm"))
        self.dt.setEnabled(False)
        self.ck_quando.toggled.connect(self._alternar_agendar)
        self.btn_add = botao(tr("Adicionar"), self._adicionar, primario=True)
        self.raiz.addWidget(cartao(
            linha(self.ed, botao(tr("Colar"), self._colar)),
            linha(rotulo(tr("VÍDEO")), self.cb_formato, rotulo(tr("PRIORIDADE")), self.cb_prioridade, self.ck_quando, self.dt,
                  None, self.btn_add)))

        # fila
        self.tabela = TabelaFila(self.fila)
        self.tabela.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabela.customContextMenuRequested.connect(self._menu)
        self.tabela.doubleClicked.connect(lambda x: self._abrir(self.fila.itens[x.row()]))
        self.tabela.selectionModel().selectionChanged.connect(lambda *_: self._botoes())
        QShortcut(QKeySequence.Delete, self.tabela, activated=self._remover).setContext(Qt.WidgetShortcut)
        self._perguntados, self._dialogo = set(), None
        self.fila.escolher.connect(lambda _: self._perguntar())
        self.b_escolher = botao(tr("Escolher arquivos"), self._escolher, primario=True)
        self.b_pausar = botao(tr("Pausar"), lambda: self.fila.pausar(self._alvo()), tr("Pausa os selecionados, ou todos."))
        self.b_continuar = botao(tr("Continuar"), lambda: self.fila.continuar(self._alvo()),
                                 tr("Continua os selecionados, ou todos os pausados."))
        self.b_remover = botao(tr("Remover"), self._remover, tr("Tira da lista. Arquivos prontos continuam na pasta."))
        self.lb_total = QLabel()
        self.lb_total.setObjectName("rotulo")
        self.raiz.addLayout(linha(self.b_escolher, self.b_pausar, self.b_continuar, self.b_remover,
                                  botao(tr("Limpar concluídos"), self._limpar), None, self.lb_total))
        self.raiz.addWidget(self.tabela, 1)

        # rodapé
        self.lb_pasta = QLabel(config.get("pasta_saida"))
        self.lb_pasta.setObjectName("rotulo")
        self.raiz.addLayout(linha(rotulo(tr("SALVAR EM")), self.lb_pasta, None, botao(tr("Alterar pasta"), self._pasta),
                                  botao(tr("Abrir pasta"), self._abrir_saida)))
        self.sp_limite = QSpinBox()
        self.sp_limite.setRange(0, 10_000_000)
        self.sp_limite.setSingleStep(500)
        self.sp_limite.setSuffix(" KB/s")
        self.sp_limite.setSpecialValueText(tr("Sem limite"))
        self.sp_limite.setValue(config.get("limite_global"))
        self.sp_limite.setKeyboardTracking(False)
        self.sp_limite.setToolTip(tr("Vale para a soma dos downloads. Torrents não obedecem: o Gopeed não tem limite de velocidade."))
        self.sp_limite.valueChanged.connect(self._limite)
        self.sp_sim = QSpinBox()
        self.sp_sim.setRange(1, 20)
        self.sp_sim.setValue(config.get("simultaneos"))
        self.sp_sim.valueChanged.connect(self._simultaneos)
        self.ck_abrir = QCheckBox(tr("Abrir a pasta quando tudo terminar"))
        self.ck_abrir.setChecked(config.get("abrir_pasta_ao_terminar"))
        self.ck_abrir.toggled.connect(lambda v: config.set("abrir_pasta_ao_terminar", v))
        self.raiz.addLayout(linha(rotulo(tr("VELOCIDADE MÁXIMA")), self.sp_limite, rotulo(tr("AO MESMO TEMPO")), self.sp_sim,
                                  None, self.ck_abrir))

        self.fila.itens_mudaram.connect(self._botoes)
        self.fila.lista_mudou.connect(self._botoes)
        self.fila.lista_mudou.connect(self.checar_ferramentas)
        self.checar_ferramentas()
        self._botoes()

    # ------------------------------------------------------------ adicionar
    def _colar(self):
        achados = links.extrair(QGuiApplication.clipboard().text())
        if achados:
            atual = self.ed.toPlainText().strip()
            self.ed.setPlainText("\n".join(([atual] if atual else []) + achados))
        self.ed.setFocus()

    def _alternar_agendar(self, ligado):
        self.dt.setEnabled(ligado)
        if ligado and self.dt.dateTime() < QDateTime.currentDateTime():
            self.dt.setDateTime(QDateTime.currentDateTime().addSecs(3600))

    def _adicionar(self):
        achados = links.extrair(self.ed.toPlainText())
        if not achados:
            self.ed.setStyleSheet(f"border-color: {tema.ERRO};")
            self.ed.setFocus()
            return
        self.ed.setStyleSheet("")
        if self.adicionar_links(achados, perguntar=True):
            self.ed.clear()
            self.ck_quando.setChecked(False)

    def adicionar_links(self, achados, perguntar=False) -> bool:
        repetidos = [l for l in achados if self.fila.tem_link(l)]
        if repetidos and perguntar:
            r = QMessageBox.question(self, tr("Link repetido"),
                                     tr("{n} link(s) já estão na lista. Adicionar de novo?", n=len(repetidos)))
            if r != QMessageBox.Yes:
                achados = [l for l in achados if l not in repetidos]
        elif repetidos:
            achados = [l for l in achados if l not in repetidos]
        quando = self.dt.dateTime().toSecsSinceEpoch() if self.ck_quando.isChecked() else 0
        novos = [f.Item(l, links.classificar(l), formato=self.cb_formato.currentData(),
                        prioridade=self.cb_prioridade.currentData(), quando=quando) for l in achados]
        if novos:
            self.fila.adicionar(novos)
        return True

    def adicionar_torrents(self, arquivos):
        self.fila.adicionar([f.Item(a, links.TORRENT, os.path.basename(a), prioridade=self.cb_prioridade.currentData())
                             for a in arquivos])

    def oferecer(self, achados):
        """Mostra a faixa verde com os links copiados."""
        self._links_clipe = achados
        self.lb_clipe.setText(tr("Link copiado: {l}", l=achados[0][:90]) if len(achados) == 1
                              else tr("{n} links copiados", n=len(achados)))
        self.clipe.show()

    def _aceitar_clipe(self):
        self.clipe.hide()
        self.adicionar_links(self._links_clipe, perguntar=True)

    def checar_ferramentas(self):
        tipos = {i.tipo for i in self.fila.itens if i.estado != f.PRONTO}
        nomes = []
        if links.VIDEO in tipos:
            nomes += ["yt-dlp", "ffmpeg", "deno"]
        if links.TORRENT in tipos:
            nomes += ["gopeed"]
        self.aviso.precisar(nomes)

    def _tentar_de_novo(self):
        self.checar_ferramentas()
        self.fila.continuar([i for i in self.fila.itens if i.estado == f.ERRO and (i.falta or i.erro.startswith("Falta o"))])

    # ------------------------------------------------------------ lista
    def _alvo(self):
        return self.tabela.selecionados() or list(self.fila.itens)

    def _botoes(self):
        alvo = self._alvo()
        self.b_pausar.setEnabled(any(i.estado in (f.ESPERA, f.BAIXANDO) for i in alvo))
        self.b_continuar.setEnabled(any(i.estado in (f.PAUSADO, f.ERRO) for i in alvo))
        self.b_remover.setEnabled(bool(self.tabela.selecionados()))
        self.b_escolher.setVisible(any(i.estado == f.ESCOLHER for i in self.fila.itens))
        ativos = self.fila.ativos()
        espera = sum(i.estado == f.ESPERA for i in self.fila.itens)
        partes = [tr("{n} baixando", n=len(ativos)), tr("{n} na fila", n=espera)]
        if v := velocidade(sum(i.velocidade for i in ativos)):
            partes.append(v)
        self.lb_total.setText(" · ".join(partes))

    def _remover(self):
        itens = self.tabela.selecionados()
        meio = [i for i in itens if i.estado != f.PRONTO and i.baixado]
        if meio and QMessageBox.question(self, tr("Remover"), tr(
                "{n} download(s) ainda não terminaram. Remover e apagar o que já baixou deles?", n=len(meio))) != QMessageBox.Yes:
            return
        self.fila.remover(itens)

    def _limpar(self):
        self.fila.remover([i for i in self.fila.itens if i.estado == f.PRONTO])

    # ------------------------------------------------------------ pastas e playlists
    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self._perguntar)

    def _perguntar(self):
        """Abre a escolha da próxima pasta lida. Uma por vez, e só uma vez cada: depois fica o botão."""
        if self._dialogo or not self.isVisible() or QApplication.activeModalWidget():
            return
        if i := next((i for i in self.fila.itens if i.estado == f.ESCOLHER and i.id not in self._perguntados), None):
            self._abrir_escolha(i)

    def _escolher(self):
        i = next((i for i in self._alvo() + self.fila.itens if i.estado == f.ESCOLHER), None)
        if i:
            self._abrir_escolha(i)

    def _abrir_escolha(self, i):
        self._perguntados.add(i.id)
        self._dialogo = d = Escolher(i, self)

        def fim(ok):
            self._dialogo = None
            if ok:
                self.fila.baixar_escolhidos(i, d.escolhidos())
            d.deleteLater()
            QTimer.singleShot(0, self._perguntar)
        d.finished.connect(fim)
        d.open()

    def _abrir(self, i):
        if i.estado == f.ESCOLHER:
            self._abrir_escolha(i)
            return
        if i.estado == f.ERRO:
            QMessageBox.warning(self, tr("Erro no download"), f"{i.link[:500]}\n\n{i.erro}")
        elif i.arquivo:
            mostrar_no_explorer(i.arquivo)

    def _menu(self, pos):
        itens = self.tabela.selecionados()
        if not itens or not self.tabela.indexAt(pos).isValid():
            return
        estados = {i.estado for i in itens}
        m = QMenu(self)

        def acao(menu, texto, funcao, ligado=True):
            a = menu.addAction(texto)
            a.setEnabled(bool(ligado))
            a.triggered.connect(lambda *_: funcao())
            return a
        if f.ESCOLHER in estados:
            acao(m, tr("Escolher arquivos…"), self._escolher)
        acao(m, tr("Baixar agora"), lambda: self.fila.continuar(itens, ja=True), estados & {f.ESPERA, f.PAUSADO, f.ERRO})
        acao(m, tr("Pausar"), lambda: self.fila.pausar(itens), estados & {f.ESPERA, f.BAIXANDO})
        acao(m, tr("Continuar"), lambda: self.fila.continuar(itens), estados & {f.PAUSADO, f.ERRO})
        acao(m, tr("Recomeçar do zero"), lambda: self.fila.recomecar(itens), estados - {f.BAIXANDO})
        m.addSeparator()
        sub = m.addMenu(tr("Prioridade"))
        for n, nome in PRIORIDADES.items():
            a = acao(sub, nome, lambda n=n: self.fila.definir(itens, prioridade=n))
            a.setCheckable(True)
            a.setChecked(all(i.prioridade == n for i in itens))
        acao(m, tr("Mover para o topo"), lambda: self.fila.mover(itens, 0))
        acao(m, tr("Limite de velocidade…"), lambda: self._limite_item(itens), any(i.tipo != links.TORRENT for i in itens))
        acao(m, tr("Agendar…"), lambda: self._agendar(itens), estados & {f.ESPERA, f.PAUSADO, f.ERRO})
        m.addSeparator()
        acao(m, tr("Mostrar na pasta"), lambda: mostrar_no_explorer(itens[0].arquivo) if itens[0].arquivo
             else abrir_pasta(itens[0].pasta))
        acao(m, tr("Copiar link"), lambda: QGuiApplication.clipboard().setText("\n".join(i.link for i in itens)))
        acao(m, tr("Remover da lista"), self._remover)
        m.exec(self.tabela.viewport().mapToGlobal(pos))

    def _limite_item(self, itens):
        v, ok = QInputDialog.getInt(self, tr("Limite de velocidade"), tr("KB/s para cada item (0 = sem limite próprio):"),
                                    itens[0].limite, 0, 10_000_000, 100)
        if ok:
            self.fila.definir([i for i in itens if i.tipo != links.TORRENT], limite=v)

    def _agendar(self, itens):
        d = QDialog(self)
        d.setWindowTitle(tr("Agendar"))
        dt = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600))
        dt.setDisplayFormat(tr("dd/MM/yyyy HH:mm"))
        dt.setMinimumDateTime(QDateTime.currentDateTime())
        b = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        b.accepted.connect(d.accept)
        b.rejected.connect(d.reject)
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel(tr("Começar em:")))
        lay.addWidget(dt)
        lay.addWidget(b)
        if d.exec():
            alvo = [i for i in itens if i.estado in (f.ESPERA, f.PAUSADO, f.ERRO)]
            self.fila.definir(alvo, quando=dt.dateTime().toSecsSinceEpoch())
            self.fila.continuar(alvo)

    # ------------------------------------------------------------ rodapé
    def _pasta(self):
        pasta = QFileDialog.getExistingDirectory(self, tr("Onde salvar os downloads?"), config.get("pasta_saida"))
        if pasta:
            config.set("pasta_saida", os.path.normpath(pasta))
            self.lb_pasta.setText(config.get("pasta_saida"))

    def _abrir_saida(self):
        os.makedirs(config.get("pasta_saida"), exist_ok=True)
        abrir_pasta(config.get("pasta_saida"))

    def _limite(self, v):
        config.set("limite_global", v)
        self.fila.aplicar_limites()

    def _simultaneos(self, v):
        config.set("simultaneos", v)
        self.fila.aplicar_limites()
        self.fila.passo()
