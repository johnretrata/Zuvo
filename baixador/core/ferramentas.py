r"""Localiza e baixa as ferramentas externas (yt-dlp, ffmpeg, deno, rclone, Gopeed). Nada é instalado no Windows.

Procura na pasta "ferramentas" do app, ao lado do app, na instalação do EditBox (para não baixar de novo) e no PATH.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from .config import pasta_app, pasta_dados
from .idioma import tr
from .rede import abrir, ultima_do_github

EXT = ".exe" if sys.platform == "win32" else ""
PASTA = pasta_dados() / "ferramentas"

_GOPEED = "2.0.0"
_FFMPEG = "9.1"
# nome -> (origem, arquivos a tirar do .zip ou None se já é o programa, tamanho aproximado, sha256 se a versão é fixa)
# Sem sha256, a origem é (repositório oficial, fim do nome do arquivo): baixa a versão mais recente e confere com o sha256
# que o GitHub informa. Nada é usado sem conferir.
ORIGENS = {
    "yt-dlp": (("yt-dlp/yt-dlp", "yt-dlp.exe"), None, "18 MB", ""),
    # mesmo autor do gyan.dev, que entregava só ~40 KB/s
    "ffmpeg": (f"https://github.com/GyanD/codexffmpeg/releases/download/{_FFMPEG}/ffmpeg-{_FFMPEG}-essentials_build.zip",
               ("ffmpeg.exe", "ffprobe.exe"), "120 MB", "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"),
    "deno": (("denoland/deno", "deno-x86_64-pc-windows-msvc.zip"), ("deno.exe",), "45 MB", ""),
    "rclone": (("rclone/rclone", "-windows-amd64.zip"), ("rclone.exe",), "25 MB", ""),
    "gopeed": (f"https://github.com/GopeedLab/gopeed/releases/download/v{_GOPEED}/gopeed-web-v{_GOPEED}-windows-amd64.zip",
               ("gopeed.exe",), "50 MB", "6c0399d34416b67044dbdd03c486efb19b6b93255202c427663f6a08438a3cc5"),
}
PARA_QUE = {"yt-dlp": "vídeos", "ffmpeg": "juntar vídeo e áudio", "deno": "vídeos do YouTube", "rclone": "contas de nuvem",
            "gopeed": "torrents"}


def localizar(nome: str) -> Path | None:
    pastas = [PASTA, pasta_app()]
    if sys.platform == "win32" and nome != "gopeed":
        pastas.append(Path(os.environ.get("LOCALAPPDATA", "")) / "EditBox" / "ferramentas")
    for pasta in pastas:
        if (pasta / (nome + EXT)).is_file():
            return pasta / (nome + EXT)
    achado = shutil.which(nome)
    return Path(achado) if achado else None


def _baixar(url: str, destino: Path, progresso=None):
    with abrir(url, timeout=60) as resp, open(destino, "wb") as saida:
        total = int(resp.headers.get("Content-Length") or 0)
        feito = 0
        while bloco := resp.read(256 * 1024):
            saida.write(bloco)
            feito += len(bloco)
            if progresso:
                progresso(int(feito * 100 / total) if total else 0, feito, total)
    if total and feito != total:
        raise OSError(tr("o download terminou incompleto"))


def conferir(arquivo: Path, sha: str, nome: str):
    with open(arquivo, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise OSError(tr("o arquivo do {nome} não confere com o original; nada foi instalado", nome=nome))


def baixar(nome: str, progresso=None) -> Path:
    url, membros, _, sha = ORIGENS[nome]
    PASTA.mkdir(parents=True, exist_ok=True)
    final = PASTA / f"{nome}.exe"
    with tempfile.TemporaryDirectory(dir=PASTA) as tmp:
        pacote = Path(tmp) / "pacote"
        if not sha:
            url, sha = ultima_do_github(*url)
        _baixar(url, pacote, progresso)
        conferir(pacote, sha, nome)
        if membros is None:
            os.replace(pacote, final)
            return final
        achados = set()
        with zipfile.ZipFile(pacote) as z:
            for membro in z.namelist():
                curto = membro.rsplit("/", 1)[-1]
                if curto in membros and curto not in achados:
                    with z.open(membro) as origem, open(Path(tmp) / curto, "wb") as saida:
                        shutil.copyfileobj(origem, saida)
                    achados.add(curto)
        if achados != set(membros):
            raise OSError(tr("o pacote do {nome} veio sem os arquivos esperados", nome=nome))
        for curto in achados:
            os.replace(Path(tmp) / curto, PASTA / curto)
    return final


def sem_janela() -> dict:
    """Opções do subprocess para não abrir janela preta no Windows e permitir encerrar os processos filhos."""
    if sys.platform == "win32":
        return {"creationflags": 0x08000000}   # CREATE_NO_WINDOW
    return {"start_new_session": True}


def matar(proc: subprocess.Popen):
    """Encerra o programa e os filhos dele (o yt-dlp abre o ffmpeg, por exemplo)."""
    if proc.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, **sem_janela())
        else:
            os.killpg(proc.pid, 9)
    except OSError:
        proc.kill()
