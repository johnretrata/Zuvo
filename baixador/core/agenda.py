"""Horário permitido para baixar (ex.: 23:00 às 07:00, em certos dias)."""

from datetime import datetime, timedelta


def _minutos(texto) -> int:
    h, m = str(texto).split(":")
    return int(h) * 60 + int(m)


def dentro(agora: datetime, inicio: str, fim: str, dias) -> bool:
    """O dia vale para quando a janela começa: 'sexta, 23:00 às 07:00' inclui a madrugada de sábado."""
    try:
        a, b = _minutos(inicio), _minutos(fim)
    except (ValueError, AttributeError):
        return True   # configuração estragada não pode travar a fila para sempre
    m = agora.hour * 60 + agora.minute
    hoje, ontem = agora.weekday(), (agora.weekday() - 1) % 7
    if a == b:
        return hoje in dias
    if a < b:
        return hoje in dias and a <= m < b
    return (hoje in dias and m >= a) or (ontem in dias and m < b)


def proxima_abertura(agora: datetime, inicio: str, dias) -> datetime | None:
    try:
        minutos = _minutos(inicio)
    except (ValueError, AttributeError):
        return None
    for d in range(8):
        dia = (agora + timedelta(days=d)).replace(hour=minutos // 60, minute=minutos % 60, second=0, microsecond=0)
        if dia > agora and dia.weekday() in dias:
            return dia
    return None
