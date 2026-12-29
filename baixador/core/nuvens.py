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
from .idioma import tr
from .motor_http import Fonte
from .tarefa import ErroDownload, Expandir, FaltaPrograma

REMOTOS = {links.DRIVE: ("gdrive", "drive"), links.ONEDRIVE: ("onedrive", "onedrive"), links.DROPBOX: ("dropbox", "dropbox")}
# o app só lê. O Dropbox fica de fora: o rclone não deixa pedir só leitura
SO_LEITURA = {links.DRIVE: ["scope=drive.readonly"],
              links.ONEDRIVE: ["access_scopes=Files.Read Files.Read.All Sites.Read.All offline_access"]}
DRIVE_API = "https://www.googleapis.com/drive/v3/files"
DROPBOX_API = "https://api.dropboxapi.com/2/"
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


# ------------------------------------------------------------------ contas (rclone)
class Contas:
    def __init__(self):
        self._trava = threading.Lock()
        self._cache = {}
        self._cache_em = float("-inf")   # nunca lida (o relógio começa em 0 quando o Windows liga)

    def _rclone(self, *args, timeout=60) -> str:
        exe = ferramentas.localizar("rclone")
        if not exe:
            raise FaltaPrograma(tr("Falta o rclone para usar contas de nuvem. Baixe em Nuvens."))
        try:
            r = subprocess.run([str(exe), *args], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
                               errors="replace", timeout=timeout, **ferramentas.sem_janela())
        except subprocess.TimeoutExpired:
            raise ErroDownload(tr("A nuvem demorou demais para responder.")) from None
        if r.returncode:
            linhas = r.stderr.strip().splitlines()
            raise ErroDownload(f"rclone: {linhas[-1][:300] if linhas else tr('erro desconhecido')}")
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

    def pode_escrever(self, tipo: str) -> bool:
        """A permissão guardada vai além da leitura? (contas conectadas antes da 0.2.2, ou por outro programa)"""
        c = self.config().get(REMOTOS[tipo][0], {})
        if tipo == links.DRIVE:
            return "readonly" not in c.get("scope", "")
        return tipo == links.DROPBOX or "Write" in c.get("access_scopes", "Write")

    def conectar(self, tipo: str):
        """Abre o navegador para o login. Demora o quanto a pessoa demorar (até 5 minutos)."""
        nome, backend = REMOTOS[tipo]
        if self.config(novo=True).get(nome, {}).get("type") not in (None, backend):
            raise ErroDownload(tr("O rclone deste computador já tem uma conta “{nome}” de outro tipo.", nome=nome))
        extras = SO_LEITURA.get(tipo, [])
        try:
            try:
                self._rclone("config", "create", nome, backend, *extras, timeout=300)
            except ErroDownload:   # no OneDrive, o rclone pode falhar depois do login, ao procurar o drive
                if tipo != links.ONEDRIVE or not self.config(novo=True).get(nome, {}).get("token"):
                    raise
            self.config(novo=True)
            self._completar(tipo)
        finally:
            self.config(novo=True)
        if not self.conectada(tipo):
            raise ErroDownload(tr("O login não foi concluído."))

    def _completar(self, tipo: str):
        """O rclone só abre o OneDrive com drive_id e drive_type, que o login dele às vezes não grava."""
        nome = REMOTOS[tipo][0]
        c = self.config().get(nome, {})
        if tipo != links.ONEDRIVE or not c.get("token") or (c.get("drive_id") and c.get("drive_type")):
            return
        try:
            drive = rede.pedir_json(f"{GRAPH}/me/drive", self.cabecalho(tipo))
        except OSError as e:
            raise ErroDownload(tr("O OneDrive não informou qual é o seu drive: {e}", e=e)) from None
        self._rclone("config", "update", nome, f"drive_id={drive['id']}", f"drive_type={drive['driveType']}", "--non-interactive")
        self.config(novo=True)

    def desconectar(self, tipo: str):
        self._rclone("config", "delete", REMOTOS[tipo][0])
        self.config(novo=True)

    def cabecalho(self, tipo: str) -> dict:
        """Authorization com a permissão atual; o próprio rclone renova quando está para vencer."""
        nome = REMOTOS[tipo][0]
        with self._trava:
            token = self._token(nome)
            if not token or _vence_logo(token.get("expiry", "")):
                if tipo == links.ONEDRIVE and not self.config().get(nome, {}).get("drive_id"):
                    try:   # com um drive qualquer ele renova a permissão; o erro que vem depois não importa
                        self._rclone("about", f"{nome}:", "--onedrive-drive-id", "0", "--onedrive-drive-type", "personal",
                                     "--retries", "1", "--low-level-retries", "1")
                    except ErroDownload:
                        pass
                else:
                    self._rclone("about" if tipo != links.DROPBOX else "lsf", f"{nome}:", *(
                        ["--max-depth", "1"] if tipo == links.DROPBOX else []))
                token = self._token(nome, novo=True)
        if not token or not token.get("access_token"):
            raise ErroDownload(tr("A conta precisa ser conectada de novo, em Nuvens."))
        return {"Authorization": f"Bearer {token['access_token']}"}

    def _token(self, nome, novo=False) -> dict:
        try:
            return json.loads(self.config(novo).get(nome, {}).get("token") or "{}")
        except ValueError:
            return {}

    def listar(self, tipo: str, caminho: str) -> list[dict]:
        """Itens de uma pasta da conta: [{'nome', 'pasta', 'tamanho', 'id', 'caminho'}], pastas primeiro."""
        self._completar(tipo)
        dados = json.loads(self._rclone("lsjson", f"{REMOTOS[tipo][0]}:{caminho}", timeout=120) or "[]")
        itens = [{"nome": d["Name"], "pasta": d["IsDir"], "tamanho": max(0, d.get("Size", 0)), "id": d.get("ID", ""),
                  "caminho": f"{caminho}/{d['Path']}".strip("/")} for d in dados]
        return sorted(itens, key=lambda i: (not i["pasta"], i["nome"].lower()))

    def listar_tudo(self, tipo: str, caminho: str) -> list[dict]:
        """Todos os arquivos de uma pasta da conta, com as subpastas."""
        self._completar(tipo)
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
    """Gera os endereços a tentar, em ordem. Pastas levantam Expandir com um nível: arquivos e subpastas.

    A subpasta vem com 'pasta': True e dados['abrir']; passar esses dados de volta aqui lista o que ela tem dentro.
    """
    if tipo == links.DRIVE:
        return _drive(link, dados)
    if tipo == links.ONEDRIVE:
        return _onedrive(link, dados)
    return _dropbox(link, dados)


