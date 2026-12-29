"""Idioma da interface. Todo texto da tela fica em português dentro de tr("..."); as traduções estão em traducoes.py.

Trocar o idioma reabre o app, porque os textos são montados quando as telas abrem.
"""

from .config import config
from .traducoes import EN, ES

IDIOMAS_APP = {"pt": "Português", "en": "English", "es": "Español"}
LOCAIS = {"pt": "pt_BR", "en": "en_US", "es": "es"}   # nomes de mês e botões do Qt
_DICIONARIOS = {"en": EN, "es": ES}

IDIOMA = config.get("idioma", "pt")
if IDIOMA not in IDIOMAS_APP:
    IDIOMA = "pt"


def tr(texto: str, **valores) -> str:
    texto = _DICIONARIOS.get(IDIOMA, {}).get(texto, texto)
    return texto.format(**valores) if valores else texto


def trocar_idioma(novo: str):
    config.set("idioma", novo)
