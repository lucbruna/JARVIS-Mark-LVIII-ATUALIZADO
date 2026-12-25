import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from core import gemini, outcome


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def _gemini_text(prompt, image_path: Path | None = None, tier=gemini.SMART) -> str:
    parts = []
    if image_path and image_path.exists():
        try:
            from PIL import Image
            parts.append(Image.open(image_path))
        except Exception:
            parts.append(image_path.read_bytes())
    parts.append(prompt)
    resp = gemini.call(parts, tier=tier, timeout_ms=90000)
    if resp is None:
        return ""
    return (getattr(resp, "text", None) or "").strip()


def _capture_webcam(camera_index: int = 0) -> Path:
    try:
        import cv2
    except Exception as e:
        raise RuntimeError("OpenCV (cv2) não instalado para captura de webcam.") from e
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        raise RuntimeError(f"Não foi possível abrir a webcam (índice {camera_index}).")
    frame = None
    for _ in range(8):
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.1)
    cap.release()
    if frame is None:
        raise RuntimeError("Falha ao capturar imagem da webcam.")
    out = Path(tempfile.gettempdir()) / f"jarvis_scan_{int(time.time())}.jpg"
    cv2.imwrite(str(out), frame)
    return out


def _ocr_image(path: Path) -> str:
    try:
        import pytesseract
        from PIL import Image
        txt = (pytesseract.image_to_string(Image.open(path), lang="por+eng") or "").strip()
        if txt:
            return txt
    except Exception:
        pass
    return _gemini_text(
        "Extraia TODO o texto visível nesta imagem/documento. Preserve tabelas com | quando possível. "
        "Retorne apenas o texto extraído.",
        image_path=path,
    )


def _export_text(text: str, out_path: Path, title: str = "Documento") -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower()
    if ext in (".txt", ".md"):
        out_path.write_text(text, encoding="utf-8")
        return out_path
    if ext == ".docx":
        from docx import Document
        doc = Document()
        doc.add_heading(title, level=0)
        for block in text.split("\n\n"):
            for line in block.splitlines():
                line = line.rstrip()
                if not line:
                    continue
                if line.startswith("# "):
                    doc.add_heading(line[2:].strip(), level=1)
                elif line.startswith("## "):
                    doc.add_heading(line[3:].strip(), level=2)
                elif line.startswith("- ") or line.startswith("* "):
                    doc.add_paragraph(line[2:].strip(), style="List Bullet")
                else:
                    doc.add_paragraph(line)
            doc.add_paragraph("")
        doc.save(out_path)
        return out_path
    if ext == ".pdf":
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfgen import canvas
            c = canvas.Canvas(str(out_path), pagesize=A4)
            w, h = A4
            y = h - 40
            c.setFont("Helvetica", 10)
            for raw in text.splitlines() or [""]:
                line = raw.replace("\t", "    ")
                while len(line) > 110:
                    c.drawString(40, y, line[:110]); line = line[110:]; y -= 14
                    if y < 40:
                        c.showPage(); c.setFont("Helvetica", 10); y = h - 40
                c.drawString(40, y, line); y -= 14
                if y < 40:
                    c.showPage(); c.setFont("Helvetica", 10); y = h - 40
            c.save()
            return out_path
        except Exception:
            alt = out_path.with_suffix(".txt")
            alt.write_text(text, encoding="utf-8")
            return alt
    if ext == ".xlsx":
        try:
            from openpyxl import Workbook
        except Exception as e:
            raise RuntimeError("openpyxl não instalado para exportar xlsx.") from e
        wb = Workbook(); ws = wb.active; ws.title = "Dados"
        rows = []
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            if "|" in s and s.count("|") >= 2:
                cells = [c.strip() for c in s.strip("|").split("|")]
                if all(set(c) <= set("-: ") for c in cells):
                    continue
                rows.append(cells)
            elif "\t" in s:
                rows.append([c.strip() for c in s.split("\t")])
            elif ";" in s and s.count(";") >= 2:
                rows.append([c.strip() for c in s.split(";")])
            else:
                rows.append([s])
        for r in (rows or [[text]]):
            ws.append(r)
        wb.save(out_path)
        return out_path
    out_path.write_text(text, encoding="utf-8")
    return out_path


def _transcribe_audio(path: Path) -> str:
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8")
        segments, _info = model.transcribe(str(path), beam_size=1)
        txt = " ".join((s.text or "").strip() for s in segments).strip()
        if txt:
            return txt
    except Exception:
        pass
    return ""


