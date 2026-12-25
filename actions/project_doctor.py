import os
import subprocess
import sys
import time
from pathlib import Path

from core import gemini, outcome


def _run(cmd: str, cwd: str | None, timeout: int) -> dict:
    p = subprocess.run(
        cmd,
        cwd=cwd or None,
        shell=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    out = (p.stdout or "") + ("\n" + p.stderr if p.stderr else "")
    return {"exit_code": p.returncode, "output": out.strip()[-12000:]}


def _diagnose(context: str) -> str:
    prompt = (
        "VocÃª Ã© o JARVIS Project Doctor. Analise o erro/log abaixo e responda em portuguÃªs com:\n"
        "1) Causa provÃ¡vel\n2) EvidÃªncia no log\n3) CorreÃ§Ã£o passo a passo\n4) Comando(s) seguros para corrigir (se houver)\n"
        "5) Como validar que resolveu.\nSeja objetivo e prÃ¡tico.\n\nLOG/CONTEXTO:\n" + context[:16000]
    )
    resp = gemini.call(prompt, tier=gemini.SMART, timeout_ms=90000)
    return ((getattr(resp, "text", None) or "").strip() or "NÃ£o foi possÃ­vel gerar diagnÃ³stico.")


def project_doctor(params: dict) -> str:
    action = (params.get("action") or "diagnose").strip().lower()
    command = (params.get("command") or "").strip()
    cwd = (params.get("cwd") or "").strip() or None
    log_text = (params.get("log_text") or "").strip()
    timeout = int(params.get("timeout") or 120)
    apply_fix = bool(params.get("apply_fix", False))
    fix_command = (params.get("fix_command") or "").strip()

    if action == "run_and_diagnose":
        if not command:
            return outcome.unverified("project_doctor", "Informe command para executar.")
        try:
            r = _run(command, cwd, timeout)
        except subprocess.TimeoutExpired:
            return outcome.unverified("project_doctor", f"Comando excedeu {timeout}s", command=command, cwd=cwd)
        diag = _diagnose(
            f"$ {command}\nCWD: {cwd or os.getcwd()}\nEXIT: {r['exit_code']}\n\nSAÃDA:\n{r['output']}"
        )
        status = "ok" if r["exit_code"] == 0 else "failed"
        result = {"action": action, "status": status, "exit_code": r["exit_code"], "output": r["output"][-4000:], "diagnosis": diag}
        if r["exit_code"] != 0 and apply_fix and fix_command:
            try:
                fix = _run(fix_command, cwd, timeout)
                result["fix_command"] = fix_command
                result["fix_exit_code"] = fix["exit_code"]
                result["fix_output"] = fix["output"][-4000:]
            except subprocess.TimeoutExpired:
                result["fix_error"] = f"fix_command excedeu {timeout}s"
        return outcome.done("project_doctor", **result)

    if action == "diagnose":
        context = log_text
        if command:
            try:
                r = _run(command, cwd, timeout)
                context = (context + "\n\n" if context else "") + f"$ {command}\nEXIT: {r['exit_code']}\n{r['output']}"
            except Exception as e:
                context = (context + "\n\n" if context else "") + f"$ {command}\nERRO AO EXECUTAR: {e}"
        if not context:
            return outcome.unverified("project_doctor", "Informe log_text ou command para diagnosticar.")
        return outcome.done("project_doctor", action=action, diagnosis=_diagnose(context))

    if action == "apply_fix":
        if not fix_command:
            return outcome.unverified("project_doctor", "Informe fix_command.")
        if not apply_fix:
            return outcome.unverified("project_doctor", "Defina apply_fix=true para executar a correÃ§Ã£o.")
        try:
            fix = _run(fix_command, cwd, timeout)
        except subprocess.TimeoutExpired:
            return outcome.unverified("project_doctor", f"fix_command excedeu {timeout}s")
        return outcome.done("project_doctor", action=action, fix_command=fix_command, exit_code=fix["exit_code"], output=fix["output"][-4000:])

    return outcome.unverified("project_doctor", f"AÃ§Ã£o desconhecida: {action}")


TOOL = {
    "name": "project_doctor",
    "description": (
        "Diagnostica problemas de execuÃ§Ã£o de projetos/PC: roda comando, captura erro, explica causa e sugere correÃ§Ã£o. "
        "Pode executar um fix_command explÃ­cito quando apply_fix=true. "
        "AÃ§Ãµes: run_and_diagnose, diagnose, apply_fix."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "run_and_diagnose | diagnose | apply_fix"},
            "command": {"type": "STRING", "description": "Comando do projeto para executar/diagnosticar."},
            "cwd": {"type": "STRING", "description": "DiretÃ³rio de trabalho."},
            "log_text": {"type": "STRING", "description": "Log/erro jÃ¡ capturado."},
            "fix_command": {"type": "STRING", "description": "Comando de correÃ§Ã£o (usado com apply_fix=true)."},
            "apply_fix": {"type": "BOOLEAN", "description": "Executar fix_command explicitamente."},
            "timeout": {"type": "INTEGER", "description": "Timeout em segundos (default 120)."},
        },
        "required": ["action"],
    },
    "handler": project_doctor,
}