def listar_dentro(d: dict) -> list[dict]:
    """O que tem dentro de uma subpasta listada antes."""
    try:
        for _ in fontes(d["tipo"], d["link"], d["dados"]):
            break
    except Expandir as e:
        return e.filhos
    return []


def _pasta(link, tipo, nome, dentro_de, abrir, tamanho=0) -> dict:
    nome = _sem_barra(nome)
    return {"link": link, "nome": nome, "tipo": tipo, "subpasta": dentro_de, "pasta": True, "tamanho": tamanho,
            "dados": {"abrir": abrir, "caminho": f"{dentro_de}/{nome}"}}


def _com_algo(filhos):
    if not filhos:
        raise ErroDownload(tr("A pasta está vazia."))
    return Expandir(filhos)


def _pedir(url, cab, dados=None):
    """Pedido que espera quando a nuvem pede calma (muitos pedidos seguidos)."""
    for tentativa in range(4):
        try:
            return rede.pedir_json(url, cab, dados)
        except HTTPError as e:
            if e.code not in (429, 503) or tentativa == 3:
                raise
            espera = e.headers.get("Retry-After", "") if e.headers else ""
            e.close()
            time.sleep(min(20, int(espera)) if espera.isdigit() else 2 ** tentativa)


def _precisa_conta(tipo):
    return ErroDownload(tr("Este link não é público. Conecte a sua conta do {nome} em Nuvens e tente de novo.",
                           nome=links.NOMES[tipo]))


# --- Google Drive
def _drive(link, dados):
    if abrir := dados.get("abrir"):
        raise Expandir(_drive_nivel(abrir, dados["caminho"]))
    alvo = dados if dados.get("id") else links.ler_drive(link)
    conectado = contas.conectada(links.DRIVE)
    if alvo.get("pasta"):
        if not conectado:
            raise ErroDownload(tr("Para baixar pastas do Google Drive, conecte a sua conta em Nuvens (só leitura)."))
        raise _com_algo(_drive_pasta(alvo))
    if conectado:
        try:
            yield from _drive_conta(alvo)
        except HTTPError as e:   # sem acesso por esta conta: ainda pode ser um link público
            e.close()
            if dados.get("conta"):
                raise ErroDownload(tr("O Google Drive recusou o arquivo (erro {n}).", n=e.code)) from None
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
        raise _com_algo(_drive_pasta(alvo))
    if google := _TIPO_GOOGLE.get(meta["mimeType"]):
        mime, ext = _EXPORTA[google]
        yield Fonte(f"{DRIVE_API}/{alvo['id']}/export?mimeType=application/{mime}", h, f"{meta['name']}.{ext}")
    elif meta["mimeType"].startswith("application/vnd.google-apps."):
        raise ErroDownload(tr("Este tipo de documento do Google não pode ser baixado."))
    else:
        yield Fonte(f"{DRIVE_API}/{alvo['id']}?alt=media&supportsAllDrives=true", h, meta["name"], aceita_html=True)


