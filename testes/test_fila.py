import os
import time
from datetime import datetime

import pytest
from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QApplication

from baixador.core import agenda, links, motor_http
from baixador.core.banco import Banco
from baixador.core.config import PADROES, config
from baixador.core.fila import ALTA, BAIXA, ERRO, ESPERA, PAUSADO, PRONTO, Fila, Item

DADOS = os.urandom(2 * 1024 * 1024)


@pytest.fixture
def fila(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(motor_http, "PECA_MINIMA", 256 * 1024)
    config._dados = dict(PADROES, pasta_saida=str(tmp_path / "d"))
    f = Fila(Banco(tmp_path / "t.db"))
    f._timer.setInterval(30)
    yield f
    f.encerrar()


def ate(cond, segundos=15):
    fim = time.time() + segundos
    while time.time() < fim:
        QCoreApplication.processEvents()
        if cond():
            return
        time.sleep(0.01)
    raise AssertionError("tempo esgotado")


def test_prioridade_e_simultaneos(fila, site):
    config._dados["simultaneos"] = 1
    for n in "abc":
        site.arquivos[f"/{n}.bin"] = {"dados": b"x" * 1000}
    fila.no_horario = lambda: False
    itens = [Item(site.url + "/a.bin", prioridade=BAIXA), Item(site.url + "/b.bin"), Item(site.url + "/c.bin", prioridade=ALTA)]
    fila.adicionar(itens)
    assert not site.pedidos
    del fila.no_horario
    ordem = []
    fila.terminou.connect(lambda i: ordem.append(i.nome))
    fim = []
    fila.esvaziou.connect(fim.append)
    ate(lambda: fim)
    assert ordem == ["c.bin", "b.bin", "a.bin"] and len(fim) == 1 and len(fim[0]) == 3
    assert [h["nome"] for h in fila.banco.historico()] == ["a.bin", "b.bin", "c.bin"]


def test_pausar_continuar_e_reabrir(fila, site, tmp_path):
    site.arquivos["/a.bin"] = {"dados": DADOS, "bps": 400_000, "cabecalhos": {"ETag": '"1"'}}
    i = Item(site.url + "/a.bin")
    fila.adicionar([i])
    ate(lambda: i.baixado > 400_000)
    fila.pausar([i])
    ate(lambda: not fila.tarefas)
    assert i.estado == PAUSADO and i.parte and i.velocidade == 0
    fila.salvar()
    outra = Fila(Banco(tmp_path / "t.db"))
    outra._timer.setInterval(30)
    j = outra.itens[0]
    assert j.estado == PAUSADO and j.parte == i.parte
    site.arquivos["/a.bin"]["bps"] = 0
    outra.continuar([j])
    ate(lambda: j.estado == PRONTO)
    assert open(j.arquivo, "rb").read() == DADOS
    outra.encerrar()


def test_remover_baixando_apaga_so_o_parcial(fila, site, tmp_path):
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "meu.txt").write_text("fica")
    site.arquivos["/a.bin"] = {"dados": DADOS, "bps": 300_000}
    i = Item(site.url + "/a.bin")
    fila.adicionar([i])
    ate(lambda: i.baixado > 100_000)
    fila.remover([i])
    ate(lambda: not fila.tarefas)
    assert os.listdir(tmp_path / "d") == ["meu.txt"] and not fila.itens


def test_remover_pronto_mantem_arquivo(fila, site):
    site.arquivos["/a.bin"] = {"dados": b"x"}
    i = Item(site.url + "/a.bin")
    fila.adicionar([i])
    ate(lambda: i.estado == PRONTO)
    fila.remover([i])
    assert os.path.exists(i.arquivo)


def test_agendado_e_baixar_agora(fila, site):
    site.arquivos["/a.bin"] = {"dados": b"x"}
    i = Item(site.url + "/a.bin", quando=time.time() + 3600)
    fila.adicionar([i])
    fila.passo()
    assert i.estado == ESPERA and not fila.tarefas
    fila.continuar([i], ja=True)
    ate(lambda: i.estado == PRONTO)


