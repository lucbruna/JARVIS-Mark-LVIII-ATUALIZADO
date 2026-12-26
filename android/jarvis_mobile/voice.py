from __future__ import annotations

from typing import Callable, Optional


class AndroidVoice:
    """Android-native speech adapter with lifecycle and async-TTS safeguards."""

    def __init__(self, on_text: Callable[[str], None], on_status: Callable[[str], None]):
        self.on_text = on_text
        self.on_status = on_status
        self._recognizer = None
        self._listener = None
        self._listening = False
        self._tts = None
        self._tts_listener = None
        self._tts_ready = False
        self._tts_initializing = False
        self._pending_speech: Optional[str] = None
        self._closed = False
        self._paused = False

    def listen(self):
        if self._closed:
            self.on_status("VOZ INDISPONÍVEL: APLICAÇÃO ENCERRADA")
            return
        if self._paused:
            self.on_status("VOZ DISPONÍVEL QUANDO O JARVIS ESTIVER EM PRIMEIRO PLANO")
            return
        if self._listening:
            self.on_status("JÁ ESTOU OUVINDO…")
            return

        try:
            from android.permissions import Permission, check_permission, request_permissions
            from jnius import PythonJavaClass, java_method, autoclass
            from kivy.clock import Clock

            if not check_permission(Permission.RECORD_AUDIO):
                self.on_status("SOLICITANDO PERMISSÃO DO MICROFONE…")

                def permission_result(_permissions, grants):
                    granted = bool(grants) and all(bool(value) for value in grants)
                    if granted:
                        Clock.schedule_once(lambda _dt: self.listen(), 0.25)
                    else:
                        Clock.schedule_once(
                            lambda _dt: self.on_status("PERMISSÃO DE MICROFONE NEGADA"),
                            0,
                        )

                request_permissions(
                    [Permission.RECORD_AUDIO],
                    permission_result,
                )
                return

            SpeechRecognizer = autoclass("android.speech.SpeechRecognizer")
            RecognizerIntent = autoclass("android.speech.RecognizerIntent")
            Intent = autoclass("android.content.Intent")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")
            activity = PythonActivity.mActivity

            if not SpeechRecognizer.isRecognitionAvailable(activity):
                self.on_status("RECONHECIMENTO DE VOZ NÃO DISPONÍVEL NESTE APARELHO")
                return

            owner = self

            class Listener(PythonJavaClass):
                __javainterfaces__ = ["android/speech/RecognitionListener"]
                __javacontext__ = "app"

                @java_method("(Landroid/os/Bundle;)V")
                def onReadyForSpeech(self, _params):
                    Clock.schedule_once(lambda _dt: owner.on_status("OUVINDO…"), 0)

                @java_method("()V")
                def onBeginningOfSpeech(self):
                    Clock.schedule_once(lambda _dt: owner.on_status("CAPTANDO SUA VOZ…"), 0)

                @java_method("(F)V")
                def onRmsChanged(self, _rms):
                    pass

                @java_method("([B)V")
                def onBufferReceived(self, _buffer):
                    pass

                @java_method("()V")
                def onEndOfSpeech(self):
                    Clock.schedule_once(lambda _dt: owner.on_status("PROCESSANDO VOZ…"), 0)

                @java_method("(I)V")
                def onError(self, error):
                    if not owner._listening:
                        return
                    owner._listening = False
                    Clock.schedule_once(
                        lambda _dt: owner.on_status(owner._speech_error(error)), 0
                    )

                @java_method("(Landroid/os/Bundle;)V")
                def onResults(self, results):
                    if not owner._listening:
                        return
                    owner._listening = False
                    choices = results.getStringArrayList(RecognizerIntent.EXTRA_RESULTS)
                    if choices and choices.size() > 0:
                        spoken = str(choices.get(0)).strip()
                        if spoken:
                            Clock.schedule_once(lambda _dt: owner.on_text(spoken), 0)
                            Clock.schedule_once(lambda _dt: owner.on_status("COMANDO RECEBIDO"), 0)
                    else:
                        Clock.schedule_once(lambda _dt: owner.on_status("NÃO ENTENDI. TENTE NOVAMENTE."), 0)

                @java_method("(Landroid/os/Bundle;)V")
                def onPartialResults(self, _results):
                    pass

                @java_method("(ILandroid/os/Bundle;)V")
                def onEvent(self, _event, _params):
                    pass

            if self._recognizer is None:
                self._recognizer = SpeechRecognizer.createSpeechRecognizer(activity)
                self._listener = Listener()
                self._recognizer.setRecognitionListener(self._listener)

            intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            intent.putExtra(
                RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                RecognizerIntent.LANGUAGE_MODEL_FREE_FORM,
            )
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE, "pt-BR")
            intent.putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "pt-BR")
            intent.putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
            self._listening = True
            self.on_status("INICIANDO MICROFONE…")
            self._recognizer.startListening(intent)
        except Exception as exc:
            self._listening = False
            self.on_status("NÃO FOI POSSÍVEL INICIAR O MICROFONE")
            print(f"[Jarvis Mobile] speech recognition error: {exc}")

    @staticmethod
    def _speech_error(error: int) -> str:
        messages = {
            1: "TEMPO ESGOTADO AO CONECTAR AO SERVIÇO DE VOZ",
            2: "FALHA NA REDE DE RECONHECIMENTO",
            3: "FALHA NO ÁUDIO DO MICROFONE",
            4: "SERVIÇO DE VOZ NÃO DISPONÍVEL",
            5: "CAPTURA DE ÁUDIO CANCELADA",
            6: "NENHUMA FALA DETECTADA",
            7: "NÃO ENTENDI. TENTE NOVAMENTE.",
            8: "RECONHECEDOR OCUPADO. TENTE NOVAMENTE.",
            9: "PERMISSÃO DE MICROFONE NEGADA",
        }
        return messages.get(int(error), f"ERRO NO RECONHECIMENTO DE VOZ ({error})")

    def speak(self, text: str):
        phrase = str(text or "").strip()
        if not phrase or self._closed:
            return
        if self._paused:
            self._pending_speech = phrase
            return

        try:
            from jnius import PythonJavaClass, java_method, autoclass
            from kivy.clock import Clock

            TextToSpeech = autoclass("android.speech.tts.TextToSpeech")
            Locale = autoclass("java.util.Locale")
            PythonActivity = autoclass("org.kivy.android.PythonActivity")

            # A resposta mais recente fica em fila enquanto o Android inicia o motor.
            self._pending_speech = phrase

            if self._tts is not None and self._tts_ready:
                result = self._tts.speak(
                    phrase, TextToSpeech.QUEUE_FLUSH, None, "jarvis-mobile"
                )
                if result == TextToSpeech.ERROR:
                    self.on_status("O MOTOR DE VOZ RECUSOU A RESPOSTA")
                    print("[Jarvis Mobile] TTS speak returned ERROR")
                return

            # Não cria várias instâncias se duas respostas chegarem durante o init.
            if self._tts_initializing:
                return

            # Uma inicialização anterior pode ter falhado; descarta a instância
            # inválida para permitir nova tentativa, em vez de ficar travado sem voz.
            if self._tts is not None:
                try:
                    self._tts.shutdown()
                except Exception:
                    pass
                self._tts = None
                self._tts_listener = None
                self._tts_ready = False
            self._tts_initializing = False

            owner = self

            class InitListener(PythonJavaClass):
                __javainterfaces__ = ["android/speech/tts/TextToSpeech$OnInitListener"]
                __javacontext__ = "app"

                @java_method("(I)V")
                def onInit(self, status):
                    def finish_init(_dt):
                        owner._tts_initializing = False
                        if owner._closed:
                            return
                        if status != TextToSpeech.SUCCESS or owner._tts is None:
                            owner._tts_ready = False
                            owner.on_status(
                                f"FALHA AO INICIAR MOTOR DE VOZ (CÓDIGO {status})"
                            )
                            print(f"[Jarvis Mobile] TextToSpeech onInit status={status}")
                            try:
                                if owner._tts is not None:
                                    owner._tts.shutdown()
                            except Exception:
                                pass
                            owner._tts = None
                            owner._tts_listener = None
                            return

                        try:
                            # Tenta primeiro português brasileiro; alguns motores
                            # Android reportam suporte apenas ao idioma pt.
                            locales = (Locale("pt", "BR"), Locale("pt"))
                            language_result = -1
                            for locale in locales:
                                language_result = owner._tts.setLanguage(locale)
                                if language_result >= 0:
                                    break

                            if language_result < 0:
                                owner._tts_ready = False
                                owner.on_status(
                                    "MOTOR DE VOZ ATIVO, MAS SEM DADOS DE PORTUGUÊS"
                                )
                                print(
                                    "[Jarvis Mobile] TTS Portuguese unavailable; "
                                    f"setLanguage result={language_result}"
                                )
                                try:
                                    owner._tts.shutdown()
                                except Exception:
                                    pass
                                owner._tts = None
                                owner._tts_listener = None
                                return

                            owner._tts.setSpeechRate(1.0)
                            owner._tts.setPitch(1.0)
                            owner._tts_ready = True
                            pending = owner._pending_speech
                            if owner._paused:
                                return
                            owner._pending_speech = None
                            if pending:
                                result = owner._tts.speak(
                                    pending,
                                    TextToSpeech.QUEUE_FLUSH,
                                    None,
                                    "jarvis-mobile",
                                )
                                if result == TextToSpeech.ERROR:
                                    owner.on_status("MOTOR DE VOZ NÃO CONSEGUIU REPRODUZIR O ÁUDIO")
                                    print("[Jarvis Mobile] queued TTS speak returned ERROR")
                                else:
                                    owner.on_status("RESPOSTA FALADA")
                        except Exception as exc:
                            owner._tts_ready = False
                            owner.on_status("ERRO AO CONFIGURAR A VOZ DO JARVIS")
                            print(f"[Jarvis Mobile] TTS language/configuration error: {exc}")
                            try:
                                if owner._tts is not None:
                                    owner._tts.shutdown()
                            except Exception:
                                pass
                            owner._tts = None
                            owner._tts_listener = None

                    Clock.schedule_once(finish_init, 0)

            self._tts_listener = InitListener()
            self._tts_initializing = True
            self._tts = TextToSpeech(
                PythonActivity.mActivity, self._tts_listener
            )
            if self._tts is None:
                self._tts_initializing = False
                self.on_status("ANDROID NÃO CRIOU O MOTOR DE SÍNTESE DE VOZ")
        except Exception as exc:
            self._tts_initializing = False
            self._tts_ready = False
            self.on_status("FALHA NA INTEGRAÇÃO DE SÍNTESE DE VOZ")
            print(f"[Jarvis Mobile] text-to-speech integration error: {exc}")

    def pause(self):
        """Stop foreground-only audio while keeping the adapter reusable."""
        if self._closed or self._paused:
            return
        self._paused = True
        self._listening = False
        try:
            if self._recognizer is not None:
                self._recognizer.cancel()
                self._recognizer.destroy()
        except Exception as exc:
            print(f"[Jarvis Mobile] speech pause cleanup: {exc}")
        finally:
            self._recognizer = None
            self._listener = None
        try:
            if self._tts is not None:
                self._tts.stop()
        except Exception as exc:
            print(f"[Jarvis Mobile] TTS pause cleanup: {exc}")

    def resume(self):
        """Re-enable voice after the app returns to the foreground."""
        if self._closed:
            return
        self._paused = False
        pending = self._pending_speech
        if pending and self._tts is not None and self._tts_ready:
            self._pending_speech = None
            try:
                from jnius import autoclass
                TextToSpeech = autoclass("android.speech.tts.TextToSpeech")
                self._tts.speak(
                    pending, TextToSpeech.QUEUE_FLUSH, None, "jarvis-mobile"
                )
            except Exception as exc:
                self._pending_speech = pending
                print(f"[Jarvis Mobile] TTS resume error: {exc}")

    def close(self):
        self._closed = True
        self._paused = True
        self._listening = False
        self._pending_speech = None
        try:
            if self._recognizer is not None:
                self._recognizer.cancel()
                self._recognizer.destroy()
        except Exception as exc:
            print(f"[Jarvis Mobile] speech recognizer cleanup: {exc}")
        finally:
            self._recognizer = None
            self._listener = None
        try:
            if self._tts is not None:
                self._tts.stop()
                self._tts.shutdown()
        except Exception as exc:
            print(f"[Jarvis Mobile] TTS cleanup: {exc}")
        finally:
            self._tts = None
            self._tts_listener = None
            self._tts_ready = False