def _drive_pasta(alvo) -> list[dict]:
    nome = _pedir(f"{DRIVE_API}/{alvo['id']}?fields=name&supportsAllDrives=true", _drive_cab(alvo))["name"]
    return _drive_nivel(alvo, _sem_barra(nome))


def _drive_nivel(alvo, caminho) -> list[dict]:
    h = _drive_cab(alvo)
    acima = [*alvo.get("acima", []), alvo["id"]]
    filhos, pagina = [], ""
    while True:
        q = {"q": f"'{alvo['id']}' in parents and trashed=false", "pageSize": 1000, "supportsAllDrives": "true",
             "includeItemsFromAllDrives": "true", "fields": "nextPageToken,files(id,name,mimeType,size,shortcutDetails)"}
        if pagina:
            q["pageToken"] = pagina
        r = _pedir(f"{DRIVE_API}?{urlencode(q)}", h)
        for f in r.get("files", []):
            atalho = f.get("shortcutDetails") or {}
            fid, mime = atalho.get("targetId", f["id"]), atalho.get("targetMimeType", f["mimeType"])
            if mime == "application/vnd.google-apps.folder":
                if fid not in acima:   # um atalho pode apontar para uma pasta de cima e nunca acabar
                    filhos.append(_pasta(f"https://drive.google.com/drive/folders/{fid}", links.DRIVE, f["name"], caminho,
                                         {"id": fid, "acima": acima}))
            elif not mime.startswith("application/vnd.google-apps.") or mime in _TIPO_GOOGLE:
                filhos.append({"link": f"https://drive.google.com/file/d/{fid}/view", "nome": f["name"], "tipo": links.DRIVE,
                               "subpasta": caminho, "tamanho": int(f.get("size") or 0), "dados": {"id": fid, "nome": f["name"]}})
        pagina = r.get("nextPageToken")
        if not pagina:
            return filhos


def _sem_barra(nome):
    return nome.replace("/", "_").replace("\\", "_")


# --- OneDrive
def _onedrive(link, dados):
    if abrir := dados.get("abrir"):
        base, cab = _onedrive_acesso(abrir["via"])
        raise Expandir(_onedrive_nivel(base, cab, abrir["drive"], abrir["item"], dados["caminho"], abrir["via"], link))
    if dados.get("conta"):
        drive, _, item = dados["id"].rpartition("#")
        base = f"{GRAPH}/drives/{drive}/items/{item}" if drive else f"{GRAPH}/me/drive/items/{item}"
        yield _onedrive_fonte(rede.pedir_json(base, contas.cabecalho(links.ONEDRIVE)))
        return
    if dados.get("item"):   # arquivo de dentro de uma pasta compartilhada
        base, cab = _onedrive_acesso(dados["via"])
        yield _onedrive_fonte(_pedir(f"{base}/drives/{dados['drive']}/items/{dados['item']}", cab))
        return
    if alvo := links.ler_onedrive(link):   # endereço copiado da barra do navegador: não carrega a permissão do link
        if not contas.conectada(links.ONEDRIVE):
            raise ErroDownload(tr("Este é o endereço da página, não o link de compartilhamento. No OneDrive, use Compartilhar > "
                                  "Copiar link e cole aqui, ou conecte a sua conta em Nuvens."))
        cab = contas.cabecalho(links.ONEDRIVE)
        try:
            item = rede.pedir_json(f"{GRAPH}/drives/{alvo['drive']}/{alvo['caminho']}", cab)
        except HTTPError as e:
            e.close()
            motivo = (tr("Esta pasta é de outra conta, ou não existe mais.") if e.code == 404
                      else tr("O OneDrive recusou (erro {n}).", n=e.code))
            raise ErroDownload(motivo + " " + tr("Use o link de compartilhamento: no OneDrive, Compartilhar > Copiar link.")) from None
        if "folder" in item:
            raise _com_algo(_onedrive_pasta(GRAPH, cab, item, "conta", link))
        yield _onedrive_fonte(item)
        return
    codigo = "u!" + base64.urlsafe_b64encode(link.encode()).decode().rstrip("=")
    comercial = (urlsplit(link).hostname or "").endswith("sharepoint.com")
    vias = ([] if comercial else ["publico"]) + (["conta"] if contas.conectada(links.ONEDRIVE) else [])
    for via in vias:
        try:
            base, cab = _onedrive_acesso(via)
            item = _pedir(f"{base}/shares/{codigo}/driveItem", {**cab, "Prefer": "autoredeem"})
            if "folder" in item:
                raise _com_algo(_onedrive_pasta(base, cab, item, via, link))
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
    token, desde = _onedrive_acesso.guardado
    if not token or time.monotonic() - desde > 600:
        token = rede.pedir_json("https://api-badgerp.svc.ms/v1.0/token",
                                dados={"appId": "5cbed6ac-a083-4e14-b191-b4ba07653de2"})["token"]
        _onedrive_acesso.guardado = token, time.monotonic()
    return ONEDRIVE_PUBLICO, {"Authorization": f"Badger {token}"}


