"""Torrents, links magnet e ed2k pelo Gopeed (github.com/GopeedLab/gopeed, GPL-3.0).

O Gopeed é um programa separado e sem modificações: o app abre o servidor dele só neste computador (127.0.0.1,
com senha sorteada a cada abertura) e conversa pela API. Ele não tem limite de velocidade.
"""

import base64
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from . import ferramentas, rede
from .config import pasta_dados
from .formatos import nome_seguro
from .idioma import tr
from .motor_http import mover_sem_sobrescrever
from .tarefa import ErroDownload, FaltaPrograma, Tarefa


class Gopeed:
    def __init__(self):
        self._trava = threading.Lock()
        self._proc = None
        self._url = ""
        self._chave = ""

    def _ligar(self):
        with self._trava:
            if self._proc and self._proc.poll() is None:
                return
            exe = ferramentas.localizar("gopeed")
            if not exe:
                raise FaltaPrograma(tr("Falta o Gopeed para baixar torrents. Clique em “Baixar agora” no aviso no topo da tela."))
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                porta = s.getsockname()[1]
            pasta = pasta_dados() / "gopeed"
            pasta.mkdir(parents=True, exist_ok=True)
            self._chave = secrets.token_urlsafe(24)
            env = {**os.environ, "GOPEED_ADDRESS": "127.0.0.1", "GOPEED_PORT": str(porta), "GOPEED_USERNAME": "app",
                   "GOPEED_PASSWORD": secrets.token_urlsafe(24), "GOPEED_APITOKEN": self._chave,
                   "GOPEED_STORAGEDIR": str(pasta), "GOPEED_DOWNLOADCONFIG": json.dumps({"maxRunning": 50})}
            self._proc = subprocess.Popen([str(exe), "-c", str(pasta / "sem-config.json")], env=env, cwd=pasta,
                                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          **ferramentas.sem_janela())
            self._url = f"http://127.0.0.1:{porta}"
            for _ in range(100):
                if self._proc.poll() is not None:
                    break
                try:
                    self._pedir("GET", "/api/v1/info", timeout=2)
                    return
                except OSError:
                    time.sleep(0.2)
            ferramentas.matar(self._proc)
            self._proc = None
            raise ErroDownload(tr("O Gopeed não abriu. Verifique se o antivírus bloqueou o programa."))

    def _pedir(self, metodo, caminho, dados=None, timeout=30):
        r = rede.pedir_json(self._url + caminho, {"X-Api-Token": self._chave}, dados, timeout, metodo)
        if r.get("code"):
            raise ErroDownload(f"Gopeed: {str(r.get('msg'))[:300]}")
        return r.get("data")

    def pedir(self, metodo, caminho, dados=None):
        self._ligar()
        return self._pedir(metodo, caminho, dados)

    def desligar(self):
        with self._trava:
            if self._proc:
                ferramentas.matar(self._proc)
            self._proc = None


gopeed = Gopeed()


class TarefaTorrent(Tarefa):
    def __init__(self, link, pasta, chave, tarefa_id=""):
        super().__init__()
        self.link, self.pasta, self.id = link, Path(pasta), tarefa_id
        # pasta só deste item: cancelar nunca mexe em arquivos que já estavam no destino
        self.temp = self.pasta / f".{chave}.parcial"

    def _endereco(self) -> str:
        if self.link.lower().startswith(("magnet:", "ed2k:")):
            return self.link
        if self.link.lower().startswith(("http:", "https:")):
            with rede.abrir(self.link) as r:
                dados = r.read(20 * 1024 * 1024)
        else:
            dados = Path(self.link).read_bytes()
        if not dados.startswith(b"d"):
            raise ErroDownload(tr("Este arquivo .torrent não é válido."))
        return "data:application/x-bittorrent;base64," + base64.b64encode(dados).decode()

    def executar(self):
        self.fase = "Procurando fontes"
        self.temp.mkdir(parents=True, exist_ok=True)
        existe = False
        if self.id:
            try:
                gopeed.pedir("PUT", f"/api/v1/tasks/{self.id}/continue")
                existe = True
            except (ErroDownload, OSError):
                gopeed.pedir("GET", "/api/v1/info")   # se o Gopeed nem abre, mostra esse erro
        if not existe:
            self.id = gopeed.pedir("POST", "/api/v1/tasks", {
                "req": {"url": self._endereco()}, "opts": {"path": str(self.temp), "skipAutoCategorize": True}})
            self.dados_novos["gopeed"] = self.id
        falhas = 0
        while True:
            if self.parar_ev.is_set():
                try:
                    gopeed.pedir("PUT", f"/api/v1/tasks/{self.id}/pause")
                except (ErroDownload, OSError):
                    pass
                self.checar()
            try:
                t = gopeed.pedir("GET", f"/api/v1/tasks/{self.id}")
                falhas = 0
            except OSError as e:
                falhas += 1
                if falhas > 10:
                    raise ErroDownload(tr("O Gopeed parou de responder: {e}", e=e)) from None
                self.parar_ev.wait(1)
                continue
            self._ler(t)
            if t["status"] == "done":
                self._terminar()
                return
            if t["status"] == "error":
                detalhe = (t.get("error") or {}).get("detail") or tr("erro desconhecido")
                raise ErroDownload(tr("O torrent falhou: {e}", e=detalhe[:300]))
            self.parar_ev.wait(1)

    def _ler(self, t):
        p = t.get("progress") or {}
        res = (t.get("meta") or {}).get("res") or {}
        self.nome = t.get("name") or res.get("name") or self.nome
        self.baixado = p.get("downloaded") or 0
        self.total = p.get("total") or res.get("size") or None
        self.velocidade = p.get("speed") or 0
        self.fase = "" if self.baixado or self.velocidade else "Procurando fontes"

    def _terminar(self):
        gopeed.pedir("DELETE", f"/api/v1/tasks/{self.id}?force=false")   # sai do Gopeed (para o envio); os arquivos ficam
        movidos = []
        for origem in sorted(self.temp.iterdir()):
            for tentativa in range(10):   # no Windows o Gopeed pode levar um instante para soltar os arquivos
                try:
                    movidos.append(mover_sem_sobrescrever(origem, self.pasta / nome_seguro(origem.name)))
                    break
                except PermissionError:
                    if tentativa == 9:
                        raise ErroDownload(
                            tr("O torrent terminou, mas não deu para mover os arquivos de {pasta}.", pasta=self.temp)) from None
                    time.sleep(0.5)
        if not movidos:
            raise ErroDownload(tr("O torrent terminou, mas nenhum arquivo foi encontrado."))
        shutil.rmtree(self.temp, ignore_errors=True)
        self.arquivo = str(movidos[0] if len(movidos) == 1 else self.pasta)
        self.nome = movidos[0].name if len(movidos) == 1 else self.nome


def esquecer(tarefa_id: str):
    """Tira do Gopeed um torrent que saiu da fila antes de terminar (os parciais são apagados por quem chama)."""
    if re.fullmatch(r"[\w-]+", tarefa_id or ""):
        try:
            gopeed.pedir("DELETE", f"/api/v1/tasks/{tarefa_id}?force=false")
        except (ErroDownload, OSError):
            pass
