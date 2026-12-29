"""Cuidados que não podem se perder: conferência do que é baixado e permissões mínimas."""

import hashlib
import json

import pytest

from baixador.core import atualizacao, ferramentas, links, nuvens, rede


def versao(url, sha):
    return {"tag_name": "v9.0.0", "assets": [
        {"name": "Zuvo-9.0.0-Instalador.exe", "browser_download_url": url, "digest": sha and "sha256:" + sha}]}


def test_atualizacao_so_abre_instalador_conferido(site, monkeypatch, tmp_path):
    site.arquivos["/i.exe"] = {"dados": b"instalador"}
    monkeypatch.setattr(atualizacao.tempfile, "gettempdir", lambda: str(tmp_path))
    certo = hashlib.sha256(b"instalador").hexdigest()
    for sha, erro in ((certo, None), ("0" * 64, "não confere"), (None, "código de conferência")):
        monkeypatch.setattr(atualizacao, "pedir_json", lambda *a, **k: versao(site.url + "/i.exe", sha))
        v = atualizacao.buscar()
        assert v.mais_nova
        if not erro:
            atualizacao.baixar_instalador(v).unlink()
            continue
        with pytest.raises(OSError, match=erro):
            atualizacao.baixar_instalador(v)
        assert not list(tmp_path.iterdir())


def test_ferramenta_adulterada_nao_e_instalada(site, monkeypatch, tmp_path):
    site.arquivos["/yt-dlp.exe"] = {"dados": b"programa"}
    monkeypatch.setattr(ferramentas, "PASTA", tmp_path)
    for sha in ("0" * 64, hashlib.sha256(b"programa").hexdigest()):
        monkeypatch.setattr(rede, "pedir_json", lambda *a, **k: {"assets": [
            {"name": "yt-dlp.exe", "browser_download_url": site.url + "/yt-dlp.exe", "digest": "sha256:" + sha}]})
        if sha[0] == "0" and sha == "0" * 64:
            with pytest.raises(OSError, match="não confere"):
                ferramentas.baixar("yt-dlp")
            assert not list(tmp_path.iterdir())
        else:
            assert ferramentas.baixar("yt-dlp").read_bytes() == b"programa"


def test_toda_ferramenta_tem_conferencia():
    for origem, _, _, sha in ferramentas.ORIGENS.values():
        assert isinstance(origem, tuple) or len(sha) == 64


def test_contas_pedem_so_leitura(monkeypatch):
    c, criados, conf = nuvens.Contas(), [], {}

    def rclone(*args, timeout=60):
        if args[:2] == ("config", "create"):
            criados.append(args)
            conf[args[2]] = {"type": args[3], "token": '{"access_token": "x"}', "drive_id": "D", "drive_type": "personal",
                             **dict(a.split("=", 1) for a in args[4:])}
        return json.dumps(conf)
    monkeypatch.setattr(c, "_rclone", rclone)
    for tipo in (links.DRIVE, links.ONEDRIVE):
        c.conectar(tipo)
        assert not c.pode_escrever(tipo)
    assert "scope=drive.readonly" in criados[0] and "Write" not in " ".join(criados[1])
    conf["onedrive"].pop("access_scopes")   # conectada numa versão antiga
    c.config(novo=True)
    assert c.pode_escrever(links.ONEDRIVE)
