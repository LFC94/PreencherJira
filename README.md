# Jira

## Pré-requisitos

Certifique-se de ter o Python instalado em sua máquina com a versão 3.12.x para utilizar este script.

- Faça o download e instale o Python visitando [python.org](https://python.org/downloads).

## Instalação

1. **Instale as dependências do PIPENV usando o pip**

   ```sh
   pip install pipenv
   ```

2. **Clone o repositório**

   ```sh
   git clone https://github.com/LFC94/PreencherJira.git
   ```

3. **Instalar dependencia do projeto**
   Na pasta do projeto.
   ```sh
   pipenv shell
   pipenv sync
   ```

4. **Renomeie o arquivo `config.exemplo.json` para `config.json`**

5. **Preencha o arquivo `config.json` com os dados do Jira, incluindo *username*, *password*, e *url***

6. **No `config.json`, é possível adicionar períodos que não devem ser incluídos, como férias, feriados locais ou períodos indesejados do ano**
   - Ex : Carnaval de 2023 (período) e Aniversario da Cidade (data única)
   ```json
      "periodoInativo": [
          {
            "inicio": "20/02/2023",
            "fim": "22/02/2023"
          },
          {
            "inicio": "20/09/2023"
          }
     ]
   ```

   - Ex : Lançar a partir de Agosto
   ```json
      "periodoInativo": [
          {
            "inicio": "01/01/2023",
            "fim": "31/07/2023"
          }
     ]

7. **Para gerar a lista de demandas, execute**

   ```sh
   pipenv run python init.py
   ```
   Selecionar a opção 1 - Buscar Demanda

8. **Escolha se deseja separar as demandas por usuário:**

   **Se sim:**
   O programa gera `output.xlsx` na raiz do projeto. Copie esse arquivo para `jira.xlsx` antes de escolher **Gerar Dados**.

   **Se não:**
   O programa lê `STATUSPAGE/time_status.csv`, converte a coluna `Created` para uma data válida e gera automaticamente `jira.xlsx` na raiz do projeto. Não é necessário copiar ou renomear o CSV.

   O arquivo `jira.xlsx` é criado sem a coluna de índice e mantém as colunas `Issue Key` e `Created`, que são usadas pelo cálculo das horas. O CSV precisa conter essas duas colunas. Quando a separação está ativada, a coluna `Author` também é usada para manter as demandas relacionadas ao usuário configurado.

9. **Para preencher os dados de horas no Jira, execute**

   ```sh
   pipenv run python init.py
   ```
   Selecionar a opção 2 - Gerar Dados

### Revisão e retomada dos lançamentos

Use a opção **Ver horas** correspondente a demanda, reunião ou daily para
revisar a lista e exportá-la em `printHora.xlsx`. A primeira revisão ou
tentativa de envio fixa a lista por conta, ano e tipo em
`lancamentos.sqlite3`. O envio apresenta essa lista para confirmação e
usa os mesmos valores, em minutos inteiros.

Antes de abrir o Jira para lançar as horas, o programa exibe uma prévia
dos itens pendentes, com data, demanda, duração de cada item e total do
lote. O lançamento só começa depois da confirmação dessa prévia.

Mantenha o banco local entre execuções. O envio pula os itens marcados
como enviados. Se uma interrupção deixar um item incerto, confira a
demanda, a data e a duração no Tempo antes de indicar se o item já
consta lá ou se pode ser tentado novamente. Para calcular horas faltantes
com base no histórico anterior ao lote, use a exportação atualizada
`lancado.xlsx` antes da primeira revisão.
