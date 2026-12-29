import hashlib
import os
import threading
import time

import pytest

from baixador.core import motor_http, rede
from baixador.core.formatos import nome_seguro
from baixador.core.limite import Limitador
from baixador.core.motor_http import Fonte, TarefaHttp


@pytest.fixture(autouse=True)
def pecas_pequenas(monkeypatch):
    monkeypatch.setattr(motor_http, "PECA_MINIMA", 256 * 1024)


def rodar(t, ate=20):
    t.iniciar()
    t.esperar(ate)
    assert not t.vivo()
    return t


def tarefa(site, caminho, pasta, **k):
    return TarefaHttp(lambda: [Fonte(site.url + caminho)], pasta, "abc123", **k)


def igual(caminho, dados):
    return hashlib.sha256(open(caminho, "rb").read()).digest() == hashlib.sha256(dados).digest()


DADOS = os.urandom(3 * 1024 * 1024 + 17)


def test_varias_conexoes(site, tmp_path):
    site.arquivos["/a.zip"] = {"dados": DADOS, "cabecalhos": {"ETag": '"x"'}}
    t = rodar(tarefa(site, "/a.zip", tmp_path))
    assert t.resultado == "ok", t.erro
    assert igual(tmp_path / "a.zip", DADOS)
    assert os.listdir(tmp_path) == ["a.zip"]
    assert len(site.pedidos) > 4


def test_pausa_e_retoma_sem_baixar_de_novo(site, tmp_path):
    site.arquivos["/a.zip"] = {"dados": DADOS, "bps": 700_000, "cabecalhos": {"ETag": '"x"'}}
    t = tarefa(site, "/a.zip", tmp_path)
    t.iniciar()
    while t.baixado < 1_000_000:
        time.sleep(0.02)
    t.parar()
    t.esperar(5)
    assert t.resultado == "parado"
    feito = t.baixado
    site.arquivos["/a.zip"]["bps"] = 0
    t2 = tarefa(site, "/a.zip", tmp_path, parte=t.dados_novos["parte"])
    t2.iniciar()
    t2.esperar(10)
    assert t2.resultado == "ok", t2.erro
    assert igual(tmp_path / "a.zip", DADOS)
    faixas = [h.get("Range") for _, h in site.pedidos]
    assert feito >= 1_000_000 and any(f and not f.startswith("bytes=0-") for f in faixas)


def test_arquivo_mudou_no_site_recomeca(site, tmp_path):
    site.arquivos["/a.zip"] = {"dados": DADOS, "bps": 500_000, "cabecalhos": {"ETag": '"x"'}}
    t = tarefa(site, "/a.zip", tmp_path)
    t.iniciar()
    while t.baixado < 500_000:
        time.sleep(0.02)
    t.parar()
    t.esperar(5)
    novos = os.urandom(len(DADOS))
    site.arquivos["/a.zip"] = {"dados": novos, "cabecalhos": {"ETag": '"y"'}}
    t2 = rodar(tarefa(site, "/a.zip", tmp_path, parte=t.dados_novos["parte"]))
    assert t2.resultado == "ok" and igual(tmp_path / "a.zip", novos)


def test_conexao_cai_e_continua(site, tmp_path):
    site.arquivos["/a.bin"] = {"dados": DADOS, "cair_apos": 200 * 1024}
    t = rodar(tarefa(site, "/a.bin", tmp_path, conexoes=2), 60)
    assert t.resultado == "ok", t.erro
    assert igual(tmp_path / "a.bin", DADOS)


def test_site_aceita_uma_conexao_so(site, tmp_path):
    site.arquivos["/a.bin"] = {"dados": DADOS, "max_conexoes": 1, "bps": 4_000_000}
    t = rodar(tarefa(site, "/a.bin", tmp_path), 40)
    assert t.resultado == "ok", t.erro
    assert igual(tmp_path / "a.bin", DADOS)


def test_sem_faixas_e_sem_tamanho(site, tmp_path):
    site.arquivos["/b.bin"] = {"dados": DADOS, "faixas": False}
    site.arquivos["/c.bin"] = {"dados": DADOS, "faixas": False, "sem_tamanho": True}
    for n in ("b", "c"):
        t = rodar(tarefa(site, f"/{n}.bin", tmp_path))
        assert t.resultado == "ok", t.erro
        assert igual(tmp_path / f"{n}.bin", DADOS)


def test_sem_faixas_incompleto_da_erro(site, tmp_path):
    site.arquivos["/b.bin"] = {"dados": DADOS, "faixas": False, "cair_apos": 200 * 1024}
    t = rodar(tarefa(site, "/b.bin", tmp_path))
    assert t.resultado == "erro" and not (tmp_path / "b.bin").exists()


def test_vazio(site, tmp_path):
    site.arquivos["/v.txt"] = {"dados": b""}
    t = rodar(tarefa(site, "/v.txt", tmp_path))
    assert t.resultado == "ok", t.erro
    assert (tmp_path / "v.txt").stat().st_size == 0


def test_nome_repetido_nao_sobrescreve(site, tmp_path):
    (tmp_path / "a.zip").write_text("meu")
    site.arquivos["/a.zip"] = {"dados": b"novo"}
    t = rodar(tarefa(site, "/a.zip", tmp_path))
    assert (tmp_path / "a.zip").read_text() == "meu" and t.nome == "a (2).zip"


