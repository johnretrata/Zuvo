"""A fila: decide o que baixa agora, respeita prioridade, horários e limites, e guarda tudo no disco."""

import dataclasses
import shutil
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from . import agenda, links, nuvens
from .banco import Banco
from .config import config
from .formatos import nome_seguro
from .idioma import tr
from .limite import Limitador
from .motor_http import Fonte, TarefaHttp, apagar_parciais
from .motor_torrent import TarefaTorrent, esquecer, gopeed
from .motor_video import TarefaVideo

ESPERA, BAIXANDO, PAUSADO, PRONTO, ERRO = "espera", "baixando", "pausado", "pronto", "erro"
LEITURAS = 4                 # pastas de nuvem lidas ao mesmo tempo
ESCOLHER = "escolher"        # pasta ou playlist já lida, esperando a pessoa marcar o que quer
ALTA, NORMAL, BAIXA = 0, 1, 2


@dataclass
class Item:
    link: str
    tipo: str = links.DIRETO
    nome: str = ""
    pasta: str = ""
    formato: str = "melhor"
    prioridade: int = NORMAL
    limite: int = 0              # KB/s, 0 = sem limite próprio
    quando: float = 0            # não começar antes deste horário (0 = sem agendamento)
    estado: str = ESPERA
    ja: bool = False             # "Baixar agora": ignora o horário permitido
    baixado: int = 0
    total: int | None = None
    erro: str = ""
    falta: bool = False          # o erro foi a falta de um programa: tenta de novo quando ele chegar
    arquivo: str = ""
    parte: str = ""
    gopeed: str = ""
    sem_retomada: bool = False
    dados: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    # só na memória
    velocidade: float = field(default=0, metadata={"mem": True})
    fase: str = field(default="", metadata={"mem": True})

    def para_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in dataclasses.fields(self) if not f.metadata.get("mem")}

    @classmethod
    def de_dict(cls, d: dict) -> "Item":
        nomes = {f.name for f in dataclasses.fields(cls) if not f.metadata.get("mem")}
        return cls(**{k: v for k, v in d.items() if k in nomes})


