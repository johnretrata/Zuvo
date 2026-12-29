"""Google Drive, OneDrive e Dropbox: links compartilhados e arquivos da própria conta.

O login é feito pelo rclone (que abre o navegador e guarda a permissão na configuração dele). O download em si usa o
motor de arquivos do app, então pausa, retomada e limite de velocidade funcionam igual para tudo.
Links públicos são tentados sem conta.
"""

import base64
import json
import subprocess
import threading
import time
from datetime import datetime, timezone
from urllib.error import HTTPError
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from . import ferramentas, links, rede
from .motor_http import Fonte
from .tarefa import ErroDownload, Expandir

REMOTOS = {links.DRIVE: ("gdrive", "drive"), links.ONEDRIVE: ("onedrive", "onedrive"), links.DROPBOX: ("dropbox", "dropbox")}
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
GRAPH = "https://graph.microsoft.com/v1.0"
ONEDRIVE_PUBLICO = "https://my.microsoftpersonalcontent.com/_api/v2.0"
_EXPORTA = {   # documentos do Google não são arquivos: saem convertidos
    "document": ("vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "spreadsheets": ("vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
    "presentation": ("vnd.openxmlformats-officedocument.presentationml.presentation", "pptx"),
}
_TIPO_GOOGLE = {"application/vnd.google-apps.document": "document",
                "application/vnd.google-apps.spreadsheet": "spreadsheets",
                "application/vnd.google-apps.presentation": "presentation"}
LIMITE_PASTA = 5000


# ------------------------------------------------------------------ contas (rclone)
class Contas:
    def __init__(self):
        self._trava = threading.Lock()
        self._cache = {}
        self._cache_em = 0.0

    def _rclone(self, *args, timeout=60) -> str:
        exe = ferramentas.localizar("rclone")
        if not exe:
            raise ErroDownload("Falta o rclone para usar contas de nuvem. Baixe em Nuvens.")
        try:
            r = subprocess.run([str(exe), *args], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                               errors="replace", timeout=timeout, **ferramentas.sem_janela())
        except subprocess.TimeoutExpired:
            raise ErroDownload("A nuvem demorou demais para responder.") from None
        if r.returncode:
            linhas = r.stderr.strip().splitlines()
            raise ErroDownload(f"rclone: {linhas[-1][:300] if linhas else 'erro desconhecido'}")
        return r.stdout

    def config(self, novo=False) -> dict:
        if novo or time.monotonic() - self._cache_em > 30:
            try:
                self._cache = json.loads(self._rclone("config", "dump") or "{}")
            except (ValueError, ErroDownload):
                self._cache = {}
            self._cache_em = time.monotonic()
        return self._cache

    def conectada(self, tipo: str) -> bool:
        nome, backend = REMOTOS[tipo]
        c = self.config().get(nome, {})
        return c.get("type") == backend and bool(c.get("token"))

    def conectar(self, tipo: str):
        """Abre o navegador para o login. Demora o quanto a pessoa demorar (até 5 minutos)."""
        nome, backend = REMOTOS[tipo]
        if self.config(novo=True).get(nome, {}).get("type") not in (None, backend):
            raise ErroDownload(f"O rclone deste computador já tem uma conta “{nome}” de outro tipo.")
        extras = ["scope=drive.readonly"] if tipo == links.DRIVE else []
        try:
            self._rclone("config", "create", nome, backend, *extras, timeout=300)
            if tipo == links.ONEDRIVE and not self.config(novo=True).get(nome, {}).get("drive_id"):
                drive = rede.pedir_json(f"{GRAPH}/me/drive", self.cabecalho(tipo))
                self._rclone("config", "update", nome, f"drive_id={drive['id']}", f"drive_type={drive['driveType']}",
                             "config_refresh_token=false")
        finally:
            self.config(novo=True)
        if not self.conectada(tipo):
            raise ErroDownload("O login não foi concluído.")

    def desconectar(self, tipo: str):
        self._rclone("config", "delete", REMOTOS[tipo][0])
        self.config(novo=True)

    def cabecalho(self, tipo: str) -> dict:
        """Authorization com a permissão atual; o próprio rclone renova quando está para vencer."""
        nome = REMOTOS[tipo][0]
        with self._trava:
            token = self._token(nome)
            if not token or _vence_logo(token.get("expiry", "")):
                self._rclone("about" if tipo != links.DROPBOX else "lsf", f"{nome}:", *(
                    ["--max-depth", "1"] if tipo == links.DROPBOX else []))
                token = self._token(nome, novo=True)
        if not token or not token.get("access_token"):
            raise ErroDownload("A conta precisa ser conectada de novo, em Nuvens.")
        return {"Authorization": f"Bearer {token['access_token']}"}

    def _token(self, nome, novo=False) -> dict:
        try:
            return json.loads(self.config(novo).get(nome, {}).get("token") or "{}")
        except ValueError:
            return {}

    def listar(self, tipo: str, caminho: str) -> list[dict]:
        """Itens de uma pasta da conta: [{'nome', 'pasta', 'tamanho', 'id', 'caminho'}], pastas primeiro."""
        dados = json.loads(self._rclone("lsjson", f"{REMOTOS[tipo][0]}:{caminho}", timeout=120) or "[]")
        itens = [{"nome": d["Name"], "pasta": d["IsDir"], "tamanho": max(0, d.get("Size", 0)), "id": d.get("ID", ""),
                  "caminho": f"{caminho}/{d['Path']}".strip("/")} for d in dados]
        return sorted(itens, key=lambda i: (not i["pasta"], i["nome"].lower()))

    def listar_tudo(self, tipo: str, caminho: str) -> list[dict]:
        """Todos os arquivos de uma pasta da conta, com as subpastas."""
        dados = json.loads(self._rclone("lsjson", "-R", "--files-only", f"{REMOTOS[tipo][0]}:{caminho}", timeout=600) or "[]")
        base = caminho.strip("/").rsplit("/", 1)[-1]
        return [{"nome": d["Name"], "tamanho": max(0, d.get("Size", 0)), "id": d.get("ID", ""),
                 "caminho": f"{caminho}/{d['Path']}".strip("/"),
                 "subpasta": "/".join([base, *d["Path"].split("/")[:-1]])} for d in dados]


def _vence_logo(expira: str) -> bool:
    if not expira or expira.startswith("0001"):
        return False
    try:
        quando = datetime.fromisoformat(expira.replace("Z", "+00:00"))
    except ValueError:
        return True
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=timezone.utc)
    return quando.timestamp() - time.time() < 180


