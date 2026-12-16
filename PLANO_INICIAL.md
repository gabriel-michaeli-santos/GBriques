# Plano Inicial — Trabalho Final (gbriques)

## 1. O que eu gostaria de aprender
Aplicar orientação a objetos separando regras de negócio e persistência em Python, integrar banco de dados PostgreSQL e estruturar uma aplicação web funcional com Streamlit e documentação em Markdown/Mermaid.

## 2. O problema que vou abordar
Acompanhar compras, custos extras com peças/frete, preço alvo, vendas concluídas e lucro real de revendas de forma centralizada e rápida, sem depender apenas de planilhas soltas.

## 3. Ferramentas esperadas
- Python 3, Streamlit, Pandas e `psycopg[binary]` (PostgreSQL)
- Git e GitHub para versionamento e envio do projeto
- Mermaid para diagrama de classes
- Ferramentas de IA/LLM para apoio na implementação e revisão

## 4. Resultado final esperado
Aplicação **gbriques** funcionando com cálculo automático de custo e lucro, cadastro/edição de itens e custos extras, filtros, arquivamento, exportação CSV e código documentado no `README.md`.

## 5. Organização do programa (diagrama de classes)
- `Peca` e `Brique` (`model.py`): modelam o domínio e os cálculos (`custo_total`, `possivel_lucro`, `lucro`, `vendido`).
- `GerenciadorBriques` (`model.py`): gerencia persistência e consultas no PostgreSQL (`listar`, `salvar`, `arquivar`).
- `app.py`: camada visual em Streamlit conectada ao `GerenciadorBriques`.

## 6. Apresentação
Apresentação de até 2 minutos ou vídeo de até 1 minuto demonstrando cadastro de brique com custo extra, marcação de venda, atualização de lucro e uso prático no dia a dia.

## 7. Divisão de tarefas
Projeto individual: modelagem POO, integração com PostgreSQL, interface Streamlit, documentação e apresentação.

## 8. Cronograma
- 16/12/2026 a 17/12/2026: Validação do plano inicial, configuração do banco PostgreSQL e testes de execução no VS Code.
- Entrega final: Repositório/arquivos organizados com `model.py`, `app.py`, `requirements.txt` e `README.md` prontos para demonstração.
