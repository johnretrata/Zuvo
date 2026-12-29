"""Vídeos pelo yt-dlp (programa separado, atualizável)."""

import json
import re
import shutil
import subprocess
from pathlib import Path

from . import ferramentas
from .idioma import tr
from .motor_http import mover_sem_sobrescrever
from .tarefa import ErroDownload, Expandir, FaltaPrograma, Tarefa

FORMATOS = {
    "melhor": "Melhor qualidade (MP4)",
    "1080": "Até 1080p (MP4)",
    "720": "Até 720p (MP4)",
    "mp3": "Só o áudio (MP3)",
    "wav": "Só o áudio (WAV)",
}

_PROGRESSO = ("download:APPPROG %(progress.downloaded_bytes)s|%(progress.total_bytes)s|"
              "%(progress.total_bytes_estimate)s|%(progress.speed)s|%(info.format_id)s")


def comando(link, formato, temp, limite_bps=0, playlist=False) -> list[str]:
    caminhos = {n: ferramentas.localizar(n) for n in ("yt-dlp", "ffmpeg", "deno")}
    if not caminhos["yt-dlp"]:
        raise FaltaPrograma(tr("Falta o yt-dlp. Clique em “Baixar agora” no aviso no topo da tela."))
    cmd = [str(caminhos["yt-dlp"]), "--ignore-config", "--encoding", "utf-8", "--no-colors"]
    if caminhos["deno"]:
        cmd += ["--js-runtimes", f"deno:{caminhos['deno']}"]
    if playlist:
        return cmd + ["--flat-playlist", "-J", "--", link]
    if caminhos["ffmpeg"]:
        cmd += ["--ffmpeg-location", str(caminhos["ffmpeg"])]
    elif formato in ("mp3", "wav"):
        raise FaltaPrograma(tr("Falta o ffmpeg para extrair o áudio. Clique em “Baixar agora” no aviso no topo da tela."))
    cmd += ["--no-playlist", "--newline", "--progress", "--windows-filenames", "--no-mtime", "--continue",
            "-P", str(temp), "--print", "before_dl:APPTITULO %(title)s", "--print", "after_move:APPARQUIVO %(filepath)s",
            "--progress-template", _PROGRESSO]
    if limite_bps:
        cmd += ["--limit-rate", str(max(1024, int(limite_bps)))]
    if formato in ("mp3", "wav"):
        cmd += ["-f", "ba/b", "-x", "--audio-format", formato]
        if formato == "mp3":
            cmd += ["--audio-quality", "0"]
    elif caminhos["ffmpeg"]:
        res = "" if formato == "melhor" else f"res:{formato},"
        cmd += ["-S", f"{res}ext:mp4:m4a", "--merge-output-format", "mp4"]
    else:   # sem ffmpeg não dá para juntar vídeo e áudio: pega a versão que já vem pronta
        cmd += ["-f", "b" if formato == "melhor" else f"b[height<={formato}]/b"]
    return cmd + ["-o", "%(title).120B [%(id)s].%(ext)s", "--", link]


def _num(t):
    try:
        return float(t)
    except ValueError:
        return None


def explicar(erros: list[str]) -> str:
    texto = " ".join(erros)
    if "Unsupported URL" in texto:
        return tr("Esta página não tem um arquivo nem um vídeo que o app consiga baixar.")
    if re.search(r"Sign in to confirm|not a bot", texto):
        return tr("O site pediu login para confirmar que não é um robô. Tente de novo mais tarde.")
    if re.search(r"Private video|members-only|login required", texto, re.I):
        return tr("Este vídeo é privado ou exige login.")
    if "Video unavailable" in texto:
        return tr("O vídeo não está disponível.")
    ultimo = erros[-1] if erros else tr("O yt-dlp terminou com erro.")
    return ultimo[:300] + "\n" + tr("Se o erro continuar, atualize o yt-dlp nas Configurações.")