def test_nome_malicioso_fica_na_pasta(site, tmp_path):
    destino = tmp_path / "destino"
    site.arquivos["/x"] = {"dados": b"1", "cabecalhos": {"Content-Disposition": 'attachment; filename="../../fora.txt"'}}
    t = rodar(tarefa(site, "/x", destino))
    assert t.resultado == "ok" and os.path.dirname(t.arquivo) == str(destino)
    assert os.listdir(tmp_path) == ["destino"]


def test_pagina_e_404(site, tmp_path):
    site.arquivos["/p"] = {"dados": b"<html>", "cabecalhos": {"Content-Type": "text/html; charset=utf-8"}}
    assert rodar(tarefa(site, "/p", tmp_path)).resultado == "html"
    t = rodar(tarefa(site, "/nada.zip", tmp_path))
    assert t.resultado == "erro" and "404" in t.erro


def test_segunda_fonte(site, tmp_path):
    site.arquivos["/p"] = {"dados": b"<html>", "cabecalhos": {"Content-Type": "text/html"}}
    site.arquivos["/ok.zip"] = {"dados": DADOS}
    t = rodar(TarefaHttp(lambda: [Fonte(site.url + "/p"), Fonte(site.url + "/404"), Fonte(site.url + "/ok.zip")], tmp_path, "k"))
    assert t.resultado == "ok" and igual(tmp_path / "ok.zip", DADOS)


def test_link_vence_no_meio(site, tmp_path):
    """Links temporários: depois de alguns pedidos dá 403, e o motor busca um endereço novo."""
    contas = {"/v1.bin": 0, "/v2.bin": 0}

    def velho(h):
        contas["/v1.bin"] += 1
        return {"status": 403} if contas["/v1.bin"] > 3 else {"dados": DADOS}
    site.arquivos["/v1.bin"] = velho
    site.arquivos["/v2.bin"] = {"dados": DADOS}
    chamadas = []

    def resolver():
        chamadas.append(1)
        return [Fonte(site.url + ("/v1.bin" if len(chamadas) == 1 else "/v2.bin"), nome="final.bin")]
    t = rodar(TarefaHttp(resolver, tmp_path, "k", conexoes=2))
    assert t.resultado == "ok", t.erro
    assert len(chamadas) == 2 and igual(tmp_path / "final.bin", DADOS)


def test_limite_e_troca_ao_vivo(site, tmp_path):
    site.arquivos["/a.bin"] = {"dados": DADOS}
    lim = Limitador(500_000)
    t = tarefa(site, "/a.bin", tmp_path, limitadores=[lim])
    t.iniciar()
    time.sleep(2)
    assert 600_000 < t.baixado < 1_300_000
    lim.bps = 0
    t.esperar(3)
    assert t.resultado == "ok" and igual(tmp_path / "a.bin", DADOS)


def test_pausa_rapida_com_site_travado(site, tmp_path):
    trava = threading.Event()

    def lento(h):
        h.send_response(200)
        h.send_header("Content-Length", "1000")
        h.end_headers()
        h.wfile.write(b"x" * 10)
        h.wfile.flush()
        trava.wait(20)
        return {"status": 500}
    site.arquivos["/l.bin"] = lento
    t = tarefa(site, "/l.bin", tmp_path)
    t.iniciar()
    time.sleep(1)
    ini = time.time()
    t.parar()
    t.esperar(10)
    trava.set()
    assert t.resultado == "parado" and time.time() - ini < 3


def test_login_nao_vai_para_outro_site(site, tmp_path):
    from servidor import Site
    outro = Site()
    outro.arquivos["/f.bin"] = {"dados": b"ok"}
    site.arquivos["/r"] = {"status": 302, "cabecalhos": {"Location": outro.url + "/f.bin"}}
    rodar(TarefaHttp(lambda: [Fonte(site.url + "/r", {"Authorization": "Bearer segredo"})], tmp_path, "k"))
    assert site.pedidos[0][1]["Authorization"] == "Bearer segredo"
    assert outro.pedidos and "Authorization" not in outro.pedidos[0][1]
    outro.fechar()


def test_nomes():
    assert nome_seguro("a/b:c?.txt") == "a_b_c_.txt"
    assert nome_seguro("CON.txt") == "_CON.txt"
    assert nome_seguro("..") == "download"
    assert len(nome_seguro("x" * 400 + ".mp4")) <= 150 and nome_seguro("x" * 400 + ".mp4").endswith(".mp4")
    assert rede.nome_da_resposta("attachment; filename*=UTF-8''a%C3%A7%C3%A3o.zip") == "ação.zip"
    assert rede.nome_da_resposta('attachment; filename="a b.zip"') == "a b.zip"


def test_muitas_conexoes_nunca_trocam_as_pecas(site, tmp_path):
    """A resposta inicial já foi gravada na peça errada quando outra conexão começava antes."""
    site.arquivos["/a.bin"] = {"dados": DADOS}
    for i in range(25):
        t = rodar(tarefa(site, "/a.bin", tmp_path / str(i), conexoes=8))
        assert t.resultado == "ok" and igual(t.arquivo, DADOS), i
