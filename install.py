# -*- coding: utf-8 -*-
"""
Универсальный установщик скилла и MCP-интеграции 1С:Предприятие 8.3 (1c-enterprise).
Позволяет любому пользователю после клонирования репозитория с GitHub установить
все зависимости, зарегистрировать скилл и подключить MCP-сервер 1С одной командой:
    python install.py
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")


def main():
    base_dir = Path(__file__).resolve().parent
    print("=== Установка скилла и интеграции 1С:Предприятие 8.3 (1c-enterprise) ===")

    # 1. Установка зависимостей Python
    req_file = base_dir / "requirements.txt"
    if req_file.exists():
        print("\n[1/4] Установка зависимостей Python...")
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(req_file)], check=False)

    # 2. Поиск 1С на компьютере пользователя
    sys.path.insert(0, str(base_dir))
    import cli_1c

    exe_1c = cli_1c.find_1c_executable()
    if exe_1c:
        print(f"\n[2/4] Найдена платформа 1С: {exe_1c}")
    else:
        print("\n[2/4] Внимание: 1cv8t.exe / 1cv8.exe не найден в стандартных папках Program Files.")
        print("      Вы сможете указать путь позже через переменную окружения ONEC_EXE.")

    # 3. Установка скилла в глобальную папку Antigravity (~/.gemini/config/skills/1c-enterprise)
    home = Path.home()
    gemini_config = home / ".gemini" / "config"
    skill_src = base_dir / "скил" if (base_dir / "скил").exists() else base_dir
    skill_dst = gemini_config / "skills" / "1c-enterprise"

    print(f"\n[3/4] Копирование скилла в {skill_dst}...")
    skill_dst.parent.mkdir(parents=True, exist_ok=True)
    if skill_dst.exists():
        shutil.rmtree(skill_dst)
    shutil.copytree(
        skill_src,
        skill_dst,
        ignore=shutil.ignore_patterns(
            ".git",
            ".gemini",
            ".agents",
            "__pycache__",
            "*.pyc",
            "*.pyo",
            "scratch",
            "screenshots",
        ),
    )

    # Регистрируем skills.json
    skills_json_path = gemini_config / "skills.json"
    skills_data = {"entries": [{"path": "~/.gemini/config/skills"}]}
    if skills_json_path.exists():
        try:
            skills_data = json.loads(skills_json_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    entries = skills_data.setdefault("entries", [])
    if not any(e.get("path") == "~/.gemini/config/skills" for e in entries):
        entries.append({"path": "~/.gemini/config/skills"})
    skills_json_path.write_text(json.dumps(skills_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # 4. Регистрация MCP-сервера в ~/.gemini/config/mcp_config.json
    mcp_json_path = gemini_config / "mcp_config.json"
    mcp_server_script = base_dir / "mcp_1c_server.py"
    if not mcp_server_script.exists() and (base_dir / "scripts" / "mcp_1c_server.py").exists():
        mcp_server_script = base_dir / "scripts" / "mcp_1c_server.py"

    mcp_data = {"mcpServers": {}}
    if mcp_json_path.exists():
        try:
            mcp_data = json.loads(mcp_json_path.read_text(encoding="utf-8"))
        except Exception:
            pass

    env_cfg = {"PYTHONIOENCODING": "utf-8"}
    if exe_1c:
        env_cfg["ONEC_EXE"] = exe_1c

    mcp_data.setdefault("mcpServers", {})["1c-enterprise"] = {
        "command": sys.executable,
        "args": [str(mcp_server_script)],
        "env": env_cfg,
    }
    mcp_json_path.write_text(json.dumps(mcp_data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[4/4] MCP-сервер '1c-enterprise' зарегистрирован в {mcp_json_path}")
    print("\nГотово! Перезапустите агент/IDE, чтобы инструменты MCP и скилл 1c-enterprise активировались.")


if __name__ == "__main__":
    main()
