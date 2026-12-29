r"""Configurações e onde ficam os arquivos do app (mesma regra do EditBox).

  - PORTÁTIL (pelo INICIAR.bat, ou o .exe com "portatil.txt" ao lado): tudo na pasta do app.
  - INSTALADO: configurações em %LOCALAPPDATA%\<app> e downloads em Downloads\<app>.
"""

import json
import os
import sys
import threading
from pathlib import Path

from .. import APP_NOME


def pasta_app() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def modo_portatil() -> bool:
    if not getattr(sys, "frozen", False):
        return True
    return (pasta_app() / "portatil.txt").exists()


def pasta_dados() -> Path:
    if os.environ.get("BAIXADOR_DADOS"):   # usado pelos testes
        pasta = Path(os.environ["BAIXADOR_DADOS"])
    elif modo_portatil():
        return pasta_app()
    else:
        pasta = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NOME
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def pasta_saida_padrao() -> Path:
    return pasta_app() / "Downloads" if modo_portatil() else Path.home() / "Downloads" / APP_NOME


ARQUIVO = pasta_dados() / "config.json"

PADROES = {
    "pasta_saida": str(pasta_saida_padrao()),
    "abrir_pasta_ao_terminar": False,
    "avisar_ao_terminar": True,
    "simultaneos": 3,
    "conexoes": 4,
    "limite_global": 0,            # KB/s, 0 = sem limite
    "area_transferencia": "perguntar",   # perguntar, adicionar, desligado
    "continuar_ao_abrir": True,
    "agenda_ligada": False,
    "agenda_inicio": "23:00",
    "agenda_fim": "07:00",
    "agenda_dias": [0, 1, 2, 3, 4, 5, 6],   # segunda = 0
    "formato_video": "melhor",
    "fechar_acao": "perguntar",
    "buscar_atualizacoes": True,
}


class Config:
    def __init__(self, arquivo=ARQUIVO):
        self._arquivo = arquivo
        self._trava = threading.Lock()
        self._dados = dict(PADROES)
        try:
            lido = json.loads(arquivo.read_text(encoding="utf-8"))
            if isinstance(lido, dict):
                self._dados.update(lido)
        except (OSError, ValueError):
            pass

    def get(self, chave, padrao=None):
        return self._dados.get(chave, PADROES.get(chave, padrao))

    def set(self, chave, valor):
        with self._trava:
            self._dados[chave] = valor
            temp = self._arquivo.with_suffix(".tmp")
            try:   # grava num arquivo ao lado e troca: uma queda de luz não estraga as configurações
                temp.write_text(json.dumps(self._dados, indent=2, ensure_ascii=False), encoding="utf-8")
                os.replace(temp, self._arquivo)
            except OSError:
                pass


config = Config()
