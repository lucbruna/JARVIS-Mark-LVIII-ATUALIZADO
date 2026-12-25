import time
from pathlib import Path

from core import gemini, outcome


def _transcribe_audio(path: Path) -> str:
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(path), beam_size=1)
        return " ".join((s.text or "").strip() for s in segments).strip()
    except Exception:
        return ""


def _summarize(text: str, kind: str = "ata") -> str:
    prompt = (
        "Você é o JARVIS. Produza em português um resultado claro e útil.\n"
        f"Tipo: {kind}.\n"
        "Inclua: resumo executivo, pontos principais, decisões, pendências/ações (com responsável quando aparecer), próximos passos.\n"
        "Se algo não estiver no texto, não invente.\n\nTEXTO:\n" + text[:18000]
    )
    resp = gemini.call(prompt, tier=gemini.SMART, timeout_ms=90000)
    return ((getattr(resp, "text", None) or "").strip() or "")


def _save_docx(title: str, body: str) -> Path:
    from docx import Document
    out = Path.home() / "Documents" / "JARVIS" / f"ata_{int(time.time())}.docx"
    out.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()
    doc.add_heading(title, level=0)
    for line in body.splitlines():
        line = line.rstrip()
        if not line:
            doc.add_paragraph("")
        elif line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=1)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=2)
        elif line.startswith("- ") or line.startswith("* "):
            doc.add_paragraph(line[2:].strip(), style="List Bullet")
        else:
            doc.add_paragraph(line)
    doc.save(out)
    return out


def meeting_minutes(params: dict) -> str:
    action = (params.get("action") or "from_text").strip().lower()
    text = (params.get("text") or "").strip()
    file_path = (params.get("file_path") or "").strip()
    title = (params.get("title") or "Ata de reunião").strip()
    save_docx = bool(params.get("save_docx", True))

    if action == "from_audio":
        if not file_path:
            return outcome.unverified("meeting_minutes", "Informe file_path do áudio.")
        p = Path(file_path)
        if not p.exists():
            return outcome.unverified("meeting_minutes", f"Áudio não encontrado: {p}")
        text = _transcribe_audio(p)
        if not text:
            return outcome.unverified("meeting_minutes", "Não consegui transcrever o áudio (instale faster-whisper ou use stt_modern).")
        action = "from_text"

    if action == "from_text":
        if not text and file_path:
            p = Path(file_path)
            if p.exists():
                text = p.read_text(encoding="utf-8", errors="replace")
        if not text:
            return outcome.unverified("meeting_minutes", "Informe text ou file_path.")
        minutes = _summarize(text, kind="ata/resumo")
        if not minutes:
            return outcome.unverified("meeting_minutes", "Falha ao gerar resumo/ata.")
        result = {"action": action, "minutes": minutes[:12000], "chars": len(minutes)}
        if save_docx:
            out = _save_docx(title, minutes)
            result["output"] = str(out)
        return outcome.done("meeting_minutes", **result)

    return outcome.unverified("meeting_minutes", f"Ação desconhecida: {action}")


TOOL = {
    "name": "meeting_minutes",
    "description": (
        "Home office/reuniões: transcreve áudio (opcional), resume e gera ata com decisões/ações/próximos passos; salva em DOCX. "
        "Ações: from_text, from_audio."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "from_text | from_audio"},
            "text": {"type": "STRING", "description": "Texto/transcrição para resumir."},
            "file_path": {"type": "STRING", "description": "Arquivo de áudio ou texto."},
            "title": {"type": "STRING", "description": "Título da ata."},
            "save_docx": {"type": "BOOLEAN", "description": "Salvar DOCX (default true)."},
        },
        "required": ["action"],
    },
    "handler": meeting_minutes,
}
