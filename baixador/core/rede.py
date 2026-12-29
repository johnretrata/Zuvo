"""Pedidos HTTP usados por todo o app."""

import base64
import json
import re
import urllib.error
import urllib.request
from email.message import Message
from urllib.parse import quote, unquote, urlsplit, urlunsplit

from .. import APP_NOME, APP_VERSAO
from .idioma import tr

AGENTE = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) {APP_NOME}/{APP_VERSAO}"
_SENSIVEIS = ("authorization", "cookie", "dropbox-api-arg", "x-goog-drive-resource-keys")


class _Redireciona(urllib.request.HTTPRedirectHandler):
    """Só segue http(s) e não entrega o login de um site para outro."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).scheme.lower() not in ("http", "https"):
            raise urllib.error.HTTPError(newurl, code, "Redirecionamento não permitido", headers, fp)
        novo = super().redirect_request(req, fp, code, msg, headers, newurl)
        if novo is not None:
            a, b = urlsplit(req.full_url), urlsplit(newurl)
            if (a.scheme, a.netloc.lower()) != (b.scheme, b.netloc.lower()):
                for nome in list(novo.headers):
                    if nome.lower() in _SENSIVEIS:
                        del novo.headers[nome]
        return novo


_abridor = urllib.request.build_opener(_Redireciona)
_abridor_local = urllib.request.build_opener(_Redireciona, urllib.request.ProxyHandler({}))   # o Gopeed roda neste PC


def preparar(url: str) -> tuple[str, dict]:
    """Corrige espaços e acentos do endereço e tira usuário:senha para o cabeçalho."""
    p = urlsplit(url.strip())
    if p.scheme.lower() not in ("http", "https") or not p.hostname:
        raise ValueError(tr("endereço inválido"))
    host = p.hostname if ":" not in p.hostname else f"[{p.hostname}]"
    if not host.isascii():
        host = host.encode("idna").decode()
    if p.port:
        host += f":{p.port}"
    extra = {}
    if p.username:
        par = f"{unquote(p.username)}:{unquote(p.password or '')}".encode()
        extra["Authorization"] = "Basic " + base64.b64encode(par).decode()
    seguro = "%/:=&?~+!$,;'@()*[]"
    return urlunsplit((p.scheme.lower(), host, quote(p.path or "/", safe=seguro), quote(p.query, safe=seguro), "")), extra


def abrir(url: str, cabecalhos=None, dados=None, timeout=30, metodo=None):
    url, extra = preparar(url)
    h = {"User-Agent": AGENTE, "Accept": "*/*", "Accept-Encoding": "identity", **extra, **(cabecalhos or {})}
    abridor = _abridor_local if urlsplit(url).hostname == "127.0.0.1" else _abridor
    return abridor.open(urllib.request.Request(url, data=dados, headers=h, method=metodo), timeout=timeout)


def pedir_json(url: str, cabecalhos=None, dados=None, timeout=30, metodo=None):
    h = dict(cabecalhos or {})
    if isinstance(dados, (dict, list)):
        dados = json.dumps(dados).encode()
        h.setdefault("Content-Type", "application/json")
    with abrir(url, h, dados, timeout, metodo) as r:
        corpo = r.read()
    return json.loads(corpo) if corpo.strip() else {}


def ultima_do_github(repo: str, fim: str) -> tuple[str, str]:
    """(endereço, sha256) do arquivo da Release mais recente cujo nome termina em `fim`. O sha256 é calculado pelo GitHub."""
    for a in pedir_json(f"https://api.github.com/repos/{repo}/releases/latest").get("assets", []):
        if a.get("name", "").endswith(fim):
            return a["browser_download_url"], sha_do_github(a)
    raise OSError(tr("a versão mais recente de {repo} não tem o arquivo esperado", repo=repo))


def sha_do_github(arquivo: dict) -> str:
    tipo, _, valor = (arquivo.get("digest") or "").partition(":")
    if tipo != "sha256" or not re.fullmatch(r"[0-9a-f]{64}", valor):
        raise OSError(tr("o GitHub não informou o código de conferência do arquivo; nada foi baixado"))
    return valor


def nome_da_resposta(cabecalho: str | None) -> str:
    """Nome que veio no Content-Disposition (aceita filename*=UTF-8'' e filename=)."""
    if not cabecalho:
        return ""
    if m := re.search(r"filename\*\s*=\s*([\w-]*)'[^']*'([^;]+)", cabecalho, re.I):
        try:
            return unquote(m[2].strip().strip('"'), encoding=m[1] or "utf-8")
        except LookupError:
            return unquote(m[2].strip().strip('"'))
    msg = Message()
    msg["Content-Disposition"] = cabecalho
    nome = msg.get_filename() or ""
    try:   # muitos servidores mandam UTF-8 direto; o Python lê como latin-1
        nome = nome.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        pass
    return unquote(nome) if re.search(r"%[0-9A-Fa-f]{2}", nome) else nome
