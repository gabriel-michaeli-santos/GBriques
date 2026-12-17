"""Camada Model: regras de negócio, otimizações, multi-usuário e persistência em PostgreSQL."""
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
from datetime import datetime
import os

import psycopg
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row


class IDJaExisteError(Exception):
    """Lançada quando o usuário tenta inserir um ID já cadastrado."""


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
    """Um custo extra agregado a um brique, podendo indicar quem pagou."""

    nome: str
    valor: float
    pago_por: str = "Gabriel"


@dataclass
class Brique:
    """Um produto comprado para revender. Ele mesmo calcula seus valores."""

    nome: str
    marca: str = "Geral"
    condicao: str = "Usado - Bom"
    sku: str = ""
    quantidade: int = 1
    notas: str = ""
    compra: float = 0.0
    comprado_por: str = "Gabriel"
    divisao_compra: str = ""
    preco_desejado: float = 0.0
    venda: float = 0.0
    taxa_venda: float = 0.0
    canal_venda: str = ""
    forma_pagamento: str = ""
    comprador_nome: str = ""
    status: str = "Disponível"
    arquivado: bool = False
    id: int | None = None
    data_cadastro: str = ""
    data_venda: str = ""
    pecas: list[Peca] = field(default_factory=list)
    imagem_bytes: bytes | None = None
    imagem_mime: str | None = None

    @property
    def qtd(self) -> int:
        return max(1, int(self.quantidade or 1))

    @property
    def vendido(self) -> bool:
        return self.status == "Vendido"

    @property
    def custo_extras(self) -> float:
        return sum(float(p.valor or 0.0) for p in self.pecas)

    @property
    def custo_total(self) -> float:
        return float(self.compra or 0.0) + self.custo_extras

    @property
    def custo_unitario(self) -> float:
        return self.custo_total / self.qtd

    @property
    def lucro_previsto(self) -> float:
        return float(self.preco_desejado or 0.0) - self.custo_total - float(self.taxa_venda or 0.0)

    @property
    def possivel_lucro(self) -> float:
        return self.lucro_previsto

    @property
    def lucro_real(self) -> float:
        if not self.vendido:
            return 0.0
        return float(self.venda or 0.0) - self.custo_total - float(self.taxa_venda or 0.0)

    @property
    def lucro(self) -> float:
        return self.lucro_real

    @property
    def margem_pct(self) -> float:
        if self.custo_total <= 0:
            return 0.0
        base_lucro = self.lucro_real if self.vendido else self.lucro_previsto
        return (base_lucro / self.custo_total) * 100.0

    def compras_por_pessoa(self) -> dict[str, float]:
        """Retorna quanto cada pessoa pagou na compra base do brique."""
        dono = (self.comprado_por or "Gabriel").strip() or "Gabriel"
        raw = (self.divisao_compra or "").strip()
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    limpo: dict[str, float] = {}
                    for k, v in parsed.items():
                        nome_k = str(k or "").strip()
                        val_v = float(v or 0.0)
                        if nome_k and val_v > 0:
                            limpo[nome_k] = limpo.get(nome_k, 0.0) + val_v
                    if limpo:
                        return limpo
            except Exception:
                pass
        if float(self.compra or 0.0) > 0:
            return {dono: float(self.compra)}
        return {}

    def gastos_por_pessoa(self) -> dict[str, float]:
        """Soma quanto cada pessoa gastou neste brique (compra dividida/base + peças extras)."""
        totais: dict[str, float] = {}
        dono = (self.comprado_por or "Gabriel").strip() or "Gabriel"
        for pessoa_c, valor_c in self.compras_por_pessoa().items():
            if valor_c > 0:
                totais[pessoa_c] = totais.get(pessoa_c, 0.0) + valor_c
        for p in self.pecas:
            pagador = (p.pago_por or dono).strip() or dono
            if float(p.valor or 0.0) > 0:
                totais[pagador] = totais.get(pagador, 0.0) + float(p.valor)
        return totais

    def participacao_lucro(self) -> list[tuple[str, float, float, float]]:
        """Retorna lista de (pessoa, peso_0_a_1, lucro_previsto_parte, lucro_real_parte)."""
        gastos = self.gastos_por_pessoa()
        total_g = sum(gastos.values())
        lp = 0.0 if self.vendido else float(self.lucro_previsto)
        lr = float(self.lucro_real) if self.vendido else 0.0
        if total_g <= 0 or not gastos:
            return []
        saida: list[tuple[str, float, float, float]] = []
        for pessoa_g, val_g in gastos.items():
            peso = val_g / total_g
            saida.append((pessoa_g, peso, lp * peso, lr * peso))
        return saida


