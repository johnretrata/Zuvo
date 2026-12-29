"""Motor de arquivos: várias conexões, pausa e retomada, limite de velocidade ao vivo."""

import http.client
import json
import mimetypes
import os
import re
import shutil
import socket
import sys
import threading
import urllib.error
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import rede
from .formatos import nome_seguro, tamanho
from .idioma import tr
from .tarefa import ErroDownload, PaginaHtml, Tarefa

PECA_MINIMA = 8 * 1024 * 1024
TENTATIVAS = 5
_REDE = (urllib.error.URLError, http.client.HTTPException, socket.timeout, ConnectionError, TimeoutError)


@dataclass
class Fonte:
    url: str
    cabecalhos: dict = field(default_factory=dict)
    nome: str = ""
    aceita_html: bool = False


class _LinkVenceu(Exception):
    pass


class _Mudou(Exception):
    pass


def explicar(e: Exception) -> str:
    if isinstance(e, urllib.error.HTTPError):
        return {401: tr("Este arquivo pede login (401)."), 403: tr("O site recusou o acesso (403)."),
                404: tr("Arquivo não encontrado (404)."), 410: tr("O arquivo não existe mais (410)."),
                429: tr("Muitos pedidos: o site pediu para esperar (429).")}.get(
                    e.code, tr("O site respondeu com erro {n}.", n=e.code))
    if isinstance(e, (socket.timeout, TimeoutError)):
        return tr("O site demorou demais para responder.")
    if isinstance(e, urllib.error.URLError):
        return tr("Não foi possível conectar: {e}", e=e.reason)
    return tr("A conexão caiu: {e}", e=str(e) or type(e).__name__)