def test_fim_do_horario_pausa_e_volta(fila, site):
    site.arquivos["/a.bin"] = {"dados": DADOS, "bps": 300_000, "cabecalhos": {"ETag": '"1"'}}
    aberto = [True]
    fila.no_horario = lambda: aberto[0]
    i = Item(site.url + "/a.bin")
    fila.adicionar([i])
    ate(lambda: i.baixado > 100_000)
    aberto[0] = False
    ate(lambda: i.estado == ESPERA and not fila.tarefas)
    site.arquivos["/a.bin"]["bps"] = 0
    aberto[0] = True
    ate(lambda: i.estado == PRONTO)
    assert open(i.arquivo, "rb").read() == DADOS


def test_erro_vai_para_historico(fila, site):
    i = Item(site.url + "/nada.bin")
    fila.adicionar([i])
    ate(lambda: i.estado == ERRO)
    assert "404" in i.erro and fila.banco.historico()[0]["resultado"] == "erro"


def test_limite_global_vale_para_a_soma(fila, site):
    config._dados.update(limite_global=400, simultaneos=3)
    fila.aplicar_limites()
    itens = []
    for n in "abc":
        site.arquivos[f"/{n}.bin"] = {"dados": DADOS}
        itens.append(Item(site.url + f"/{n}.bin"))
    fila.adicionar(itens)
    ate(lambda: sum(i.baixado for i in itens) > 100_000)
    ini, t0 = sum(t.baixado for t in fila.tarefas.values()), time.time()
    ate(lambda: time.time() - t0 > 3)
    taxa = (sum(t.baixado for t in fila.tarefas.values()) - ini) / (time.time() - t0) / 1024
    assert 300 < taxa < 480, taxa


def test_limite_por_item(fila, site):
    site.arquivos["/a.bin"] = {"dados": DADOS}
    i = Item(site.url + "/a.bin", limite=200)
    fila.adicionar([i])
    ate(lambda: i.baixado > 100_000)
    ini, t0 = fila.tarefas[i.id].baixado, time.time()
    ate(lambda: time.time() - t0 > 2)
    assert 140 < (fila.tarefas[i.id].baixado - ini) / (time.time() - t0) / 1024 < 260
    fila.definir([i], limite=0)
    ate(lambda: i.estado == PRONTO, 3)


def test_agenda():
    d = lambda dia, h, m=0: datetime(2026, 12, dia, h, m)   # 28/12/2026 é segunda
    noite = ("23:00", "07:00", [0])
    assert agenda.dentro(d(28, 23), *noite) and agenda.dentro(d(29, 6, 59), *noite)
    assert not agenda.dentro(d(29, 7), *noite) and not agenda.dentro(d(28, 6), *noite) and not agenda.dentro(d(29, 23), *noite)
    assert agenda.dentro(d(28, 9), "08:00", "12:00", [0]) and not agenda.dentro(d(28, 12), "08:00", "12:00", [0])
    assert agenda.proxima_abertura(d(28, 23, 30), "23:00", [0]) == datetime(2027, 1, 4, 23)


def test_links():
    c = links.classificar
    assert c("https://www.youtube.com/watch?v=abc") == links.VIDEO
    assert c("https://drive.google.com/file/d/1AbCdEfGhIjKlMn/view?usp=sharing") == links.DRIVE
    assert c("https://1drv.ms/u/s!abc") == links.ONEDRIVE and c("https://x-my.sharepoint.com/:v:/g/a") == links.ONEDRIVE
    assert c("https://www.dropbox.com/scl/fi/abc/a.zip?rlkey=1&dl=0") == links.DROPBOX
    assert c("magnet:?xt=urn:btih:abc") == links.TORRENT and c("https://a.org/x.torrent") == links.TORRENT
    assert c("https://notyoutube.com/a.zip") == links.DIRETO and c("https://fox.com/v") == links.DIRETO
    assert links.extrair("veja https://a.com/x_(1).zip, e (https://b.com/y.zip) ttps://c.com/z.zip") == [
        "https://a.com/x_(1).zip", "https://b.com/y.zip", "https://c.com/z.zip"]
    assert not links.reconhecido("https://g1.globo.com/noticia") and links.reconhecido("https://a.com/x.zip")
    assert links.ler_drive("https://drive.google.com/drive/folders/1AbCdEfGhIjKl?resourcekey=0-x")["pasta"]


