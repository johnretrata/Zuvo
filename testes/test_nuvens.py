"""As respostas do Google, da Microsoft e do Dropbox são simuladas: aqui se confere o que o app pede e como lê."""

import base64
import io
import json
from urllib.error import HTTPError

import pytest

from baixador.core import links, nuvens
from baixador.core.tarefa import ErroDownload, Expandir

ID = "1AbCdEfGhIjKlMnOp"


@pytest.fixture
def api(monkeypatch):
    class Api:
        respostas, pedidos, conectadas = {}, [], set()

        def pedir(self, url, cabecalhos=None, dados=None, timeout=30, metodo=None):
            self.pedidos.append((url, cabecalhos or {}, dados))
            for trecho, r in self.respostas.items():
                if trecho in url:
                    r = r.pop(0) if isinstance(r, list) else r
                    if isinstance(r, int):
                        raise HTTPError(url, r, "", {}, io.BytesIO())
                    return r
            raise HTTPError(url, 404, "", {}, io.BytesIO())
    a = Api()
    a.respostas, a.pedidos, a.conectadas = {}, [], set()
    nuvens._onedrive_acesso.guardado = "", 0.0
    monkeypatch.setattr(nuvens.time, "sleep", lambda s: None)
    monkeypatch.setattr(nuvens.rede, "pedir_json", a.pedir)
    monkeypatch.setattr(nuvens.contas, "conectada", lambda t: t in a.conectadas)
    monkeypatch.setattr(nuvens.contas, "cabecalho", lambda t: {"Authorization": "Bearer t"})
    return a


def pegar(tipo, link, dados=None):
    return list(nuvens.fontes(tipo, link, dados or {}))


def test_drive_publico_sem_conta(api):
    f, = pegar(links.DRIVE, f"https://drive.google.com/file/d/{ID}/view?resourcekey=0-ab")
    assert f.url.startswith("https://drive.usercontent.google.com/download?id=" + ID) and "resourcekey=0-ab" in f.url
    assert not f.cabecalhos and not api.pedidos
    f, = pegar(links.DRIVE, f"https://docs.google.com/spreadsheets/d/{ID}/edit")
    assert f.url == f"https://docs.google.com/spreadsheets/d/{ID}/export?format=xlsx"


def test_drive_conta_com_volta_para_publico(api):
    api.conectadas = {links.DRIVE}
    api.respostas = {f"/files/{ID}?": {"name": "a.zip", "mimeType": "application/zip"}}
    conta, publico = pegar(links.DRIVE, f"https://drive.google.com/open?id={ID}")
    assert conta.nome == "a.zip" and "alt=media" in conta.url and conta.cabecalhos["Authorization"]
    assert "Authorization" not in publico.cabecalhos
    api.respostas = {}
    so_publico, = pegar(links.DRIVE, f"https://drive.google.com/open?id={ID}")
    assert "usercontent" in so_publico.url


def test_drive_pasta_com_subpasta_e_paginas(api):
    link = f"https://drive.google.com/drive/folders/{ID}"
    with pytest.raises(ErroDownload, match="conecte a sua conta"):
        pegar(links.DRIVE, link)
    api.conectadas = {links.DRIVE}
    pasta = "application/vnd.google-apps.folder"
    api.respostas = {f"/files/{ID}?": {"name": "Raiz"}, "/files?": [
        {"files": [{"id": "s1" * 6, "name": "Sub/pasta", "mimeType": pasta}, {"id": "a" * 12, "name": "a.txt", "mimeType": "text/plain"}],
         "nextPageToken": "p2"},
        {"files": [{"id": "d" * 12, "name": "Doc", "mimeType": "application/vnd.google-apps.document"},
                   {"id": "x" * 12, "name": "Form", "mimeType": "application/vnd.google-apps.form"}]},
        {"files": [{"id": "b" * 12, "name": "b.txt", "mimeType": "text/plain"}, {"id": ID, "name": "volta", "mimeType": pasta}]}]}
    with pytest.raises(Expandir) as e:
        pegar(links.DRIVE, link)
    sub, a, doc = e.value.filhos
    assert sub["pasta"] and [(f["nome"], f["subpasta"]) for f in (sub, a, doc)] == [("Sub_pasta", "Raiz"), ("a.txt", "Raiz"), ("Doc", "Raiz")]
    b, = nuvens.listar_dentro(sub)   # o atalho que volta para a pasta de cima fica de fora
    assert (b["nome"], b["subpasta"]) == ("b.txt", "Raiz/Sub_pasta")


def test_onedrive_publico(api):
    api.respostas = {"badgerp": {"token": "tk"}, "/driveItem": {"name": "a.mp4", "@content.downloadUrl": "https://x/y"}}
    link = "https://1drv.ms/v/s!AbC"
    f = next(iter(nuvens.fontes(links.ONEDRIVE, link, {})))
    assert f.url == "https://x/y" and f.nome == "a.mp4"
    url, cab, _ = api.pedidos[1]
    codigo = url.split("/shares/u!")[1].split("/")[0]
    assert base64.urlsafe_b64decode(codigo + "=" * (-len(codigo) % 4)).decode() == link
    assert cab["Authorization"] == "Badger tk" and cab["Prefer"] == "autoredeem"


