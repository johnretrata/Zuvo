"""Ícones das ferramentas, desenhados por código no mesmo estilo do ícone do app.

Cada ferramenta ganha um "azulejo" arredondado (o mesmo formato do ícone do app) com um degradê
tirado das cores da marca (verde -> esmeralda -> petróleo) e um desenho branco de traço único por cima.
Assim todos os ícones têm a mesma cara, não dependem de emoji e ficam iguais em qualquer Windows.

Para uma ferramenta nova: escreva uma função _desenho_xxx(p) aqui, coloque em DESENHOS e use
ICONE = "xxx" na classe da aba.
"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .marca import _squircle

BRANCO = QColor(255, 255, 255)

# Par de cores (início, fim) de cada azulejo, andando pelo degradê da marca.
CORES = {
    "baixar": ("#35b865", "#1f9f63"),
    "historico": ("#1f9f63", "#118a68"),
    "nuvem": ("#118a68", "#0d7a6f"),
    "config": ("#0d7a6f", "#0b6474"),
    "sobre": ("#4a5160", "#353a46"),
}
CORES_PADRAO = ("#4a5160", "#353a46")


def _caneta(p: QPainter, largura=1.9):
    p.setPen(QPen(BRANCO, largura, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)


# Os desenhos usam uma grade de 24 x 24 (o azulejo inteiro).

def _desenho_baixar(p):
    _caneta(p)
    p.drawLine(QPointF(12, 5.5), QPointF(12, 14))
    seta = QPainterPath(QPointF(8.2, 10.5))
    seta.lineTo(12, 14.3)
    seta.lineTo(15.8, 10.5)
    p.drawPath(seta)
    bandeja = QPainterPath(QPointF(6, 14.5))
    bandeja.lineTo(6, 17.2)
    bandeja.quadTo(6, 18.5, 7.3, 18.5)
    bandeja.lineTo(16.7, 18.5)
    bandeja.quadTo(18, 18.5, 18, 17.2)
    bandeja.lineTo(18, 14.5)
    p.drawPath(bandeja)


def _desenho_historico(p):
    _caneta(p)
    p.drawEllipse(QRectF(5.5, 5.5, 13, 13))
    ponteiros = QPainterPath(QPointF(12, 8.4))
    ponteiros.lineTo(12, 12.2)
    ponteiros.lineTo(14.8, 13.8)
    p.drawPath(ponteiros)


def _desenho_config(p):
    _caneta(p)
    for y, x in ((8, 14.5), (12, 9), (16, 13)):
        p.drawLine(QPointF(5.8, y), QPointF(18.2, y))
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(BRANCO)
        p.drawEllipse(QPointF(x, y), 2, 2)
        p.restore()


def _desenho_nuvem(p):
    _caneta(p)
    nuvem = QPainterPath(QPointF(8.2, 17))
    nuvem.cubicTo(5.6, 17, 4.6, 14.9, 5.1, 13.3)
    nuvem.cubicTo(5.5, 12, 6.6, 11.3, 7.8, 11.4)
    nuvem.cubicTo(8.2, 8.4, 10.4, 6.9, 12.6, 7)
    nuvem.cubicTo(14.9, 7.1, 16.6, 8.8, 16.9, 11)
    nuvem.cubicTo(18.6, 11.1, 19.6, 12.5, 19.5, 14)
    nuvem.cubicTo(19.4, 15.8, 18.1, 17, 16.3, 17)
    nuvem.closeSubpath()
    p.drawPath(nuvem)


def _desenho_sobre(p):
    _caneta(p)
    p.drawEllipse(QRectF(5.5, 5.5, 13, 13))
    p.drawLine(QPointF(12, 11.3), QPointF(12, 15.3))
    p.setPen(Qt.NoPen)
    p.setBrush(BRANCO)
    p.drawEllipse(QPointF(12, 8.6), 1.15, 1.15)


DESENHOS = {
    "baixar": _desenho_baixar,
    "historico": _desenho_historico,
    "nuvem": _desenho_nuvem,
    "config": _desenho_config,
    "sobre": _desenho_sobre,
}


def desenhar_icone_ferramenta(nome: str, lado: int) -> QPixmap:
    pm = QPixmap(lado, lado)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(lado / 24.0, lado / 24.0)

    forma = _squircle(QRectF(0, 0, 24, 24))
    c1, c2 = CORES.get(nome, CORES_PADRAO)
    g = QLinearGradient(QPointF(0, 0), QPointF(24, 24))
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawPath(forma)
    # brilho leve em cima, como no ícone do app
    luz = QLinearGradient(QPointF(0, 0), QPointF(0, 24))
    luz.setColorAt(0, QColor(255, 255, 255, 40))
    luz.setColorAt(0.5, QColor(255, 255, 255, 0))
    p.setBrush(luz)
    p.drawPath(forma)
    # contorno fino, para o azulejo não sumir quando o item está selecionado (fundo verde)
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(255, 255, 255, 45), 24.0 / lado))
    p.drawPath(_squircle(QRectF(0.5 * 24 / lado, 0.5 * 24 / lado, 24 - 24 / lado, 24 - 24 / lado)))

    desenho = DESENHOS.get(nome)
    if desenho:
        desenho(p)
    p.end()
    return pm


def icone_ferramenta(nome: str, lado: int = 22) -> QIcon:
    """QIcon com várias resoluções (nítido em telas com zoom de 125%, 150%, 200%)."""
    ic = QIcon()
    for fator in (1, 1.25, 1.5, 2, 3):
        pm = desenhar_icone_ferramenta(nome, round(lado * fator))
        ic.addPixmap(pm, QIcon.Normal)
        ic.addPixmap(pm, QIcon.Selected)  # sem isso o Qt "tinge" o ícone do item selecionado
    return ic
