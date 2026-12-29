"""Fila e histórico guardados num arquivo SQLite (dados.db)."""

import json
import sqlite3

from .config import pasta_dados


class Banco:
    def __init__(self, caminho=None):
        self._c = sqlite3.connect(str(caminho or pasta_dados() / "dados.db"))
        self._c.executescript("""
            pragma journal_mode=wal;
            create table if not exists fila (id text primary key, ordem integer, dados text not null);
            create table if not exists historico (
                n integer primary key autoincrement, quando real, nome text, link text, tipo text,
                tamanho integer, arquivo text, resultado text, erro text);
        """)

    def ler_fila(self) -> list[dict]:
        itens = []
        for (texto,) in self._c.execute("select dados from fila order by ordem"):
            try:
                itens.append(json.loads(texto))
            except ValueError:
                continue
        return itens

    def gravar_fila(self, itens: list[dict]):
        with self._c:
            self._c.execute("delete from fila")
            self._c.executemany("insert into fila values (?,?,?)",
                                [(d["id"], n, json.dumps(d, ensure_ascii=False)) for n, d in enumerate(itens)])

    def registrar(self, quando, nome, link, tipo, tamanho, arquivo, resultado, erro=""):
        with self._c:
            self._c.execute("insert into historico (quando,nome,link,tipo,tamanho,arquivo,resultado,erro) values (?,?,?,?,?,?,?,?)",
                            (quando, nome, link, tipo, tamanho, arquivo, resultado, erro))

    def historico(self, busca="", limite=2000) -> list[dict]:
        campos = ("n", "quando", "nome", "link", "tipo", "tamanho", "arquivo", "resultado", "erro")
        termo = "%" + busca.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        linhas = self._c.execute(f"select {','.join(campos)} from historico where nome like ? escape '\\' or link like ? "
                                 "escape '\\' order by n desc limit ?", (termo, termo, limite))
        return [dict(zip(campos, l)) for l in linhas]

    def apagar_historico(self, ns=None):
        with self._c:
            if ns is None:
                self._c.execute("delete from historico")
            else:
                self._c.executemany("delete from historico where n=?", [(n,) for n in ns])

    def fechar(self):
        self._c.close()