class TarefaHttp(Tarefa):
    """`resolver()` devolve as fontes possíveis em ordem; a primeira que entregar um arquivo é usada.

    É chamado de novo se o endereço vencer no meio (links temporários do OneDrive, por exemplo).
    """

    def __init__(self, resolver, pasta, chave, limitadores=(), conexoes=4, nome="", parte=""):
        super().__init__()
        self.resolver = resolver
        self.pasta = Path(pasta)
        self.chave = chave
        self.limitadores = list(limitadores)
        self.conexoes = max(1, conexoes)
        self.nome = nome
        self.parte = Path(parte) if parte else None
        self._trava = threading.Lock()
        self._conexoes = []

    # ------------------------------------------------------------ início
    def executar(self):
        self.pasta.mkdir(parents=True, exist_ok=True)
        ultimo_baixado, sem_avanco = -1, 0
        while True:
            self.checar()
            fonte, resp, info = self._abrir_fonte()
            try:
                self._baixar(fonte, resp, info)
                return
            except _LinkVenceu as e:
                sem_avanco = 0 if self.baixado > ultimo_baixado else sem_avanco + 1
                ultimo_baixado = self.baixado
                if sem_avanco >= 2:
                    raise ErroDownload(str(e)) from None
            except _Mudou:
                self._descartar()
                sem_avanco += 1
                if sem_avanco >= 3:
                    raise ErroDownload(
                        tr("O arquivo muda no site a cada pedido. Tente com 1 conexão, nas Configurações.")) from None
            finally:
                resp.close()

    def _abrir_fonte(self):
        erro, html = None, False
        for fonte in self.resolver():
            self.checar()
            for tentativa in range(3):
                try:
                    resp = self._pedir(fonte, "bytes=0-")
                    info = self._ler_info(fonte, resp)
                    return fonte, resp, info
                except PaginaHtml:
                    html = True
                    break
                except urllib.error.HTTPError as e:
                    e.close()
                    erro = e
                    if e.code not in (408, 429, 500, 502, 503, 504):
                        break
                except _REDE as e:
                    erro = e
                except ValueError as e:
                    raise ErroDownload(tr("Link inválido: {e}", e=e)) from None
                self.parar_ev.wait(2 ** tentativa)
                self.checar()
        if html:
            raise PaginaHtml
        raise ErroDownload(explicar(erro) if erro else tr("Nenhum endereço para baixar."))

    @staticmethod
    def _pedir(fonte, faixa=None, extra=None):
        h = {**fonte.cabecalhos, **(extra or {})}
        if faixa:
            h["Range"] = faixa
        try:
            return rede.abrir(fonte.url, h)
        except urllib.error.HTTPError as e:
            if e.code == 416 and faixa == "bytes=0-":   # arquivo vazio ou servidor que não aceita faixas
                e.close()
                return rede.abrir(fonte.url, fonte.cabecalhos)
            raise

    def _ler_info(self, fonte, resp):
        h = resp.headers
        tipo = (h.get_content_type() or "").lower()
        disposicao = h.get("Content-Disposition")
        if tipo in ("text/html", "application/xhtml+xml") and not fonte.aceita_html \
                and "attachment" not in (disposicao or "").lower() \
                and not re.search(r"\.x?html?$", urlsplit(fonte.url).path, re.I):
            resp.close()
            raise PaginaHtml
        total, faixas = None, False
        if resp.status == 206 and (m := re.match(r"bytes 0-(\d+)/(\d+)$", h.get("Content-Range", "").strip())):
            total = int(m[2])
            faixas = int(m[1]) == total - 1   # só confia em quem respondeu exatamente o que foi pedido
        elif resp.status != 206 and (h.get("Content-Length") or "").isdigit():
            total = int(h["Content-Length"])
        if h.get("Content-Encoding", "identity").lower() not in ("", "identity"):
            total, faixas = None, False   # tamanho informado é o do arquivo compactado pelo servidor
        nome = fonte.nome or rede.nome_da_resposta(disposicao) or unquote(urlsplit(resp.url).path.rsplit("/", 1)[-1])
        nome = nome_seguro(nome)
        if "." not in nome and (ext := mimetypes.guess_extension(tipo)) and tipo != "application/octet-stream":
            nome += ext
        self.nome = nome
        self.total = total
        return {"total": total, "faixas": faixas, "etag": h.get("ETag", ""), "data": h.get("Last-Modified", "")}

    # ------------------------------------------------------------ arquivo parcial
    @property
    def _arq_estado(self):
        return Path(str(self.parte) + ".json")

    def _descartar(self):
        self.baixado = 0
        for a in (self.parte, self._arq_estado) if self.parte else ():
            a.unlink(missing_ok=True)

    def _ler_estado(self, info):
        """Peças já baixadas, se o arquivo no site ainda for o mesmo."""
        if not (info["faixas"] and self.parte and self.parte.exists()):
            return None
        try:
            est = json.loads(self._arq_estado.read_text(encoding="utf-8"))
            pecas = [[int(a), int(b), int(c)] for a, b, c in est["pecas"]]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if est.get("total") != info["total"] or self.parte.stat().st_size != info["total"]:
            return None
        for campo in ("etag", "data"):
            if est.get(campo) and info[campo]:
                if est[campo] != info[campo]:
                    return None
                break
        pos = 0
        for ini, fim, feito in pecas:   # as peças têm de cobrir o arquivo inteiro, sem buracos
            if ini != pos or not 0 <= feito <= fim - ini:
                return None
            pos = fim
        return pecas if pos == info["total"] else None

    def _gravar_estado(self, info, pecas):
        with self._trava:
            est = {"total": info["total"], "etag": info["etag"], "data": info["data"], "pecas": [list(p) for p in pecas]}
        temp = Path(str(self._arq_estado) + ".tmp")
        temp.write_text(json.dumps(est), encoding="utf-8")
        os.replace(temp, self._arq_estado)

    def _checar_espaco(self, falta):
        livre = shutil.disk_usage(self.pasta).free
        if falta > livre:
            raise ErroDownload(tr("Espaço insuficiente: faltam {t} no disco de destino.", t=tamanho(falta - livre)))

    # ------------------------------------------------------------ download
    def _baixar(self, fonte, resp, info):
        if self.parte is None:
            self.parte = self.pasta / f"{self.nome}.{self.chave}.part"
            self.dados_novos["parte"] = str(self.parte)
        if not info["faixas"] or not info["total"]:
            self._baixar_corrido(resp, info)
            return
        total = info["total"]
        pecas = self._ler_estado(info)
        novo = pecas is None
        if novo:
            self._descartar()
            self._checar_espaco(total)
            passo = total if self.conexoes == 1 else max(PECA_MINIMA, -(-total // 64))
            pecas = [[i, min(i + passo, total), 0] for i in range(0, total, passo)]
            with open(self.parte, "wb") as f:
                f.truncate(total)
            self._gravar_estado(info, pecas)
        else:
            self._checar_espaco(0)
        self.baixado = sum(p[2] for p in pecas)
        fila = [p for p in pecas if p[2] < p[1] - p[0]]
        ctx = {"fila": fila, "ativos": 0, "erro": None, "fim": threading.Event()}
        primeira = resp if novo else None
        if primeira is None:
            resp.close()
        n = min(self.conexoes, len(fila))
        minha = fila.pop(0) if novo else None   # tirada da fila antes das threads: ninguém mais pode pegá-la
        ctx["ativos"] = n
        threads = [threading.Thread(target=self._trabalhar, args=(fonte, info, ctx, *((primeira, minha) if i == 0 else (None, None))), daemon=True)
                   for i in range(n)]
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            for t in threads:
                t.join(1.0 / n)
            self._gravar_estado(info, pecas)
            if self.parar_ev.is_set():
                for c in list(self._conexoes):   # solta quem está esperando dados da rede
                    _derrubar(c)
        self._gravar_estado(info, pecas)
        self.checar()
        if ctx["erro"]:
            raise ctx["erro"]
        if any(p[2] != p[1] - p[0] for p in pecas):
            raise ErroDownload(tr("O download terminou incompleto. Continue para tentar de novo."))
        self._finalizar()

    def _trabalhar(self, fonte, info, ctx, resp, minha):
        """`resp`, se vier, é a resposta inicial (começa no byte 0) e só serve para `minha`, a peça 0."""
        falhas = 0
        with open(self.parte, "r+b", buffering=0) as f:
            while not self.parar_ev.is_set() and not ctx["fim"].is_set():
                with self._trava:
                    if not (minha or ctx["fila"]):
                        ctx["ativos"] -= 1
                        return
                    peca = minha or ctx["fila"].pop(0)
                    minha = None
                antes = peca[2]
                erro, desistir = None, False
                try:
                    if resp is None:
                        resp = self._abrir_peca(fonte, info, peca)
                    self._ler_peca(resp, f, peca, ctx)
                except _Mudou as e:
                    erro, desistir = e, True
                except urllib.error.HTTPError as e:
                    e.close()
                    erro = _LinkVenceu(explicar(e)) if e.code in (401, 403, 404, 410) else e
                    desistir = isinstance(erro, _LinkVenceu)
                except _REDE as e:
                    erro = e
                except OSError as e:
                    erro, desistir = e, True   # disco cheio, pendrive removido...
                finally:
                    if resp is not None:
                        if resp in self._conexoes:
                            self._conexoes.remove(resp)
                        resp.close()
                    resp = None
                completa = peca[2] >= peca[1] - peca[0]
                if completa:
                    falhas = 0
                    continue
                with self._trava:
                    ctx["fila"].insert(0, peca)
                if self.parar_ev.is_set() or ctx["fim"].is_set():
                    break
                falhas = 1 if peca[2] > antes else falhas + 1
                recusou = isinstance(erro, (urllib.error.HTTPError, _LinkVenceu))
                if desistir or falhas >= TENTATIVAS or recusou:
                    with self._trava:
                        # o site pode aceitar menos conexões: se outra ainda trabalha, esta só sai de cena
                        if ctx["ativos"] > 1 and recusou:
                            ctx["ativos"] -= 1
                            return
                        if desistir or falhas >= TENTATIVAS:
                            ctx["erro"] = erro if isinstance(erro, (_LinkVenceu, _Mudou, OSError)) and not isinstance(
                                erro, _REDE) else ErroDownload(explicar(erro) if erro else tr("A conexão caiu várias vezes."))
                            ctx["fim"].set()
                            ctx["ativos"] -= 1
                            return
                self.parar_ev.wait(min(16, 2 ** (falhas - 1)))
        with self._trava:
            ctx["ativos"] -= 1

    def _abrir_peca(self, fonte, info, peca):
        ini = peca[0] + peca[2]
        extra = {}
        if info["etag"] and not info["etag"].startswith("W/"):
            extra["If-Range"] = info["etag"]
        resp = self._pedir(fonte, f"bytes={ini}-{peca[1] - 1}", extra)
        faixa = resp.headers.get("Content-Range", "")
        if resp.status != 206 or not re.match(rf"bytes {ini}-\d+/{info['total']}$", faixa.strip()):
            resp.close()
            raise _Mudou
        return resp

    def _ler_peca(self, resp, f, peca, ctx):
        self._conexoes.append(resp)
        pos, fim = peca[0] + peca[2], peca[1]
        f.seek(pos)
        while pos < fim and not self.parar_ev.is_set() and not ctx["fim"].is_set():
            dados = self._ler(resp, fim - pos)
            if not dados:
                raise ConnectionError(tr("o site encerrou antes do fim"))
            _escrever(f, dados)
            pos += len(dados)
            with self._trava:
                peca[2] += len(dados)
                self.baixado += len(dados)

    def _ler(self, resp, maximo):
        n = min([maximo, 128 * 1024] + [l.bloco() for l in self.limitadores])
        try:
            dados = resp.read1(n)
        except (AttributeError, ValueError, OSError) as e:   # conexão derrubada por nós ao pausar
            if self.parar_ev.is_set():
                return b""
            if isinstance(e, AttributeError):
                raise ConnectionError(tr("conexão encerrada")) from None
            raise
        for l in self.limitadores:
            l.consumir(len(dados), self.parar_ev)
        return dados

    def _baixar_corrido(self, resp, info):
        """Servidor sem retomada: uma conexão, do começo ao fim."""
        self._descartar()
        if info["total"]:
            self._checar_espaco(info["total"])
        self.dados_novos["sem_retomada"] = True
        self._conexoes.append(resp)
        fecha = threading.Event()

        def vigiar():
            while not fecha.wait(0.3):
                if self.parar_ev.is_set():
                    _derrubar(resp)
                    return
        threading.Thread(target=vigiar, daemon=True).start()
        try:
            with open(self.parte, "wb", buffering=0) as f:
                while dados := self._ler(resp, 1 << 30):
                    _escrever(f, dados)
                    self.baixado += len(dados)
                    self.checar()
        except _REDE as e:
            self.checar()
            raise ErroDownload(explicar(e) + " " + tr("Este site não permite continuar de onde parou.")) from None
        finally:
            fecha.set()
        self.checar()
        if info["total"] is not None and self.baixado != info["total"]:
            raise ErroDownload(tr("A conexão caiu antes do fim e este site não permite continuar de onde parou."))
        self.total = self.baixado
        self._finalizar()

    def _finalizar(self):
        self.arquivo = str(mover_sem_sobrescrever(self.parte, self.pasta / self.nome))
        self.nome = os.path.basename(self.arquivo)
        self._arq_estado.unlink(missing_ok=True)


def _escrever(f, dados):
    vista = memoryview(dados)
    while vista:
        vista = vista[f.write(vista):]


def _derrubar(resp):
    try:
        sock = resp.fp.raw._sock
    except (AttributeError, ValueError):
        return
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except (OSError, ValueError):
        pass
    if sys.platform == "win32":   # aqui o shutdown não acorda quem já está esperando dados: só fechar o socket acorda
        try:
            if (fd := sock.detach()) != -1:
                socket.close(fd)
        except OSError:
            pass


_trava_nomes = threading.Lock()


def mover_sem_sobrescrever(origem: Path, destino: Path) -> Path:
    """'video.mp4' já existe? Grava 'video (2).mp4'."""
    with _trava_nomes:
        base, ext, n = destino.stem, destino.suffix, 2
        if base.endswith(".tar"):
            base, ext = base[:-4], ".tar" + ext
        while destino.exists():
            destino = destino.with_name(f"{base} ({n}){ext}")
            n += 1
        shutil.move(str(origem), str(destino))
    return destino


def apagar_parciais(parte: str):
    for a in (parte, parte + ".json", parte + ".json.tmp"):
        try:
            os.unlink(a)
        except OSError:
            pass
