# Compatibilidade e validação

Este documento separa a faixa aceita pelo instalador da cobertura automatizada
disponível no repositório.

## Python e sistemas operacionais

| Ambiente | Situação | Observação |
|---|---|---|
| Windows + Python 3.11 | Coberto pela CI | Instala `requirements.txt` e roda `python -m pytest -q`. |
| Windows + Python 3.12 | Coberto pela CI | Também é a versão usada no comando de instalação do README. |
| Windows + Python 3.13 | Coberto pela CI | A matriz do workflow valida a suíte nessa versão. |
| Linux + Python 3.11 ou superior | Preparado pelo instalador; sem job de CI neste workflow | Ferramentas nativas e permissões do sistema podem afetar recursos específicos. |
| macOS + Python 3.11 ou superior | Preparado pelo instalador; sem job de CI neste workflow | Automação de janelas e acessibilidade depende das permissões do macOS. |
| Python anterior a 3.11 | Não suportado | `setup.py` interrompe a instalação. |
| Python posterior a 3.13 | Não coberto pela CI | O instalador avisa e tenta continuar; compatibilidade de dependências não é garantida. |

O `requirements.txt` usa marcadores de plataforma para selecionar dependências
específicas de cada sistema. O instalador também busca navegadores Playwright;
essa etapa pode falhar sem impedir o uso das demais funções.

O Android é um cliente companion do dashboard remoto. O HUD principal continua
sendo um aplicativo desktop PyQt6; veja [`ANDROID.md`](ANDROID.md) para o fluxo
do APK e do pareamento.

## Testes automatizados

Na raiz do projeto, execute:

```sh
python -m pytest -q
```

O `pytest.ini` limita a descoberta automática à pasta `tests/`. A GitHub Actions
executa a suíte em Windows com as três versões de Python listadas na tabela.

O teste manual de controle de janelas usa uma janela temporária real do Windows
e fica fora da suíte automática. Para executá-lo nessa plataforma:

```powershell
python tools/window_control_smoke.py
```

Testes automatizados devem usar fixtures, mocks e diretórios temporários para
evitar depender de hardware, credenciais pessoais ou contas externas. O teste
de configuração de projeto cria um ambiente virtual temporário e instala um
pacote pequeno, então precisa acessar o índice de pacotes Python.

## Recursos que exigem validação manual

A suíte automatizada não comprova o funcionamento de microfones, câmeras,
permissões do sistema, provedores de IA, modelos locais ou dispositivos Android.
Valide esses recursos no sistema e no hardware de destino antes de anunciar uma
mudança como compatível com eles.
