"""Ícone e tela de abertura, desenhados por código (sem arquivos de imagem para manter)."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient,
)

from .. import APP_IDEALIZADOR, APP_NOME, APP_SLOGAN, APP_VERSAO
from . import tema
from .idioma import tr

COR_A = QColor("#3cc46b")
COR_B = QColor("#0f9d6e")
COR_C = QColor("#0b6b74")


def _squircle(r: QRectF, k=0.235):
    """Quadrado 'superelíptico' (estilo ícone de app moderno)."""
    path = QPainterPath()
    x, y, w, h = r.x(), r.y(), r.width(), r.height()
    c = w * k
    path.moveTo(x + c, y)
    path.lineTo(x + w - c, y)
    path.cubicTo(x + w - c * 0.18, y, x + w, y + c * 0.18, x + w, y + c)
    path.lineTo(x + w, y + h - c)
    path.cubicTo(x + w, y + h - c * 0.18, x + w - c * 0.18, y + h, x + w - c, y + h)
    path.lineTo(x + c, y + h)
    path.cubicTo(x + c * 0.18, y + h, x, y + h - c * 0.18, x, y + h - c)
    path.lineTo(x, y + c)
    path.cubicTo(x, y + c * 0.18, x + c * 0.18, y, x + c, y)
    return path

def desenhar_icone(lado: int) -> QPixmap:
    pm = QPixmap(lado, lado)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = lado / 512.0
    p.scale(s, s)
    pequeno = lado <= 32

    base = QRectF(16, 16, 480, 480)
    forma = _squircle(base)

    # sombra suave embaixo

    # fundo em degradê verde -> esmeralda -> petróleo
    g = QLinearGradient(QPointF(40, 20), QPointF(470, 500))
    g.setColorAt(0.0, QColor("#3cc46b"))
    g.setColorAt(0.55, QColor("#0f9d6e"))
    g.setColorAt(1.0, QColor("#0b6b74"))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(forma)

    # brilho no canto superior esquerdo
    p.save()
    p.setClipPath(forma)
    brilho = QRadialGradient(QPointF(130, 90), 330)
    brilho.setColorAt(0, QColor(255, 255, 255, 80))
    brilho.setColorAt(1, QColor(255, 255, 255, 0))
    p.setBrush(brilho)
    p.drawRect(base)
    p.restore()

    # borda interna clarinha
    if not pequeno:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 50), 4))
        p.drawPath(_squircle(QRectF(18, 18, 476, 476)))

    branco = QColor(255, 255, 255)
    def seta():
        caminho = QPainterPath(QPointF(256, 112))
        caminho.lineTo(256, 306)
        caminho.moveTo(172, 226)
        caminho.lineTo(256, 310)
        caminho.lineTo(340, 226)
        return caminho

    largura = 58 if pequeno else 48
    if not pequeno:   # sombra da seta
        p.save()
        p.translate(0, 10)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(5, 60, 50, 70), largura, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(seta())
        p.restore()
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(branco, largura, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.drawPath(seta())

    # barra de progresso, com a parte que falta mais clara
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 95))
    p.drawRoundedRect(QRectF(112, 374, 288, 40), 20, 20)
    p.setBrush(QColor("#fde047"))
    p.drawRoundedRect(QRectF(112, 374, 190, 40), 20, 20)
    p.end()
    return pm


def icone_app() -> QIcon:
    ic = QIcon()
    for lado in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(desenhar_icone(lado))
    return ic


def tela_abertura(escala: float = 1.0) -> QPixmap:
    w, h = int(560 * escala), int(320 * escala)
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(escala, escala)
    p.setPen(QPen(QColor(tema.BORDA), 1))
    p.setBrush(QColor(tema.FUNDO))
    p.drawRoundedRect(QRectF(0.5, 0.5, 559, 319), 18, 18)
    cartao = QPainterPath()
    cartao.addRoundedRect(QRectF(0.5, 0.5, 559, 319), 18, 18)
    p.setClipPath(cartao)

    # faixa em degradê no topo
    grad = QLinearGradient(0, 0, 560, 0)
    grad.setColorAt(0, COR_A)
    grad.setColorAt(0.55, COR_B)
    grad.setColorAt(1, COR_C)
    p.setPen(Qt.NoPen)
    p.setBrush(grad)
    p.drawRect(QRectF(0, 0, 560, 6))
    p.setClipping(False)

    p.drawPixmap(44, 78, desenhar_icone(112))

    def texto(x, y, t, tamanho, peso=QFont.Normal, cor=tema.TEXTO):
        f = QFont("Segoe UI")
        f.setPixelSize(tamanho)
        f.setWeight(peso)
        p.setFont(f)
        p.setPen(QColor(cor))
        p.drawText(QPointF(x, y), t)

    texto(184, 132, APP_NOME, 46, QFont.Bold)
    texto(186, 162, tr(APP_SLOGAN), 15, cor=tema.TEXTO_SUAVE)
    texto(186, 200, tr("Arquivos · Vídeos · Torrents · Google Drive · OneDrive · Dropbox"), 12, cor=tema.TEXTO_SUAVE)
    texto(44, 286, tr("idealizado por") + f" {APP_IDEALIZADOR}", 13, QFont.DemiBold, cor=tema.TEXTO)
    texto(440, 286, tr("versão {v}", v=APP_VERSAO), 12, cor=tema.TEXTO_SUAVE)
    p.end()
    return pm
