# Contribuindo

Obrigado por ajudar a melhorar o JARVIS. Este guia resume o fluxo local e os
contratos que mantêm a aplicação e os plugins compatíveis.

## Ambiente de desenvolvimento

O projeto usa Python 3.11 a 3.13; o README recomenda Python 3.12 para uma nova
instalação. Na raiz do repositório, crie e prepare um ambiente virtual:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m pip install "pytest>=8,<9"
```

No macOS ou Linux, troque a criação e os caminhos do ambiente virtual por:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install 'pytest>=8,<9'
```

Execute os testes automatizados com:

```sh
python -m pytest -q
```

O GitHub Actions também roda essa suíte no Windows com Python 3.11, 3.12 e
3.13. A matriz completa e o que ainda precisa de validação manual estão em
[`docs/COMPATIBILITY.md`](docs/COMPATIBILITY.md).

## Criando um plugin

Comece por [`plugins/_template.py`](plugins/_template.py). Copie-o para um
arquivo em `plugins/` sem `_` no início; o loader descobre o arquivo na próxima
inicialização.

- Declare `PLUGIN` com `name`, `description` e `parameters`. Use um nome único;
  o módulo precisa expor a função pública `run`.
- Implemente `run(parameters, player=None, session_memory=None)` e retorne uma
  mensagem curta. Trate falhas dentro do plugin e retorne uma explicação em vez
  de deixar a exceção escapar.
- Considere `player` opcional. Para mostrar conteúdo, use métodos públicos e
  seguros para threads do `player`; não crie nem altere widgets Qt dentro de um
  plugin ou ação.
- Mantenha `run()` rápido. Faça trabalho demorado em uma thread de trabalho e
  entregue o resultado pela interface pública do `player`.
- Para chamar um modelo, use `core.gemini`; trate respostas vazias e erros.
- Nunca grave chaves ou configurações diretamente em
  `config/api_keys.json`. Use `memory/config_manager.py`.

Depois, adicione testes em `tests/` para o comportamento novo, usando diretórios
temporários e dependências simuladas quando apropriado. As regras completas de
arquitetura e thread estão em [`AGENTS.md`](AGENTS.md).

## Enviando uma mudança

1. Mantenha a alteração focada e atualize a documentação relacionada.
2. Rode `python -m pytest -q` localmente quando tiver as dependências necessárias.
3. Confira `git diff --check` e confirme que nenhum segredo, token, configuração
   pessoal ou arquivo de runtime entrou no diff.
4. Abra um pull request com o problema, a solução e os comandos de validação
   executados. O workflow de CI deve ficar verde antes da integração.