def office_workflow(params: dict) -> str:
    action = (params.get("action") or "scan_to_document").strip().lower()
    title = (params.get("title") or "Documento JARVIS").strip()
    out_format = (params.get("output_format") or "docx").strip().lower().lstrip(".")
    out_name = (params.get("output_name") or title.replace(" ", "_"))[:60]
    camera_index = int(params.get("camera_index") or 0)
    source_path = (params.get("file_path") or "").strip()

    docs = Path.home() / "Documents" / "JARVIS"
    docs.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())

    if action in ("scan_to_document", "scan_table_to_excel"):
        src = Path(source_path) if source_path else _capture_webcam(camera_index)
        if not src.exists():
            return outcome.unverified("office_workflow", f"Arquivo não encontrado: {src}")
        text = _ocr_image(src)
        if not text:
            return outcome.unverified("office_workflow", "Não consegui extrair texto da imagem/documento.")
        if action == "scan_table_to_excel" or out_format == "xlsx":
            structured = _gemini_text(
                "Extraia a(s) tabela(s) do texto abaixo e devolva SOMENTE TSV (colunas separadas por TAB, uma linha por registro). "
                "Mantenha cabeçalho e valores fiéis. Sem explicações.\n\nTEXTO:\n" + text[:12000],
                tier=gemini.SMART,
            ) or text
            out = docs / f"{out_name}_{stamp}.xlsx"
            final = _export_text(structured, out, title=title)
            return outcome.done("office_workflow", action=action, source=str(src), output=str(final), chars=len(structured), format="xlsx")
        structured = _gemini_text(
            "Organize o texto abaixo em um documento limpo e bem formatado em português. "
            "Corrija quebras de OCR óbvias, preserve valores, nomes e tabelas. "
            "Use títulos Markdown (#/##) e listas quando fizer sentido.\n\nTEXTO:\n" + text[:12000],
            tier=gemini.SMART,
        ) or text
        out = docs / f"{out_name}_{stamp}.{out_format}"
        final = _export_text(structured, out, title=title)
        return outcome.done("office_workflow", action=action, source=str(src), output=str(final), chars=len(structured))

    if action == "transcribe_audio":
        if not source_path:
            return outcome.unverified("office_workflow", "Informe file_path do áudio para transcrever.")
        src = Path(source_path)
        if not src.exists():
            return outcome.unverified("office_workflow", f"Áudio não encontrado: {src}")
        text = _transcribe_audio(src)
        if not text:
            return outcome.unverified("office_workflow", "Não consegui transcrever (instale faster-whisper ou use stt_modern).")
        fmt = out_format if out_format in ("txt", "docx", "pdf", "md") else "txt"
        out = docs / f"{out_name}_{stamp}.{fmt}"
        final = _export_text(text, out, title=title)
        return outcome.done("office_workflow", action=action, source=str(src), output=str(final), chars=len(text))

    if action == "dictation_to_word":
        text = (params.get("text") or "").strip()
        if not text:
            return outcome.unverified("office_workflow", "Informe text (ou use voice_dictation/stt e depois esta ação).")
        out = Path(source_path) if source_path.lower().endswith(".docx") else (docs / f"{out_name}_{stamp}.docx")
        if source_path.lower().endswith(".docx") and Path(source_path).exists():
            from docx import Document
            doc = Document(source_path)
            doc.add_paragraph(text)
            doc.save(source_path)
            out = Path(source_path)
        else:
            _export_text(text, out, title=title)
        return outcome.done("office_workflow", action=action, output=str(out), chars=len(text))

    return outcome.unverified("office_workflow", f"Ação desconhecida: {action}")


TOOL = {
    "name": "office_workflow",
    "description": (
        "Produtividade/home office: escaneia documento pela webcam (ou arquivo de imagem), faz OCR e exporta para Word/Excel/PDF/TXT; "
        "transcreve áudio para documento; grava texto ditado em Word. "
        "Ações: scan_to_document, scan_table_to_excel, transcribe_audio, dictation_to_word."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "scan_to_document | scan_table_to_excel | transcribe_audio | dictation_to_word"},
            "file_path": {"type": "STRING", "description": "Imagem/áudio/documento de origem (opcional no scan webcam)."},
            "output_format": {"type": "STRING", "description": "docx | pdf | txt | md | xlsx"},
            "output_name": {"type": "STRING", "description": "Nome base do arquivo de saída."},
            "title": {"type": "STRING", "description": "Título do documento."},
            "text": {"type": "STRING", "description": "Texto para dictation_to_word."},
            "camera_index": {"type": "INTEGER", "description": "Índice da webcam (default 0)."},
        },
        "required": ["action"],
    },
    "handler": office_workflow,
}