def test_onedrive_privado_pede_conta(api):
    api.respostas = {"badgerp": {"token": "tk"}, "/driveItem": 403}
    with pytest.raises(ErroDownload, match="Conecte a sua conta do OneDrive"):
        pegar(links.ONEDRIVE, "https://1drv.ms/v/s!AbC")


def test_onedrive_pasta_e_arquivo_de_dentro(api):
    api.conectadas = {links.ONEDRIVE}
    api.respostas = {"badgerp": 500, "/driveItem": {"folder": {}, "id": "R", "name": "Fotos", "parentReference": {"driveId": "D"}},
                     "/items/R/children": {"value": [{"id": "S", "name": "2026", "folder": {}}, {"id": "A", "name": "a.jpg", "file": {}}]},
                     "/items/S/children": {"value": [{"id": "B", "name": "b.jpg", "file": {}}]},
                     "/drives/D/items/B": {"name": "b.jpg", "@microsoft.graph.downloadUrl": "https://dl/b"}}
    with pytest.raises(Expandir) as e:
        pegar(links.ONEDRIVE, "https://1drv.ms/f/s!AbC")
    sub, a = e.value.filhos
    b, = nuvens.listar_dentro(sub)
    assert (a["subpasta"], b["subpasta"]) == ("Fotos", "Fotos/2026") and b["dados"]["via"] == "conta"
    f, = pegar(links.ONEDRIVE, b["link"], b["dados"])
    assert f.url == "https://dl/b"


def test_sharepoint_publico(api):
    f, = pegar(links.ONEDRIVE, "https://x-my.sharepoint.com/:v:/g/personal/a/Eabc?e=1")
    assert f.url == "https://x-my.sharepoint.com/:v:/g/personal/a/Eabc?e=1&download=1"


def test_dropbox(api):
    g = nuvens.fontes(links.DROPBOX, "https://www.dropbox.com/scl/fi/abc/A%20b.zip?rlkey=k&dl=0", {})
    assert next(g).url == "https://www.dropbox.com/scl/fi/abc/A%20b.zip?rlkey=k&dl=1"
    with pytest.raises(ErroDownload, match="Dropbox"):
        next(g)
    f, = pegar(links.DROPBOX, "Dropbox: Ação/a.txt", {"conta": True, "caminho": "Ação/a.txt"})
    assert f.cabecalhos["Dropbox-API-Arg"].isascii() and json.loads(f.cabecalhos["Dropbox-API-Arg"]) == {"path": "/Ação/a.txt"}


def test_token_vencendo():
    assert nuvens._vence_logo("2020-01-01T00:00:00.123456789-03:00") and nuvens._vence_logo("2020-01-01T00:00:00Z")
    assert not nuvens._vence_logo("2999-01-01T00:00:00Z") and not nuvens._vence_logo("0001-01-01T00:00:00Z")


def test_onedrive_endereco_da_pagina(api):
    link = ("https://onedrive.live.com/shared?id=%2Fpersonal%2F0123456789abcdef%2FDocuments%2FUtil%2F%40Minha%2DPasta%2FM%C3%BAsicas"
            "&listurl=%2Fpersonal%2F0123456789abcdef%2FDocuments&ithint=folder&e=x&ga=1")
    assert links.classificar(link) == links.ONEDRIVE
    with pytest.raises(ErroDownload, match="Copiar link"):
        pegar(links.ONEDRIVE, link)
    api.conectadas = {links.ONEDRIVE}
    api.respostas = {"/root:/Util/%40Minha-Pasta/M%C3%BAsicas": {
        "folder": {}, "id": "R", "name": "Músicas", "parentReference": {"driveId": "D"}},
        "/items/R/children": {"value": [{"id": "A", "name": "a.mp3", "file": {}}]}}
    with pytest.raises(Expandir) as e:
        pegar(links.ONEDRIVE, link)
    assert api.pedidos[0][0].startswith("https://graph.microsoft.com/v1.0/drives/0123456789abcdef/root:/")
    assert e.value.filhos[0]["subpasta"] == "Músicas"
    api.respostas = {}
    with pytest.raises(ErroDownload, match="outra conta"):
        pegar(links.ONEDRIVE, link)
    assert links.ler_onedrive("https://onedrive.live.com/?id=ABCDEF12345%21678&cid=ABCDEF12345")["caminho"] == "items/ABCDEF12345!678"
    assert links.ler_onedrive("https://onedrive.live.com/?authkey=x&id=ABCDEF12345%21678") is None