class Fila(QObject):
    lista_mudou = Signal()          # itens entraram, saíram ou mudaram de ordem
    itens_mudaram = Signal()        # andamento ou estado
    terminou = Signal(object)       # Item pronto
    escolher = Signal(object)       # Item de pasta pronto para a pessoa escolher os arquivos
    falhou = Signal(object)         # Item com erro
    esvaziou = Signal(object)       # lista dos itens prontos desde que a fila começou a andar

    def __init__(self, banco: Banco, parent=None):
        super().__init__(parent)
        self.banco = banco
        self.itens: list[Item] = []
        self.tarefas = {}            # id -> Tarefa viva (inclusive a que está terminando de pausar)
        self._medidas = {}           # id -> (hora, baixado) para calcular a velocidade
        self._limites_item = {}      # id -> Limitador
        self._cota_video = {}        # id -> bytes/s entregues ao yt-dlp
        self._reiniciar = set()      # pausados só para trocar o limite: voltam sozinhos
        self._apagar = {}            # id -> Item removido, esperando a tarefa parar para apagar os parciais
        self._prontos = []
        self._andou = False
        self._suja = False
        self._salvo_em = 0.0
        self.global_ = Limitador()
        self._carregar()
        self.aplicar_limites()
        self._timer = QTimer(self)
        self._timer.setInterval(500)
        self._timer.timeout.connect(self.passo)
        self._timer.start()

    # ------------------------------------------------------------ disco
    def _carregar(self):
        for d in self.banco.ler_fila():
            try:
                item = Item.de_dict(d)
            except TypeError:
                continue
            if item.estado == BAIXANDO:
                item.estado = ESPERA
            if item.estado == ESPERA and not config.get("continuar_ao_abrir"):
                item.estado = PAUSADO
            self.itens.append(item)

    def salvar(self):
        self.banco.gravar_fila([i.para_dict() for i in self.itens])
        self._suja, self._salvo_em = False, time.monotonic()

    def _mudou(self, lista=False):
        self._suja = True
        (self.lista_mudou if lista else self.itens_mudaram).emit()

    # ------------------------------------------------------------ comandos
    def adicionar(self, novos: list[Item]):
        for i in novos:
            i.pasta = i.pasta or config.get("pasta_saida")
            i.nome = i.nome or links.nome_do_link(i.link)
        self.itens.extend(novos)
        self.salvar()
        self._mudou(lista=True)
        self.passo()

    def tem_link(self, link) -> bool:
        return any(i.link == link and i.estado != ERRO for i in self.itens)

    def pausar(self, itens):
        for i in itens:
            self._reiniciar.discard(i.id)
            if i.estado in (ESPERA, BAIXANDO):
                i.estado, i.velocidade, i.fase = PAUSADO, 0, ""
                if t := self.tarefas.get(i.id):
                    t.parar()
        self._mudou()

    def continuar(self, itens, ja=False):
        for i in itens:
            if i.estado in (PAUSADO, ERRO) or (i.estado == ESPERA and ja):
                i.estado, i.erro = ESPERA, ""
                if ja:
                    i.ja, i.quando = True, 0
        self._mudou()
        self.passo()

    def recomecar(self, itens):
        """Do zero: apaga o que já tinha baixado (nunca o arquivo pronto)."""
        for i in itens:
            if i.id not in self.tarefas:
                self._limpar_parciais(i)
                i.dados.pop("filhos", None)
                i.estado, i.erro, i.baixado, i.total, i.arquivo = ESPERA, "", 0, None, ""
        self._mudou()
        self.passo()

    def remover(self, itens):
        ids = {i.id for i in itens}
        for i in itens:
            self._reiniciar.discard(i.id)
            if t := self.tarefas.get(i.id):
                t.parar()
                self._apagar[i.id] = i
            elif i.estado != PRONTO:
                self._limpar_parciais(i)
        self.itens = [i for i in self.itens if i.id not in ids]
        self.salvar()
        self._mudou(lista=True)

    def _limpar_parciais(self, i: Item):
        if i.parte:
            apagar_parciais(i.parte)
        if i.gopeed and gopeed._proc:
            esquecer(i.gopeed)
        if i.pasta:
            shutil.rmtree(Path(i.pasta) / f".{i.id}.parcial", ignore_errors=True)
        i.parte = i.gopeed = ""

    def mover(self, itens, posicao: int):
        ids = {i.id for i in itens}
        antes = [i for i in self.itens[:posicao] if i.id not in ids]
        depois = [i for i in self.itens[posicao:] if i.id not in ids]
        self.itens = antes + [i for i in self.itens if i.id in ids] + depois
        self._mudou(lista=True)

    def definir(self, itens, **campos):
        for i in itens:
            for k, v in campos.items():
                setattr(i, k, v)
            if "quando" in campos and campos["quando"]:
                i.ja = False
        if "limite" in campos:
            self.aplicar_limites()
        self._mudou()

    # ------------------------------------------------------------ limites
    def aplicar_limites(self):
        """Limite global e por item. O yt-dlp recebe uma parte fixa do global; o resto fica com as outras conexões."""
        for i in self.itens:
            if l := self._limites_item.get(i.id):
                l.bps = i.limite * 1024
            if i.id in self._cota_video and self._cota(i) != self._cota_video[i.id]:
                t = self.tarefas.get(i.id)
                if t and not t.parar_ev.is_set() and t.fase == "":   # o yt-dlp só aceita o limite ao abrir: reabre
                    self._reiniciar.add(i.id)
                    t.parar()
        self._dividir_global()

    def _cota(self, i: Item) -> int:
        total = config.get("limite_global") * 1024
        cotas = [c for c in (total // max(1, config.get("simultaneos")) if total else 0, i.limite * 1024) if c]
        return min(cotas) if cotas else 0

    def _dividir_global(self):
        total = config.get("limite_global") * 1024
        if not total:
            self.global_.bps = 0
            return
        self.global_.bps = max(1024, total - sum(self._cota_video.values()))

    # ------------------------------------------------------------ andamento
    def no_horario(self) -> bool:
        return not config.get("agenda_ligada") or agenda.dentro(
            datetime.now(), config.get("agenda_inicio"), config.get("agenda_fim"), config.get("agenda_dias"))

    def passo(self):
        mudou = False
        for id_ in list(self.tarefas):
            mudou |= self._acompanhar(id_)
        aberto = self.no_horario()
        agora = time.time()
        if not aberto:   # o horário acabou: guarda o que já veio e volta sozinho na próxima janela
            for i in self.itens:
                if i.estado == BAIXANDO and not i.ja and not self._so_lista(i) and i.id not in self._reiniciar:
                    self._reiniciar.add(i.id)
                    self.tarefas[i.id].parar()
        lendo = sum(i.id in self.tarefas and self._so_lista(i) for i in self.itens)
        for i in [i for i in self.itens if i.estado == ESPERA and i.id not in self.tarefas and self._so_lista(i)][:max(0, LEITURAS - lendo)]:
            self._iniciar(i)   # ler a lista é rápido: não espera vaga nem horário
            lendo += 1
            mudou = True
        vagas = config.get("simultaneos") - len(self.tarefas) + lendo
        if vagas > 0:
            prontos = [i for i in self.itens if i.estado == ESPERA and i.id not in self.tarefas
                       and not self._so_lista(i) and i.quando <= agora and (aberto or i.ja)]
            for i in sorted(prontos, key=lambda i: i.prioridade)[:vagas]:   # sorted mantém a ordem da lista
                self._iniciar(i)
                mudou = True
        if mudou:
            self._mudou()
        if self._suja and time.monotonic() - self._salvo_em > 5:
            self.salvar()
        self._ver_se_esvaziou()

    @staticmethod
    def _so_lista(i: Item) -> bool:
        return bool(i.dados.get("abrir")) or not i.dados and i.tipo != links.TORRENT and links.e_pasta(i.link)

    def _ver_se_esvaziou(self):
        if self.tarefas:
            self._andou = True
        elif self._andou and not any(i.estado == ESPERA for i in self.itens):
            self._andou = False
            prontos, self._prontos = self._prontos, []
            if prontos:
                self.esvaziou.emit(prontos)

    def ativos(self) -> list[Item]:
        return [i for i in self.itens if i.estado == BAIXANDO]

    def _iniciar(self, i: Item):
        i.estado, i.erro, i.fase, i.velocidade = BAIXANDO, "", "Lendo a pasta" if self._so_lista(i) else "Conectando", 0
        if i.tipo == links.VIDEO:
            self._cota_video[i.id] = self._cota(i)
            t = TarefaVideo(i.link, i.pasta, i.id, i.formato, self._cota_video[i.id], links.e_playlist(i.link))
            self._dividir_global()
        elif i.tipo == links.TORRENT:
            t = TarefaTorrent(i.link, i.pasta, i.id, i.gopeed)
        else:
            lim = self._limites_item.setdefault(i.id, Limitador())
            lim.bps = i.limite * 1024
            if i.tipo == links.DIRETO:
                fonte = Fonte(i.link)
                resolver = lambda: [fonte]
            else:
                resolver = lambda tipo=i.tipo, link=i.link, dados=dict(i.dados): nuvens.fontes(tipo, link, dados)
            t = TarefaHttp(resolver, i.pasta, i.id, [self.global_, lim], config.get("conexoes"), i.nome, i.parte)
        self.tarefas[i.id] = t
        self._medidas[i.id] = (time.monotonic(), None)
        t.iniciar()
        _manter_acordado(True)

    def _acompanhar(self, id_) -> bool:
        t = self.tarefas[id_]
        i = next((x for x in self.itens if x.id == id_), None)
        if i:
            for k, v in list(t.dados_novos.items()):
                setattr(i, k, v)
            if t.nome:
                i.nome = t.nome
            i.baixado, i.total = max(t.baixado, i.baixado if t.fase or not t.baixado else 0), t.total or i.total
            if i.estado == BAIXANDO:
                i.fase = t.fase or ("" if t.baixado else "Lendo a pasta" if self._so_lista(i) else "Conectando")
                i.velocidade = t.velocidade if t.velocidade is not None else self._medir(i, t)
        if t.vivo():
            return True
        del self.tarefas[id_]
        self._medidas.pop(id_, None)
        self._limites_item.pop(id_, None)
        if self._cota_video.pop(id_, None) is not None:
            self._dividir_global()
        if not self.tarefas:
            _manter_acordado(False)
        if i is None:   # foi removido da fila enquanto baixava
            if antigo := self._apagar.pop(id_, None):
                for k, v in t.dados_novos.items():
                    setattr(antigo, k, v)
                self._limpar_parciais(antigo)
            return True
        self._concluir(i, t)
        return True

    def _medir(self, i, t):
        agora = time.monotonic()
        antes, feito = self._medidas[i.id]
        if feito is None or t.baixado < feito:
            self._medidas[i.id] = (agora, t.baixado)
            return 0
        if agora - antes < 0.4:
            return i.velocidade
        inst = (t.baixado - feito) / (agora - antes)
        self._medidas[i.id] = (agora, t.baixado)
        return inst if not i.velocidade else i.velocidade * 0.7 + inst * 0.3

    def _concluir(self, i: Item, t):
        i.velocidade, i.fase = 0, ""
        voltar = i.id in self._reiniciar
        self._reiniciar.discard(i.id)
        if t.resultado == "ok":
            i.estado, i.arquivo, i.parte, i.gopeed, i.ja = PRONTO, t.arquivo, "", "", False
            i.baixado = i.total = t.total or t.baixado
            self.banco.registrar(time.time(), i.nome, i.link, i.tipo, i.total, i.arquivo, "ok")
            self._prontos.append(i)
            self.salvar()
            self.terminou.emit(i)
        elif i.estado == PAUSADO:
            pass   # o usuário pausou: fica como está
        elif t.resultado == "parado":
            i.estado = ESPERA if voltar else PAUSADO
        elif t.resultado == "html" and i.tipo == links.DIRETO:
            i.tipo, i.estado = links.VIDEO, ESPERA   # é uma página: deixa o yt-dlp procurar o vídeo
        elif t.resultado == "expandir" and i.dados.get("abrir"):   # a pessoa já marcou esta pasta inteira
            self._trocar_por_filhos(i, t.filhos)
        elif t.resultado == "expandir":
            i.estado, i.dados = ESCOLHER, {**i.dados, "filhos": t.filhos}
            i.nome = (t.filhos[0].get("subpasta") or "").split("/")[0] or i.nome
            self.salvar()
            self.escolher.emit(i)
        else:
            i.estado = ERRO
            i.falta = t.falta
            i.erro = t.erro or (tr("Este link não é público. Conecte a sua conta em Nuvens e tente de novo.")
                                if t.resultado == "html" else tr("Erro desconhecido."))
            self.banco.registrar(time.time(), i.nome, i.link, i.tipo, i.baixado, "", "erro", i.erro)
            self.falhou.emit(i)
        self._suja = True

    @staticmethod
    def _filhos(filhos: list[dict], base: Item) -> list[Item]:
        novos = []
        for f in filhos:
            pasta = Path(base.pasta or config.get("pasta_saida"))
            # a subpasta espera na fila e vira os arquivos dela; o caminho completo vem com eles
            for parte in (f.get("subpasta") or "").split("/") if not f.get("pasta") else ():
                if parte:
                    pasta /= nome_seguro(parte, "pasta")
            novos.append(Item(f["link"], f["tipo"], f["nome"], str(pasta), base.formato, base.prioridade, base.limite,
                              base.quando, ja=base.ja, total=f.get("tamanho") or None, dados=f.get("dados") or {}))
        return novos

    def adicionar_filhos(self, filhos: list[dict]):
        """Arquivos escolhidos na tela Nuvens."""
        self.adicionar(self._filhos(filhos, Item("")))

    def baixar_escolhidos(self, i: Item, filhos: list[dict]):
        """Troca a pasta pelos arquivos marcados."""
        if i in self.itens and filhos:
            self._trocar_por_filhos(i, filhos)
            self.passo()

    def _trocar_por_filhos(self, i: Item, filhos: list[dict]):
        pos = self.itens.index(i)
        self.itens[pos:pos + 1] = self._filhos(filhos, i)
        self._mudou(lista=True)

    # ------------------------------------------------------------ sair
    def encerrar(self):
        self._timer.stop()
        for t in self.tarefas.values():
            t.parar()
        limite = time.monotonic() + 8
        for t in self.tarefas.values():
            t.esperar(max(0.1, limite - time.monotonic()))
        for id_ in list(self.tarefas):   # recolhe o andamento; o que baixava volta para a espera
            self._reiniciar.add(id_)
            self._acompanhar(id_)
        gopeed.desligar()
        self.salvar()
        _manter_acordado(False)


def _manter_acordado(ligar: bool):
    """Impede o Windows de suspender enquanto há download (a tela pode apagar)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if ligar else 0x80000000)
