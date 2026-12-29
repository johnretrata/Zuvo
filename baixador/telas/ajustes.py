"""Configurações: horário permitido, conexões, avisos e ferramentas."""

from PySide6.QtCore import QTime
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QPushButton, QScrollArea, QSpinBox, QTimeEdit, QVBoxLayout, QWidget

from ..core.config import config
from ..core.idioma import tr
from ..core.motor_video import atualizar_ytdlp
from .base import Segundo, Tela, botao, cartao, linha

DIAS = [tr(d) for d in ("Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom")]


class Ajustes(Tela):
    NOME = tr("Configurações")
    ICONE = "config"

    def montar(self):
        miolo = QWidget()
        col = QVBoxLayout(miolo)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(12)

        # horário
        self.ck_agenda = self._marca(tr("Baixar só neste horário"), "agenda_ligada")
        self.ini, self.fim = self._hora("agenda_inicio"), self._hora("agenda_fim")
        self.dias = []
        for n, nome in enumerate(DIAS):
            b = QPushButton(nome)
            b.setObjectName("dia")
            b.setCheckable(True)
            b.setChecked(n in config.get("agenda_dias"))
            b.toggled.connect(self._dias)
            self.dias.append(b)
        nota = self._nota(tr("Fora do horário, a fila pausa e volta sozinha depois. Para furar o horário num item, clique com o "
                             "botão direito nele e escolha “Baixar agora”. O computador precisa estar ligado e o app aberto."))
        self.ck_agenda.toggled.connect(self._ligar_agenda)
        col.addWidget(cartao(QLabel("<b>" + tr("Horário permitido") + "</b>"), self.ck_agenda,
                             linha(QLabel(tr("Das")), self.ini, QLabel(tr("às")), self.fim, None),
                             linha(*self.dias, None, espaco=6), nota))
        self._ligar_agenda(self.ck_agenda.isChecked())

        # downloads
        self.sp_con = QSpinBox()
        self.sp_con.setRange(1, 16)
        self.sp_con.setValue(config.get("conexoes"))
        self.sp_con.valueChanged.connect(lambda v: config.set("conexoes", v))
        col.addWidget(cartao(
            QLabel("<b>" + tr("Downloads") + "</b>"),
            linha(QLabel(tr("Conexões por arquivo:")), self.sp_con, None),
            self._nota(tr("Mais conexões podem acelerar, mas alguns sites bloqueiam. Vale para os próximos downloads.")),
            linha(QLabel(tr("Quando eu copiar um link:")), self._escolha("area_transferencia", {
                "perguntar": tr("Perguntar se quero baixar"), "adicionar": tr("Adicionar direto"),
                "desligado": tr("Não fazer nada")}), None),
            self._marca(tr("Continuar os downloads pendentes ao abrir o app"), "continuar_ao_abrir")))

        # janela
        col.addWidget(cartao(
            QLabel("<b>" + tr("Avisos e janela") + "</b>"),
            self._marca(tr("Avisar quando um download terminar ou falhar"), "avisar_ao_terminar"),
            linha(QLabel(tr("Ao clicar no X da janela:")), self._escolha("fechar_acao", {
                "perguntar": tr("Perguntar"), "bandeja": tr("Minimizar para a bandeja"), "sair": tr("Fechar o programa")}), None)))

        # ferramentas
        self.lb_ytdlp = self._nota(tr("Os sites de vídeo mudam sempre. Se os vídeos começarem a falhar, atualize."))
        self.b_ytdlp = botao(tr("Atualizar yt-dlp"), self._atualizar)
        col.addWidget(cartao(QLabel("<b>" + tr("Vídeos") + "</b>"), linha(self.b_ytdlp, None), self.lb_ytdlp))
        col.addStretch()

        rolagem = QScrollArea()
        rolagem.setWidgetResizable(True)
        rolagem.setWidget(miolo)
        self.raiz.addWidget(rolagem, 1)

    def showEvent(self, ev):   # a janela de fechar também muda esta opção
        super().showEvent(ev)
        cb = self._escolhas["fechar_acao"]
        cb.setCurrentIndex(cb.findData(config.get("fechar_acao")))

    @staticmethod
    def _nota(texto):
        n = QLabel(texto)
        n.setObjectName("rotulo")
        n.setWordWrap(True)
        return n

    @staticmethod
    def _marca(texto, chave):
        c = QCheckBox(texto)
        c.setChecked(bool(config.get(chave)))
        c.toggled.connect(lambda v: config.set(chave, v))
        return c

    def _escolha(self, chave, opcoes):
        c = QComboBox()
        for k, v in opcoes.items():
            c.addItem(v, k)
        c.setCurrentIndex(max(0, c.findData(config.get(chave))))
        c.currentIndexChanged.connect(lambda _: config.set(chave, c.currentData()))
        self.__dict__.setdefault("_escolhas", {})[chave] = c
        return c

    def _hora(self, chave):
        h = QTime.fromString(config.get(chave), "HH:mm")
        t = QTimeEdit(h if h.isValid() else QTime(0, 0))
        t.setDisplayFormat("HH:mm")
        t.timeChanged.connect(lambda v: config.set(chave, v.toString("HH:mm")))
        return t

    def _dias(self, *_):
        config.set("agenda_dias", [n for n, b in enumerate(self.dias) if b.isChecked()])

    def _ligar_agenda(self, v):
        for w in (self.ini, self.fim, *self.dias):
            w.setEnabled(v)

    def _atualizar(self):
        self.b_ytdlp.setEnabled(False)
        self.lb_ytdlp.setText(tr("Atualizando…"))

        def fim(texto):
            self.b_ytdlp.setEnabled(True)
            self.lb_ytdlp.setText(texto)
        t = Segundo(lambda _: atualizar_ytdlp())
        t.pronto.connect(fim)
        t.falhou.connect(fim)
        t.start()
