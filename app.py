"""Camada View: interface web em Streamlit (V11 - Mobile First). Rode com: streamlit run app.py"""
from io import BytesIO
import json

import pandas as pd
import streamlit as st
from PIL import Image, ImageOps

from model import Brique, GerenciadorBriques, IDJaExisteError, Peca

st.set_page_config(page_title="gbriques", page_icon="📦", layout="wide")
st.markdown(
    """
    <meta name="google" content="notranslate">
    <style>
    /* Evita que tradutores automáticos alterem nós do DOM do React/Streamlit */
    html, body, [data-testid="stAppViewContainer"] { translate: no; }
    </style>
    """,
    unsafe_allow_html=True,
)
st.session_state.setdefault("versao", 0)
st.session_state.setdefault("aba_ativa", "Meus briques")
st.session_state.setdefault("ir_para_aba", None)

# Aplica troca de aba pendente ANTES de instanciar o st.radio(key="aba_ativa")
if st.session_state["ir_para_aba"]:
    st.session_state["aba_ativa"] = st.session_state["ir_para_aba"]
    st.session_state["ir_para_aba"] = None
st.session_state.setdefault("item_edicao_id", None)
st.session_state.setdefault("item_detalhe_mobile_id", None)
st.session_state.setdefault("rascunho_duplicar", None)
st.session_state.setdefault("_refresh", 0)
st.session_state.setdefault("modo_visualizacao", "📱 Celular")

CONDICOES_PADRAO = [
    "Usado - Bom",
    "Usado - Marcas de uso",
    "Novo / Lacrado",
    "Para reparo / revisão",
]
CANAIS_PADRAO = ["", "OLX", "Facebook Marketplace", "Mercado Livre", "Direto / WhatsApp", "Outro"]
PAGAMENTOS_PADRAO = [
    "",
    "Pix",
    "Dinheiro",
    "Cartão",
    "Troca",
    "Troca + volta",
    "Troca - volta",
    "Misto",
]


@st.cache_resource
def obter_banco() -> GerenciadorBriques:
    return GerenciadorBriques()


@st.cache_data(ttl=30, show_spinner=False)
def carregar_itens_cacheados(db_url: str, _refresh: int) -> list[Brique]:
    return GerenciadorBriques(db_url).listar(arquivados=False)


@st.cache_data(ttl=30, show_spinner=False)
def carregar_lixeira_cacheada(db_url: str, _refresh: int) -> list[Brique]:
    return GerenciadorBriques(db_url).listar(arquivados=True)


@st.cache_data(ttl=30, show_spinner=False)
def carregar_pessoas_cacheadas(db_url: str, _refresh: int) -> list[str]:
    return GerenciadorBriques(db_url).listar_pessoas()


@st.cache_data(ttl=30, show_spinner=False)
def carregar_historico_cacheado(db_url: str, _refresh: int) -> list[dict]:
    return GerenciadorBriques(db_url).listar_historico(limite=150)


def recarregar_dados():
    st.cache_data.clear()
    st.session_state["_refresh"] += 1