def test_dropbox_pasta(api):
    link = "https://www.dropbox.com/scl/fo/abc/xyz?rlkey=k&dl=0"
    with pytest.raises(Expandir) as e:   # sem conta: só a pasta inteira
        pegar(links.DROPBOX, link)
    zip_, = e.value.filhos
    assert zip_["dados"] == {"zip": True, "sem_conta": True}
    assert next(nuvens.fontes(links.DROPBOX, link, zip_["dados"])).url.endswith("rlkey=k&dl=1")
    api.conectadas = {links.DROPBOX}
    api.respostas = {"get_shared_link_metadata": {"name": "Músicas"}, "list_folder/continue": {"entries": [], "has_more": False},
                     "files/list_folder": [
        {"entries": [{".tag": "folder", "name": "Sub"}, {".tag": "file", "name": "a.mp3", "size": 5}], "has_more": True, "cursor": "c"},
        {"entries": [{".tag": "file", "name": "b.mp3", "size": 7}], "has_more": False}]}
    with pytest.raises(Expandir) as e:
        pegar(links.DROPBOX, link)
    sub, a = e.value.filhos
    b, = nuvens.listar_dentro(sub)
    assert (a["subpasta"], b["subpasta"], b["tamanho"]) == ("Músicas", "Músicas/Sub", 7)
    assert [p[2]["path"] for p in api.pedidos if p[0].endswith("list_folder")] == ["", "/Sub"]
    f, = pegar(links.DROPBOX, link, b["dados"])
    assert json.loads(f.cabecalhos["Dropbox-API-Arg"]) == {"url": link, "path": "/Sub/b.mp3"}
    api.respostas = {}
    with pytest.raises(Expandir) as e:   # a conta não conseguiu listar
        pegar(links.DROPBOX, link)
    assert e.value.filhos[0]["dados"] == {"zip": True, "sem_conta": False}


def test_reconhece_pastas():
    for l in (f"https://drive.google.com/drive/folders/{ID}", "https://1drv.ms/f/s!AbC", "https://x-my.sharepoint.com/:f:/g/a/E?e=1",
              "https://onedrive.live.com/shared?id=%2Fpersonal%2F0123456789abcdef%2FDocuments%2FX&ithint=folder",
              "https://www.dropbox.com/scl/fo/a/b?rlkey=k", "https://www.youtube.com/playlist?list=PL1"):
        assert links.e_pasta(l), l
    for l in (f"https://drive.google.com/file/d/{ID}/view", "https://1drv.ms/v/s!AbC", "https://www.dropbox.com/scl/fi/a/b.zip",
              "https://a.com/f/x.zip", "https://youtu.be/abc"):
        assert not links.e_pasta(l), l


def test_nuvem_pede_calma(api):
    api.respostas = {"badgerp": {"token": "tk"}, "/driveItem": [429, 503, {"name": "a.mp4", "@content.downloadUrl": "https://x/y"}]}
    assert next(iter(nuvens.fontes(links.ONEDRIVE, "https://1drv.ms/v/s!AbC", {}))).url == "https://x/y"


def test_onedrive_conectado_sem_drive(monkeypatch):
    """O login do rclone pode gravar só o token: o app descobre o drive e completa."""
    c, feitos = nuvens.Contas(), []
    conf = {"onedrive": {"type": "onedrive", "token": json.dumps({"access_token": "velho", "expiry": "2020-01-01T00:00:00Z"})}}

    def rclone(*args, timeout=60):
        feitos.append(args)
        if args[:2] == ("config", "dump"):
            return json.dumps(conf)
        if args[:2] == ("config", "create"):
            raise ErroDownload("rclone: Failed to query available drives")
        if args[0] == "about":
            assert "--onedrive-drive-id" in args
            conf["onedrive"]["token"] = json.dumps({"access_token": "novo", "expiry": "2999-01-01T00:00:00Z"})
            raise ErroDownload("rclone: drive 0")
        if args[:2] == ("config", "update"):
            conf["onedrive"].update(a.split("=") for a in args[3:5])
        return json.dumps([{"Name": "a", "Path": "a", "IsDir": False, "Size": 1, "ID": "X"}]) if args[0] == "lsjson" else ""
    monkeypatch.setattr(c, "_rclone", rclone)
    pedidos = []
    monkeypatch.setattr(nuvens.rede, "pedir_json", lambda u, cab=None, d=None: pedidos.append(cab) or {"id": "D1", "driveType": "personal"})
    assert c.listar(links.ONEDRIVE, "")[0]["nome"] == "a"   # conta já salva pela metade
    assert conf["onedrive"]["drive_id"] == "D1" and pedidos == [{"Authorization": "Bearer novo"}]
    c.listar(links.ONEDRIVE, "")
    assert len(pedidos) == 1
    del conf["onedrive"]["drive_id"]
    c.conectar(links.ONEDRIVE)
    assert conf["onedrive"]["drive_id"] == "D1"


def test_conta_aparece_logo_depois_de_ligar_o_pc(monkeypatch):
    monkeypatch.setattr(nuvens.time, "monotonic", lambda: 5.0)
    c = nuvens.Contas()
    monkeypatch.setattr(c, "_rclone", lambda *a, **k: '{"gdrive": {"type": "drive", "token": "x"}}')
    assert c.conectada(links.DRIVE)
