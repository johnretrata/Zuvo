"""Usa os programas de verdade (yt-dlp, ffmpeg, Gopeed). Pula o que não estiver no PATH."""

import os
import shutil
import subprocess
import time

import pytest

from baixador.core import links
from baixador.core.fila import ERRO, PRONTO, Item
from test_fila import ate, fila  # noqa: F401

precisa = lambda *n: pytest.mark.skipif(not all(map(shutil.which, n)), reason="programa ausente: " + ", ".join(n))


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    p = tmp_path_factory.mktemp("v") / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=4:s=640x360", "-f", "lavfi", "-i", "sine=d=4",
                    "-c:v", "mpeg4", "-b:v", "3M", "-shortest", str(p)], check=True)
    return p.read_bytes()


def pagina(site, video, **k):
    site.arquivos["/v.mp4"] = {"dados": video, "cabecalhos": {"Content-Type": "video/mp4"}, **k}
    site.arquivos["/pagina"] = {"dados": b"<html><head><title>Meu clipe: a/b</title></head><body><video src='/v.mp4'></video></body></html>",
                                "cabecalhos": {"Content-Type": "text/html"}}


@precisa("yt-dlp", "ffmpeg")
def test_pagina_vira_video(fila, site, video, tmp_path):  # noqa: F811
    pagina(site, video)
    i = Item(site.url + "/pagina")
    fila.adicionar([i])
    ate(lambda: i.estado in (PRONTO, ERRO), 40)
    assert i.estado == PRONTO, i.erro
    assert i.tipo == links.VIDEO and i.nome.endswith(".mp4") and "Meu clipe" in i.nome
    assert os.listdir(tmp_path / "d") == [i.nome]


@precisa("yt-dlp", "ffmpeg")
def test_audio_mp3(fila, site, video):  # noqa: F811
    pagina(site, video)
    i = Item(site.url + "/pagina", links.VIDEO, formato="mp3")
    fila.adicionar([i])
    ate(lambda: i.estado in (PRONTO, ERRO), 40)
    assert i.estado == PRONTO and i.arquivo.endswith(".mp3"), i.erro


@precisa("yt-dlp", "ffmpeg")
def test_video_pausa_continua_e_remove(fila, site, video, tmp_path):  # noqa: F811
    pagina(site, video, bps=150_000)
    i = Item(site.url + "/pagina", links.VIDEO)
    fila.adicionar([i])
    ate(lambda: i.baixado > 100_000, 40)
    assert i.total == len(video)
    fila.pausar([i])
    ate(lambda: not fila.tarefas)
    fila.continuar([i])
    ate(lambda: i.baixado > 200_000, 40)
    fila.remover([i])
    ate(lambda: not fila.tarefas)
    assert os.listdir(tmp_path / "d") == []


@precisa("yt-dlp")
def test_pagina_sem_video(fila, site):  # noqa: F811
    site.arquivos["/p"] = {"dados": b"<html><title>x</title>oi</html>", "cabecalhos": {"Content-Type": "text/html"}}
    i = Item(site.url + "/p")
    fila.adicionar([i])
    ate(lambda: i.estado == ERRO, 40)
    assert "não tem um arquivo" in i.erro


@precisa("gopeed")
@pytest.mark.parametrize("pausar", [False, True])
def test_torrent(fila, site, tmp_path, pausar):  # noqa: F811
    lt = pytest.importorskip("libtorrent")
    origem = tmp_path / "seed" / "Pacote"
    origem.mkdir(parents=True)
    conteudo = os.urandom(3_000_000)
    (origem / "um.bin").write_bytes(conteudo)
    (origem / "dois.txt").write_text("olá")
    fs = lt.file_storage()
    lt.add_files(fs, str(origem))
    t = lt.create_torrent(fs)
    lt.set_piece_hashes(t, str(origem.parent))
    dados = lt.bencode(t.generate())
    info = lt.torrent_info(lt.bdecode(dados))
    ses = lt.session({"listen_interfaces": "127.0.0.1:0", "enable_dht": False, "enable_lsd": False,
                      "upload_rate_limit": 600_000 if pausar else 0, "allow_multiple_connections_per_ip": True})
    ses.apply_settings({"allow_multiple_connections_per_ip": True})
    h = ses.add_torrent({"ti": info, "save_path": str(origem.parent)})
    if pausar:
        h.set_upload_limit(600_000)
    ate(lambda: h.status().is_seeding and ses.listen_port(), 15)
    (tmp_path / "d" / "Pacote").mkdir(parents=True)
    (tmp_path / "d" / "Pacote" / "meu.txt").write_text("fica")
    i = Item(f"magnet:?xt=urn:btih:{info.info_hash()}&dn=Pacote&x.pe=127.0.0.1:{ses.listen_port()}", links.TORRENT)
    fila.adicionar([i])
    if pausar:
        ate(lambda: i.baixado > 300_000 or i.estado == ERRO, 40)
        fila.pausar([i])
        ate(lambda: not fila.tarefas)
        antes = i.baixado
        time.sleep(0.5)
        fila.continuar([i])
        ate(lambda: fila.tarefas and i.baixado >= antes, 20)
    ate(lambda: i.estado in (PRONTO, ERRO), 40)
    assert i.estado == PRONTO, i.erro
    assert i.arquivo.endswith("Pacote (2)")
    assert open(os.path.join(i.arquivo, "um.bin"), "rb").read() == conteudo
    assert (tmp_path / "d" / "Pacote" / "meu.txt").read_text() == "fica"
    assert sorted(os.listdir(tmp_path / "d")) == ["Pacote", "Pacote (2)"]