def comprimir_imagem(uploaded_file, max_lado: int = 1280, qualidade: int = 82) -> tuple[bytes, str]:
    raw = uploaded_file.getvalue()
    try:
        img = Image.open(BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            fundo = Image.new("RGB", img.size, (255, 255, 255))
            if img.mode == "P":
                img = img.convert("RGBA")
            alpha = img.split()[-1] if "A" in img.getbands() else None
            fundo.paste(img.convert("RGB"), mask=alpha)
            img = fundo
        elif img.mode != "RGB":
            img = img.convert("RGB")
        img.thumbnail((max_lado, max_lado))
        out = BytesIO()
        img.save(out, format="JPEG", quality=qualidade, optimize=True)
        return out.getvalue(), "image/jpeg"
    except Exception:
        return raw, (uploaded_file.type or "image/jpeg")


def reais(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def renderizar_exclusao_rapida(item_sel: Brique, banco_ref: GerenciadorBriques, prefixo: str):
    """Exibe confirmação 'Tem certeza que você quer excluir?' e envia para a lixeira."""
    confirmar = st.checkbox(
        "Tem certeza que você quer excluir?",
        key=f"conf-rapida-{prefixo}-{item_sel.id}",
    )
    if st.button(
        "🗑️ Excluir brique",
        key=f"btn-exc-rapida-{prefixo}-{item_sel.id}",
        type="secondary",
        disabled=not confirmar,
        width="stretch",
    ):
        banco_ref.mover_para_lixeira(
            item_sel.id, usuario_acao=st.session_state["usuario_atual"]
        )
        if st.session_state.get("item_edicao_id") == item_sel.id:
            st.session_state["item_edicao_id"] = None
        if st.session_state.get("item_detalhe_mobile_id") == item_sel.id:
            st.session_state["item_detalhe_mobile_id"] = None
        recarregar_dados()
        st.rerun()


def mostrar_painel_detalhe(item_sel: Brique, banco_ref: GerenciadorBriques, is_mobile: bool):
    """Exibe foto, detalhes, botões rápidos (Editar / Duplicar / Marcar vendido)."""
    st.divider()
    st.subheader(f"#{item_sel.id} — {item_sel.nome}")
    if is_mobile:
        if item_sel.imagem_bytes:
            st.image(
                item_sel.imagem_bytes,
                caption=f"{item_sel.nome} ({item_sel.condicao})",
                width="stretch",
            )
        col_img, col_info = None, st.container()
    else:
        col_img, col_info = st.columns([1, 2])
        with col_img:
            if item_sel.imagem_bytes:
                st.image(
                    item_sel.imagem_bytes,
                    caption=f"{item_sel.nome} ({item_sel.condicao})",
                    width="stretch",
                )
            else:
                st.info("Sem foto cadastrada para este item.")

    with col_info:
        st.write(
            f"**Marca:** {item_sel.marca} | **Condição:** {item_sel.condicao} | **Qtd:** {item_sel.qtd}"
        )
        datas_info = []
        if item_sel.data_cadastro:
            datas_info.append(f"Cad.: {item_sel.data_cadastro[:16]}")
        if item_sel.vendido and item_sel.data_venda:
            datas_info.append(f"Vendido em: {item_sel.data_venda[:16]}")
        st.write(
            f"**Status:** {item_sel.status} | **Comprado por:** {item_sel.comprado_por}"
            + (f" | **SKU:** {item_sel.sku}" if item_sel.sku else "")
        )
        if datas_info:
            st.caption(" • ".join(datas_info))
        st.write(
            f"**Custo:** {reais(item_sel.custo_total)} | "
            f"**Alvo:** {reais(item_sel.preco_desejado)} | "
            f"**Venda:** {reais(item_sel.venda)}"
            + (f" | **Taxas:** {reais(item_sel.taxa_venda)}" if item_sel.taxa_venda > 0 else "")
        )
        st.write(
            f"**Lucro previsto:** {reais(item_sel.lucro_previsto)} | "
            f"**Lucro real:** {reais(item_sel.lucro_real)} | "
            f"**Margem:** {item_sel.margem_pct:.1f}%"
        )
        partes_lucro = item_sel.participacao_lucro()
        if len(partes_lucro) > 1:
            if item_sel.vendido:
                resumo_div = " • ".join(
                    f"{p}: {reais(lr_p)} ({peso_p*100:.0f}%)"
                    for p, peso_p, _, lr_p in partes_lucro
                )
                st.caption(f"Divisão do lucro real: {resumo_div}")
            else:
                resumo_div = " • ".join(
                    f"{p}: {reais(lp_p)} ({peso_p*100:.0f}%)"
                    for p, peso_p, lp_p, _ in partes_lucro
                )
                st.caption(f"Divisão do lucro previsto: {resumo_div}")
        if item_sel.canal_venda or item_sel.forma_pagamento or item_sel.comprador_nome:
            st.write(
                f"**Canal:** {item_sel.canal_venda or '—'} | "
                f"**Pagamento:** {item_sel.forma_pagamento or '—'} | "
                f"**Comprador:** {item_sel.comprador_nome or '—'}"
            )
        if item_sel.notas:
            st.write(f"**Notas:** {item_sel.notas}")
        if item_sel.pecas:
            st.write(
                "**Custos extras:** "
                + ", ".join(
                    f"{p.nome} ({reais(p.valor)} - {p.pago_por})" for p in item_sel.pecas
                )
            )

        col_btn_edit, col_btn_dup = st.columns(2)
        with col_btn_edit:
            if st.button(
                "✏️ Editar este brique",
                type="primary",
                width="stretch",
                key=f"btn-edit-{item_sel.id}",
            ):
                st.session_state["item_edicao_id"] = item_sel.id
                st.session_state["rascunho_duplicar"] = None
                st.session_state["ir_para_aba"] = "Cadastrar / editar"
                st.rerun()
        with col_btn_dup:
            if st.button(
                "📋 Duplicar brique",
                width="stretch",
                key=f"btn-dup-{item_sel.id}",
            ):
                st.session_state["rascunho_duplicar"] = Brique(
                    nome=f"{item_sel.nome} (cópia)",
                    marca=item_sel.marca,
                    condicao=item_sel.condicao,
                    sku="",
                    quantidade=item_sel.qtd,
                    notas=item_sel.notas,
                    compra=item_sel.compra,
                    comprado_por=st.session_state["usuario_atual"],
                    preco_desejado=item_sel.preco_desejado,
                    venda=0.0,
                    taxa_venda=0.0,
                    status="Disponível",
                    pecas=[Peca(p.nome, p.valor, p.pago_por) for p in item_sel.pecas],
                )
                st.session_state["item_edicao_id"] = None
                st.session_state["versao"] += 1
                st.session_state["ir_para_aba"] = "Cadastrar / editar"
                st.rerun()

        st.divider()
        col_esq_acao, col_dir_acao = st.columns([1.4, 1])
        with col_esq_acao:
            with st.container(key=f"acao-venda-box-{item_sel.id}"):
                if item_sel.vendido:
                    st.caption("Item marcado como vendido:")
                    if st.button(
                        "↩️ Reverter venda (voltar p/ Disponível)",
                        key=f"btn-rev-{item_sel.id}",
                        width="stretch",
                    ):
                        banco_ref.reverter_venda(
                            item_sel.id, usuario_acao=st.session_state["usuario_atual"]
                        )
                        st.session_state["item_detalhe_mobile_id"] = None
                        recarregar_dados()
                        st.rerun()
                else:
                    with st.expander("✅ Marcar como vendido (baixa rápida)", expanded=False):
                        with st.form(f"venda-rapida-{item_sel.id}"):
                            cv1, cv2 = st.columns(2)
                            with cv1:
                                valor_venda_rapida = st.number_input(
                                    "Valor da venda (R$)",
                                    min_value=0.0,
                                    value=float(item_sel.preco_desejado) if item_sel.preco_desejado > 0 else None,
                                    step=10.0,
                                    placeholder="0,00",
                                )
                                canal_rapido = st.selectbox("Canal de venda", CANAIS_PADRAO)
                            with cv2:
                                taxa_rapida = st.number_input(
                                    "Taxa / frete (R$)",
                                    min_value=0.0,
                                    value=None,
                                    step=5.0,
                                    placeholder="0,00",
                                )
                                pag_rapido = st.selectbox("Forma de pagamento", PAGAMENTOS_PADRAO)
                            comp_rapido = st.text_input("Nome do comprador (opcional)", value="")
                            confirmar_venda = st.form_submit_button("✅ Confirmar venda", type="primary")
                        if confirmar_venda:
                            banco_ref.marcar_vendido(
                                item_sel.id,
                                float(valor_venda_rapida) if valor_venda_rapida is not None else 0.0,
                                float(taxa_rapida) if taxa_rapida is not None else 0.0,
                                canal_rapido,
                                pag_rapido,
                                comp_rapido,
                                usuario_acao=st.session_state["usuario_atual"],
                            )
                            recarregar_dados()
                            st.rerun()

        with col_dir_acao:
            with st.expander("🗑️ Excluir brique", expanded=False):
                renderizar_exclusao_rapida(item_sel, banco_ref, prefixo="detalhe")


banco = obter_banco()
pessoas = carregar_pessoas_cacheadas(banco.database_url, st.session_state["_refresh"])
st.session_state.setdefault("usuario_atual", pessoas[0] if pessoas else "Gabriel")
if st.session_state["usuario_atual"] not in pessoas:
    st.session_state["usuario_atual"] = pessoas[0] if pessoas else "Gabriel"

col_titulo, col_user, col_modo, col_atualizar = st.columns([3.2, 1.8, 1.8, 1.2])
with col_titulo:
    st.title("📦 gbriques")
with col_user:
    opcoes_usuario = pessoas if pessoas else ["Geral"]
    if st.session_state.get("usuario_atual") not in opcoes_usuario:
        st.session_state["usuario_atual"] = opcoes_usuario[0]
    st.selectbox(
        "Quem está usando?",
        opcoes_usuario,
        key="usuario_atual",
    )
with col_modo:
    modo_visualizacao = st.radio(
        "Visualização",
        ["📱 Celular", "🖥️ Desktop"],
        key="modo_visualizacao",
        horizontal=True,
    )
with col_atualizar:
    st.write("")
    if st.button("🔄 Atualizar", width="stretch"):
        recarregar_dados()
        st.rerun()

is_mobile = modo_visualizacao == "📱 Celular"

itens = carregar_itens_cacheados(banco.database_url, st.session_state["_refresh"])
estoque = [b for b in itens if not b.vendido]
unidades_base = sum(b.qtd for b in estoque)
metrica_unid_placeholder = st.empty()

def renderizar_metrica_unidades(qtd_unid: int, rotulo_mob: str = "Unidades exibidas", rotulo_desk: str = "Unidades exibidas"):
    with metrica_unid_placeholder.container():
        if is_mobile:
            m1, m2 = st.columns(2)
            m1.metric("Investido", reais(sum(b.custo_total for b in estoque)))
            m2.metric(rotulo_mob, qtd_unid)
            m3, m4 = st.columns(2)
            m3.metric("Lucro previsto", reais(sum(b.lucro_previsto for b in estoque)))
            m4.metric("Lucro real", reais(sum(b.lucro_real for b in itens)))
        else:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Investido em estoque", reais(sum(b.custo_total for b in estoque)))
            c2.metric("Lucro previsto", reais(sum(b.lucro_previsto for b in estoque)))
            c3.metric("Lucro realizado", reais(sum(b.lucro_real for b in itens)))
            c4.metric(rotulo_desk, qtd_unid)

aba_selecionada = st.radio(
    "Navegação",
    ["Meus briques", "Cadastrar / editar", "Sócios & Gastos", "Lixeira", "Histórico"],
    key="aba_ativa",
    horizontal=True,
    label_visibility="collapsed",
)

if aba_selecionada in ("Cadastrar / editar", "Sócios & Gastos", "Histórico"):
    renderizar_metrica_unidades(0, "Unidades exibidas", "Unidades exibidas")
else:
    renderizar_metrica_unidades(unidades_base)
st.divider()

# ======================== ABA 1: MEUS BRIQUES ========================
if aba_selecionada == "Meus briques":
    busca = st.text_input("Buscar por ID, SKU, nome ou marca").strip().lower()

    if is_mobile:
        with st.expander("⚙️ Filtros e ordenação", expanded=False):
            marcas_filtro = ["Todas"] + banco.listar_marcas()
            pessoas_filtro = ["Todas"] + pessoas
            status = st.radio("Status", ["Todos", "Disponível", "Vendido"], horizontal=True)
            marca_filtro = st.selectbox("Filtrar por marca", marcas_filtro)
            pessoa_filtro = st.selectbox("Comprado por", pessoas_filtro)
            ordem = st.selectbox(
                "Ordenar por",
                ["ID (mais recente)", "ID (crescente)", "Nome (A → Z)", "Nome (Z → A)"],
            )
    else:
        marcas_filtro = ["Todas"] + banco.listar_marcas()
        pessoas_filtro = ["Todas"] + pessoas
        col_marca, col_pessoa, col_ordem = st.columns([1, 1, 1.2])
        with col_marca:
            marca_filtro = st.selectbox("Filtrar por marca", marcas_filtro)
        with col_pessoa:
            pessoa_filtro = st.selectbox("Comprado por", pessoas_filtro)
        with col_ordem:
            ordem = st.selectbox(
                "Ordenar por",
                ["ID (mais recente)", "ID (crescente)", "Nome (A → Z)", "Nome (Z → A)"],
            )
        status = st.radio("Status", ["Todos", "Disponível", "Vendido"], horizontal=True)

    filtrados = [
        b
        for b in itens
        if (
            not busca
            or busca in str(b.id)
            or busca in (b.sku or "").lower()
            or busca in b.nome.lower()
            or busca in b.marca.lower()
        )
        and (marca_filtro == "Todas" or b.marca.lower() == marca_filtro.lower())
        and (pessoa_filtro == "Todas" or b.comprado_por.lower() == pessoa_filtro.lower())
        and status in ("Todos", b.status)
    ]
    qtd_filtrada = sum(b.qtd for b in filtrados)
    if status == "Vendido":
        renderizar_metrica_unidades(qtd_filtrada, "Unidades vendidas", "Unidades vendidas")
    elif status == "Disponível":
        renderizar_metrica_unidades(qtd_filtrada, "Unidades disp.", "Unidades disponíveis")
    else:
        renderizar_metrica_unidades(qtd_filtrada, "Unidades exibidas", "Unidades exibidas")

    if ordem == "ID (mais recente)":
        filtrados = sorted(filtrados, key=lambda x: x.id or 0, reverse=True)
    elif ordem == "ID (crescente)":
        filtrados = sorted(filtrados, key=lambda x: x.id or 0)
    elif ordem == "Nome (A → Z)":
        filtrados = sorted(filtrados, key=lambda x: x.nome.lower())
    elif ordem == "Nome (Z → A)":
        filtrados = sorted(filtrados, key=lambda x: x.nome.lower(), reverse=True)

    if filtrados:
        if is_mobile:
            formato_lista = st.radio(
                "Formato no celular",
                ["🃏 Cards (toque fácil)", "📋 Tabela enxuta"],
                horizontal=True,
                label_visibility="collapsed",
            )
            if formato_lista == "🃏 Cards (toque fácil)":
                for b in filtrados:
                    with st.container(border=True, key=f"card-mob-{b.id}"):
                        ct1, ct2 = st.columns([3, 1.3])
                        with ct1:
                            icone_foto = " 📷" if b.imagem_bytes else ""
                            st.markdown(f"**#{b.id} — {b.nome}**{icone_foto}")
                            st.caption(
                                f"{b.marca} • Qtd: {b.qtd} • {b.status} • {b.comprado_por}"
                            )
                        with ct2:
                            valor_exib = b.venda if b.vendido else b.preco_desejado
                            lucro_exib = b.lucro_real if b.vendido else b.lucro_previsto
                            st.markdown(f"**{reais(valor_exib)}**")
                            st.caption(f"Lucro: {reais(lucro_exib)}")

                        cb1, cb2, cb3 = st.columns([1.2, 1.2, 0.9])
                        with cb1:
                            if st.button(
                                "👁️ Ver / Vender",
                                key=f"mob-ver-{b.id}",
                                width="stretch",
                            ):
                                st.session_state["item_detalhe_mobile_id"] = b.id
                        with cb2:
                            if st.button(
                                "✏️ Editar",
                                key=f"mob-edit-{b.id}",
                                type="primary",
                                width="stretch",
                            ):
                                st.session_state["item_edicao_id"] = b.id
                                st.session_state["rascunho_duplicar"] = None
                                st.session_state["ir_para_aba"] = "Cadastrar / editar"
                                st.rerun()
                        with cb3:
                            if st.button(
                                "🗑️ Excluir",
                                key=f"mob-del-trigger-{b.id}",
                                width="stretch",
                            ):
                                st.session_state["confirmar_excluir_id"] = b.id
                                st.rerun()

                id_conf_exc = st.session_state.get("confirmar_excluir_id")
                if id_conf_exc is not None:
                    item_conf = next((x for x in filtrados if x.id == id_conf_exc), None)
                    if item_conf:
                        st.warning(f"Mover **#{item_conf.id} — {item_conf.nome}** para a lixeira?")
                        col_c1, col_c2 = st.columns(2)
                        with col_c1:
                            if st.button(
                                "✅ Confirmar exclusão",
                                key=f"conf-sim-{item_conf.id}",
                                type="primary",
                                width="stretch",
                            ):
                                banco.mover_para_lixeira(
                                    item_conf.id, usuario_acao=st.session_state["usuario_atual"]
                                )
                                st.session_state["confirmar_excluir_id"] = None
                                if st.session_state.get("item_detalhe_mobile_id") == item_conf.id:
                                    st.session_state["item_detalhe_mobile_id"] = None
                                if st.session_state.get("item_edicao_id") == item_conf.id:
                                    st.session_state["item_edicao_id"] = None
                                recarregar_dados()
                                st.rerun()
                        with col_c2:
                            if st.button(
                                "Cancelar",
                                key=f"conf-nao-{item_conf.id}",
                                width="stretch",
                            ):
                                st.session_state["confirmar_excluir_id"] = None
                                st.rerun()

                id_mob = st.session_state.get("item_detalhe_mobile_id")
                item_mob = next((x for x in filtrados if x.id == id_mob), None)
                if item_mob:
                    mostrar_painel_detalhe(item_mob, banco, is_mobile=True)
            else:
                tabela_mob = pd.DataFrame([
                    {
                        "ID": b.id,
                        "Produto": b.nome,
                        "Qtd": b.qtd,
                        "Status": b.status,
                        "Alvo/Venda": b.venda if b.vendido else b.preco_desejado,
                        "Lucro": b.lucro_real if b.vendido else b.lucro_previsto,
                    }
                    for b in filtrados
                ])
                evento = st.dataframe(
                    tabela_mob,
                    hide_index=True,
                    column_config={
                        "Alvo/Venda": st.column_config.NumberColumn(format="R$ %.2f"),
                        "Lucro": st.column_config.NumberColumn(format="R$ %.2f"),
                    },
                    on_select="rerun",
                    selection_mode="single-row",
                    key="tabela_briques_mobile",
                )
                linhas_sel = evento.selection.rows if evento and evento.selection else []
                if linhas_sel:
                    id_sel = int(tabela_mob.iloc[linhas_sel[0]]["ID"])
                    item_sel = next((x for x in filtrados if x.id == id_sel), None)
                    if item_sel:
                        mostrar_painel_detalhe(item_sel, banco, is_mobile=True)
        else:
            tabela = pd.DataFrame([
                {
                    "ID": b.id,
                    "SKU": b.sku or "—",
                    "Produto": b.nome,
                    "Marca": b.marca,
                    "Condição": b.condicao,
                    "Qtd": b.qtd,
                    "Comprado por": b.comprado_por,
                    "Status": b.status,
                    "Custo": b.custo_total,
                    "Alvo": b.preco_desejado,
                    "Venda": b.venda,
                    "Taxas": b.taxa_venda,
                    "Lucro previsto": b.lucro_previsto,
                    "Lucro real": b.lucro_real,
                    "Margem": round(b.margem_pct, 1),
                    "Foto": "Sim" if b.imagem_bytes else "—",
                }
                for b in filtrados
            ])

            dinheiro = {
                n: st.column_config.NumberColumn(format="R$ %.2f")
                for n in ("Custo", "Alvo", "Venda", "Taxas", "Lucro previsto", "Lucro real")
            }
            dinheiro["Margem"] = st.column_config.NumberColumn(format="%.1f%%")

            evento = st.dataframe(
                tabela,
                hide_index=True,
                column_config=dinheiro,
                on_select="rerun",
                selection_mode="single-row",
                key="tabela_briques_desktop",
            )

            st.download_button(
                "Baixar CSV",
                tabela.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                "briques.csv",
                "text/csv",
            )

            linhas_sel = evento.selection.rows if evento and evento.selection else []
            if linhas_sel:
                id_sel = int(tabela.iloc[linhas_sel[0]]["ID"])
                item_sel = next((x for x in filtrados if x.id == id_sel), None)
                if item_sel:
                    mostrar_painel_detalhe(item_sel, banco, is_mobile=False)
    else:
        st.info("Nenhum brique encontrado. Cadastre na aba ao lado.")

# ======================== ABA 2: CADASTRAR / EDITAR ========================
elif aba_selecionada == "Cadastrar / editar":
    por_id = {b.id: b for b in itens}
    opcoes_form = [None, *por_id]
    id_salvo_sessao = st.session_state.get("item_edicao_id")
    idx_inicial = opcoes_form.index(id_salvo_sessao) if id_salvo_sessao in opcoes_form else 0

    escolhido = st.selectbox(
        "O que deseja fazer?",
        opcoes_form,
        index=idx_inicial,
        format_func=lambda i: "➕ Novo brique" if i is None else f"{i} - {por_id[i].nome}",
    )
    if escolhido != id_salvo_sessao:
        st.session_state["item_edicao_id"] = escolhido
        if escolhido is not None:
            st.session_state["rascunho_duplicar"] = None

    editando = escolhido is not None
    rascunho = st.session_state.get("rascunho_duplicar")
    if editando:
        b = por_id[escolhido]
    elif isinstance(rascunho, Brique):
        b = rascunho
    else:
        b = Brique(nome="", comprado_por=st.session_state["usuario_atual"])

    chave = f"{escolhido}-{st.session_state.versao}"

    marcas_salvas = banco.listar_marcas()
    if b.marca and b.marca not in marcas_salvas:
        marcas_salvas.append(b.marca)
    marcas_salvas = sorted(marcas_salvas, key=lambda s: (s.lower() != "geral", s.lower()))
    if "Geral" not in marcas_salvas:
        marcas_salvas.insert(0, "Geral")
    indice_marca = marcas_salvas.index(b.marca) if b.marca in marcas_salvas else 0

    pessoas_opcoes = list(pessoas)
    if b.comprado_por and b.comprado_por not in pessoas_opcoes:
        pessoas_opcoes.append(b.comprado_por)
    indice_pessoa = (
        pessoas_opcoes.index(b.comprado_por) if b.comprado_por in pessoas_opcoes else 0
    )

    condicoes_opcoes = list(CONDICOES_PADRAO)
    if b.condicao and b.condicao not in condicoes_opcoes:
        condicoes_opcoes.insert(0, b.condicao)
    indice_condicao = condicoes_opcoes.index(b.condicao) if b.condicao in condicoes_opcoes else 0

    canais_opcoes = list(CANAIS_PADRAO)
    if b.canal_venda and b.canal_venda not in canais_opcoes:
        canais_opcoes.append(b.canal_venda)
    idx_canal = canais_opcoes.index(b.canal_venda) if b.canal_venda in canais_opcoes else 0

    pags_opcoes = list(PAGAMENTOS_PADRAO)
    if b.forma_pagamento and b.forma_pagamento not in pags_opcoes:
        pags_opcoes.append(b.forma_pagamento)
    idx_pag = pags_opcoes.index(b.forma_pagamento) if b.forma_pagamento in pags_opcoes else 0

    with st.form(f"form-{chave}"):
        id_manual = st.number_input(
            "ID (opcional — vazio = automático)" if not editando else "ID do brique",
            min_value=1,
            step=1,
            value=(int(b.id) if (editando and b.id) else None),
            placeholder="Automático",
        )

        col_nome, col_qtd = st.columns([3, 1])
        with col_nome:
            nome = st.text_input("Nome do produto", b.nome)
        with col_qtd:
            quantidade = st.number_input("Qtd", min_value=1, step=1, value=int(b.qtd))

        col_marca, col_nova_marca = st.columns(2)
        with col_marca:
            marca_escolhida = st.selectbox("Marca", marcas_salvas, index=indice_marca)
        with col_nova_marca:
            nova_marca = st.text_input(
                "Ou nova marca",
                value="",
                placeholder="Ex.: Nintendo Wii...",
            )

        col_val1, col_val2 = st.columns(2)
        with col_val1:
            compra = st.number_input(
                "Compra (R$)",
                min_value=0.0,
                value=float(b.compra) if ((editando or rascunho) and b.compra > 0) else None,
                step=1.0,
                format="%.2f",
                placeholder="Ex.: 67 ou 700",
            )
        with col_val2:
            alvo = st.number_input(
                "Preço alvo (R$)",
                min_value=0.0,
                value=float(b.preco_desejado) if ((editando or rascunho) and b.preco_desejado > 0) else None,
                step=10.0,
                placeholder="0,00",
            )

        situacao = st.radio(
            "Status", ["Disponível", "Vendido"], index=int(b.vendido), horizontal=True
        )

        # Foto do produto (no celular o próprio seletor já oferece Fototeca, Tirar Foto e Escolher Arquivo)
        foto_upload = st.file_uploader(
            "Foto do produto (opcional)",
            type=["png", "jpg", "jpeg", "webp"],
            key=f"foto-{chave}",
        )

        remover_foto = False
        if editando and b.imagem_bytes:
            st.image(b.imagem_bytes, caption="Foto atual salva", width=220)
            remover_foto = st.checkbox("Remover foto atual ao salvar", key=f"rem-foto-{chave}")

        # Campos secundários colapsáveis para deixar o formulário curto no celular
        with st.expander("📋 Condição, SKU, quem comprou e notas", expanded=not is_mobile):
            sku = st.text_input("SKU / Nº de série", b.sku or "", placeholder="Opcional")
            col_cond, col_comp_por = st.columns(2)
            with col_cond:
                condicao = st.selectbox("Condição", condicoes_opcoes, index=indice_condicao)
            with col_comp_por:
                comprado_por = st.selectbox(
                    "Quem pagou a compra?", pessoas_opcoes, index=indice_pessoa
                )
            notas = st.text_area("Notas", b.notas or "")

        with st.expander("💰 Dados da venda e taxas", expanded=(b.vendido or not is_mobile)):
            col_vd1, col_vd2 = st.columns(2)
            with col_vd1:
                venda = st.number_input(
                    "Venda real (R$)",
                    min_value=0.0,
                    value=float(b.venda) if (editando and b.venda > 0) else None,
                    step=1.0,
                    format="%.2f",
                    placeholder="0,00",
                )
                canal_venda = st.selectbox("Canal de venda", canais_opcoes, index=idx_canal)
            with col_vd2:
                taxa_venda = st.number_input(
                    "Taxas / frete (R$)",
                    min_value=0.0,
                    value=float(b.taxa_venda) if ((editando or rascunho) and b.taxa_venda > 0) else None,
                    step=1.0,
                    format="%.2f",
                    placeholder="0,00",
                )
                forma_pagamento = st.selectbox("Forma de pagamento", pags_opcoes, index=idx_pag)
            comprador_nome = st.text_input("Comprador (opcional)", b.comprador_nome or "")

        divisao_atual_b = getattr(b, "divisao_compra", "") or ""
        with st.expander("🤝 Dividir compra e lucro entre sócios (opcional)", expanded=bool(divisao_atual_b)):
            divisao_compra_json = ""
            socios_padrao_div = []
            if divisao_atual_b:
                try:
                    ant_d = json.loads(divisao_atual_b)
                    if isinstance(ant_d, dict):
                        socios_padrao_div = [k for k in ant_d.keys() if k in pessoas_opcoes]
                except Exception:
                    pass
            if not socios_padrao_div:
                for cand in ["Gabriel", "Kauan", "Cauã", comprado_por]:
                    for op in pessoas_opcoes:
                        if op.lower() == cand.lower() and op not in socios_padrao_div:
                            socios_padrao_div.append(op)
                if len(socios_padrao_div) < 2:
                    socios_padrao_div = pessoas_opcoes[: min(2, len(pessoas_opcoes))]

            socios_escolhidos = st.multiselect(
                "Selecione os sócios (salvos)",
                options=pessoas_opcoes,
                default=socios_padrao_div,
                key=f"ms-div-{chave}",
            )

            compra_base_ref = float(compra or 0.0)
            alvo_base_ref = float(alvo or 0.0)
            venda_base_ref = float(venda or 0.0)
            taxa_base_ref = float(taxa_venda or 0.0)
            extras_base_ref = float(getattr(b, "custo_extras", 0.0) or 0.0)
            custo_total_ref = compra_base_ref + extras_base_ref
            lucro_prev_ref = alvo_base_ref - custo_total_ref - taxa_base_ref
            lucro_real_ref = (
                (venda_base_ref - custo_total_ref - taxa_base_ref)
                if situacao == "Vendido"
                else 0.0
            )

            aportes_calculados: dict[str, float] = {}
            if len(socios_escolhidos) >= 2:
                dict_existente = {}
                if divisao_atual_b:
                    try:
                        dict_existente = json.loads(divisao_atual_b)
                    except Exception:
                        dict_existente = {}

                st.caption("Valor pago por cada sócio na compra (digite o valor e aperte Enter):")
                cols_div = st.columns(len(socios_escolhidos))
                for idx_s, nome_s in enumerate(socios_escolhidos):
                    with cols_div[idx_s]:
                        default_val = float(
                            dict_existente.get(nome_s, compra_base_ref / len(socios_escolhidos))
                        )
                        val_s = st.number_input(
                            f"{nome_s} pagou (R$)",
                            min_value=0.0,
                            value=default_val,
                            step=1.0,
                            format="%.2f",
                            key=f"div-val-{chave}-{nome_s}",
                        )
                        if val_s > 0:
                            aportes_calculados[nome_s] = float(val_s)

                soma_aportes = sum(aportes_calculados.values())
                if soma_aportes > 0:
                    divisao_compra_json = json.dumps(aportes_calculados, ensure_ascii=False)
                    linhas_previa = []
                    for nome_s, val_s in aportes_calculados.items():
                        pct_s = (val_s / soma_aportes) * 100.0
                        lp_s = lucro_prev_ref * (val_s / soma_aportes)
                        lr_s = lucro_real_ref * (val_s / soma_aportes)
                        if situacao == "Vendido":
                            linhas_previa.append(
                                f"**{nome_s}**: {reais(val_s)} ({pct_s:.0f}%) • Lucro real: **{reais(lr_s)}**"
                            )
                        else:
                            linhas_previa.append(
                                f"**{nome_s}**: {reais(val_s)} ({pct_s:.0f}%) • Lucro prev.: **{reais(lp_s)}**"
                            )
                    st.info(" | ".join(linhas_previa))
            else:
                st.caption("Selecione pelo menos 2 sócios na lista acima.")

        with st.expander("🔧 Custos extras (peças, frete, manutenção)", expanded=bool(b.pecas)):
            base = pd.DataFrame(
                [(p.nome, p.valor, p.pago_por or comprado_por) for p in b.pecas],
                columns=["nome", "valor", "pago_por"],
            ).astype({"nome": str, "valor": float, "pago_por": str})
            pecas = st.data_editor(
                base,
                num_rows="dynamic",
                hide_index=True,
                key=f"p-{chave}",
                column_config={
                    "nome": st.column_config.TextColumn("Descrição"),
                    "valor": st.column_config.NumberColumn("Valor (R$)", min_value=0.0, format="%.2f"),
                    "pago_por": st.column_config.SelectboxColumn(
                        "Pago por", options=pessoas_opcoes, default=comprado_por
                    ),
                },
            )

        salvar = st.form_submit_button("💾 Salvar brique", type="primary", width="stretch")

    if salvar:
        if not nome.strip():
            st.error("Digite o nome do produto.")
        else:
            extras = []
            for n, v, pag in pecas.values.tolist():
                if pd.notna(n) and pd.notna(v) and str(n).strip():
                    pagador = str(pag).strip() if (pd.notna(pag) and str(pag).strip()) else comprado_por
                    extras.append(Peca(str(n).strip(), float(v), pagador))

            marca_final = (
                nova_marca.strip() if nova_marca.strip() else (marca_escolhida or "Geral")
            )
            id_escolhido = int(id_manual) if id_manual is not None else None
            compra_val = float(compra) if compra is not None else 0.0
            alvo_val = float(alvo) if alvo is not None else 0.0
            taxa_val = float(taxa_venda) if taxa_venda is not None else 0.0
            venda_val = float(venda) if (situacao == "Vendido" and venda is not None) else 0.0

            img_bytes = None
            img_mime = None
            manter_img = True
            arquivo_foto = foto_upload
            if arquivo_foto is not None:
                img_bytes, img_mime = comprimir_imagem(arquivo_foto)
            elif editando and remover_foto:
                manter_img = False

            try:
                comprador_final = comprado_por
                compra_final = compra_val
                if divisao_compra_json:
                    try:
                        ap_dict = json.loads(divisao_compra_json)
                        if isinstance(ap_dict, dict) and len(ap_dict) >= 2:
                            comprador_final = " + ".join(ap_dict.keys())
                            if compra_val <= 0:
                                compra_final = sum(float(v or 0.0) for v in ap_dict.values())
                    except Exception:
                        pass
                import inspect as _inspect
                _kwargs_brique = {
                    "nome": (nome or "").strip(),
                    "marca": str(marca_final or "Geral"),
                    "condicao": str(condicao or "Usado - Bom"),
                    "sku": (sku or "").strip(),
                    "quantidade": int(quantidade or 1),
                    "notas": str(notas or ""),
                    "compra": float(compra_final or 0.0),
                    "comprado_por": str(comprador_final or "Geral"),
                    "divisao_compra": str(divisao_compra_json or ""),
                    "preco_desejado": float(alvo_val or 0.0),
                    "taxa_venda": float(taxa_val or 0.0),
                    "canal_venda": str(canal_venda or ""),
                    "forma_pagamento": str(forma_pagamento or ""),
                    "comprador_nome": (comprador_nome or "").strip(),
                    "status": str(situacao or "Disponível"),
                    "venda": float(venda_val or 0.0),
                    "id": getattr(b, "id", None),
                    "pecas": list(extras) if extras else [],
                    "imagem_bytes": img_bytes,
                    "imagem_mime": img_mime,
                }
                _params_aceitos = set(_inspect.signature(Brique).parameters.keys())
                _kwargs_brique_filtrados = {
                    k: v for k, v in _kwargs_brique.items() if k in _params_aceitos
                }
                _obj_brique = Brique(**_kwargs_brique_filtrados)
                if "divisao_compra" not in _params_aceitos and divisao_compra_json:
                    setattr(_obj_brique, "divisao_compra", str(divisao_compra_json))
                banco.salvar(
                    _obj_brique,
                    id_manual=id_escolhido,
                    editando=editando,
                    manter_imagem_existente=manter_img,
                    usuario_acao=st.session_state["usuario_atual"],
                )
                st.session_state["rascunho_duplicar"] = None
                st.session_state["item_edicao_id"] = None
                st.session_state["ir_para_aba"] = "Meus briques"
                recarregar_dados()
                st.session_state.versao += 1
                st.rerun()
            except IDJaExisteError as exc:
                st.error(str(exc))

    if editando and b.id is not None:
        st.divider()
        if st.button("📋 Duplicar este brique como novo", width="stretch"):
            st.session_state["rascunho_duplicar"] = Brique(
                nome=f"{b.nome} (cópia)",
                marca=b.marca,
                condicao=b.condicao,
                sku="",
                quantidade=b.qtd,
                notas=b.notas,
                compra=b.compra,
                comprado_por=b.comprado_por or st.session_state["usuario_atual"],
                divisao_compra=getattr(b, "divisao_compra", ""),
                preco_desejado=b.preco_desejado,
                venda=0.0,
                taxa_venda=0.0,
                status="Disponível",
                pecas=[Peca(p.nome, p.valor, p.pago_por) for p in b.pecas],
            )
            st.session_state["item_edicao_id"] = None
            st.session_state.versao += 1
            st.rerun()

        st.caption("Zona de exclusão")
        confirmar_exclusao = st.checkbox(
            f"Tem certeza que você quer excluir? (#{b.id} - {b.nome})",
            key=f"conf-del-{b.id}-{st.session_state.versao}",
        )
        if st.button("🗑️ Excluir brique", type="secondary", disabled=not confirmar_exclusao, width="stretch"):
            banco.mover_para_lixeira(b.id, usuario_acao=st.session_state["usuario_atual"])
            st.session_state["item_edicao_id"] = None
            st.session_state["ir_para_aba"] = "Meus briques"
            recarregar_dados()
            st.session_state.versao += 1
            st.rerun()

# ======================== ABA 3: SÓCIOS & GASTOS ========================
elif aba_selecionada == "Sócios & Gastos":
    st.subheader("👥 Gerenciar pessoas / sócios")
    with st.form("form-nova-pessoa"):
        cp1, cp2 = st.columns([3, 1])
        with cp1:
            nome_pessoa = st.text_input("Adicionar pessoa / sócio", placeholder="Ex.: João, Lucas...")
        with cp2:
            st.write("")
            add_p = st.form_submit_button("➕ Adicionar", width="stretch")
    if add_p:
        if nome_pessoa.strip():
            banco.adicionar_pessoa(nome_pessoa.strip())
            recarregar_dados()
            st.success(f"Pessoa '{nome_pessoa.strip()}' adicionada!")
            st.rerun()
        else:
            st.error("Digite o nome da pessoa.")

    pessoas_removiveis = [p for p in pessoas if p.strip()]
    if pessoas_removiveis:
        with st.expander("🗑️ Remover pessoa / sócio", expanded=False):
            col_rm1, col_rm2 = st.columns(2)
            with col_rm1:
                socio_remover = st.selectbox(
                    "Quem você quer remover?",
                    options=pessoas_removiveis,
                    key="sel-remover-socio",
                )
            outros_socios = ["(Nenhum — só remover da lista)"] + [
                p for p in pessoas_removiveis if p != socio_remover
            ]
            with col_rm2:
                destino_transf = st.selectbox(
                    "Transferir compras/peças desse nome para:",
                    options=outros_socios,
                    key="sel-transf-socio",
                )
            confirmar_rm = st.checkbox(
                f"Confirmar remoção de '{socio_remover}'",
                key="chk-confirmar-rm-socio",
            )
            if st.button(
                "🗑️ Apagar sócio",
                type="secondary",
                disabled=not confirmar_rm,
                key="btn-apagar-socio",
                width="stretch",
            ):
                subst = None if destino_transf.startswith("(Nenhum") else destino_transf
                banco.remover_pessoa(socio_remover, substituir_por=subst)
                if st.session_state.get("usuario_atual") == socio_remover:
                    restantes = banco.listar_pessoas()
                    st.session_state["usuario_atual"] = restantes[0] if restantes else "Geral"
                recarregar_dados()
                st.success(f"'{socio_remover}' removido!")
                st.rerun()

    st.divider()
    st.subheader("💸 Resumo de gastos e lucros por sócio")
    col_f_status, col_f_lucro = st.columns([2, 1.5])
    with col_f_status:
        filtro_status_gasto = st.radio(
            "Considerar itens",
            ["Todos", "Só em estoque (Disponível)", "Só vendidos"],
            horizontal=True,
        )
    with col_f_lucro:
        modo_divisao = st.selectbox(
            "Como dividir o lucro por sócio?",
            [
                "Proporcional ao gasto (compra + extras)",
                "Meio a meio (igual entre todos)",
            ],
        )

    if filtro_status_gasto == "Só em estoque (Disponível)":
        base_gastos = [b for b in itens if not b.vendido]
    elif filtro_status_gasto == "Só vendidos":
        base_gastos = [b for b in itens if b.vendido]
    else:
        base_gastos = itens

    todas_pessoas = sorted(
        [p.strip() for p in pessoas if p and p.strip()],
        key=str.lower,
    )

    gastos_compra: dict[str, float] = {p: 0.0 for p in todas_pessoas}
    gastos_extras: dict[str, float] = {p: 0.0 for p in todas_pessoas}
    qtd_compras: dict[str, int] = {p: 0 for p in todas_pessoas}
    lucro_prev_socio: dict[str, float] = {p: 0.0 for p in todas_pessoas}
    lucro_real_socio: dict[str, float] = {p: 0.0 for p in todas_pessoas}

    for b in base_gastos:
        dono = (b.comprado_por or "Gabriel").strip() or "Gabriel"
        compras_item = b.compras_por_pessoa()
        if compras_item:
            for pessoa_c, val_c in compras_item.items():
                gastos_compra[pessoa_c] = gastos_compra.get(pessoa_c, 0.0) + float(val_c)
                qtd_compras[pessoa_c] = qtd_compras.get(pessoa_c, 0) + 1
        else:
            qtd_compras[dono] = qtd_compras.get(dono, 0) + 1
        for p in b.pecas:
            pag = (p.pago_por or dono).strip() or dono
            gastos_extras[pag] = gastos_extras.get(pag, 0.0) + float(p.valor or 0.0)

        gastos_item = b.gastos_por_pessoa()
        total_gasto_item = sum(gastos_item.values())
        lp_item = 0.0 if b.vendido else float(b.lucro_previsto)
        lr_item = float(b.lucro_real) if b.vendido else 0.0

        if modo_divisao == "Proporcional ao gasto (compra + extras)" and total_gasto_item > 0:
            for pessoa_g, valor_g in gastos_item.items():
                peso = valor_g / total_gasto_item
                lucro_prev_socio[pessoa_g] = lucro_prev_socio.get(pessoa_g, 0.0) + (lp_item * peso)
                lucro_real_socio[pessoa_g] = lucro_real_socio.get(pessoa_g, 0.0) + (lr_item * peso)
        else:
            participantes = (
                list(gastos_item.keys())
                if (modo_divisao == "Proporcional ao gasto (compra + extras)" and gastos_item)
                else todas_pessoas
            )
            n_part = max(1, len(participantes))
            for pessoa_g in participantes:
                lucro_prev_socio[pessoa_g] = lucro_prev_socio.get(pessoa_g, 0.0) + (lp_item / n_part)
                lucro_real_socio[pessoa_g] = lucro_real_socio.get(pessoa_g, 0.0) + (lr_item / n_part)

    linhas_resumo = []
    for p in todas_pessoas:
        vc = gastos_compra.get(p, 0.0)
        ve = gastos_extras.get(p, 0.0)
        lp = lucro_prev_socio.get(p, 0.0)
        lr = lucro_real_socio.get(p, 0.0)
        total_p = vc + ve
        linhas_resumo.append({
            "Pessoa": p,
            "Itens comprados": qtd_compras.get(p, 0),
            "Gasto em compras": vc,
            "Gasto em extras/peças": ve,
            "Total gasto": total_p,
            "Parte lucro previsto": lp,
            "Parte lucro real": lr,
            "Retorno líquido": lr - total_p,
        })

    total_geral = sum(r["Total gasto"] for r in linhas_resumo)
    linhas_ordenadas = sorted(linhas_resumo, key=lambda x: x["Total gasto"], reverse=True)

    if linhas_ordenadas:
        cols_cards = st.columns(min(len(linhas_ordenadas), 2 if is_mobile else 4))
        for i, r in enumerate(linhas_ordenadas):
            pct = (r["Total gasto"] / total_geral * 100.0) if total_geral > 0 else 0.0
            with cols_cards[i % len(cols_cards)]:
                st.metric(
                    label=f"👤 {r['Pessoa']}",
                    value=reais(r["Total gasto"]),
                    delta=f"{pct:.1f}% do gasto" if total_geral > 0 else "0% do gasto",
                    delta_color="off",
                )
                st.caption(
                    f"Lucro previsto: **{reais(r['Parte lucro previsto'])}** • "
                    f"Lucro real: **{reais(r['Parte lucro real'])}**"
                )

    df_resumo = pd.DataFrame(linhas_ordenadas)
    st.dataframe(
        df_resumo,
        hide_index=True,
        column_config={
            "Gasto em compras": st.column_config.NumberColumn(format="R$ %.2f"),
            "Gasto em extras/peças": st.column_config.NumberColumn(format="R$ %.2f"),
            "Total gasto": st.column_config.NumberColumn(format="R$ %.2f"),
            "Parte lucro previsto": st.column_config.NumberColumn(format="R$ %.2f"),
            "Parte lucro real": st.column_config.NumberColumn(format="R$ %.2f"),
            "Retorno líquido": st.column_config.NumberColumn(
                format="R$ %.2f",
                help="Parte lucro real menos o Total gasto pela pessoa.",
            ),
        },
    )

    if not df_resumo.empty:
        try:
            import altair as alt

            paleta_cores = ["#e63946", "#2a9d8f", "#457b9d", "#f4a261", "#9b5de5", "#00b4d8"]
            nomes_ordem = df_resumo["Pessoa"].tolist()
            cores_mapa = []
            for idx_p, nome_p in enumerate(nomes_ordem):
                nl = nome_p.lower()
                if "gabriel" in nl:
                    cores_mapa.append("#e63946")  # vermelho
                elif "kauan" in nl or "cauã" in nl or "caua" in nl:
                    cores_mapa.append("#3b82f6")  # azul
                else:
                    cores_mapa.append(paleta_cores[(idx_p + 2) % len(paleta_cores)])

            def montar_grafico_barra(coluna_x: str, titulo_x: str):
                return (
                    alt.Chart(df_resumo)
                    .mark_bar(cornerRadiusEnd=6, size=28)
                    .encode(
                        x=alt.X(f"{coluna_x}:Q", title=titulo_x),
                        y=alt.Y("Pessoa:N", sort="-x", title=None),
                        color=alt.Color(
                            "Pessoa:N",
                            scale=alt.Scale(domain=nomes_ordem, range=cores_mapa),
                            legend=None,
                        ),
                        tooltip=[
                            alt.Tooltip("Pessoa:N", title="Sócio"),
                            alt.Tooltip("Total gasto:Q", title="Total gasto", format=",.2f"),
                            alt.Tooltip("Parte lucro previsto:Q", title="Lucro previsto", format=",.2f"),
                            alt.Tooltip("Parte lucro real:Q", title="Lucro real", format=",.2f"),
                            alt.Tooltip("Retorno líquido:Q", title="Retorno líquido", format=",.2f"),
                        ],
                    )
                    .properties(height=max(120, len(df_resumo) * 54))
                )

            if total_geral > 0:
                st.markdown("**Comparativo visual de gastos por sócio**")
                st.altair_chart(montar_grafico_barra("Total gasto", "Total gasto (R$)"), use_container_width=True)

            st.markdown("**Comparativo visual de lucro por sócio**")
            col_tipo_lucro_graf, _ = st.columns([2, 2])
            with col_tipo_lucro_graf:
                tipo_lucro_graf = st.radio(
                    "Lucro no gráfico",
                    ["Parte lucro real", "Parte lucro previsto"],
                    horizontal=True,
                    key="tipo-lucro-graf-socio",
                )
            st.altair_chart(
                montar_grafico_barra(tipo_lucro_graf, f"{tipo_lucro_graf} (R$)"),
                use_container_width=True,
            )
        except Exception:
            st.bar_chart(df_resumo.set_index("Pessoa")[["Total gasto", "Parte lucro real"]])

# ======================== ABA 4: LIXEIRA ========================
elif aba_selecionada == "Lixeira":
    st.subheader("♻️ Lixeira (recuperar itens excluídos)")
    st.caption("Itens excluídos ficam aqui para você recuperar se apagar sem querer. Também dá para apagar de vez.")
    itens_lixeira = carregar_lixeira_cacheada(banco.database_url, st.session_state["_refresh"])
    qtd_lixeira = sum(item_lix.qtd for item_lix in itens_lixeira)
    renderizar_metrica_unidades(qtd_lixeira, "Unidades na lixeira", "Unidades na lixeira")
    if itens_lixeira:
        for item_lix in itens_lixeira:
            with st.container(border=True, key=f"card-lix-{item_lix.id}"):
                cl1, cl2, cl3 = st.columns([3, 1.3, 1.3])
                with cl1:
                    st.markdown(f"**#{item_lix.id} — {item_lix.nome}**")
                    st.caption(
                        f"{item_lix.marca} • Qtd: {item_lix.qtd} • "
                        f"Compra: {reais(item_lix.custo_total)} • Alvo: {reais(item_lix.preco_desejado)}"
                    )
                with cl2:
                    if st.button(
                        "♻️ Recuperar",
                        key=f"rec-{item_lix.id}",
                        type="primary",
                        width="stretch",
                    ):
                        banco.restaurar_lixeira(
                            item_lix.id, usuario_acao=st.session_state["usuario_atual"]
                        )
                        recarregar_dados()
                        st.rerun()
                with cl3:
                    conf_perm = st.checkbox(
                        "Apagar de vez",
                        key=f"conf-perm-{item_lix.id}",
                    )
                    if st.button(
                        "❌ Excluir permanentemente",
                        key=f"del-perm-{item_lix.id}",
                        disabled=not conf_perm,
                        width="stretch",
                    ):
                        banco.excluir(
                            item_lix.id,
                            usuario_acao=st.session_state["usuario_atual"],
                            permanente=True,
                        )
                        recarregar_dados()
                        st.rerun()
    else:
        st.info("A lixeira está vazia.")

# ======================== ABA 5: HISTÓRICO ========================
elif aba_selecionada == "Histórico":
    st.subheader("🕒 Histórico de movimentações")
    st.caption("Mostra as últimas 150 ações feitas no sistema (quem criou, editou, vendeu ou excluiu).")
    hist = carregar_historico_cacheado(banco.database_url, st.session_state["_refresh"])
    if hist:
        df_hist = pd.DataFrame([
            {
                "Data/Hora": h["data_hora"],
                "Usuário": h["usuario"],
                "Ação": h["acao"],
                "ID Brique": h["brique_id"],
                "Produto": h["brique_nome"],
                "Detalhes": h["detalhes"],
            }
            for h in hist
        ])
        st.dataframe(df_hist, hide_index=True)
    else:
        st.info("Ainda não há movimentações registradas.")