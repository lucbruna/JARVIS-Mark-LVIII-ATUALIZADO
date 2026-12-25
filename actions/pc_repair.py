import subprocess
from pathlib import Path

from core import outcome

# Safe/common Windows repair recipes. Each requires confirm=true to execute.
RECIPES = {
    "flush_dns": {
        "desc": "Limpa cache DNS",
        "cmd": "ipconfig /flushdns",
    },
    "renew_ip": {
        "desc": "Renova IP (release/renew)",
        "cmd": "ipconfig /release && ipconfig /renew",
    },
    "winsock_reset": {
        "desc": "Reseta Winsock (pode exigir reinício)",
        "cmd": "netsh winsock reset",
    },
    "network_reset": {
        "desc": "Reseta pilha TCP/IP (pode exigir reinício)",
        "cmd": "netsh int ip reset",
    },
    "sfc": {
        "desc": "Verifica/repara arquivos de sistema (SFC)",
        "cmd": "sfc /scannow",
    },
    "dism_restore": {
        "desc": "Repara imagem do Windows (DISM)",
        "cmd": "DISM /Online /Cleanup-Image /RestoreHealth",
    },
    "clear_print_spooler": {
        "desc": "Limpa fila de impressão travada",
        "cmd": 'net stop spooler && del /Q /F /S "%systemroot%\\System32\\Spool\\Printers\\*" && net start spooler',
    },
    "restart_explorer": {
        "desc": "Reinicia Windows Explorer",
        "cmd": "taskkill /f /im explorer.exe && start explorer.exe",
    },
}


def _run(cmd: str, timeout: int = 300) -> dict:
    p = subprocess.run(
        cmd, shell=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=timeout,
    )
    out = ((p.stdout or "") + ("\n" + p.stderr if p.stderr else "")).strip()
    return {"exit_code": p.returncode, "output": out[-8000:]}


def pc_repair(params: dict) -> str:
    action = (params.get("action") or "list").strip().lower()
    recipe = (params.get("recipe") or "").strip().lower()
    confirm = bool(params.get("confirm", False))
    timeout = int(params.get("timeout") or 300)
    custom_cmd = (params.get("command") or "").strip()

    if action == "list":
        items = [{"recipe": k, "description": v["desc"], "command": v["cmd"]} for k, v in RECIPES.items()]
        return outcome.done("pc_repair", action=action, recipes=items)

    if action == "run":
        if recipe not in RECIPES and not custom_cmd:
            return outcome.unverified("pc_repair", f"Receita desconhecida: {recipe}", available=list(RECIPES.keys()))
        cmd = custom_cmd or RECIPES[recipe]["cmd"]
        desc = "comando personalizado" if custom_cmd else RECIPES[recipe]["desc"]
        if not confirm:
            return outcome.unverified("pc_repair", "Confirmação necessária: defina confirm=true para executar.", recipe=recipe or "custom", description=desc, command=cmd)
        try:
            r = _run(cmd, timeout=timeout)
        except subprocess.TimeoutExpired:
            return outcome.unverified("pc_repair", f"Comando excedeu {timeout}s", recipe=recipe, command=cmd)
        return outcome.done("pc_repair", action=action, recipe=recipe or "custom", description=desc, command=cmd, exit_code=r["exit_code"], output=r["output"], ok=r["exit_code"] == 0)

    return outcome.unverified("pc_repair", f"Ação desconhecida: {action}")


TOOL = {
    "name": "pc_repair",
    "description": (
        "Correções seguras e comuns do Windows/PC (DNS, rede, SFC, DISM, spooler de impressão, Explorer). "
        "Lista receitas ou executa com confirm=true. Ações: list, run."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "list | run"},
            "recipe": {"type": "STRING", "description": "flush_dns | renew_ip | winsock_reset | network_reset | sfc | dism_restore | clear_print_spooler | restart_explorer"},
            "command": {"type": "STRING", "description": "Comando personalizado (alternativa à receita)."},
            "confirm": {"type": "BOOLEAN", "description": "Obrigatório true para executar."},
            "timeout": {"type": "INTEGER", "description": "Timeout em segundos (default 300)."},
        },
        "required": ["action"],
    },
    "handler": pc_repair,
}
