"""Servidor local para os testes: faixas, quedas, nomes, páginas e links que vencem."""

import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Site:
    def __init__(self):
        self.arquivos = {}     # caminho -> dict(dados, faixas, cabecalhos, status, cair_apos, bps, max_conexoes)
        self.pedidos = []
        self.ativos = {}
        self.trava = threading.Lock()
        site = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                caminho = self.path.split("?")[0]
                a = site.arquivos.get(caminho)
                with site.trava:
                    site.pedidos.append((caminho, dict(self.headers)))
                    site.ativos[caminho] = site.ativos.get(caminho, 0) + 1
                    ativos = site.ativos[caminho]
                try:
                    if a is None:
                        return self._vazio(404)
                    if callable(a):
                        a = a(self)
                    if a.get("status", 200) != 200:
                        return self._vazio(a["status"], a.get("cabecalhos"))
                    if ativos > a.get("max_conexoes", 999):
                        return self._vazio(503)
                    self._mandar(a)
                except (ConnectionError, BrokenPipeError):
                    self.close_connection = True
                finally:
                    with site.trava:
                        site.ativos[caminho] -= 1

            def _vazio(self, status, cab=None):
                self.send_response(status)
                for k, v in (cab or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _mandar(self, a):
                dados, ini, fim = a["dados"], 0, len(a["dados"])
                m = re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
                if m and a.get("faixas", True):
                    ini, fim = int(m[1]), min(int(m[2] or fim - 1) + 1, fim)
                    if ini >= len(dados):
                        return self._vazio(416)
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {ini}-{fim - 1}/{len(dados)}")
                else:
                    self.send_response(200)
                if not a.get("sem_tamanho"):
                    self.send_header("Content-Length", str(fim - ini))
                else:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                for k, v in a.get("cabecalhos", {}).items():
                    self.send_header(k, v)
                self.end_headers()
                bloco, enviados = 32 * 1024, 0
                while ini < fim:
                    if a.get("cair_apos") and enviados >= a["cair_apos"]:
                        self.close_connection = True
                        self.connection.close()
                        return
                    self.wfile.write(dados[ini:min(ini + bloco, fim)])
                    ini += bloco
                    enviados += bloco
                    if a.get("bps"):
                        time.sleep(bloco / a["bps"])

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def fechar(self):
        self.http.shutdown()
        self.http.server_close()
