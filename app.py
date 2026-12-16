"""Camada View: interface web em Streamlit. Rode com: streamlit run app.py"""
import pandas as pd
import streamlit as st
from model import Brique, Peca, GerenciadorBriques

st.set_page_config(page_title="gbriques", page_icon="📦", layout="wide")
banco = GerenciadorBriques()
st.session_state.setdefault("versao", 0)  # muda para limpar o formulário


def reais(v: float) -> str:
    return f"R$ {v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


st.title("📦 gbriques")
st.button("🔄 Atualizar dados")  # busca o que foi mudado em outro aparelho
itens = banco.listar()
estoque = [b for b in itens if not b.vendido]

c1, c2, c3 = st.columns(3)
c1.metric("Investido em estoque", reais(sum(b.custo_total for b in estoque)))
c2.metric("Lucro previsto", reais(sum(b.possivel_lucro for b in estoque)))
c3.metric("Lucro realizado", reais(sum(b.lucro for b in itens)))

aba_lista, aba_form, aba_arq = st.tabs(["Meus briques", "Cadastrar / editar", "Arquivados"])

with aba_lista:
    busca = st.text_input("Buscar por nome ou marca").lower()
    status = st.radio("Status", ["Todos", "Disponível", "Vendido"], horizontal=True)
    filtrados = [b for b in itens
                 if (busca in b.nome.lower() or busca in b.marca.lower())
                 and status in ("Todos", b.status)]
    if filtrados:
        tabela = pd.DataFrame([{
            "ID": b.id, "Produto": b.nome, "Marca": b.marca, "Status": b.status,
            "Custo": b.custo_total, "Alvo": b.preco_desejado,
            "Venda": b.venda, "Lucro": b.lucro} for b in filtrados])
        dinheiro = {n: st.column_config.NumberColumn(format="R$ %.2f")
                    for n in ("Custo", "Alvo", "Venda", "Lucro")}
        st.dataframe(tabela, hide_index=True, column_config=dinheiro)
        st.download_button("Baixar CSV", tabela.to_csv(index=False, sep=";", decimal=","
                           ).encode("utf-8-sig"), "briques.csv", "text/csv")
    else:
        st.info("Nenhum brique encontrado. Cadastre na aba ao lado.")

with aba_form:
    por_id = {b.id: b for b in itens}
    escolhido = st.selectbox(
        "O que deseja fazer?", [None, *por_id],
        format_func=lambda i: "➕ Novo brique" if i is None else f"{i} - {por_id[i].nome}")
    b = por_id.get(escolhido) or Brique(nome="")
    chave = f"{escolhido}-{st.session_state.versao}"

    with st.form(f"form-{chave}"):
        nome = st.text_input("Nome do produto", b.nome)
        marca = st.text_input("Marca / fornecedor", b.marca)
        notas = st.text_area("Notas", b.notas or "")
        compra = st.number_input("Compra (R$)", 0.0, value=float(b.compra), step=10.0)
        alvo = st.number_input("Preço alvo (R$)", 0.0, value=float(b.preco_desejado), step=10.0)
        situacao = st.radio("Status", ["Disponível", "Vendido"],
                            index=int(b.vendido), horizontal=True)
        venda = st.number_input("Venda real (R$), se vendido", 0.0,
                                value=float(b.venda), step=10.0)
        st.write("Custos extras (peças, frete...)")
        base = pd.DataFrame([(p.nome, p.valor) for p in b.pecas],
                            columns=["nome", "valor"]).astype({"nome": str, "valor": float})
        pecas = st.data_editor(base, num_rows="dynamic", hide_index=True, key=f"p-{chave}")
        salvar = st.form_submit_button("Salvar brique", type="primary")

    if salvar:
        if not nome.strip():
            st.error("Digite o nome do produto.")
        else:
            extras = [Peca(str(n).strip(), float(v)) for n, v in pecas.values.tolist()
                      if pd.notna(n) and pd.notna(v) and str(n).strip()]
            banco.salvar(Brique(
                nome=nome.strip(), marca=marca.strip() or "Geral", notas=notas,
                compra=compra, preco_desejado=alvo, status=situacao,
                venda=venda if situacao == "Vendido" else 0.0, id=b.id, pecas=extras))
            st.session_state.versao += 1
            st.rerun()

    if b.id is not None and st.button("Arquivar este brique"):
        banco.arquivar(b.id)
        st.rerun()

with aba_arq:
    arquivados = banco.listar(arquivados=True)
    if not arquivados:
        st.info("Nada arquivado.")
    for a in arquivados:
        if st.button(f"Restaurar {a.id} - {a.nome}", key=f"r{a.id}"):
            banco.arquivar(a.id, False)
            st.rerun()
