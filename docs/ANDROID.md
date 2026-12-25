# Android: conexão com o celular e build do APK (Mark LVIII)

> O LVIII inclui também o app Android standalone Kivy, portado e adaptado do LVI.
> Veja [ANDROID_MOBILE.md](ANDROID_MOBILE.md) para build, recursos e limites.

O JARVIS Mark LVIII é uma aplicação desktop PyQt6. O celular Android **não
executa o HUD PyQt** — ele se conecta ao **dashboard remoto** que já roda no
computador (`dashboard/server.py`) via QR Code, WebSocket e microfone.

Este guia cobre as duas metades portadas/adaptadas de
`lucbruna/Jarvis-Mark-LVI-Atualizado`:

1. **Conexão Android ↔ desktop** (já presente no LVIII, com correções).
2. **APK companion Android** (novo em `android/`, compilado com o Android SDK
   instalado na máquina) e a especificação `buildozer.spec` corrigida.

## 1. Como o celular se conecta

No computador:

1. Inicie o JARVIS e clique em **◉ REMOTE CONTROL** (ou **📷 HOME SECURITY**
   para câmeras IP). O painel mostra um QR Code, uma chave de 8 caracteres e a
   URL manual (`http://<IP-da-LAN>:8000` ou `https://<IP-da-LAN>:8001` se
   `"dashboard_https": true` em `config/api_keys.json`).
2. No celular, abra o APK **JARVIS Remote** (ou o navegador) e escaneie o QR /
   digite a chave de **8 caracteres**.

O servidor (`dashboard/server.py`):

* Porta `8000` (HTTP) redireciona para a porta segura quando HTTPS está ativo,
  para que digitar `192.168.x.x:8000` no Chrome Android funcione.
* `/auto-login?key=<chave>` faz o pareamento de um toque via QR.
* `/login` valida a chave de 8 caracteres com PBKDF2 (200.000 rounds) e
  rate limit; `/api/device-login` reconecta dispositivos já pareados.
* `/ws` (comandos e eventos), `/ws/phone-audio` (microfone PCM16 → Gemini
  Live), `/api/upload` (envio de arquivos) e `/api/command`.
* Quando HTTPS está ligado, comandos são cifrados com **AES-256-GCM** usando
  a chave derivada da chave de pareamento.

> **Correção aplicada:** `dashboard/static/login.html` aceitava apenas 6
> caracteres (`maxlength="6"`, `key.length < 6`), enquanto o servidor gera
> chaves de **8** caracteres. O formulário foi alinhado para 8 caracteres.

### Microfone no navegador vs. no APK

`getUserMedia` só funciona em contexto seguro (HTTPS), o que obrigava a
ativar `chrome://flags` → *Insecure origins treated as secure* no Chrome
Android quando o dashboard roda em HTTP. O APK companion evita isso: o botão
**MIC** captura o áudio nativamente com `AudioRecord` (16 kHz, PCM16, mono) e
envia direto para `/ws/phone-audio?token=...`, funcionando em HTTP ou HTTPS.

O APK também aceita o certificado autoassinado do dashboard com confirmação
explícita. O diálogo exibe a impressão digital SHA-256; a conexão de microfone
via WSS verifica essa mesma impressão digital e o hostname antes de enviar o
token da sessão. Uma alteração do certificado exige nova aprovação.

Quando o microfone está ativo, o app sobe um **foreground service** com
notificação ("JARVIS microphone active") para manter a captura com a tela
desligada/segundo plano (Android 14+ exige tipo `microphone`). O botão MIC
também tenta renovar o token de sessão via `device_token` (`/api/device-login`)
antes de conectar, cobrindo reinícios do desktop.

## 2. Build do APK com o Android SDK (Windows / Linux / macOS)

O caminho recomendado na máquina de desenvolvimento Windows usa o Android SDK
já instalado — **não precisa de WSL nem de Buildozer**:

Requisitos:
* JDK 17 ou 21 (`JAVA_HOME` apontando para o JDK)
* Android SDK com `platforms/android-36` (ou `36.1`) e `build-tools/36+`
  (36.x ou 37.x, com `aapt2`, `aapt`, `d8`, `zipalign`, `apksigner`);
  detecção automática via `ANDROID_HOME`,
  `ANDROID_SDK_ROOT`, `%LOCALAPPDATA%\Android\Sdk` ou `~/Android/Sdk`)