contas = Contas()


def filho_da_conta(tipo: str, item: dict) -> dict:
    """Item da fila para um arquivo escolhido na tela Nuvens."""
    return {"link": f"{links.NOMES[tipo]}: {item['caminho']}", "nome": item["nome"], "tipo": tipo,
            "subpasta": item.get("subpasta", ""), "dados": {"conta": True, "id": item["id"], "caminho": item["caminho"]}}


# ------------------------------------------------------------------ resolver
def fontes(tipo: str, link: str, dados: dict):
    """Gera os endereços a tentar, em ordem. Pastas levantam Expandir com os arquivos de dentro."""
    if tipo == links.DRIVE:
        return _drive(link, dados)
    if tipo == links.ONEDRIVE:
        return _onedrive(link, dados)
    return _dropbox(link, dados)


def _precisa_conta(tipo):
    return ErroDownload(f"Este link não é público. Conecte a sua conta do {links.NOMES[tipo]} em Nuvens e tente de novo.")


# --- Google Drive
def _drive(link, dados):
    alvo = dados if dados.get("id") else links.ler_drive(link)
    conectado = contas.conectada(links.DRIVE)
    if alvo.get("pasta"):
        if not conectado:
            raise ErroDownload("Para baixar pastas do Google Drive, conecte a sua conta em Nuvens (só leitura).")
        raise Expandir(_drive_pasta(alvo))
    if conectado:
        try:
            yield from _drive_conta(alvo)
        except HTTPError as e:   # sem acesso por esta conta: ainda pode ser um link público
            e.close()
            if dados.get("conta"):
                raise ErroDownload(f"O Google Drive recusou o arquivo (erro {e.code}).") from None
    if google := alvo.get("google"):
        ext = _EXPORTA[google][1]
        fim = "export/pptx" if google == "presentation" else f"export?format={ext}"
        yield Fonte(f"https://docs.google.com/{google}/d/{alvo['id']}/{fim}")
    else:
        q = {"id": alvo["id"], "export": "download", "confirm": "t"}
        if alvo.get("chave"):
            q["resourcekey"] = alvo["chave"]
        yield Fonte("https://drive.usercontent.google.com/download?" + urlencode(q), nome=dados.get("nome", ""))


