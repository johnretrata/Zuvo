"""Idioma da interface. Todo texto da tela fica em português dentro de tr("...")."""

from .config import config
from .traducoes import EN, ES

IDIOMAS_APP = {"pt": "Português"}   # quando as traduções existirem: "en": "English", "es": "Español"
_DICIONARIOS = {"en": EN, "es": ES}

IDIOMA = config.get("idioma", "pt")
if IDIOMA not in IDIOMAS_APP:
    IDIOMA = "pt"


def tr(texto: str, **valores) -> str:
    texto = _DICIONARIOS.get(IDIOMA, {}).get(texto, texto)
    return texto.format(**valores) if valores else texto