```powershell
python android/build_apk.py
# ou
.\android\build_apk.ps1
```

O script (`android/build_apk.py`) executa, nesta ordem:
`aapt2 compile` → `aapt2 link` → `javac` → `d8` (DEX) → montagem do APK →
`zipalign -f 4` → `apksigner sign` → `apksigner verify`.

Saída: `android/apk/JARVIS-Mark-LVIII-debug.apk` (APK assinado com a chave de
debug e verificado por `apksigner verify`; já incluído no repositório pronto
para instalar no celular).

Build de release (sua keystore; **não commitar** a keystore/senha):

```powershell
python android/build_apk.py `
  --keystore C:\caminho\release.keystore `
  --keyalias jarvis `
  --storepass SUA_SENHA `
  --keypass SUA_SENHA `
  --output android/apk/JARVIS-Mark-LVIII-release.apk
```

### Estrutura do app Android

| Arquivo | Função |
| --- | --- |
| `android/app/src/main/AndroidManifest.xml` | permissões (`INTERNET`, `RECORD_AUDIO`, `POST_NOTIFICATIONS`, `FOREGROUND_SERVICE_MICROPHONE`), `android:exported`, `usesCleartextTraffic` |
| `android/app/src/main/java/.../MainActivity.java` | WebView do dashboard, URL persistida, pareamento por QR, diálogo de certificado autoassinado, botão MIC nativo com auto-reconexão por `device_token` |
| `android/app/src/main/java/.../PhoneMicClient.java` | cliente WebSocket RFC 6455 (sem dependências externas) para `/ws/phone-audio` |
| `android/app/src/main/java/.../MicService.java` | foreground service/notificação enquanto o microfone está ativo (tela desligada/segundo plano) |
| `android/app/src/main/res/xml/network_security_config.xml` | permite HTTP somente na rede local/private LAN |
| `android/build_apk.py` | orquestra o build com o Android SDK e valida o APK assinado |

### Correções de build SDK aplicadas

* `android:exported="true"` explícito na `MainActivity` (obrigatório desde API 31).
* `minSdkVersion 24` / `targetSdkVersion 36` / `compileSdk 36`, compatíveis com
  o `android.jar` e o `d8` instalados (o spec antigo fixava API 33 + NDK 25b,
  que não existem nesta máquina).
* Bytecode Java 8 (`--release 8`) antes do `d8` — evita o erro
  *"Invalid class file version"* com JDK 21.
* `d8` recebe `android.jar` como `--lib`, evitando falhas de desugaring.
* `zipalign` antes de `apksigner sign` (assinar depois de alinhar, nunca antes).
* `buildozer.spec`: `package.name` em minúsculas, `android.api/sdk = 36`,
  `android.ndk = 27c`, `cryptography` incluída e permissões de microfone.

## 3. Build via Buildozer (Linux / WSL)

Buildozer e `python-for-android` **não rodam no Windows**. Em Linux com SDK,
NDK e JDK configurados:

```bash
pip install buildozer
buildozer android debug       # gera bin/marklvi...-debug.apk (nome do pacote)
buildozer android release     # assinar com jarsinger / apksigner depois
```

Se o WSL Ubuntu falhar ao anexar o disco (`E:\WSL\Ubuntu\ext4.vhdx`), use o
build nativo `python android/build_apk.py` descrito acima.

## 4. Solução de problemas

| Sintoma | Causa / correção |
| --- | --- |
| "Invalid or expired key" ao digitar a chave do PC | Chave tem 8 caracteres; versões antigas do `login.html` cortavam em 6 |
| `ERR_CONNECTION_REFUSED` no celular | Firewall do Windows ou rede marcada como **Pública**; abra **REMOTE CONTROL** no HUD para corrigir e mude a rede para **Privada** |
| "Certificate not trusted" | Ative `"dashboard_https": true` e aceite o certificado, ou escaneie o QR no APK (que pede confirmação do certificado) |
| Microfone não abre no Chrome | Use o botão MIC do APK ou ative `chrome://flags` → *Insecure origins treated as secure* |
| `sdkmanager` / `aapt2` não encontrados | Defina `ANDROID_HOME` para a pasta raiz do SDK e instale `platforms;android-36` e `build-tools;36.0.0` |
| `Unsupported class file major version` | Use `--release 8` no `javac` (JDK 21 + `d8` do build-tools 36) |
