"""Reconhece links e decide qual motor baixa cada um. Sem interface."""

import re
from urllib.parse import parse_qs, quote, unquote, urlsplit

DIRETO, VIDEO, DRIVE, ONEDRIVE, DROPBOX, TORRENT = "direto", "video", "drive", "onedrive", "dropbox", "torrent"

NOMES = {DIRETO: "Arquivo", VIDEO: "Vídeo", DRIVE: "Google Drive", ONEDRIVE: "OneDrive", DROPBOX: "Dropbox",
         TORRENT: "Torrent"}

_VIDEO = ("youtube.com", "youtu.be", "youtube-nocookie.com", "instagram.com", "tiktok.com", "vimeo.com",
          "facebook.com", "fb.watch", "twitter.com", "x.com", "twitch.tv", "dailymotion.com", "soundcloud.com",
          "reddit.com", "bilibili.com", "kwai.com", "pinterest.com", "bandcamp.com", "globoplay.globo.com")

_EXT = set("""zip rar 7z tar gz bz2 xz zst tgz iso img dmg exe msi msix apk deb rpm appimage jar bin
pdf epub mobi doc docx xls xlsx ppt pptx odt csv txt json xml srt
mp4 mkv avi mov wmv webm m4v mpg mpeg mxf braw r3d mp3 wav flac m4a aac ogg opus aif aiff wma
jpg jpeg png gif webp tif tiff psd ai eps svg raw cr2 cr3 nef arw dng heic ttf otf woff2
prproj aep mogrt drp cube safetensors gguf blend fbx obj stl torrent""".split())

_URL = re.compile(r"(?:https?://|magnet:\?|ed2k://)[^\s<>\"'`]+", re.I)


def _dominio(host: str, *nomes) -> bool:
    return any(host == n or host.endswith("." + n) for n in nomes)


def _host(link: str) -> str:
    try:
        return (urlsplit(link).hostname or "").lower()
    except ValueError:
        return ""


def extensao(link: str) -> str:
    try:
        ultimo = unquote(urlsplit(link).path).rsplit("/", 1)[-1]
    except ValueError:
        return ""
    return ultimo.rsplit(".", 1)[-1].lower() if "." in ultimo else ""


def classificar(link: str) -> str:
    if link.lower().startswith(("magnet:", "ed2k:")):
        return TORRENT
    host = _host(link)
    if _dominio(host, "drive.google.com", "docs.google.com", "drive.usercontent.google.com") and ler_drive(link):
        return DRIVE
    if _dominio(host, "1drv.ms", "onedrive.live.com", "sharepoint.com"):
        return ONEDRIVE
    if _dominio(host, "dropbox.com"):
        return DROPBOX
    if extensao(link) == "torrent":
        return TORRENT
    if _dominio(host, *_VIDEO):
        return VIDEO
    return DIRETO   # se for uma página, o motor percebe e passa para o yt-dlp


def reconhecido(link: str) -> bool:
    """Vale a pena oferecer este link quando ele aparece na área de transferência? (não oferece qualquer site)"""
    tipo = classificar(link)
    if tipo == VIDEO:
        partes = urlsplit(link)
        return bool(partes.path.strip("/") or partes.query)
    return tipo != DIRETO or extensao(link) in _EXT


def extrair(texto: str) -> list[str]:
    """Links do texto, sem repetir. Aceita também 'ttps://' (colado sem o h)."""
    texto = re.sub(r"(?<![a-z])ttps://", "https://", texto or "")
    vistos, achados = set(), []
    for link in _URL.findall(texto):
        link = link.rstrip(".,;!")
        while link.endswith((")", "]", "}")) and link.count(link[-1]) > link.count({")": "(", "]": "[", "}": "{"}[link[-1]]):
            link = link[:-1].rstrip(".,;!")
        if link.lower().startswith("http") and not _host(link):
            continue
        if link not in vistos:
            vistos.add(link)
            achados.append(link)
    return achados


def nome_do_link(link: str) -> str:
    """Nome provisório para mostrar na fila até o site dizer o nome certo."""
    try:
        partes = urlsplit(link)
        if link.lower().startswith("magnet:"):
            return parse_qs(partes.query).get("dn", [link[:80]])[0]
        if link.lower().startswith("ed2k:"):
            campos = link.split("|")
            return unquote(campos[2]) if len(campos) > 2 else link[:80]
        ultimo = unquote(partes.path.rstrip("/").rsplit("/", 1)[-1])
    except ValueError:
        return link[:80]
    return ultimo if "." in ultimo else link


def e_playlist(link: str) -> bool:
    try:
        partes = urlsplit(link)
        return _dominio(_host(link), "youtube.com") and partes.path == "/playlist" and "list" in parse_qs(partes.query)
    except ValueError:
        return False


def ler_drive(link: str) -> dict | None:
    """{'id', 'pasta', 'google' (document, spreadsheets, presentation ou ''), 'chave' (resourcekey)}"""
    try:
        partes = urlsplit(link)
        q = parse_qs(partes.query)
    except ValueError:
        return None
    chave = q.get("resourcekey", [""])[0]
    if m := re.search(r"/folders/([\w-]{10,})", partes.path):
        return {"id": m[1], "pasta": True, "google": "", "chave": chave}
    if m := re.search(r"/(document|spreadsheets|presentation)/(?:u/\d+/)?d/([\w-]{10,})", partes.path):
        return {"id": m[2], "pasta": False, "google": m[1], "chave": chave}
    if m := re.search(r"/file/(?:u/\d+/)?d/([\w-]{10,})", partes.path):
        return {"id": m[1], "pasta": False, "google": "", "chave": chave}
    if re.fullmatch(r"[\w-]{10,}", q.get("id", [""])[0]):
        return {"id": q["id"][0], "pasta": "folderview" in partes.path, "google": "", "chave": chave}
    return None


def ler_onedrive(link: str) -> dict | None:
    """Endereço da página do OneDrive pessoal (?id=/personal/<dono>/Documents/... ou ?id=<dono>!123), ou None."""
    try:
        q = parse_qs(urlsplit(link).query)
    except ValueError:
        return None
    if not _dominio(_host(link), "onedrive.live.com") or "authkey" in q:
        return None
    alvo = q.get("id", q.get("resid", [""]))[0]
    if m := re.fullmatch(r"/personal/([0-9a-fA-F]{8,16})/Documents(/.*)?", alvo):
        caminho = (m[2] or "").strip("/")
        return {"drive": m[1], "caminho": f"root:/{quote(caminho)}" if caminho else "root"}
    if m := re.fullmatch(r"([0-9a-fA-F]{8,16})!(\w+)", alvo):
        return {"drive": m[1], "caminho": f"items/{alvo}"}
    return None


def dropbox_pasta(link: str) -> bool:
    return _dominio(_host(link), "dropbox.com") and bool(re.match(r"/(scl/fo|sh)/", urlsplit(link).path))


def e_pasta(link: str) -> bool:
    """Pasta de nuvem ou playlist, só pelo endereço: a lista de dentro pode ser lida já, sem esperar a vez na fila."""
    try:
        p = urlsplit(link)
        q = parse_qs(p.query)
    except ValueError:
        return False
    tipo = classificar(link)
    if tipo == DRIVE:
        return ler_drive(link)["pasta"]
    if tipo == ONEDRIVE:
        return p.path.startswith("/f/") or "/:f:/" in p.path or q.get("ithint", [""])[0].startswith("folder")
    return dropbox_pasta(link) or e_playlist(link)
