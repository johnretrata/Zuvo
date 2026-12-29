"""Traduções da interface: (português, English, Español).

Ainda vazio: a primeira versão sai só em português. Para ligar outro idioma, preencha TEXTOS com uma linha por
texto de tr("...") e acrescente o idioma em idioma.IDIOMAS_APP.
"""

TEXTOS: list[tuple[str, str, str]] = []

EN = {pt: en for pt, en, _ in TEXTOS}
ES = {pt: es for pt, _, es in TEXTOS}
