"""Visual do app (tema escuro). Mude as cores aqui para mudar o app inteiro."""

DESTAQUE = "#1ba45b"
FUNDO = "#16181d"
PAINEL = "#1f232b"
BORDA = "#2c313c"
TEXTO = "#e6e9ef"
TEXTO_SUAVE = "#9aa3b2"
OK = "#3ecf8e"
ERRO = "#ff6b6b"

QSS = f"""
* {{ font-family: "Segoe UI", "Inter", sans-serif; font-size: 10pt; color: {TEXTO}; }}
QMainWindow, QWidget#raiz, QDialog {{ background: {FUNDO}; }}

QListWidget#menu {{
    background: {PAINEL}; border: none; border-right: 1px solid {BORDA};
    padding: 10px 6px; outline: 0;
}}
QListWidget#menu::item {{ padding: 10px 12px; border-radius: 8px; margin: 2px 0; color: {TEXTO_SUAVE}; }}
QListWidget#menu::item:hover {{ background: {BORDA}; color: {TEXTO}; }}
QListWidget#menu::item:selected {{ background: {DESTAQUE}; color: white; }}

QLabel#titulo {{ font-size: 17pt; font-weight: 600; }}
QLabel#subtitulo {{ color: {TEXTO_SUAVE}; }}
QLabel#rotulo {{ color: {TEXTO_SUAVE}; font-size: 9pt; }}
QLabel#marca {{ font-size: 14pt; font-weight: 700; }}
QLabel#assinatura {{ color: {TEXTO_SUAVE}; font-size: 8pt; padding: 12px 12px 0 12px; border-top: 1px solid {BORDA}; }}
QLabel#versao {{ color: {TEXTO_SUAVE}; font-size: 8pt; padding: 8px 12px; }}

QPushButton#apoie {{
    background: transparent; color: #f2c46d; text-align: left; padding: 8px 12px 0 12px; font-size: 9pt;
}}
QPushButton#apoie:hover {{ color: #ffd88f; text-decoration: underline; }}
QPushButton#novaversao {{
    background: #1f3b2c; color: {OK}; border: 1px solid #2f6b4c; text-align: left; margin: 8px 10px 0 10px;
    padding: 7px 10px; font-size: 9pt; font-weight: 600;
}}
QPushButton#novaversao:hover {{ background: #24503a; }}
QTextBrowser {{ background: {FUNDO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 8px; }}
QComboBox#idioma {{ background: transparent; border: none; color: {TEXTO_SUAVE}; font-size: 8pt; padding: 2px 4px; }}
QComboBox#idioma:hover {{ color: {TEXTO}; }}
QComboBox#idioma::drop-down {{ border: none; width: 0px; }}
QPlainTextEdit {{
    background: {FUNDO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {DESTAQUE};
}}
QPlainTextEdit:focus {{ border-color: {DESTAQUE}; }}

QFrame#cartao {{ background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; }}
QLabel#zona {{
    border: 2px dashed {BORDA}; border-radius: 10px; color: {TEXTO_SUAVE}; padding: 12px;
}}
QLabel#zona[ativa="true"] {{ border-color: {DESTAQUE}; color: {TEXTO}; background: #152e20; }}
QFrame#aviso {{ background: #3a2f12; border: 1px solid #6b5520; border-radius: 10px; }}

QLineEdit, QComboBox {{
    background: {FUNDO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 7px 10px;
    selection-background-color: {DESTAQUE};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {DESTAQUE}; }}
QLineEdit:disabled {{ color: #5c6370; }}
QComboBox QAbstractItemView {{ background: {PAINEL}; border: 1px solid {BORDA}; selection-background-color: {DESTAQUE}; }}

QPushButton {{
    background: {BORDA}; border: none; border-radius: 8px; padding: 8px 14px;
}}
QPushButton:hover {{ background: #3a404d; }}
QPushButton:disabled {{ color: #5c6370; background: #22262e; }}
QPushButton#primario {{ background: {DESTAQUE}; color: white; font-weight: 600; }}
QPushButton#primario:hover {{ background: #1eb664; }}
QPushButton#primario:disabled {{ background: #1e412f; color: #66947b; }}

QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {BORDA}; background: {FUNDO}; }}
QCheckBox::indicator:checked {{ background: {DESTAQUE}; border-color: {DESTAQUE}; image: url("@marca"); }}

QTableWidget {{
    background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; gridline-color: transparent;
    alternate-background-color: #232833;
}}
QTableWidget::item {{ padding: 6px; border: none; }}
QTableWidget::item:selected {{ background: #1f3b2c; }}
QHeaderView::section {{
    background: {PAINEL}; color: {TEXTO_SUAVE}; border: none; border-bottom: 1px solid {BORDA};
    border-right: 1px solid {BORDA}; padding: 8px 6px; font-size: 9pt;
}}
QHeaderView::section:last {{ border-right: none; }}

QProgressBar {{
    background: {FUNDO}; border: none; border-radius: 6px; text-align: center; height: 14px; font-size: 8pt;
}}
QProgressBar::chunk {{ background: {DESTAQUE}; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; }}
QScrollBar::handle:vertical {{ background: {BORDA}; border-radius: 5px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
QToolTip {{ background: {PAINEL}; border: 1px solid {BORDA}; padding: 6px; }}

QTableView {{
    background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; gridline-color: transparent;
    alternate-background-color: #232833; selection-background-color: #1f3b2c; selection-color: {TEXTO}; outline: 0;
}}
QTreeWidget {{
    background: {PAINEL}; border: 1px solid {BORDA}; border-radius: 12px; outline: 0; padding: 4px;
}}
QTreeWidget::item {{ padding: 5px 4px; border-radius: 6px; }}
QTreeView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid {TEXTO_SUAVE}; background: {FUNDO}; }}
QTreeView::indicator:checked {{ background: {DESTAQUE}; border-color: {DESTAQUE}; image: url("@marca"); }}
QTreeView::indicator:indeterminate {{ background: #1e412f; border-color: {DESTAQUE}; }}
QTreeWidget::item:selected {{ background: #1f3b2c; color: {TEXTO}; }}
QHeaderView {{ background: transparent; }}
QFrame#clipe {{ background: #152e20; border: 1px solid {DESTAQUE}; border-radius: 10px; }}
QSpinBox, QTimeEdit, QDateTimeEdit {{
    background: {FUNDO}; border: 1px solid {BORDA}; border-radius: 8px; padding: 6px 8px;
    selection-background-color: {DESTAQUE};
}}
QSpinBox:focus, QTimeEdit:focus, QDateTimeEdit:focus {{ border-color: {DESTAQUE}; }}
QSpinBox:disabled, QTimeEdit:disabled, QDateTimeEdit:disabled {{ color: #5c6370; }}
QPushButton#dia {{ padding: 6px 10px; }}
QPushButton#dia:checked {{ background: {DESTAQUE}; color: white; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QMenu {{ background: {PAINEL}; border: 1px solid {BORDA}; padding: 6px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {DESTAQUE}; color: white; }}
QMenu::item:disabled {{ color: #5c6370; }}
QMenu::separator {{ height: 1px; background: {BORDA}; margin: 5px 8px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("@baixo"); width: 10px; height: 10px; }}
QComboBox#idioma::down-arrow {{ image: none; }}
QSpinBox::up-button, QTimeEdit::up-button, QDateTimeEdit::up-button,
QSpinBox::down-button, QTimeEdit::down-button, QDateTimeEdit::down-button {{ border: none; background: transparent; width: 20px; }}
QSpinBox::up-arrow, QTimeEdit::up-arrow, QDateTimeEdit::up-arrow {{ image: url("@cima"); width: 9px; height: 9px; }}
QSpinBox::down-arrow, QTimeEdit::down-arrow, QDateTimeEdit::down-arrow {{ image: url("@baixo"); width: 9px; height: 9px; }}
"""


def qss() -> str:
    """O QSS só aceita setas e marcas como arquivo de imagem: desenha as três na pasta de dados do app."""
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF

    from .config import pasta_dados
    pasta = pasta_dados() / "tema"
    pasta.mkdir(parents=True, exist_ok=True)
    texto = QSS
    desenhos = {"baixo": (TEXTO_SUAVE, [(2, 3.5), (5, 6.5), (8, 3.5)]), "cima": (TEXTO_SUAVE, [(2, 6.5), (5, 3.5), (8, 6.5)]),
                "marca": ("#ffffff", [(2.2, 5.2), (4.3, 7.3), (8, 3)])}
    for nome, (cor, pontos) in desenhos.items():
        pm = QPixmap(40, 40)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(4, 4)
        p.setPen(QPen(QColor(cor), 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline(QPolygonF([QPointF(*x) for x in pontos]))
        p.end()
        arquivo = pasta / f"{nome}.png"
        pm.save(str(arquivo))
        texto = texto.replace(f"@{nome}", arquivo.as_posix())
    return texto
