"""Camada Model: regras de negócio e persistência em PostgreSQL."""
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
import os

import psycopg
from psycopg.rows import dict_row


def _obter_database_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if url:
        return url
    try:
        import streamlit as st

        if "DATABASE_URL" in st.secrets:
            return str(st.secrets["DATABASE_URL"]).strip()
    except Exception:
        pass
    raise RuntimeError(
        "Defina DATABASE_URL no ambiente ou em .streamlit/secrets.toml."
    )


@dataclass
class Peca:
    """Um custo extra agregado a um brique."""

    nome: str
    valor: float


@dataclass
class Brique:
    """Um produto comprado para revender. Ele mesmo calcula seus valores."""

    nome: str
    marca: str = "Geral"
    notas: str = ""
    compra: float = 0.0
    preco_desejado: float = 0.0
    venda: float = 0.0
    status: str = "Disponível"
    arquivado: bool = False
    id: int | None = None
    pecas: list[Peca] = field(default_factory=list)

    @property
    def vendido(self) -> bool:
        return self.status == "Vendido"

    @property
    def custo_total(self) -> float:
        return self.compra + sum(p.valor for p in self.pecas)

    @property
    def possivel_lucro(self) -> float:
        return self.preco_desejado - self.custo_total

    @property
    def lucro(self) -> float:
        return self.venda - self.custo_total if self.vendido else 0.0


class GerenciadorBriques:
    """Salva e carrega os briques no PostgreSQL."""

    def __init__(self, database_url: str | None = None):
        self.database_url = database_url or _obter_database_url()
        with self._conectar() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS briques (
                    id SERIAL PRIMARY KEY,
                    nome TEXT NOT NULL,
                    notas TEXT,
                    compra DOUBLE PRECISION DEFAULT 0.0,
                    preco_desejado DOUBLE PRECISION DEFAULT 0.0,
                    possivel_lucro DOUBLE PRECISION DEFAULT 0.0,
                    venda DOUBLE PRECISION DEFAULT 0.0,
                    lucro DOUBLE PRECISION DEFAULT 0.0,
                    status TEXT DEFAULT 'Disponível',
                    arquivado INTEGER DEFAULT 0,
                    data_cadastro TEXT,
                    data_venda TEXT,
                    marca TEXT DEFAULT 'Geral'
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS pecas (
                    id SERIAL PRIMARY KEY,
                    brique_id INTEGER REFERENCES briques(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    valor DOUBLE PRECISION NOT NULL
                )
                """
            )

    @contextmanager
    def _conectar(self):
        """Abre a conexão, confirma transações e fecha cursor e conexão."""
        conn = psycopg.connect(self.database_url, row_factory=dict_row)
        try:
            with conn.cursor() as cur:
                yield cur
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def listar(self, arquivados: bool = False) -> list[Brique]:
        campos = (
            "id",
            "nome",
            "marca",
            "notas",
            "compra",
            "preco_desejado",
            "venda",
            "status",
        )
        with self._conectar() as cur:
            cur.execute(
                "SELECT * FROM briques WHERE arquivado = %s ORDER BY id DESC",
                (int(arquivados),),
            )
            linhas = cur.fetchall()
            resultado: list[Brique] = []
            for r in linhas:
                cur.execute(
                    "SELECT nome, valor FROM pecas WHERE brique_id = %s ORDER BY id ASC",
                    (r["id"],),
                )
                pecas_linhas = cur.fetchall()
                resultado.append(
                    Brique(
                        **{k: r[k] for k in campos},
                        arquivado=arquivados,
                        pecas=[Peca(p["nome"], float(p["valor"])) for p in pecas_linhas],
                    )
                )
            return resultado

    def salvar(self, b: Brique):
        """Insere um brique novo (id None) ou atualiza um existente."""
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        dados = (
            b.nome,
            b.marca,
            b.notas,
            b.compra,
            b.preco_desejado,
            b.possivel_lucro,
            b.venda,
            b.lucro,
            b.status,
        )
        with self._conectar() as cur:
            if b.id is None:
                cur.execute(
                    """
                    INSERT INTO briques (
                        nome, marca, notas, compra, preco_desejado,
                        possivel_lucro, venda, lucro, status, data_cadastro
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (*dados, agora),
                )
                b.id = cur.fetchone()["id"]
            else:
                cur.execute(
                    """
                    UPDATE briques
                    SET nome=%s, marca=%s, notas=%s, compra=%s, preco_desejado=%s,
                        possivel_lucro=%s, venda=%s, lucro=%s, status=%s
                    WHERE id=%s
                    """,
                    (*dados, b.id),
                )

            cur.execute(
                """
                UPDATE briques
                SET data_venda = CASE
                    WHEN status = 'Vendido' THEN COALESCE(NULLIF(data_venda, ''), %s)
                    ELSE NULL
                END
                WHERE id = %s
                """,
                (agora, b.id),
            )
            cur.execute("DELETE FROM pecas WHERE brique_id = %s", (b.id,))
            if b.pecas:
                cur.executemany(
                    "INSERT INTO pecas (brique_id, nome, valor) VALUES (%s, %s, %s)",
                    [(b.id, p.nome, p.valor) for p in b.pecas],
                )

    def arquivar(self, brique_id: int, arquivado: bool = True):
        with self._conectar() as cur:
            cur.execute(
                "UPDATE briques SET arquivado = %s WHERE id = %s",
                (int(arquivado), brique_id),
            )
