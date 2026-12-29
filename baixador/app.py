"""Janela principal, bandeja, área de transferência e abertura única."""

import getpass
import hashlib
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, QProcess, QSize, Qt, QTimer, QTranslator
from PySide6.QtGui import QColor, QPalette
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMenu,
    QMessageBox, QPushButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import APP_IDEALIZADOR, APP_NOME, APP_VERSAO
from .core import links, tema
from .core.banco import Banco
from .core.config import config, pasta_dados
from .core.fila import Fila
from .core.formatos import velocidade
from .core.icones import icone_ferramenta
from .core.idioma import IDIOMA, IDIOMAS_APP, LOCAIS, tr, trocar_idioma
from .core.marca import desenhar_icone, icone_app
from .telas.ajustes import Ajustes
from .telas.atualizar import BuscaVersao, JanelaAtualizacao
from .telas.base import abrir_pasta, mostrar_no_explorer
from .telas.downloads import Downloads
from .telas.historico import Historico
from .telas.nuvens import Nuvens
from .telas.sobre import Sobre

TELAS = [Downloads, Historico, Nuvens, Ajustes, Sobre]


class Janela(QMainWindow):
    def __init__(self, fila: Fila):
        super().__init__()
        self.fila = fila
        self.setWindowTitle(APP_NOME)
        self.setWindowIcon(icone_app())
        self.resize(1180, 740)
        self.setMinimumSize(1000, 600)
        self.setAcceptDrops(True)

        lateral = QWidget()
        lateral.setObjectName("lateral")
        lateral.setFixedWidth(210)
        lateral.setStyleSheet(f"QWidget#lateral {{ background: {tema.PAINEL}; border-right: 1px solid {tema.BORDA}; }}")
        ll = QVBoxLayout(lateral)
        ll.setContentsMargins(0, 16, 1, 8)
        ll.setSpacing(0)
        logo = QLabel()
        pm = desenhar_icone(90)
        pm.setDevicePixelRatio(3)
        logo.setPixmap(pm)
        nome = QLabel(APP_NOME)
        nome.setObjectName("marca")
        topo = QHBoxLayout()
        topo.setContentsMargins(14, 0, 12, 14)
        topo.setSpacing(10)
        topo.addWidget(logo)
        topo.addWidget(nome, 1)
        self.menu = QListWidget()
        self.menu.setObjectName("menu")
        self.menu.setStyleSheet("QListWidget#menu { border-right: none; }")
        self.menu.setIconSize(QSize(22, 22))
        self.b_nova = QPushButton()
        self.b_nova.setObjectName("novaversao")
        self.b_nova.hide()
        self.b_nova.clicked.connect(self._mostrar_versao)
        assinatura = QLabel(tr("idealizado por") + f"<br><b>{APP_IDEALIZADOR}</b>")
        assinatura.setObjectName("assinatura")
        versao = QLabel(tr("versão {v}", v=APP_VERSAO))
        versao.setObjectName("versao")
        self.cb_idioma = QComboBox()   # no mesmo lugar do EditBox
        self.cb_idioma.setObjectName("idioma")
        for chave, nome_idioma in IDIOMAS_APP.items():
            self.cb_idioma.addItem(f"🌐  {nome_idioma}", chave)
        self.cb_idioma.setCurrentIndex(self.cb_idioma.findData(IDIOMA))
        self.cb_idioma.setToolTip("Idioma · Language")
        letra = self.cb_idioma.fontMetrics()
        self.cb_idioma.setMinimumWidth(22 + max(letra.horizontalAdvance(self.cb_idioma.itemText(n))
                                                for n in range(self.cb_idioma.count())))
        self.cb_idioma.currentIndexChanged.connect(self._trocar_idioma)
        rodape = QHBoxLayout()
        rodape.setContentsMargins(0, 0, 10, 0)
        rodape.addWidget(versao, 1)
        rodape.addWidget(self.cb_idioma)
        ll.addLayout(topo)
        ll.addWidget(self.menu, 1)
        ll.addWidget(self.b_nova)
        ll.addWidget(assinatura)
        ll.addLayout(rodape)

        self.paginas = QStackedWidget()
        self.telas = []
        for classe in TELAS:
            t = classe(fila)
            self.telas.append(t)
            self.paginas.addWidget(t)
            QListWidgetItem(icone_ferramenta(classe.ICONE), "  " + classe.NOME, self.menu)
        self.downloads = self.telas[0]
        self.menu.currentRowChanged.connect(self.paginas.setCurrentIndex)
        self.menu.setCurrentRow(0)
        raiz = QWidget()
        raiz.setObjectName("raiz")
        lay = QHBoxLayout(raiz)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(lateral)
        lay.addWidget(self.paginas, 1)
        self.setCentralWidget(raiz)

        self._sair = False
        self.reiniciar = False       # abrir de novo ao sair, já no outro idioma
        self._do_aviso = None        # o que fazer se a pessoa clicar no aviso da bandeja
        self._bandeja()
        fila.terminou.connect(self._terminou)
        fila.falhou.connect(self._falhou)
        fila.esvaziou.connect(self._esvaziou)
        fila.itens_mudaram.connect(self._dica_bandeja)

        self._ultimo_clipe = QApplication.clipboard().text()
        QApplication.clipboard().dataChanged.connect(self._clipe_mudou)

        self.versao_nova = self._busca = None
        if config.get("buscar_atualizacoes"):
            QTimer.singleShot(3000, self._buscar_versao)

    # ------------------------------------------------------------ bandeja e avisos
    def _bandeja(self):
        self.bandeja = QSystemTrayIcon(icone_app(), self)
        m = QMenu(self)
        m.addAction(tr("Abrir {app}", app=APP_NOME), self.reabrir)
        m.addSeparator()
        m.addAction(tr("Pausar tudo"), lambda: self.fila.pausar(list(self.fila.itens)))
        m.addAction(tr("Continuar tudo"), lambda: self.fila.continuar(list(self.fila.itens)))
        m.addSeparator()
        m.addAction(tr("Sair"), self.sair)
        self._menu_bandeja = m
        self.bandeja.setContextMenu(m)
        self.bandeja.activated.connect(
            lambda motivo: self.reabrir() if motivo in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.bandeja.messageClicked.connect(self._clicou_aviso)
        self.bandeja.setToolTip(APP_NOME)
        self.bandeja.show()

    def _dica_bandeja(self):
        ativos = self.fila.ativos()
        extra = " · ".join(filter(None, [tr("{n} baixando", n=len(ativos)), velocidade(sum(i.velocidade for i in ativos))]))
        self.bandeja.setToolTip(f"{APP_NOME}\n{extra}" if ativos else APP_NOME)

    def avisar(self, titulo, texto, ao_clicar=None):
        self._do_aviso = ao_clicar
        self.bandeja.showMessage(titulo, texto, icone_app(), 6000)

    def _clicou_aviso(self):
        acao, self._do_aviso = self._do_aviso, None
        (acao or self.reabrir)()

    def _terminou(self, item):
        if config.get("avisar_ao_terminar"):
            self.avisar(tr("Download pronto"), item.nome, lambda: mostrar_no_explorer(item.arquivo))

    def _falhou(self, item):
        if config.get("avisar_ao_terminar"):
            self.avisar(tr("O download falhou"), f"{item.nome}\n{item.erro.splitlines()[0]}")

    def _esvaziou(self, prontos):
        if config.get("abrir_pasta_ao_terminar"):
            pastas = {i.pasta for i in prontos}
            if len(prontos) == 1:
                mostrar_no_explorer(prontos[0].arquivo)
            else:
                abrir_pasta(os.path.commonpath(pastas) if len({os.path.splitdrive(p)[0] for p in pastas}) == 1
                            else prontos[-1].pasta)

    def reabrir(self):
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.show()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------ links de fora
    def _clipe_mudou(self):
        texto = QApplication.clipboard().text()
        if texto == self._ultimo_clipe or len(texto) > 200_000:
            return
        self._ultimo_clipe = texto
        modo = config.get("area_transferencia")
        if modo == "desligado" or QApplication.clipboard().ownsClipboard():   # copiado do próprio app
            return
        achados = [l for l in links.extrair(texto) if links.reconhecido(l) and not self.fila.tem_link(l)]
        if not achados:
            return
        if modo == "adicionar":
            self.downloads.adicionar_links(achados)
            self.avisar(tr("Adicionado à fila"), "\n".join(achados[:3]))
            return
        self.downloads.oferecer(achados)
        if not self.isActiveWindow():
            def aceitar():
                self.reabrir()
                self.menu.setCurrentRow(0)
            self.avisar(tr("Baixar o link copiado?"), achados[0][:120], aceitar)

    @staticmethod
    def _ler_soltos(mime):
        """(links, torrents) do que foi arrastado: texto, endereços, atalhos .url, listas .txt e arquivos .torrent."""
        achados, torrents, textos = [], [], []
        for u in mime.urls():
            if not u.isLocalFile():
                textos.append(u.toString())
                continue
            p = Path(u.toLocalFile())
            if p.suffix.lower() == ".torrent":
                torrents.append(str(p))
            elif p.suffix.lower() in (".url", ".txt") and p.is_file() and p.stat().st_size < 2_000_000:
                texto = p.read_text(encoding="utf-8", errors="replace")
                if p.suffix.lower() == ".url":
                    texto = "\n".join(re.findall(r"^URL=(.+)$", texto, re.M))
                textos.append(texto)
        if not mime.hasUrls() and mime.hasText():
            textos.append(mime.text())
        for t in textos:
            achados += [l for l in links.extrair(t) if l not in achados]
        return achados, torrents

    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() or ev.mimeData().hasText():
            ev.setDropAction(Qt.CopyAction)
            ev.accept()

    def dropEvent(self, ev):
        achados, torrents = self._ler_soltos(ev.mimeData())
        ev.setDropAction(Qt.CopyAction)
        ev.accept()
        self.menu.setCurrentRow(0)
        if achados:
            QTimer.singleShot(0, lambda: self.downloads.adicionar_links(achados, perguntar=True))
        if torrents:
            self.downloads.adicionar_torrents(torrents)

    def receber(self, texto):
        """Outra abertura do app mandou links (ou só pediu para mostrar a janela)."""
        self.reabrir()
        achados = links.extrair(texto)
        if achados:
            self.menu.setCurrentRow(0)
            self.downloads.adicionar_links(achados)

    # ------------------------------------------------------------ versão nova
    def _buscar_versao(self):
        self._busca = BuscaVersao()
        self._busca.achou.connect(self._achou_versao)
        self._busca.start()

    def _achou_versao(self, versao):
        if versao.mais_nova:
            self.versao_nova = versao
            self.b_nova.setText("⬆  " + tr("Versão {v} disponível", v=versao.numero))
            self.b_nova.show()

    def _mostrar_versao(self):
        JanelaAtualizacao(self.versao_nova, self).exec()

    # ------------------------------------------------------------ idioma
    def _trocar_idioma(self):
        """Os textos são montados ao abrir: guarda a escolha e reabre o app, a menos que algo esteja baixando."""
        novo = self.cb_idioma.currentData()
        trocar_idioma(novo)
        if novo == IDIOMA:
            return
        if self.fila.tarefas:
            QMessageBox.information(self, APP_NOME, tr("O idioma muda na próxima vez que você abrir o app."))
            return
        self.reiniciar = True
        self.sair()

    # ------------------------------------------------------------ fechar
    def sair(self):
        self._sair = True
        self.close()

    def _acao_fechar(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return "sair"
        if config.get("fechar_acao") in ("bandeja", "sair"):
            return config.get("fechar_acao")
        c = QMessageBox(QMessageBox.Question, tr("Fechar o {app}", app=APP_NOME),
                        tr("Continuar baixando com a janela fechada?"), parent=self)
        b_bandeja = c.addButton(tr("Minimizar para a bandeja"), QMessageBox.AcceptRole)
        b_sair = c.addButton(tr("Fechar o programa"), QMessageBox.DestructiveRole)
        c.addButton(tr("Cancelar"), QMessageBox.RejectRole)
        c.setDefaultButton(b_bandeja)
        marca = QCheckBox(tr("Não perguntar novamente"))
        c.setCheckBox(marca)
        c.exec()
        acao = "bandeja" if c.clickedButton() is b_bandeja else "sair" if c.clickedButton() is b_sair else None
        if acao and marca.isChecked():
            config.set("fechar_acao", acao)
        return acao

    def closeEvent(self, ev):
        acao = "sair" if self._sair else self._acao_fechar()
        self._sair = False
        if acao != "sair":
            ev.ignore()
            if acao == "bandeja":
                self.hide()
            return
        self.downloads.tabela.guardar_colunas()
        self.hide()
        self.bandeja.hide()
        self.fila.encerrar()
        self.fila.banco.fechar()
        ev.accept()
        QApplication.quit()


def _nome_canal() -> str:
    """Um canal por usuário e por pasta de dados: o portátil e o instalado podem ficar abertos juntos."""
    return "baixador-" + hashlib.sha256(f"{getpass.getuser()}|{pasta_dados()}".encode()).hexdigest()[:20]


def _mandar_para_aberto(texto) -> bool:
    s = QLocalSocket()
    s.connectToServer(_nome_canal())
    if not s.waitForConnected(500):
        return False
    s.write(texto.encode() + b"\n")
    s.waitForBytesWritten(1000)
    s.disconnectFromServer()
    return True


def _escutar(janela) -> QLocalServer:
    servidor = QLocalServer(janela)
    servidor.setSocketOptions(QLocalServer.UserAccessOption)
    if not servidor.listen(_nome_canal()):   # sobra de um fechamento forçado
        QLocalServer.removeServer(_nome_canal())
        servidor.listen(_nome_canal())

    def chegou():
        while s := servidor.nextPendingConnection():
            partes = []
            s.readyRead.connect(lambda s=s: partes.append(bytes(s.readAll())))

            def fim(s=s):
                partes.append(bytes(s.readAll()))
                janela.receber(b"".join(partes)[:200_000].decode("utf-8", "replace"))
                s.deleteLater()
            s.disconnected.connect(fim)
            if s.state() == QLocalSocket.UnconnectedState:
                fim()
    servidor.newConnection.connect(chegou)
    return servidor


def criar_app(argv) -> QApplication:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(f"johnretrata.{APP_NOME}")
    app = QApplication(argv)
    app.setApplicationName(APP_NOME)
    app.setApplicationDisplayName(APP_NOME)
    QLocale.setDefault(QLocale(LOCAIS[IDIOMA]))
    qt = QTranslator(app)   # botões Sim/Não e menus que o próprio Qt escreve (em inglês não precisa)
    if qt.load(f"qtbase_{LOCAIS[IDIOMA]}", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(qt)
    app.setStyle("Fusion")
    p = QPalette()   # menus e caixas do Qt que o QSS não cobre também ficam escuros
    for papel, cor in ((QPalette.Window, tema.FUNDO), (QPalette.Base, tema.PAINEL), (QPalette.Button, tema.BORDA),
                       (QPalette.Text, tema.TEXTO), (QPalette.WindowText, tema.TEXTO), (QPalette.ButtonText, tema.TEXTO),
                       (QPalette.Highlight, tema.DESTAQUE), (QPalette.PlaceholderText, "#6b7383")):
        p.setColor(papel, QColor(cor))
    app.setPalette(p)
    app.setStyleSheet(tema.qss())
    app.setQuitOnLastWindowClosed(False)
    return app


def main():
    app = criar_app(sys.argv)
    if _mandar_para_aberto("\n".join(sys.argv[1:])):
        return
    janela = Janela(Fila(Banco()))
    janela._servidor = _escutar(janela)
    janela.show()
    if len(sys.argv) > 1:
        janela.receber("\n".join(sys.argv[1:]))
    codigo = app.exec()
    if janela.reiniciar:
        janela._servidor.close()   # senão o app novo acharia que este ainda está aberto
        QProcess.startDetached(sys.executable, [] if getattr(sys, "frozen", False) else sys.argv[:1])
    sys.exit(codigo)
