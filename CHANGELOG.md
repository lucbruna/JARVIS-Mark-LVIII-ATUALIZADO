# Changelog

As mudanças relevantes do projeto são registradas aqui. O histórico anterior a
esta primeira entrada pode ser consultado no histórico de commits do Git.

## Não lançado

### Adicionado

- App Android standalone Kivy com tarefas, notas, lembretes, voz e ações Android
  permitidas, integrado sem substituir o companion WebView existente.
- Painel Android redesenhado com status do link ao PC e comandos rápidos de hora,
  data, tarefas, lembretes, bateria e nova nota.
- IA online do APK usa Gemini por padrão; a chave é informada no celular e não é
  incluída no APK.
- Workflow separado para testar o núcleo móvel e gerar APK debug com Buildozer.
- Guia `docs/ANDROID_MOBILE.md` com build, recursos e limites do app standalone.

- Workflow do GitHub Actions para executar a suíte no Windows com Python 3.11,
  3.12 e 3.13.
- Configuração do pytest que limita a descoberta automática à pasta `tests/`.
- Guia de contribuição com instruções de ambiente, testes e criação de plugins.
- Matriz de compatibilidade, cobertura da CI e recursos que pedem validação
  manual.

### Corrigido

- Renomeado o teste manual de controle de janelas para que o pytest não o
  importe durante a coleta; ele continua disponível como
  `python tools/window_control_smoke.py`.
- Validado o certificado TLS aprovado pelo usuário também no WebSocket nativo
  do microfone; a sessão agora falha se o certificado ou hostname não conferir.
- Limitado o HTTP do companion a endereços privados e removida a concessão de
  captura de áudio para origens WebView diferentes do dashboard pareado.
- Recompilado e verificado o APK companion assinado de debug.