class GerenciadorBriques:
    """Salva e carrega os briques no PostgreSQL com suporte a sócios/pessoas e auditoria."""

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
                    marca TEXT DEFAULT 'Geral',
                    condicao TEXT DEFAULT 'Usado - Bom',
                    quantidade INTEGER DEFAULT 1,
                    imagem_bytes BYTEA,
                    imagem_mime TEXT,
                    sku TEXT DEFAULT '',
                    comprado_por TEXT DEFAULT 'Gabriel',
                    taxa_venda DOUBLE PRECISION DEFAULT 0.0,
                    canal_venda TEXT DEFAULT '',
                    forma_pagamento TEXT DEFAULT '',
                    comprador_nome TEXT DEFAULT ''
                )
                """
            )
            alteracoes_briques = [
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS condicao TEXT DEFAULT 'Usado - Bom'",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS quantidade INTEGER DEFAULT 1",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS imagem_bytes BYTEA",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS imagem_mime TEXT",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS sku TEXT DEFAULT ''",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS comprado_por TEXT DEFAULT 'Gabriel'",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS taxa_venda DOUBLE PRECISION DEFAULT 0.0",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS canal_venda TEXT DEFAULT ''",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS forma_pagamento TEXT DEFAULT ''",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS comprador_nome TEXT DEFAULT ''",
                "ALTER TABLE briques ADD COLUMN IF NOT EXISTS divisao_compra TEXT DEFAULT ''",
            ]
            for sql in alteracoes_briques:
                cur.execute(sql)

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS pecas (
                    id SERIAL PRIMARY KEY,
                    brique_id INTEGER REFERENCES briques(id) ON DELETE CASCADE,
                    nome TEXT NOT NULL,
                    valor DOUBLE PRECISION NOT NULL,
                    pago_por TEXT DEFAULT 'Gabriel'
                )
                """
            )
            cur.execute(
                "ALTER TABLE pecas ADD COLUMN IF NOT EXISTS pago_por TEXT DEFAULT 'Gabriel'"
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS marcas (
                    id SERIAL PRIMARY KEY,
                    nome TEXT UNIQUE NOT NULL
                )
                """
            )
            cur.execute(
                "INSERT INTO marcas (nome) VALUES ('Geral') ON CONFLICT (nome) DO NOTHING"
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS pessoas (
                    id SERIAL PRIMARY KEY,
                    nome TEXT UNIQUE NOT NULL
                )
                """
            )
            cur.execute(
                "INSERT INTO pessoas (nome) VALUES ('Gabriel') ON CONFLICT (nome) DO NOTHING"
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS historico (
                    id SERIAL PRIMARY KEY,
                    brique_id INTEGER,
                    brique_nome TEXT,
                    usuario TEXT DEFAULT 'Sistema',
                    acao TEXT NOT NULL,
                    detalhes TEXT,
                    data_hora TEXT NOT NULL
                )
                """
            )

    @contextmanager
    def _conectar(self):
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

    def _registrar_evento(
        self,
        cur,
        brique_id: int | None,
        brique_nome: str,
        usuario: str,
        acao: str,
        detalhes: str = "",
    ):
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            """
            INSERT INTO historico (brique_id, brique_nome, usuario, acao, detalhes, data_hora)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (brique_id, brique_nome, (usuario or "Gabriel").strip(), acao, detalhes, agora),
        )

    def listar_marcas(self) -> list[str]:
        with self._conectar() as cur:
            cur.execute(
                """
                SELECT nome FROM (
                    SELECT DISTINCT TRIM(nome) AS nome FROM (
                        SELECT nome FROM marcas
                        UNION
                        SELECT marca AS nome FROM briques WHERE marca IS NOT NULL AND TRIM(marca) <> ''
                    ) u
                    WHERE TRIM(nome) <> ''
                ) d
                ORDER BY LOWER(nome) ASC
                """
            )
            return [r["nome"] for r in cur.fetchall() if r["nome"]]

    def listar_pessoas(self) -> list[str]:
        with self._conectar() as cur:
            cur.execute(
                """
                SELECT nome
                FROM (
                    SELECT DISTINCT TRIM(nome) AS nome
                    FROM pessoas
                    WHERE nome IS NOT NULL AND TRIM(nome) <> ''
                ) p_dist
                ORDER BY LOWER(nome) ASC
                """
            )
            return [r["nome"] for r in cur.fetchall() if r["nome"]]

    def adicionar_pessoa(self, nome: str):
        nome_limpo = (nome or "").strip()
        if not nome_limpo:
            return
        with self._conectar() as cur:
            cur.execute(
                "INSERT INTO pessoas (nome) VALUES (%s) ON CONFLICT (nome) DO NOTHING",
                (nome_limpo,),
            )

    def remover_pessoa(self, nome: str, substituir_por: str | None = None):
        nome_limpo = (nome or "").strip()
        if not nome_limpo:
            return
        alvo_subst = (substituir_por or "").strip()
        alvo_final = alvo_subst if (alvo_subst and alvo_subst.lower() != nome_limpo.lower()) else ""
        with self._conectar() as cur:
            cur.execute(
                "DELETE FROM pessoas WHERE LOWER(TRIM(nome)) = LOWER(%s)",
                (nome_limpo,),
            )
            if alvo_final:
                cur.execute(
                    "INSERT INTO pessoas (nome) VALUES (%s) ON CONFLICT (nome) DO NOTHING",
                    (alvo_final,),
                )

            cur.execute("SELECT id, comprado_por, divisao_compra FROM briques")
            linhas_b = cur.fetchall()
            for rb in linhas_b:
                comp_atual = (rb.get("comprado_por") or "").strip()
                partes_comp = [pt.strip() for pt in comp_atual.split("+") if pt.strip()]
                if any(pt.lower() == nome_limpo.lower() for pt in partes_comp):
                    novas_partes = []
                    for pt in partes_comp:
                        if pt.lower() == nome_limpo.lower():
                            if alvo_final and alvo_final.lower() not in [x.lower() for x in novas_partes]:
                                novas_partes.append(alvo_final)
                        else:
                            if pt.lower() not in [x.lower() for x in novas_partes]:
                                novas_partes.append(pt)
                    novo_comp_str = " + ".join(novas_partes)
                    cur.execute(
                        "UPDATE briques SET comprado_por = %s WHERE id = %s",
                        (novo_comp_str, rb["id"]),
                    )

                div_raw = (rb.get("divisao_compra") or "").strip()
                if div_raw:
                    try:
                        parsed_div = json.loads(div_raw)
                        if isinstance(parsed_div, dict):
                            novo_div: dict[str, float] = {}
                            for k_d, v_d in parsed_div.items():
                                k_str = str(k_d or "").strip()
                                val_f = float(v_d or 0.0)
                                if k_str.lower() == nome_limpo.lower():
                                    if alvo_final:
                                        novo_div[alvo_final] = novo_div.get(alvo_final, 0.0) + val_f
                                else:
                                    novo_div[k_str] = novo_div.get(k_str, 0.0) + val_f
                            novo_div_json = json.dumps(novo_div, ensure_ascii=False) if novo_div else ""
                            cur.execute(
                                "UPDATE briques SET divisao_compra = %s WHERE id = %s",
                                (novo_div_json, rb["id"]),
                            )
                    except Exception:
                        pass

            cur.execute("SELECT id, pago_por FROM pecas")
            for rp in cur.fetchall():
                pag_atual = (rp.get("pago_por") or "").strip()
                if pag_atual.lower() == nome_limpo.lower():
                    cur.execute(
                        "UPDATE pecas SET pago_por = %s WHERE id = %s",
                        (alvo_final, rp["id"]),
                    )

    def listar_historico(self, limite: int = 100) -> list[dict]:
        with self._conectar() as cur:
            cur.execute(
                """
                SELECT id, brique_id, brique_nome, usuario, acao, detalhes, data_hora
                FROM historico
                ORDER BY id DESC
                LIMIT %s
                """,
                (int(limite),),
            )
            return list(cur.fetchall())

    def listar(self, arquivados: bool = False) -> list[Brique]:
        with self._conectar() as cur:
            cur.execute(
                """
                SELECT id, nome, marca, condicao, sku, quantidade, notas,
                       compra, comprado_por, divisao_compra, preco_desejado, venda, taxa_venda,
                       canal_venda, forma_pagamento, comprador_nome,
                       status, data_cadastro, data_venda, imagem_bytes, imagem_mime
                FROM briques
                WHERE arquivado = %s
                ORDER BY id DESC
                """,
                (int(arquivados),),
            )
            linhas = cur.fetchall()
            if not linhas:
                return []

            ids = [r["id"] for r in linhas]
            cur.execute(
                """
                SELECT brique_id, nome, valor, pago_por
                FROM pecas
                WHERE brique_id = ANY(%s)
                ORDER BY id ASC
                """,
                (ids,),
            )
            pecas_por_brique: dict[int, list[Peca]] = {bid: [] for bid in ids}
            for p in cur.fetchall():
                pecas_por_brique[p["brique_id"]].append(
                    Peca(p["nome"], float(p["valor"]), p.get("pago_por") or "Gabriel")
                )

            resultado: list[Brique] = []
            for r in linhas:
                img_raw = r.get("imagem_bytes")
                img_bytes = bytes(img_raw) if img_raw is not None else None
                resultado.append(
                    Brique(
                        id=r["id"],
                        nome=r["nome"],
                        marca=r.get("marca") or "Geral",
                        condicao=r.get("condicao") or "Usado - Bom",
                        sku=r.get("sku") or "",
                        quantidade=max(1, int(r.get("quantidade") or 1)),
                        notas=r.get("notas") or "",
                        compra=float(r.get("compra") or 0.0),
                        comprado_por=r.get("comprado_por") or "Gabriel",
                        divisao_compra=r.get("divisao_compra") or "",
                        preco_desejado=float(r.get("preco_desejado") or 0.0),
                        venda=float(r.get("venda") or 0.0),
                        taxa_venda=float(r.get("taxa_venda") or 0.0),
                        canal_venda=r.get("canal_venda") or "",
                        forma_pagamento=r.get("forma_pagamento") or "",
                        comprador_nome=r.get("comprador_nome") or "",
                        status=r.get("status") or "Disponível",
                        arquivado=arquivados,
                        data_cadastro=r.get("data_cadastro") or "",
                        data_venda=r.get("data_venda") or "",
                        pecas=pecas_por_brique.get(r["id"], []),
                        imagem_bytes=img_bytes,
                        imagem_mime=r.get("imagem_mime"),
                    )
                )
            return resultado

    def salvar(
        self,
        b: Brique,
        id_manual: int | None = None,
        editando: bool = False,
        manter_imagem_existente: bool = True,
        usuario_acao: str = "Gabriel",
    ):
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        marca_limpa = (b.marca or "Geral").strip() or "Geral"
        condicao_limpa = (b.condicao or "Usado - Bom").strip() or "Usado - Bom"
        comprador_item = (b.comprado_por or "Gabriel").strip() or "Gabriel"
        qtd_limpa = max(1, int(b.quantidade or 1))
        dados = (
            b.nome,
            marca_limpa,
            condicao_limpa,
            (b.sku or "").strip(),
            qtd_limpa,
            b.notas,
            b.compra,
            comprador_item,
            (b.divisao_compra or "").strip(),
            b.preco_desejado,
            b.lucro_previsto,
            b.venda,
            b.taxa_venda,
            (b.canal_venda or "").strip(),
            (b.forma_pagamento or "").strip(),
            (b.comprador_nome or "").strip(),
            b.lucro_real,
            b.status,
        )
        with self._conectar() as cur:
            cur.execute(
                "INSERT INTO marcas (nome) VALUES (%s) ON CONFLICT (nome) DO NOTHING",
                (marca_limpa,),
            )
            cur.execute(
                "INSERT INTO pessoas (nome) VALUES (%s) ON CONFLICT (nome) DO NOTHING",
                (comprador_item,),
            )
            for p in b.pecas:
                pag = (p.pago_por or comprador_item).strip() or comprador_item
                cur.execute(
                    "INSERT INTO pessoas (nome) VALUES (%s) ON CONFLICT (nome) DO NOTHING",
                    (pag,),
                )

            if not editando:
                try:
                    if id_manual is not None:
                        cur.execute(
                            """
                            INSERT INTO briques (
                                id, nome, marca, condicao, sku, quantidade, notas,
                                compra, comprado_por, divisao_compra, preco_desejado, possivel_lucro,
                                venda, taxa_venda, canal_venda, forma_pagamento, comprador_nome,
                                lucro, status, data_cadastro, imagem_bytes, imagem_mime
                            )
                            VALUES (
                                %s, %s, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s
                            )
                            RETURNING id
                            """,
                            (
                                int(id_manual),
                                *dados,
                                agora,
                                b.imagem_bytes,
                                b.imagem_mime,
                            ),
                        )
                        b.id = cur.fetchone()["id"]
                        cur.execute(
                            """
                            SELECT setval(
                                pg_get_serial_sequence('briques', 'id'),
                                COALESCE((SELECT MAX(id) FROM briques), 1),
                                true
                            )
                            """
                        )
                    else:
                        cur.execute("SELECT id FROM briques ORDER BY id ASC")
                        ids_existentes = {int(r["id"]) for r in cur.fetchall() if r["id"] is not None}
                        prox_id = 1
                        while prox_id in ids_existentes:
                            prox_id += 1
                        cur.execute(
                            """
                            INSERT INTO briques (
                                id, nome, marca, condicao, sku, quantidade, notas,
                                compra, comprado_por, divisao_compra, preco_desejado, possivel_lucro,
                                venda, taxa_venda, canal_venda, forma_pagamento, comprador_nome,
                                lucro, status, data_cadastro, imagem_bytes, imagem_mime
                            )
                            VALUES (
                                %s, %s, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s,
                                %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s
                            )
                            RETURNING id
                            """,
                            (prox_id, *dados, agora, b.imagem_bytes, b.imagem_mime),
                        )
                        b.id = cur.fetchone()["id"]
                        cur.execute(
                            """
                            SELECT setval(
                                pg_get_serial_sequence('briques', 'id'),
                                COALESCE((SELECT MAX(id) FROM briques), 1),
                                true
                            )
                            """
                        )
                except UniqueViolation as exc:
                    raise IDJaExisteError(f"Já existe um brique com o ID {id_manual}.") from exc
                b.id = novo_id_alvo
                cur.execute(
                    """
                    SELECT setval(
                        pg_get_serial_sequence('briques', 'id'),
                        COALESCE((SELECT MAX(id) FROM briques), 1),
                        true
                    )
                    """
                )
                self._registrar_evento(
                    cur,
                    b.id,
                    b.nome,
                    usuario_acao,
                    "Criado",
                    f"Qtd: {qtd_limpa} | Compra: R$ {b.compra:.2f} ({comprador_item}) | Status: {b.status}",
                )
            else:
                novo_id_alvo = int(id_manual) if (id_manual is not None and int(id_manual) > 0) else int(b.id)
                if novo_id_alvo != int(b.id):
                    cur.execute(
                        "SELECT id FROM briques WHERE id = %s AND id <> %s",
                        (novo_id_alvo, int(b.id)),
                    )
                    if cur.fetchone():
                        raise IDJaExisteError(f"Já existe um brique com o ID {novo_id_alvo}.")
                    cur.execute(
                        "UPDATE pecas SET brique_id = %s WHERE brique_id = %s",
                        (novo_id_alvo, int(b.id)),
                    )
                    cur.execute(
                        "UPDATE historico SET brique_id = %s WHERE brique_id = %s",
                        (novo_id_alvo, int(b.id)),
                    )
                if b.imagem_bytes is not None:
                    cur.execute(
                        """
                        UPDATE briques
                        SET id=%s, nome=%s, marca=%s, condicao=%s, sku=%s, quantidade=%s, notas=%s,
                            compra=%s, comprado_por=%s, divisao_compra=%s, preco_desejado=%s, possivel_lucro=%s,
                            venda=%s, taxa_venda=%s, canal_venda=%s, forma_pagamento=%s,
                            comprador_nome=%s, lucro=%s, status=%s,
                            imagem_bytes=%s, imagem_mime=%s
                        WHERE id=%s
                        """,
                        (novo_id_alvo, *dados, b.imagem_bytes, b.imagem_mime, b.id),
                    )
                elif manter_imagem_existente:
                    cur.execute(
                        """
                        UPDATE briques
                        SET id=%s, nome=%s, marca=%s, condicao=%s, sku=%s, quantidade=%s, notas=%s,
                            compra=%s, comprado_por=%s, divisao_compra=%s, preco_desejado=%s, possivel_lucro=%s,
                            venda=%s, taxa_venda=%s, canal_venda=%s, forma_pagamento=%s,
                            comprador_nome=%s, lucro=%s, status=%s
                        WHERE id=%s
                        """,
                        (novo_id_alvo, *dados, b.id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE briques
                        SET id=%s, nome=%s, marca=%s, condicao=%s, sku=%s, quantidade=%s, notas=%s,
                            compra=%s, comprado_por=%s, divisao_compra=%s, preco_desejado=%s, possivel_lucro=%s,
                            venda=%s, taxa_venda=%s, canal_venda=%s, forma_pagamento=%s,
                            comprador_nome=%s, lucro=%s, status=%s,
                            imagem_bytes=NULL, imagem_mime=NULL
                        WHERE id=%s
                        """,
                        (novo_id_alvo, *dados, b.id),
                    )
                self._registrar_evento(
                    cur,
                    b.id,
                    b.nome,
                    usuario_acao,
                    "Editado",
                    f"Qtd: {qtd_limpa} | Compra: R$ {b.compra:.2f} | Status: {b.status} | Venda: R$ {b.venda:.2f}",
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
                    "INSERT INTO pecas (brique_id, nome, valor, pago_por) VALUES (%s, %s, %s, %s)",
                    [
                        (b.id, p.nome, p.valor, (p.pago_por or comprador_item).strip() or comprador_item)
                        for p in b.pecas
                    ],
                )

    def marcar_vendido(
        self,
        brique_id: int,
        valor_venda: float,
        taxa_venda: float = 0.0,
        canal_venda: str = "",
        forma_pagamento: str = "",
        comprador_nome: str = "",
        usuario_acao: str = "Gabriel",
    ):
        agora = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._conectar() as cur:
            cur.execute(
                """
                SELECT nome, compra,
                       COALESCE((SELECT SUM(valor) FROM pecas WHERE brique_id = briques.id), 0.0) AS extras
                FROM briques WHERE id = %s
                """,
                (int(brique_id),),
            )
            row = cur.fetchone()
            nome_item = row["nome"] if row else f"#{brique_id}"
            custo = (float(row["compra"] or 0.0) + float(row["extras"] or 0.0)) if row else 0.0
            lucro_calc = float(valor_venda) - custo - float(taxa_venda or 0.0)
            cur.execute(
                """
                UPDATE briques
                SET status = 'Vendido',
                    venda = %s,
                    taxa_venda = %s,
                    canal_venda = %s,
                    forma_pagamento = %s,
                    comprador_nome = %s,
                    lucro = %s,
                    data_venda = COALESCE(NULLIF(data_venda, ''), %s)
                WHERE id = %s
                """,
                (
                    float(valor_venda),
                    float(taxa_venda or 0.0),
                    (canal_venda or "").strip(),
                    (forma_pagamento or "").strip(),
                    (comprador_nome or "").strip(),
                    lucro_calc,
                    agora,
                    int(brique_id),
                ),
            )
            self._registrar_evento(
                cur,
                int(brique_id),
                nome_item,
                usuario_acao,
                "Vendido",
                f"Venda: R$ {float(valor_venda):.2f} | Taxa: R$ {float(taxa_venda or 0.0):.2f} | Canal: {canal_venda or '-'}",
            )

    def reverter_venda(self, brique_id: int, usuario_acao: str = "Gabriel"):
        """Reverte um item vendido de volta para Disponível, limpando dados de venda."""
        with self._conectar() as cur:
            cur.execute("SELECT nome, venda FROM briques WHERE id = %s", (int(brique_id),))
            row = cur.fetchone()
            nome_item = row["nome"] if row else f"#{brique_id}"
            venda_antiga = float(row["venda"] or 0.0) if row else 0.0
            cur.execute(
                """
                UPDATE briques
                SET status = 'Disponível',
                    venda = 0.0,
                    taxa_venda = 0.0,
                    canal_venda = '',
                    forma_pagamento = '',
                    comprador_nome = '',
                    lucro = 0.0,
                    data_venda = NULL
                WHERE id = %s
                """,
                (int(brique_id),),
            )
            self._registrar_evento(
                cur,
                int(brique_id),
                nome_item,
                usuario_acao,
                "Venda revertida",
                f"Voltou para Disponível (venda anterior: R$ {venda_antiga:.2f})",
            )

    def mover_para_lixeira(self, brique_id: int, usuario_acao: str = "Gabriel"):
        """Move o brique para a lixeira (arquivado=1) podendo ser recuperado depois."""
        with self._conectar() as cur:
            cur.execute("SELECT nome FROM briques WHERE id = %s", (int(brique_id),))
            row = cur.fetchone()
            nome_item = row["nome"] if row else f"#{brique_id}"
            cur.execute(
                "UPDATE briques SET arquivado = 1 WHERE id = %s",
                (int(brique_id),),
            )
            self._registrar_evento(
                cur, int(brique_id), nome_item, usuario_acao, "Movido p/ lixeira", "Pode ser recuperado"
            )

    def restaurar_lixeira(self, brique_id: int, usuario_acao: str = "Gabriel"):
        """Restaura um brique da lixeira (arquivado=0) de volta para a lista principal."""
        with self._conectar() as cur:
            cur.execute("SELECT nome FROM briques WHERE id = %s", (int(brique_id),))
            row = cur.fetchone()
            nome_item = row["nome"] if row else f"#{brique_id}"
            cur.execute(
                "UPDATE briques SET arquivado = 0 WHERE id = %s",
                (int(brique_id),),
            )
            self._registrar_evento(
                cur, int(brique_id), nome_item, usuario_acao, "Recuperado", "Voltou da lixeira"
            )

    def excluir(self, brique_id: int, usuario_acao: str = "Gabriel", permanente: bool = False):
        """Exclui definitivamente da base (ou move para lixeira se permanente=False)."""
        if not permanente:
            self.mover_para_lixeira(brique_id, usuario_acao=usuario_acao)
            return
        with self._conectar() as cur:
            cur.execute("SELECT nome FROM briques WHERE id = %s", (int(brique_id),))
            row = cur.fetchone()
            nome_item = row["nome"] if row else f"#{brique_id}"
            cur.execute("DELETE FROM briques WHERE id = %s", (int(brique_id),))
            self._registrar_evento(
                cur, int(brique_id), nome_item, usuario_acao, "Excluído permanentemente", ""
            )