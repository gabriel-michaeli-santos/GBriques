# gbriques

Sistema web em **Python + Streamlit + PostgreSQL** para controle de compras, custos extras (peças/frete), preço alvo, vendas e lucro na revenda de produtos.

## Arquitetura (Orientação a Objetos)
- **`model.py`**:
  - `Peca`: representa um custo extra agregado ao item (`nome`, `valor`).
  - `Brique`: entidade principal com cálculo automático de `vendido`, `custo_total`, `possivel_lucro` e `lucro`.
  - `GerenciadorBriques`: encapsula a conexão com PostgreSQL e as operações de `listar()`, `salvar()` e `arquivar()`.
- **`app.py`**: interface em Streamlit com indicadores de estoque/lucro, cadastro/edição, filtros, exportação CSV e arquivamento.

## Diagrama de classes
```mermaid
classDiagram
    Brique "1" *-- "0..*" Peca : compõe custos extras
    GerenciadorBriques ..> Brique : salva e carrega
    GerenciadorBriques ..> Peca : salva itens do brique
    class Brique {
        +int id
        +str nome
        +str marca
        +str notas
        +float compra
        +float preco_desejado
        +float venda
        +str status
        +bool arquivado
        +list~Peca~ pecas
        +vendido() bool
        +custo_total() float
        +possivel_lucro() float
        +lucro() float
    }
    class Peca {
        +str nome
        +float valor
    }
    class GerenciadorBriques {
        +str database_url
        +listar(arquivados) list~Brique~
        +salvar(b)
        +arquivar(brique_id, arquivado)
    }
```

## Como rodar
1. Instale as dependências:
   ```bash
   python -m pip install -r requirements.txt
   ```
2. Configure `DATABASE_URL` em `.streamlit/secrets.toml` ou como variável de ambiente.
3. Execute a aplicação:
   ```bash
   python -m streamlit run app.py
   ```
4. No celular (mesma rede Wi-Fi), abra `http://SEU_IPV4:8501` (verifique o IPv4 com `ipconfig` no Windows).