def test_pasta_espera_a_escolha(fila, site, tmp_path, monkeypatch):
    from baixador.core import nuvens
    from baixador.core.fila import ESCOLHER
    from baixador.core.motor_http import Fonte
    from baixador.core.tarefa import Expandir
    site.arquivos["/b.txt"] = {"dados": b"oi"}

    def fontes(tipo, link, dados):
        if not dados:
            raise Expandir([{"link": link, "nome": f"{n}.txt", "tipo": tipo, "subpasta": "Raiz/Sub", "tamanho": 2,
                             "dados": {"item": n}} for n in "ab"])
        return [Fonte(site.url + f"/{dados['item']}.txt")]
    monkeypatch.setattr(nuvens, "fontes", fontes)
    fila.no_horario = lambda: False   # a lista é lida mesmo fora do horário
    pedidos = []
    fila.escolher.connect(pedidos.append)
    fila.adicionar([Item("https://1drv.ms/f/s!A", links.ONEDRIVE)])
    ate(lambda: pedidos)
    i, = fila.itens
    assert i.estado == ESCOLHER and i.nome == "Raiz" and not site.pedidos
    assert Item.de_dict(fila.banco.ler_fila()[0]).dados["filhos"] == i.dados["filhos"]   # sobrevive a fechar o app
    fila.continuar([i])
    fila.pausar([i])
    assert i.estado == ESCOLHER
    fila.baixar_escolhidos(i, i.dados["filhos"][1:])
    b, = fila.itens
    assert b.estado == ESPERA and b.total == 2
    del fila.no_horario
    ate(lambda: b.estado == PRONTO)
    assert (tmp_path / "d" / "Raiz" / "Sub" / "b.txt").read_bytes() == b"oi"


def test_pasta_marcada_inteira(fila, site, tmp_path, monkeypatch):
    from baixador.core import nuvens
    from baixador.core.motor_http import Fonte
    from baixador.core.tarefa import Expandir

    def pasta(nome, em):
        return {"link": "L", "nome": nome, "tipo": links.ONEDRIVE, "subpasta": em, "pasta": True, "tamanho": 9,
                "dados": {"abrir": {"item": nome}, "caminho": f"{em}/{nome}"}}

    def arquivo(nome, em):
        site.arquivos[f"/{nome}"] = {"dados": nome.encode()}
        return {"link": "L", "nome": nome, "tipo": links.ONEDRIVE, "subpasta": em, "tamanho": 5, "dados": {"item": nome}}
    dentro = {"A": [pasta("B", "R/A"), pasta("Vazia", "R/A"), arquivo("1.txt", "R/A")], "B": [arquivo("2.txt", "R/A/B")], "Vazia": []}

    def fontes(tipo, link, dados):
        if "abrir" in dados:
            raise Expandir(dentro[dados["abrir"]["item"]])
        return [Fonte(site.url + "/" + dados["item"])]
    monkeypatch.setattr(nuvens, "fontes", fontes)
    i = Item("https://1drv.ms/f/s!A", links.ONEDRIVE, "R", estado="escolher")
    fila.adicionar([i])
    perguntas = []
    fila.escolher.connect(perguntas.append)
    fila.baixar_escolhidos(i, [pasta("A", "R")])
    ate(lambda: len(fila.itens) == 2 and all(x.estado == PRONTO for x in fila.itens))
    assert not perguntas and (tmp_path / "d/R/A/1.txt").exists() and (tmp_path / "d/R/A/B/2.txt").exists()
