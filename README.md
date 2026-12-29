# Jira

## Estrutura do projeto

```text
init.py                     Entrada do menu no terminal
interface.py                Entrada da interface Windows
preencher_jira/
    interface.py            Telas de configuração e consulta
    preencher.py            Cálculo e lançamento de horas
    time_status.py          Busca de demandas e exportação
    lote_horas.py           Persistência dos lotes no SQLite
    uteis.py                Componentes do menu de terminal
exemplos/                   Planilhas de exemplo
config.exemplo.json         Modelo de configuração
gerar_executavel.ps1         Geração do executável Windows
```

Os arquivos de trabalho, como `config.json`, `jira.xlsx` e
`lancamentos.sqlite3`, ficam na raiz ao executar pelo terminal.
Na interface compilada, ficam ao lado do executável.

## Interface Windows

Abra `dist/PreencherJira.exe` com dois cliques. Na aba **Configuração**,
edite os dados do Jira e as demais opções JSON e salve. O arquivo
`config.json` fica ao lado do executável. Na aba **Dados**, abra
`jira.xlsx`, `lancado.xlsx`, o histórico SQLite ou selecione um CSV.
A interface permite consultar até 10.000 linhas por arquivo.

Na aba **Busca e lançamentos**, informe as datas e, opcionalmente, as
evolutivas. A busca inclui demandas das evolutivas informadas ou cujo
campo **Desenvolvedor** corresponda ao usuário da configuração.
Se uma demanda tiver alteração de status no período e já existir antes dele,
a exportação adiciona uma linha `inicio_periodo` na data inicial.
O cálculo usa essa referência como início e preserva as transições originais
na planilha. Demandas já fechadas no início não recebem essa linha.
Com a separação por usuário, essas demandas também são preservadas.
Para comparar a extração, marque **Testar histórico direto** antes da busca.
O teste gera `jira_teste.xlsx` e `STATUSPAGE/change_log_teste.csv`,
preservando `jira.xlsx`. O log informa a duração de cada fluxo. Execute
a mesma busca com e sem a opção para comparar os tempos.
Salve a configuração antes da busca. Para lançar, escolha o ano
e o tipo. O lote salvo no SQLite aparece automaticamente. Se ainda não houver
lote, use **Gerar prévia**. Marque os itens novos na coluna **Enviar** ou use
**Marcar todos**. O botão **Enviar pendentes** solicita confirmação e envia
somente os itens marcados. Itens incertos
devem ser conferidos no Tempo e reconciliados pelo fluxo de terminal.

Use **Recalcular todos os pendentes** para aplicar a distribuição conjunta
ao ano selecionado. A operação substitui os itens novos dos três modos e
preserva enviados e incertos. O cálculo reserva de 5 a 17 minutos para daily,
com preferência por 7 a 10 minutos. A duração é estável por data e é usada
na reserva e no lançamento. A daily é omitida quando o saldo não comporta sua duração.
distribui a demanda por duração e completa o saldo da jornada com reunião
nas datas com atividade. A meta varia por data entre 6h50 e 8h50,
com maior frequência em torno de 7h50 e 8h05. A meta fica estável para cada data.
Se já houver horas acima desse limite no histórico, elas são preservadas.

A aba **Log de execução** mostra as mensagens das operações com horário.
Use **Limpar log** para limpar a visualização.

Na aba **Dados**, use **Importar horas lançadas** para selecionar uma
planilha Excel de qualquer pasta. São necessárias as colunas
`Questão-chave`, `data de Trabalho` e `Horas`. Os registros são gravados
como enviados no SQLite da aplicação, por usuário e ano. Uma combinação
existente de demanda, data e duração é reconhecida durante a importação.

A ordem de lançamento por data é daily, demanda e reunião. A reunião
completa apenas o saldo da meta diária. O envio solicita a conclusão dos
itens prioritários pendentes na mesma data.

Para usar as folhas de ponto, coloque os PDFs em `pontos/` ao lado do
executável. Ao gerar uma nova prévia ou recalcular os pendentes, o programa
lê automaticamente a coluna **Horas Trabalhadas** de todos os PDFs.
Na aba **Busca e lançamentos**, o aviso do ponto compara as horas trabalhadas
com os registros locais de todos os modos. Use **Ver horas sem cobertura**
para consultar os dias e saldos. Os avisos são informativos e não criam
lançamentos nem são enviados ao Tempo.
Datas sem horas registradas ficam fora do planejamento. Folhas com valores
conflitantes para a mesma data interrompem o cálculo para conferência.
Sem PDFs, a meta variável configurada continua sendo usada.

