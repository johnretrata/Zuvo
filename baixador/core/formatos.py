"""Textos de tamanho, velocidade e tempo, e limpeza de nomes de arquivo."""

import re

from .idioma import IDIOMA, tr


_DECIMAL = "." if IDIOMA == "en" else ","


def tamanho(n) -> str:
    if n is None:
        return ""
    n = float(n)
    for un in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {un}" if un == "B" else f"{n:.1f} {un}".replace(".", _DECIMAL)
        n /= 1024
    return f"{n:.1f} TB".replace(".", _DECIMAL)


def texto_tamanho(feito, total) -> str:
    return tr("{a} de {b}", a=tamanho(feito), b=tamanho(total)) if total else tamanho(feito)


def velocidade(bps) -> str:
    return tamanho(bps) + "/s" if bps and bps >= 1 else ""


def tempo(segundos) -> str:
    s = int(segundos)
    if s >= 86400:
        return f"{s // 86400}d {s % 86400 // 3600}h"
    if s >= 3600:
        return f"{s // 3600}h {s % 3600 // 60:02d}min"
    if s >= 60:
        return f"{s // 60}min {s % 60:02d}s"
    return f"{s}s"


_RESERVADOS = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def nome_seguro(nome: str, padrao="download") -> str:
    """Nome válido no Windows e que nunca sai da pasta de destino."""
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "_", nome or "").strip().rstrip(". ")
    if not nome.strip("._ "):
        nome = padrao
    if nome.split(".")[0].strip().lower() in _RESERVADOS:
        nome = "_" + nome
    if len(nome) > 150:
        base, ponto, ext = nome.rpartition(".")
        nome = base[:149 - len(ext)] + ponto + ext if ponto and len(ext) <= 10 else nome[:150]
    return nome
