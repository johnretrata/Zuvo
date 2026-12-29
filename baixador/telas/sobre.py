"""Créditos, versão e apoio."""

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QLabel

from .. import APP_IDEALIZADOR, APP_NOME, APP_SLOGAN, APP_VERSAO, LINK_GITHUB, LINK_KOFI, LINK_PIX
from ..core.config import config
from ..core.idioma import tr
from ..core.marca import desenhar_icone
from .atualizar import BuscaVersao, JanelaAtualizacao
from .base import Tela, botao, cartao, linha


def abrir(url):
    QDesktopServices.openUrl(QUrl(url))


class Sobre(Tela):
    NOME = tr("Sobre")
    ICONE = "sobre"
    DESCRICAO = tr("{app} é gratuito e de código aberto.", app=APP_NOME)

    def montar(self):
        logo = QLabel()
        pm = desenhar_icone(168)
        pm.setDevicePixelRatio(3)
        logo.setPixmap(pm)
        info = QLabel(f"<span style='font-size:14pt; font-weight:600'>{APP_NOME}</span> "
                      f"<span style='color:#9aa3b2'>{tr('versão {v}', v=APP_VERSAO)}</span><br>"
                      f"{tr(APP_SLOGAN)}. {tr('Idealizado por')} <b>{APP_IDEALIZADOR}</b>.<br>"
                      f"<a style='color:#1eb664' href='{LINK_GITHUB}'>{tr('Código no GitHub')}</a> · {tr('licença MIT')}")
        info.setOpenExternalLinks(True)
        self._busca = None
        self.b_buscar = botao(tr("Buscar atualizações"), self._buscar)
        self.lb = QLabel()
        self.lb.setObjectName("rotulo")
        ck = QCheckBox(tr("Avisar quando sair versão nova"))
        ck.setChecked(bool(config.get("buscar_atualizacoes")))
        ck.toggled.connect(lambda v: config.set("buscar_atualizacoes", v))
        self.raiz.addWidget(cartao(linha(logo, info, None, self.b_buscar, espaco=14), linha(ck, self.lb, None)))
        self.raiz.addWidget(cartao(linha(
            QLabel("<b>☕ " + tr("Apoie o projeto") + "</b>"), None, botao(tr("Pix (LivePix)"), lambda: abrir(LINK_PIX)),
            botao(tr("Ko-fi (cartão / PayPal)"), lambda: abrir(LINK_KOFI)),
            botao(tr("Contar um problema ou ideia"), lambda: abrir(LINK_GITHUB + "/issues/new")))))
        a = "<a style='color:#1eb664' href='https://"
        creditos = QLabel(
            "<b>" + tr("Feito com") + "</b><br>"
            f"{a}www.qt.io/qt-for-python'>PySide6 (Qt)</a> (LGPLv3) · {a}github.com/yt-dlp/yt-dlp'>yt-dlp</a> (Unlicense) · "
            f"{a}ffmpeg.org'>FFmpeg</a> (GPL) · {a}deno.com'>Deno</a> (MIT) · {a}rclone.org'>rclone</a> (MIT) · "
            f"{a}github.com/GopeedLab/gopeed'>Gopeed</a> (GPL-3.0), {tr('motor de torrents, usado sem modificações')}.<br>"
            + tr("Esses programas são separados e baixados dos sites oficiais só quando você precisa deles.")
            + "<br><br>" + tr("Baixe só o que você tem direito de baixar."))
        creditos.setOpenExternalLinks(True)
        creditos.setWordWrap(True)
        self.raiz.addWidget(cartao(creditos))
        self.raiz.addStretch()

    def _buscar(self):
        self.b_buscar.setEnabled(False)
        self.lb.setText(tr("Procurando…"))
        self._busca = BuscaVersao()
        self._busca.achou.connect(self._achou)
        self._busca.falhou.connect(lambda _: self._fim(tr("Não deu para verificar agora.")))
        self._busca.start()

    def _fim(self, texto):
        self.b_buscar.setEnabled(True)
        self.lb.setText(texto)

    def _achou(self, versao):
        self._fim(tr("Versão {v} disponível!", v=versao.numero) if versao.mais_nova else tr("Você já tem a versão mais nova ✓"))
        if versao.mais_nova:
            JanelaAtualizacao(versao, self).exec()