Após gerar uma prévia, use **Horas por demanda** ou **Horas por dia** para
consultar os totais do histórico SQLite de todos os modos e estados do ano.
As cores indicam menos de 5h em laranja, de 5h até menos de 6h em amarelo,
de 6h até 8h15 em verde e acima de 8h15 em azul.

Para gerar novamente o executável no Windows, execute
`./gerar_executavel.ps1` na raiz do projeto após instalar as dependências
de desenvolvimento com `pipenv sync --dev`.

A versão exibida no título e no rodapé combina `VERSAO`, definida em
`preencher_jira/versao.py`, com a data e hora geradas automaticamente
por `gerar_executavel.ps1` no formato `AAAA.MM.DD.HHMMSS`.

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

   Para feriados municipais ou outras datas que se repetem todos os anos,
   use `periodoInativoFixo` com o formato `DD/MM`. O ano será aplicado
   automaticamente ao ano do lançamento e essas datas também serão usadas
   na validação inicial.

   ```json
   "periodoInativoFixo": [
     {"data": "09/07"},
     {"data": "20/11"}
   ]
   ```

7. **Para gerar a lista de demandas, execute**

   ```sh
   pipenv run python init.py
   ```
   Selecionar a opção 1 - Buscar Demanda

   Informe uma ou mais evolutivas no primeiro campo. Use vírgulas para
   separar os números, por exemplo `1, 2, 3`. A busca consulta essas
   evolutivas ou o Desenvolvedor configurado. Deixe vazio para buscar
   somente pelo Desenvolvedor.

8. **Escolha se deseja separar as demandas por usuário:**

   **Se sim:**
     O programa gera `output.xlsx` e pergunta se deseja substituir `jira.xlsx`
     pelo relatório filtrado. Ao escolher Não, `jira.xlsx` permanece intacto.

   **Se não:**
   O programa lê `STATUSPAGE/time_status.csv`, normaliza os fusos horários da coluna `Created` e gera automaticamente `jira.xlsx` na raiz do projeto. Não é necessário copiar ou renomear o CSV.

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

Quando uma issue atravessa vários dias, a distribuição diária considera
o horário da primeira e da última ocorrência. Em cada dia, a issue com
menor intervalo entre abertura e fechamento recebe primeiro o tempo
disponível. O restante do expediente é completado pela issue mais longa
que ainda estiver ativa naquele dia.

O cálculo usa apenas linhas com `Field Type = jira` e remove transições
duplicadas. A primeira transição com `To String = Closed` encerra o uso da
issue no início daquela data, inclusive se houver eventos posteriores.

O planejamento limita cada demanda a 260 horas acumuladas. Se o histórico
registrar mais de 260 horas úteis em Desenvolvimento, o limite passa a ser
o tempo observado nesse status, contado em dias de semana das 8h às 18h.
O histórico de outros anos também entra no acumulado da demanda.

Se o usuário configurado aparecer uma única vez como `Author` de uma
issue, com `From String` igual a `Revisão de Código` e `To String` igual
a `Teste`, essa issue recebe somente um lançamento aleatório entre 30 e
60 minutos na data dessa transição.

Mantenha o banco local entre execuções. O envio pula os itens marcados
como enviados. Se uma interrupção deixar um item incerto, confira a
demanda, a data e a duração no Tempo antes de indicar se o item já
consta lá ou se pode ser tentado novamente. O cálculo de horas faltantes
usa todos os registros existentes do `lancamentos.sqlite3`, sem filtrar
estado ou tipo de lote.

O modo daily não cria lançamento em uma data que já tenha `GRA-149`. O
modo reunião não cria lançamento em uma data que já tenha `GRA-71`.

Ao informar o ano do lançamento, o programa verifica se existe algum
`periodoInativo` configurado para esse ano. Se não existir, pede confirmação
antes de abrir o menu de lançamento.

Quando já existir um lote no `lancamentos.sqlite3`, o programa pergunta
se ele deve ser reutilizado. Se você escolher começar do zero, os registros
de `lancado.xlsx` são carregados como já enviados antes dos novos cálculos,
evitando que sejam lançados novamente.