def _drive_cab(alvo):
    h = contas.cabecalho(links.DRIVE)
    if alvo.get("chave"):
        h["X-Goog-Drive-Resource-Keys"] = f"{alvo['id']}/{alvo['chave']}"
    return h


def _drive_conta(alvo):
    h = _drive_cab(alvo)
    meta = rede.pedir_json(f"{DRIVE_API}/{alvo['id']}?fields=id,name,mimeType,shortcutDetails&supportsAllDrives=true", h)
    if atalho := meta.get("shortcutDetails"):
        alvo = {"id": atalho["targetId"]}
        meta = rede.pedir_json(f"{DRIVE_API}/{alvo['id']}?fields=id,name,mimeType&supportsAllDrives=true", h)
    if meta["mimeType"] == "application/vnd.google-apps.folder":
        raise Expandir(_drive_pasta(alvo))
    if google := _TIPO_GOOGLE.get(meta["mimeType"]):
        mime, ext = _EXPORTA[google]
        yield Fonte(f"{DRIVE_API}/{alvo['id']}/export?mimeType=application/{mime}", h, f"{meta['name']}.{ext}")
    elif meta["mimeType"].startswith("application/vnd.google-apps."):
        raise ErroDownload("Este tipo de documento do Google não pode ser baixado.")
    else:
        yield Fonte(f"{DRIVE_API}/{alvo['id']}?alt=media&supportsAllDrives=true", h, meta["name"], aceita_html=True)


def _drive_pasta(alvo) -> list[dict]:
    h = _drive_cab(alvo)
    nome = rede.pedir_json(f"{DRIVE_API}/{alvo['id']}?fields=name&supportsAllDrives=true", h)["name"]
    filhos, vistas, pendentes = [], set(), [(alvo["id"], nome)]
    while pendentes and len(filhos) < LIMITE_PASTA:
        pasta_id, caminho = pendentes.pop(0)
        if pasta_id in vistas:
            continue
        vistas.add(pasta_id)
        pagina = ""
        while True:
            q = {"q": f"'{pasta_id}' in parents and trashed=false", "pageSize": 1000, "supportsAllDrives": "true",
                 "includeItemsFromAllDrives": "true", "fields": "nextPageToken,files(id,name,mimeType,size,shortcutDetails)"}
            if pagina:
                q["pageToken"] = pagina
            r = rede.pedir_json(f"{DRIVE_API}?{urlencode(q)}", h)
            for f in r.get("files", []):
                atalho = f.get("shortcutDetails") or {}
                fid, mime = atalho.get("targetId", f["id"]), atalho.get("targetMimeType", f["mimeType"])
                if mime == "application/vnd.google-apps.folder":
                    pendentes.append((fid, f"{caminho}/{_sem_barra(f['name'])}"))
                elif not mime.startswith("application/vnd.google-apps.") or mime in _TIPO_GOOGLE:
                    filhos.append({"link": f"https://drive.google.com/file/d/{fid}/view", "nome": f["name"],
                                   "tipo": links.DRIVE, "subpasta": caminho, "tamanho": int(f.get("size") or 0),
                                   "dados": {"id": fid, "nome": f["name"]}})
            pagina = r.get("nextPageToken")
            if not pagina:
                break
    if not filhos:
        raise ErroDownload("A pasta está vazia.")
    return filhos


