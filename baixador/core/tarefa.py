"""Base de todo download: roda numa thread e expõe números simples, que a fila lê de tempos em tempos."""

import threading


class Parado(Exception):
    """O usuário pausou ou removeu o item."""


class ErroDownload(Exception):
    """Erro com mensagem pronta para o usuário."""


class PaginaHtml(Exception):
    """O link abre uma página, não um arquivo."""


class Expandir(Exception):
    """O link é uma pasta ou playlist: troca o item pelos itens de dentro."""

    def __init__(self, filhos: list[dict]):
        super().__init__(f"{len(filhos)} itens")
        self.filhos = filhos   # dicts com link, nome, tipo e, se preciso, subpasta e dados


class Tarefa:
    def __init__(self):
        self.parar_ev = threading.Event()
        self.baixado = 0
        self.total = None
        self.nome = ""
        self.fase = ""            # texto que substitui a velocidade (ex.: "Juntando vídeo e áudio")
        self.velocidade = None    # None = a fila calcula pelo que foi baixado
        self.resultado = None     # ok, parado, erro, html, expandir
        self.erro = ""
        self.arquivo = ""
        self.filhos = []
        self.dados_novos = {}     # o que a tarefa quer guardar no item para retomar depois
        self._thread = None

    def iniciar(self):
        self._thread = threading.Thread(target=self._corpo, daemon=True)
        self._thread.start()

    def parar(self):
        self.parar_ev.set()

    def vivo(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def esperar(self, segundos=5):
        if self._thread:
            self._thread.join(segundos)

    def _corpo(self):
        try:
            self.executar()
            self.resultado = "ok"
        except Parado:
            self.resultado = "parado"
        except PaginaHtml:
            self.resultado = "html"
        except Expandir as e:
            self.filhos = e.filhos
            self.resultado = "expandir"
        except ErroDownload as e:
            self.erro, self.resultado = str(e), "erro"
        except OSError as e:
            self.erro = "O disco está cheio." if e.errno == 28 else f"Erro ao gravar ou conectar: {e}"
            self.resultado = "erro"
        except Exception as e:  # nunca deixa a fila travada por um erro inesperado
            self.erro, self.resultado = f"Erro inesperado: {type(e).__name__}: {e}", "erro"
        if self.parar_ev.is_set() and self.resultado == "erro":
            self.resultado = "parado"

    def executar(self):
        raise NotImplementedError

    def checar(self):
        if self.parar_ev.is_set():
            raise Parado