class TarefaVideo(Tarefa):
    def __init__(self, link, pasta, chave, formato="melhor", limite_bps=0, playlist=False):
        super().__init__()
        self.link, self.pasta, self.formato = link, Path(pasta), formato
        self.temp = self.pasta / f".{chave}.parcial"
        self.limite_bps, self.playlist = limite_bps, playlist
        self.proc = None

    def parar(self):
        super().parar()
        if self.proc:
            ferramentas.matar(self.proc)

    def _abrir(self, cmd, **k):
        self.checar()
        self.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf-8",
                                     errors="replace", **k, **ferramentas.sem_janela())
        if self.parar_ev.is_set():   # pausou enquanto o programa abria
            ferramentas.matar(self.proc)
        return self.proc

    def executar(self):
        if self.playlist:
            self._expandir()
        self.fase = "Lendo o link"
        self.temp.mkdir(parents=True, exist_ok=True)
        proc = self._abrir(comando(self.link, self.formato, self.temp, self.limite_bps), stderr=subprocess.STDOUT)
        erros, final = [], ""
        partes, atual = {}, ""   # vídeo e áudio vêm separados: soma os dois
        for linha in proc.stdout:
            linha = linha.strip()
            if linha.startswith("APPTITULO "):
                self.nome = linha[10:]
            elif linha.startswith("APPARQUIVO "):
                final = linha[11:]
            elif linha.startswith("APPPROG "):
                self.fase = ""
                feito, total, estimado, vel, formato = (linha[8:].split("|") + [""] * 5)[:5]
                atual = formato or atual
                partes[atual] = (_num(feito) or 0, _num(total) or _num(estimado))
                self.baixado = int(sum(p[0] for p in partes.values()))
                totais = [p[1] for p in partes.values()]
                self.total = int(sum(totais)) if all(totais) else None
                self.velocidade = _num(vel) or 0
            elif linha.startswith(("[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Fixup")):
                self.fase, self.velocidade = "Finalizando", 0
            elif linha.startswith("ERROR:"):
                erros.append(linha[6:].strip())
        codigo = proc.wait()
        self.checar()
        if codigo != 0 or not final:
            raise ErroDownload(explicar(erros))
        origem = Path(final)
        if self.temp.resolve() not in origem.resolve().parents or not origem.is_file():
            raise ErroDownload(tr("O yt-dlp terminou, mas o arquivo não foi encontrado."))
        nome = origem.name
        if self.formato in ("1080", "720"):
            nome = f"{origem.stem} [{self.formato}p]{origem.suffix}"
        destino = mover_sem_sobrescrever(origem, self.pasta / nome)
        shutil.rmtree(self.temp, ignore_errors=True)
        self.arquivo, self.nome = str(destino), destino.name
        self.baixado = self.total = destino.stat().st_size

    def _expandir(self):
        self.fase = "Lendo a playlist"
        proc = self._abrir(comando(self.link, self.formato, self.temp, playlist=True), stderr=subprocess.PIPE)
        saida, erro = proc.communicate()
        self.checar()
        try:
            dados = json.loads(saida)
        except ValueError:
            raise ErroDownload(explicar([l[6:].strip() for l in erro.splitlines() if l.startswith("ERROR:")])) from None
        filhos = [{"link": e["url"], "nome": e.get("title") or e["url"], "tipo": "video", "subpasta": dados.get("title") or ""}
                  for e in dados.get("entries") or [] if str(e.get("url", "")).startswith("http")]
        if not filhos:
            raise ErroDownload(tr("A playlist está vazia ou é privada."))
        raise Expandir(filhos)


def atualizar_ytdlp() -> str:
    caminho = ferramentas.localizar("yt-dlp")
    if not caminho:
        return tr("O yt-dlp ainda não foi baixado.")
    r = subprocess.run([str(caminho), "-U"], capture_output=True, encoding="utf-8", errors="replace", timeout=300,
                       stdin=subprocess.DEVNULL, **ferramentas.sem_janela())
    linhas = (r.stdout + r.stderr).strip().splitlines()
    return linhas[-1] if linhas else tr("Pronto.")