def _sem_barra(nome):
    return nome.replace("/", "_").replace("\\", "_")


# --- OneDrive
def _onedrive(link, dados):
    if dados.get("conta"):
        drive, _, item = dados["id"].rpartition("#")
        base = f"{GRAPH}/drives/{drive}/items/{item}" if drive else f"{GRAPH}/me/drive/items/{item}"
        yield _onedrive_fonte(rede.pedir_json(base, contas.cabecalho(links.ONEDRIVE)))
        return
    if dados.get("item"):   # arquivo de dentro de uma pasta compartilhada
        base, cab = _onedrive_acesso(dados["via"])
        yield _onedrive_fonte(rede.pedir_json(f"{base}/drives/{dados['drive']}/items/{dados['item']}", cab))
        return
    if alvo := links.ler_onedrive(link):   # endereço copiado da barra do navegador: não carrega a permissão do link
        if not contas.conectada(links.ONEDRIVE):
            raise ErroDownload("Este é o endereço da página, não o link de compartilhamento. No OneDrive, use Compartilhar > "
                               "Copiar link e cole aqui, ou conecte a sua conta em Nuvens.")
        cab = contas.cabecalho(links.ONEDRIVE)
        try:
            item = rede.pedir_json(f"{GRAPH}/drives/{alvo['drive']}/{alvo['caminho']}", cab)
        except HTTPError as e:
            e.close()
            raise ErroDownload(f"A sua conta não conseguiu abrir este endereço (erro {e.code}). No OneDrive, use Compartilhar > "
                               "Copiar link e cole aqui.") from None
        if "folder" in item:
            raise Expandir(_onedrive_pasta(GRAPH, cab, item, "conta", link))
        yield _onedrive_fonte(item)
        return
    codigo = "u!" + base64.urlsafe_b64encode(link.encode()).decode().rstrip("=")
    comercial = (urlsplit(link).hostname or "").endswith("sharepoint.com")
    vias = ([] if comercial else ["publico"]) + (["conta"] if contas.conectada(links.ONEDRIVE) else [])
    for via in vias:
        try:
            base, cab = _onedrive_acesso(via)
            item = rede.pedir_json(f"{base}/shares/{codigo}/driveItem", {**cab, "Prefer": "autoredeem"})
            if "folder" in item:
                raise Expandir(_onedrive_pasta(base, cab, item, via, link))
            yield _onedrive_fonte(item)
        except (OSError, KeyError, ValueError):
            continue   # tenta a próxima forma de acesso
    if comercial and "/:f:/" not in link:
        p = urlsplit(link)
        q = [(k, v) for k, v in parse_qsl(p.query) if k != "download"] + [("download", "1")]
        yield Fonte(urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), "")))
    elif "conta" not in vias:
        raise _precisa_conta(links.ONEDRIVE)


def _onedrive_acesso(via):
    if via == "conta":
        return GRAPH, contas.cabecalho(links.ONEDRIVE)
    # acesso anônimo que a própria página do OneDrive usa para links públicos (não documentado: pode mudar)
    r = rede.pedir_json("https://api-badgerp.svc.ms/v1.0/token", dados={"appId": "5cbed6ac-a083-4e14-b191-b4ba07653de2"})
    return ONEDRIVE_PUBLICO, {"Authorization": f"Badger {r['token']}"}


def _onedrive_fonte(item) -> Fonte:
    url = item.get("@microsoft.graph.downloadUrl") or item.get("@content.downloadUrl")
    if not url:
        raise ErroDownload("Este item do OneDrive não pode ser baixado.")
    return Fonte(url, nome=item.get("name", ""), aceita_html=True)