_onedrive_acesso.guardado = "", 0.0


def _onedrive_fonte(item) -> Fonte:
    url = item.get("@microsoft.graph.downloadUrl") or item.get("@content.downloadUrl")
    if not url:
        raise ErroDownload(tr("Este item do OneDrive não pode ser baixado."))
    return Fonte(url, nome=item.get("name", ""), aceita_html=True)


def _onedrive_pasta(base, cab, raiz, via, link) -> list[dict]:
    return _onedrive_nivel(base, cab, raiz["parentReference"]["driveId"], raiz["id"], _sem_barra(raiz["name"]), via, link)


def _onedrive_nivel(base, cab, drive, pasta, caminho, via, link) -> list[dict]:
    filhos, url = [], f"{base}/drives/{drive}/items/{pasta}/children?$top=1000"
    while url:
        if not url.startswith(base + "/"):
            raise ErroDownload(tr("Resposta inesperada do OneDrive."))
        r = _pedir(url, cab)
        for i in r.get("value", []):
            if "folder" in i:
                filhos.append(_pasta(link, links.ONEDRIVE, i["name"], caminho, {"item": i["id"], "drive": drive, "via": via},
                                     i.get("size") or 0))
            elif "file" in i:
                filhos.append({"link": link, "nome": i["name"], "tipo": links.ONEDRIVE, "subpasta": caminho,
                               "tamanho": i.get("size") or 0, "dados": {"item": i["id"], "drive": drive, "via": via}})
        url = r.get("@odata.nextLink")
    return filhos


# --- Dropbox
def _dropbox(link, dados):
    if abrir := dados.get("abrir"):
        raise Expandir(_dropbox_nivel(link, abrir["dentro"], dados["caminho"]))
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
                if not filhos:
                    raise ErroDownload(tr("A pasta está vazia."))
            except HTTPError as e:   # a conta não conseguiu listar: ainda dá para baixar a pasta toda
                e.close()
        raise Expandir(filhos or [{"link": link, "nome": tr("Pasta inteira (.zip)"), "tipo": links.DROPBOX,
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
    r = _pedir(DROPBOX_API + "sharing/get_shared_link_metadata", contas.cabecalho(links.DROPBOX), {"url": link})
    return _dropbox_nivel(link, "", _sem_barra(r.get("name") or "Dropbox"))


def _dropbox_nivel(link, pasta, caminho) -> list[dict]:
    h, filhos = contas.cabecalho(links.DROPBOX), []
    r = _pedir(DROPBOX_API + "files/list_folder", h, {"path": pasta, "shared_link": {"url": link}})
    while True:
        for i in r.get("entries", []):
            dentro = f"{pasta}/{i['name']}"
            if i[".tag"] == "folder":
                filhos.append(_pasta(link, links.DROPBOX, i["name"], caminho, {"dentro": dentro}))
            elif i[".tag"] == "file":
                filhos.append({"link": link, "nome": i["name"], "tipo": links.DROPBOX, "subpasta": caminho,
                               "tamanho": i.get("size") or 0, "dados": {"dentro": dentro, "nome": i["name"]}})
        if not r.get("has_more"):
            return filhos
        r = _pedir(DROPBOX_API + "files/list_folder/continue", h, {"cursor": r["cursor"]})
