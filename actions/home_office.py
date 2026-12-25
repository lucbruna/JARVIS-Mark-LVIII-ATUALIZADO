import os
import subprocess
import time
from pathlib import Path

from core import dictation, outcome


def _start_app(name: str) -> str:
    name = (name or "").strip().lower()
    if name in ("word", "winword", "microsoft word"):
        cmd = ["cmd", "/c", "start", "", "winword"]
    elif name in ("excel", "microsoft excel"):
        cmd = ["cmd", "/c", "start", "", "excel"]
    elif name in ("notepad", "bloco de notas"):
        cmd = ["cmd", "/c", "start", "", "notepad"]
    elif name in ("powerpoint", "ppt"):
        cmd = ["cmd", "/c", "start", "", "powerpnt"]
    else:
        cmd = ["cmd", "/c", "start", "", name]
    subprocess.Popen(cmd, shell=False)
    return name


def home_office(params: dict) -> str:
    action = (params.get("action") or "open_and_dictate").strip().lower()
    app = (params.get("app") or "word").strip()
    text = (params.get("text") or "").strip()

    if action == "open_app":
        opened = _start_app(app)
        return outcome.done("home_office", action=action, app=opened)

    if action == "open_and_dictate":
        _start_app(app)
        time.sleep(2.0)
        eng = dictation.DictationEngine(
            on_text=lambda t: dictation.type_text(t + " "),
            language=(params.get("language") or None),
            model_size=str(params.get("model_size") or "base"),
            silence_ms=int(params.get("silence_ms") or 750),
        )
        ok, msg = eng.start()
        # Store engine on module for stop/status
        global _ENGINE
        _ENGINE = eng
        return outcome.done("home_office", action=action, app=app, running=ok, message=msg) if ok else outcome.unverified("home_office", msg)

    if action == "type_text":
        if not text:
            return outcome.unverified("home_office", "Informe text.")
        if app:
            _start_app(app)
            time.sleep(1.5)
        ok = dictation.type_text(text)
        return outcome.done("home_office", action=action, typed=bool(ok), chars=len(text)) if ok else outcome.unverified("home_office", "Não consegui digitar na janela ativa.")

    if action == "stop_dictation":
        eng = globals().get("_ENGINE")
        if eng is None:
            return outcome.done("home_office", action=action, running=False)
        msg = eng.stop()
        return outcome.done("home_office", action=action, running=False, message=msg)

    if action == "status":
        eng = globals().get("_ENGINE")
        return outcome.done("home_office", action=action, running=bool(eng and eng.running), phrases=len(getattr(eng, 'history', []) or []))

    return outcome.unverified("home_office", f"Ação desconhecida: {action}")


_ENGINE = None

TOOL = {
    "name": "home_office",
    "description": (
        "Modo home office: abre Word/Excel/Notepad e inicia ditado por voz para digitar no app ativo, "
        "ou digita texto direto no app focado. Ações: open_app, open_and_dictate, type_text, stop_dictation, status."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "open_app | open_and_dictate | type_text | stop_dictation | status"},
            "app": {"type": "STRING", "description": "word | excel | notepad | powerpoint (ou nome do app)."},
            "text": {"type": "STRING", "description": "Texto para type_text."},
            "language": {"type": "STRING", "description": "Idioma STT (pt, en, es) opcional."},
            "model_size": {"type": "STRING", "description": "Modelo Whisper: tiny/base/small."},
            "silence_ms": {"type": "INTEGER", "description": "Silêncio para fim de frase (ms)."},
        },
        "required": ["action"],
    },
    "handler": home_office,
}