def _onedrive_pasta(base, cab, raiz, via, link) -> list[dict]:
    filhos, pendentes = [], [(raiz["parentReference"]["driveId"], raiz["id"], _sem_barra(raiz["name"]))]
    while pendentes and len(filhos) < LIMITE_PASTA:
        drive, pasta, caminho = pendentes.pop(0)
        url = f"{base}/drives/{drive}/items/{pasta}/children"
        while url:
            if not url.startswith(base + "/"):
                raise ErroDownload("Resposta inesperada do OneDrive.")
            r = rede.pedir_json(url, cab)
            for i in r.get("value", []):
                if "folder" in i:
                    pendentes.append((drive, i["id"], f"{caminho}/{_sem_barra(i['name'])}"))
                elif "file" in i:
                    filhos.append({"link": link, "nome": i["name"], "tipo": links.ONEDRIVE, "subpasta": caminho,
                                   "tamanho": i.get("size") or 0,
                                   "dados": {"item": i["id"], "drive": drive, "via": via}})
            url = r.get("@odata.nextLink")
    if not filhos:
        raise ErroDownload("A pasta está vazia.")
    return filhos


# --- Dropbox
def _dropbox(link, dados):
    if dados.get("conta"):
        yield Fonte("https://content.dropboxapi.com/2/files/download",
                    {**contas.cabecalho(links.DROPBOX), "Dropbox-API-Arg": json.dumps({"path": "/" + dados["caminho"]})},
                    dados["caminho"].rsplit("/", 1)[-1], aceita_html=True)
        return
    conectado = contas.conectada(links.DROPBOX)
    if dados.get("dentro"):   # arquivo de dentro de uma pasta compartilhada
        yield Fonte("https://content.dropboxapi.com/2/sharing/get_shared_link_file",
                    {**contas.cabecalho(links.DROPBOX),
                     "Dropbox-API-Arg": json.dumps({"url": link, "path": dados["dentro"]})}, dados["nome"], aceita_html=True)
        return
    if links.dropbox_pasta(link) and not dados.get("zip"):
        filhos = []
        if conectado:
            try:
                filhos = _dropbox_pasta(link)
            except HTTPError as e:   # a conta não conseguiu listar: ainda dá para baixar a pasta toda
                e.close()
        raise Expandir(filhos or [{"link": link, "nome": "Pasta inteira (.zip)", "tipo": links.DROPBOX,
                                   "dados": {"zip": True, "sem_conta": not conectado}}])
    p = urlsplit(link)
    q = [(k, v) for k, v in parse_qsl(p.query) if k not in ("dl", "raw")] + [("dl", "1")]
    yield Fonte(urlunsplit((p.scheme, p.netloc, quote(p.path, safe="/%"), urlencode(q), "")))   # pasta vem como .zip
    if conectado:
        yield Fonte("https://content.dropboxapi.com/2/sharing/get_shared_link_file",
                    {**contas.cabecalho(links.DROPBOX), "Dropbox-API-Arg": json.dumps({"url": link})}, aceita_html=True)
    else:
        raise _precisa_conta(links.DROPBOX)


def _dropbox_pasta(link) -> list[dict]:
    h = contas.cabecalho(links.DROPBOX)
    api = "https://api.dropboxapi.com/2/"
    raiz = _sem_barra(rede.pedir_json(api + "sharing/get_shared_link_metadata", h, {"url": link}).get("name") or "Dropbox")
    filhos, pendentes = [], [""]
    while pendentes and len(filhos) < LIMITE_PASTA:
        pasta = pendentes.pop(0)
        r = rede.pedir_json(api + "files/list_folder", h, {"path": pasta, "shared_link": {"url": link}})
        while True:
            for i in r.get("entries", []):
                caminho = f"{pasta}/{i['name']}"
                if i[".tag"] == "folder":
                    pendentes.append(caminho)
                elif i[".tag"] == "file":
                    filhos.append({"link": link, "nome": i["name"], "tipo": links.DROPBOX, "subpasta": raiz + pasta,
                                   "tamanho": i.get("size") or 0, "dados": {"dentro": caminho, "nome": i["name"]}})
            if not r.get("has_more"):
                break
            r = rede.pedir_json(api + "files/list_folder/continue", h, {"cursor": r["cursor"]})
    if not filhos:
        raise ErroDownload("A pasta está vazia.")
    return filhos
