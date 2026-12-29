"""Limite de velocidade compartilhado entre várias conexões, com troca ao vivo."""

import threading
import time


class Limitador:
    def __init__(self, bps: float = 0):
        self._trava = threading.Lock()
        self._bps = max(0.0, float(bps))
        self._livre_em = 0.0

    @property
    def bps(self):
        return self._bps

    @bps.setter
    def bps(self, valor):
        valor = max(0.0, float(valor))
        with self._trava:
            if valor != self._bps:
                self._bps = valor
                self._livre_em = 0.0

    def bloco(self, maximo=128 * 1024) -> int:
        """Tamanho de leitura: pequeno quando o limite é baixo, para a velocidade ficar estável."""
        bps = self._bps
        return maximo if bps <= 0 else max(1024, min(maximo, int(bps / 8)))

    def consumir(self, n: int, parar: threading.Event):
        with self._trava:
            if self._bps <= 0:
                return
            agora = time.monotonic()
            taxa = self._bps
            self._livre_em = max(self._livre_em, agora) + n / taxa
            ate = self._livre_em
        while not parar.is_set():
            falta = ate - time.monotonic()
            if falta <= 0 or self._bps != taxa:
                return
            parar.wait(min(falta, 0.25))
