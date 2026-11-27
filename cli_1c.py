# -*- coding: utf-8 -*-
"""
Универсальная CLI-утилита и библиотека интеграции с 1С:Предприятие 8.3 (Учебная и коммерческая версии).
Путь по умолчанию в колледже: g:\\УКГП\\ТРиЗБД\\Практическая по 1С\\Демо\\интеграция\\cli_1c.py
"""

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Any

sys.dont_write_bytecode = True
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

import xml_generator as xg
import gui_1c
import diagram_generator as dg


def find_1c_executable() -> Optional[str]:
    """Автоматически находит исполняемый файл 1cv8t.exe или 1cv8.exe на компьютере."""
    env_exe = os.environ.get("ONEC_EXE")
    if env_exe and os.path.exists(env_exe):
        return env_exe

    search_patterns = [
        r"C:\Program Files (x86)\1cv8t\*\bin\1cv8t.exe",
        r"C:\Program Files\1cv8t\*\bin\1cv8t.exe",
        r"C:\Program Files (x86)\1cv8\*\bin\1cv8.exe",
        r"C:\Program Files\1cv8\*\bin\1cv8.exe",
    ]
    candidates = []
    for pattern in search_patterns:
        candidates.extend(glob.glob(pattern))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0]


def get_ibases_paths() -> List[str]:
    """Возвращает пути к файлам списка баз ibases.v8i (учебная и полная версии)."""
    appdata = os.environ.get("APPDATA", "")
    paths = [
        os.path.join(appdata, "1C", "1cestartt", "ibases.v8i"),
        os.path.join(appdata, "1C", "1CEStart", "ibases.v8i"),
    ]
    return paths


def list_registered_infobases() -> List[Dict[str, str]]:
    """Читает список зарегистрированных информационных баз из ibases.v8i."""
    result = []
    for v8i_path in get_ibases_paths():
        if not os.path.exists(v8i_path):
            continue
        with open(v8i_path, "r", encoding="utf-8-sig", errors="replace") as f:
            current_name = None
            current_entry: Dict[str, str] = {}
            for raw_line in f:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("[") and line.endswith("]"):
                    if current_name:
                        current_entry["name"] = current_name
                        current_entry["v8i_file"] = v8i_path
                        result.append(current_entry)
                    current_name = line[1:-1]
                    current_entry = {}
                elif "=" in line and current_name:
                    k, v = line.split("=", 1)
                    current_entry[k.strip()] = v.strip()
            if current_name:
                current_entry["name"] = current_name
                current_entry["v8i_file"] = v8i_path
                result.append(current_entry)
    return result


def register_infobase_in_v8i(name: str, ib_path: str) -> List[str]:
    """Регистрирует файловую информационную базу в ibases.v8i, чтобы она отображалась в окне запуска 1С."""
    abs_ib_path = os.path.abspath(ib_path)
    updated_files = []
    for v8i_path in get_ibases_paths():
        os.makedirs(os.path.dirname(v8i_path), exist_ok=True)
        existing = ""
        if os.path.exists(v8i_path):
            with open(v8i_path, "r", encoding="utf-8-sig", errors="replace") as f:
                existing = f.read()
        if f"[{name}]" in existing or f'File="{abs_ib_path}"' in existing:
            updated_files.append(v8i_path)
            continue
        block = (
            f"\n[{name}]\n"
            f'Connect=File="{abs_ib_path}";\n'
            f"ID={uuid.uuid4()}\n"
            f"OrderInList=256\n"
            f"Folder=/\n"
            f"OrderInTree=256\n"
            f"External=0\n"
            f"ClientConnectionSpeed=Normal\n"
            f"App=Auto\n"
            f"WA=1\n"
        )
        with open(v8i_path, "a", encoding="utf-8-sig") as f:
            f.write(block)
        updated_files.append(v8i_path)
    return updated_files


def run_1c_command(
    args: List[str],
    user: Optional[str] = None,
    password: Optional[str] = None,
    timeout: int = 120,
) -> Dict[str, Any]:
    """Выполняет пакетную команду 1cv8t.exe / 1cv8.exe с перехватом лога /Out."""
    exe = find_1c_executable()
    if not exe:
        return {"ok": False, "error": "Исполняемый файл 1cv8t.exe / 1cv8.exe не найден."}

    with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as tmp:
        log_path = tmp.name

    try:
        full_args = [exe] + args
        if user:
            full_args.extend(["/N", user])
        if password:
            full_args.extend(["/P", password])
        full_args.extend([
            "/Out",
            log_path,
            "/DisableStartupDialogs",
            "/DisableStartupMessages",
        ])

        proc = subprocess.run(full_args, timeout=timeout, check=False)
        log_text = ""
        if os.path.exists(log_path):
            with open(log_path, "r", encoding="utf-8-sig", errors="replace") as f:
                log_text = f.read().strip()

        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "command": full_args,
            "log": log_text,
        }
    finally:
        if os.path.exists(log_path):
            try:
                os.remove(log_path)
            except OSError:
                pass


def create_infobase(
    ib_path: str,
    register_name: Optional[str] = None,
    init_default_xml: bool = False,
    xml_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Создает новую файловую информационную базу 1С и (при init_default_xml или xml_dir) выгружает стартовый XML."""
    abs_path = os.path.abspath(ib_path)
    os.makedirs(abs_path, exist_ok=True)
    exe = find_1c_executable()
    if not exe:
        return {"ok": False, "error": "Исполняемый файл 1cv8t.exe / 1cv8.exe не найден."}

    with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as tmp:
        log_path = tmp.name

    try:
        # 1cv8t.exe CREATEINFOBASE на Windows требует неэкранированные кавычки в File="..."
        cmd_str = (
            f'"{exe}" CREATEINFOBASE File="{abs_path}";Locale="ru_RU" '
            f'/Out "{log_path}" /DisableStartupDialogs /DisableStartupMessages'
        )
        proc = subprocess.run(cmd_str, shell=True, timeout=120, check=False)
        log_text = ""
        if os.path.exists(log_path):
            with open(log_path, "r", encoding="utf-8-sig", errors="replace") as f:
                log_text = f.read().strip()
        res: Dict[str, Any] = {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "command": cmd_str,
            "log": log_text,
        }
    finally:
        if os.path.exists(log_path):
            try:
                os.remove(log_path)
            except OSError:
                pass

    if res["ok"] and register_name:
        res["registered_in"] = register_infobase_in_v8i(register_name, abs_path)
    if res["ok"] and (init_default_xml or xml_dir):
        target_xml_dir = os.path.abspath(xml_dir) if xml_dir else os.path.join(os.path.dirname(abs_path), "КонфигурацияXML")
        dump_res = dump_config_to_xml(abs_path, target_xml_dir)
        res["initial_xml_dump"] = dump_res
    res["ib_path"] = abs_path
    return res


def validate_xml_forms(xml_dir: str) -> Dict[str, Any]:
    """
    Проверяет, что для каждого <Form>ИмяФормы</Form> внутри объектов метаданных существует описание
    Forms/<ИмяФормы>/Ext/Form.xml (и автоматически исправляет частую ошибку вложенности Ext/Form/Form.xml -> Ext/Form.xml).
    Предотвращает «немую» загрузку пустой формы без элементов в 1С 8.3!
    """
    import re

    abs_xml = os.path.abspath(xml_dir)
    missing_forms: List[Dict[str, str]] = []
    auto_fixed: List[Dict[str, str]] = []

    for folder in ("Catalogs", "Documents", "DataProcessors", "Reports"):
        fdir = os.path.join(abs_xml, folder)
        if not os.path.isdir(fdir):
            continue
        for fn in sorted(os.listdir(fdir)):
            if not fn.endswith(".xml"):
                continue
            obj_name = os.path.splitext(fn)[0]
            obj_xml = os.path.join(fdir, fn)
            try:
                with open(obj_xml, "r", encoding="utf-8", errors="replace") as f:
                    txt = f.read()
            except Exception:
                continue
            for m in re.finditer(r"<Form>([^<]+)</Form>", txt):
                form_name = m.group(1).strip()
                if not form_name:
                    continue
                meta_f = os.path.join(fdir, obj_name, "Forms", f"{form_name}.xml")
                ext_f = os.path.join(fdir, obj_name, "Forms", form_name, "Ext", "Form.xml")
                wrong_nested_f = os.path.join(fdir, obj_name, "Forms", form_name, "Ext", "Form", "Form.xml")

                if not os.path.exists(ext_f) and os.path.exists(wrong_nested_f):
                    os.makedirs(os.path.dirname(ext_f), exist_ok=True)
                    shutil.move(wrong_nested_f, ext_f)
                    auto_fixed.append({"object": f"{folder}/{obj_name}", "form": form_name, "moved_to": ext_f})

                if not os.path.exists(meta_f) or not os.path.exists(ext_f):
                    missing_forms.append({
                        "object": f"{folder}/{obj_name}",
                        "form": form_name,
                        "expected_meta_xml": meta_f,
                        "expected_ext_form_xml": ext_f,
                    })

    return {
        "ok": len(missing_forms) == 0,
        "auto_fixed_nested_form_xml": auto_fixed,
        "missing_forms": missing_forms,
    }


def _attach_lock_hint(res: Dict[str, Any]) -> Dict[str, Any]:
    log_low = (res.get("log") or "").lower()
    if not res.get("ok") and ("блокировк" in log_low or "заблокирован" in log_low):
        res["lock_hint"] = (
            "Информационная база заблокирована открытым окном Конфигуратора или 1С:Предприятие. "
            "Выполни close-1c или передай флаг --force-close."
        )
    return res


def dump_config_to_xml(
    ib_path: str,
    xml_dir: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> Dict[str, Any]:
    """Выгружает конфигурацию информационной базы в иерархические XML-файлы."""
    if force_close:
        gui_1c.close_1c_processes(force=True)
    abs_ib = os.path.abspath(ib_path)
    abs_xml = os.path.abspath(xml_dir)
    os.makedirs(abs_xml, exist_ok=True)
    res = run_1c_command(
        ["DESIGNER", "/F", abs_ib, "/DumpConfigToFiles", abs_xml],
        user=user,
        password=password,
    )
    if res["ok"]:
        files = []
        for root, _, filenames in os.walk(abs_xml):
            for fn in filenames:
                files.append(os.path.relpath(os.path.join(root, fn), abs_xml))
        res["files"] = sorted(files)
        res["xml_dir"] = abs_xml
    return _attach_lock_hint(res)


def load_config_from_xml(
    ib_path: str,
    xml_dir: str,
    update_db: bool = True,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> Dict[str, Any]:
    """Загружает конфигурацию из XML-файлов в информационную базу (с предварительной проверкой путей форм) и обновляет БД."""
    if force_close:
        gui_1c.close_1c_processes(force=True)
    abs_ib = os.path.abspath(ib_path)
    abs_xml = os.path.abspath(xml_dir)

    form_check = validate_xml_forms(abs_xml)
    if not form_check["ok"]:
        return {
            "ok": False,
            "stage": "validate_xml_forms",
            "error": (
                "Обнаружены привязанные формы (<Form>), для которых отсутствует файл Forms/<ИмяФормы>/Ext/Form.xml! "
                "Помни: Form.xml лежит в Ext/Form.xml, а Module.bsl — в Ext/Form/Module.bsl."
            ),
            "missing_forms": form_check["missing_forms"],
        }

    dump_info = os.path.join(abs_xml, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        try:
            os.remove(dump_info)
        except OSError:
            pass
    cmd = ["DESIGNER", "/F", abs_ib, "/LoadConfigFromFiles", abs_xml]
    if update_db:
        cmd.append("/UpdateDBCfg")
    res = run_1c_command(cmd, user=user, password=password)
    if form_check.get("auto_fixed_nested_form_xml"):
        res["auto_fixed_nested_form_xml"] = form_check["auto_fixed_nested_form_xml"]
    return _attach_lock_hint(res)


# Короткие алиасы функций для удобства импорта в пользовательских Python-скриптах (cli_1c.load_xml / cli_1c.dump_xml)
dump_xml = dump_config_to_xml
load_xml = load_config_from_xml


def check_config(
    ib_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> Dict[str, Any]:
    """Проверяет конфигурацию и синтаксис модулей BSL через Конфигуратор."""
    if force_close:
        gui_1c.close_1c_processes(force=True)
    abs_ib = os.path.abspath(ib_path)
    cmd = [
        "DESIGNER",
        "/F",
        abs_ib,
        "/CheckConfig",
        "-ConfigLogIntegrity",
        "-IncorrectReferences",
        "-ThinClient",
        "-Server",
        "-ExternalConnection",
        "/CheckModules",
        "-ThinClient",
        "-Server",
        "-ExternalConnection",
    ]
    return _attach_lock_hint(run_1c_command(cmd, user=user, password=password))


def dump_dt(
    ib_path: str,
    dt_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Выгружает информационную базу в архив .dt."""
    abs_ib = os.path.abspath(ib_path)
    abs_dt = os.path.abspath(dt_path)
    os.makedirs(os.path.dirname(abs_dt), exist_ok=True)
    res = run_1c_command(["DESIGNER", "/F", abs_ib, "/DumpIB", abs_dt], user=user, password=password)
    res["dt_path"] = abs_dt
    return res


def restore_dt(
    ib_path: str,
    dt_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Загружает информационную базу из архива .dt."""
    abs_ib = os.path.abspath(ib_path)
    abs_dt = os.path.abspath(dt_path)
    if not os.path.exists(os.path.join(abs_ib, "1Cv8.1CD")):
        create_infobase(abs_ib)
    return run_1c_command(["DESIGNER", "/F", abs_ib, "/RestoreIB", abs_dt], user=user, password=password)


def inspect_1cd(ib_path: str, xml_dir: Optional[str] = None) -> Dict[str, Any]:
    """Прямое чтение таблиц 1Cv8.1CD через библиотеку onec_dtools (без запуска 1С) + сводка метаданных из КонфигурацияXML."""
    import onec_dtools

    cd_file = ib_path if ib_path.lower().endswith(".1cd") else os.path.join(ib_path, "1Cv8.1CD")
    if not os.path.exists(cd_file):
        return {"ok": False, "error": f"Файл 1Cv8.1CD не найден по пути: {cd_file}"}

    # Дополнительно собираем логические имена объектов из указанной или соседней папки КонфигурацияXML,
    # чтобы агент сразу видел сопоставление физических таблиц (_Reference*, _Document*) и объектов метаданных.
    ib_dir = os.path.dirname(os.path.abspath(cd_file))
    xml_dir_candidate = os.path.abspath(xml_dir) if xml_dir else os.path.join(os.path.dirname(ib_dir), "КонфигурацияXML")
    logical_metadata: Dict[str, List[str]] = {}
    if os.path.isdir(xml_dir_candidate):
        for folder in ["Catalogs", "Documents", "Enums", "DataProcessors", "Reports", "InformationRegisters", "AccumulationRegisters"]:
            f_path = os.path.join(xml_dir_candidate, folder)
            if os.path.isdir(f_path):
                logical_metadata[folder] = sorted(
                    os.path.splitext(fn)[0] for fn in os.listdir(f_path) if fn.endswith(".xml")
                )

    with open(cd_file, "rb") as f:
        db = onec_dtools.DatabaseReader(f)
        tables_summary = {}
        user_tables = []
        for t_name, t_obj in db.tables.items():
            tables_summary[t_name] = len(t_obj)
            if t_name.startswith("_Reference") or t_name.startswith("_Document") or t_name.startswith("_AccumRg") or t_name.startswith("_InfoRg") or t_name.startswith("_Enum"):
                user_tables.append({"table": t_name, "rows": len(t_obj)})

        return {
            "ok": True,
            "file": os.path.abspath(cd_file),
            "version": getattr(db, "version", "unknown"),
            "total_tables": len(db.tables),
            "logical_metadata_from_xml": logical_metadata,
            "user_data_tables": user_tables,
            "all_tables": tables_summary,
        }


def read_lab_document(
    doc_path: Optional[str] = None,
    max_chars: int = 20000,
    file_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Читает текст методички или лабораторной работы (.doc или .docx). Принимает doc_path или file_path."""
    target_path = doc_path or file_path
    if not target_path:
        return {"ok": False, "error": "Не указан путь к файлу (doc_path / file_path)."}
    abs_doc = os.path.abspath(target_path)
    if not os.path.exists(abs_doc):
        return {"ok": False, "error": f"Файл не найден: {abs_doc}"}

    ext = os.path.splitext(abs_doc)[1].lower()
    if ext == ".docx":
        try:
            import docx

            d = docx.Document(abs_doc)
            paragraphs = [p.text for p in d.paragraphs if p.text.strip()]
            for table in d.tables:
                for row in table.rows:
                    row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_txt:
                        paragraphs.append(row_txt)
            full_text = "\n".join(paragraphs)
            return {
                "ok": True,
                "path": abs_doc,
                "total_length": len(full_text),
                "text": full_text[:max_chars],
            }
        except Exception as e:
            pass

    # Для старого формата .doc (Word 97-2003) используем COM-объект Word.Application
    try:
        import win32com.client

        word = win32com.client.Dispatch("Word.Application")
        word.Visible = False
        doc = word.Documents.Open(abs_doc, ReadOnly=True)
        full_text = doc.Content.Text.replace("\r\x07", " | ").replace("\r", "\n")
        doc.Close(False)
        word.Quit()
        lines = [line.strip() for line in full_text.splitlines() if line.strip()]
        cleaned = "\n".join(lines)
        return {
            "ok": True,
            "path": abs_doc,
            "total_length": len(cleaned),
            "text": cleaned[:max_chars],
        }
    except Exception as e:
        return {"ok": False, "error": f"Ошибка чтения документа {abs_doc}: {e}"}


def launch_1c_gui(
    ib_path: str,
    mode: str = "DESIGNER",  # DESIGNER или ENTERPRISE
    user: Optional[str] = None,
    password: Optional[str] = None,
    dismiss_edu_dialog: bool = True,
) -> Dict[str, Any]:
    """Запускает окно 1С:Предприятие или Конфигуратор для указанной базы."""
    import time

    exe = find_1c_executable()
    if not exe:
        return {"ok": False, "error": "1cv8t.exe / 1cv8.exe не найден."}
    abs_ib = os.path.abspath(ib_path)
    args = [exe, mode.upper(), "/F", abs_ib]
    if user:
        args.extend(["/N", user])
    if password:
        args.extend(["/P", password])
    proc = subprocess.Popen(args)
    res: Dict[str, Any] = {"ok": True, "pid": proc.pid, "mode": mode.upper(), "ib_path": abs_ib}
    if dismiss_edu_dialog and mode.upper() == "ENTERPRISE":
        time.sleep(1.5)
        res["educational_dialog"] = gui_1c.dismiss_educational_dialog(timeout_sec=4.0)
    return res


def run_enterprise_with_screenshot(
    ib_path: str,
    screenshot_path: Optional[str] = None,
    wait_seconds: int = 5,
    close_after: bool = True,
) -> Dict[str, Any]:
    """
    Запускает 1С:Предприятие (ENTERPRISE), автоматически закрывает окно учебной версии,
    ждет отрисовки интерфейса, делает скриншот окна 1С и (опционально) закрывает процесс,
    чтобы не блокировать базу.
    """
    import time

    gui_1c.close_1c_processes(force=True)
    launch_res = launch_1c_gui(ib_path, mode="ENTERPRISE", dismiss_edu_dialog=True)
    if not launch_res.get("ok"):
        return launch_res
    ready_res = gui_1c.wait_for_1c_ready(timeout_sec=max(20.0, float(wait_seconds) + 12.0), pid=launch_res.get("pid"))
    time.sleep(max(1, wait_seconds - 1))
    gui_1c.dismiss_educational_dialog(timeout_sec=1.0)
    shot_res = gui_1c.take_screenshot(output_path=screenshot_path, window_only=True)
    if close_after:
        gui_1c.close_1c_processes(force=True)
    return {
        "ok": True,
        "launch": launch_res,
        "ready": ready_res,
        "screenshot": shot_res,
        "closed_after": close_after,
    }


def clean_startup_bsl(ib_path: str, xml_dir: str, wipe_all: bool = False) -> Dict[str, Any]:
    """
    Очищает Ext/ManagedApplicationModule.bsl от временного стартового кода и вызовов ЗавершитьРаботуСистемы(),
    перезагружая конфигурацию в базу, чтобы запуск по F5 в Конфигураторе работал штатно.
    ВАЖНО: Если в ManagedApplicationModule.bsl есть штатный вызов ОткрытьФорму(...) (например, открытие
    стартовой формы авторизации «РабочееМесто») и wipe_all=False, функция удаляет только строки с
    ЗавершитьРаботуСистемы(), сохраняя открытие стартовой формы!
    """
    gui_1c.close_1c_processes(force=True)
    abs_xml = os.path.abspath(xml_dir)
    bsl_path = os.path.join(abs_xml, "Ext", "ManagedApplicationModule.bsl")
    preserved_code = ""
    if not wipe_all and os.path.exists(bsl_path):
        with open(bsl_path, "r", encoding="utf-8-sig", errors="replace") as f:
            curr = f.read()
        if "ОткрытьФорму" in curr:
            clean_lines = [
                line for line in curr.splitlines()
                if "ЗавершитьРаботуСистемы" not in line
            ]
            preserved_code = "\n".join(clean_lines) + "\n"

    xg.set_managed_app_module(abs_xml, preserved_code)
    load_res = load_config_from_xml(ib_path, abs_xml, update_db=True)
    return {
        "ok": load_res.get("ok", False),
        "bsl_path": bsl_path,
        "preserved_open_form": bool(preserved_code),
        "load_result": load_res,
    }


def run_temp_startup_bsl(
    ib_path: str,
    xml_dir: str,
    bsl_code: str,
    wait_seconds: int = 6,
    screenshot_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Безопасно выполняет временный код BSL при старте 1С:Предприятие (в Ext/ManagedApplicationModule.bsl — КЛИЕНТСКИЙ контекст!),
    предварительно проверяет синтаксис через check_config, читает тестовый вывод из %TEMP%\\1c_test_result.txt (если скрипт записал его),
    опционально делает скриншот и ГАРАНТИРОВАННО (в блоке finally) восстанавливает исходный ManagedApplicationModule.bsl
    (без ЗавершитьРаботуСистемы) и обновляет БД, чтобы запуск по F5 в Конфигураторе никогда не ломался!
    """
    import time

    abs_ib = os.path.abspath(ib_path)
    abs_xml = os.path.abspath(xml_dir)
    bsl_path = os.path.join(abs_xml, "Ext", "ManagedApplicationModule.bsl")
    original_bsl = ""
    if os.path.exists(bsl_path):
        with open(bsl_path, "r", encoding="utf-8-sig", errors="replace") as f:
            original_bsl = f.read()
        if "ЗавершитьРаботуСистемы" in original_bsl:
            clean_lines = [l for l in original_bsl.splitlines() if "ЗавершитьРаботуСистемы" not in l]
            original_bsl = "\n".join(clean_lines) if "ОткрытьФорму" in original_bsl else ""

    result_txt_path = os.path.join(tempfile.gettempdir(), "1c_test_result.txt")
    if os.path.exists(result_txt_path):
        try:
            os.remove(result_txt_path)
        except OSError:
            pass

    gui_1c.close_1c_processes(force=True)
    check_res = None
    launch_res = None
    shot_res = None
    test_output = None
    try:
        xg.set_managed_app_module(abs_xml, bsl_code)
        load_res = load_config_from_xml(abs_ib, abs_xml, update_db=True)
        if not load_res.get("ok"):
            return {"ok": False, "stage": "load_temp_bsl", "load_result": load_res}

        # Проверяем синтаксис перед запуском, чтобы отловить ошибки клиентского контекста ManagedApplicationModule.bsl
        check_res = check_config(abs_ib)
        if not check_res.get("ok") or (check_res.get("log") and "Синтаксических ошибок не обнаружено" not in check_res.get("log", "")):
            return {
                "ok": False,
                "stage": "syntax_check",
                "hint": "Помни: Ext/ManagedApplicationModule.bsl выполняется на КЛИЕНТЕ! Серверные вызовы (Запросы, Справочники, ЗаписьЖурналаРегистрации) помещай в серверный ОбщийМодуль с флагом ВызовСервера и вызывай его из ПриНачалеРаботыСистемы().",
                "check_result": check_res,
            }

        launch_res = launch_1c_gui(abs_ib, mode="ENTERPRISE", dismiss_edu_dialog=True)
        pid = launch_res.get("pid")
        # Ждем завершения окна «Загрузка конфигурационной информации...» (первый старт после load-xml может занять 10-20 сек!)
        gui_1c.wait_for_1c_ready(timeout_sec=25.0, pid=pid)
        end_wait = time.time() + max(1, wait_seconds)
        while time.time() < end_wait:
            gui_1c.dismiss_educational_dialog(timeout_sec=0.25)
            if pid and not gui_1c.psutil.pid_exists(pid) and not screenshot_path:
                break
            time.sleep(0.4)

        if screenshot_path:
            shot_res = gui_1c.take_screenshot(output_path=screenshot_path, window_only=True)

        if os.path.exists(result_txt_path):
            try:
                with open(result_txt_path, "r", encoding="utf-8-sig", errors="replace") as rf:
                    test_output = rf.read().strip()
            except Exception:
                pass
    finally:
        gui_1c.close_1c_processes(force=True)
        xg.set_managed_app_module(abs_xml, original_bsl)
        cleanup_load = load_config_from_xml(abs_ib, abs_xml, update_db=True)

    return {
        "ok": True,
        "launch": launch_res,
        "syntax_check": check_res,
        "test_output": test_output,
        "screenshot": shot_res,
        "cleanup_restored": cleanup_load.get("ok", False),
    }


# Алиас для удобства вызова из внешних скриптов
test_startup_bsl = run_temp_startup_bsl


def sync_all_infobases(
    source_ib_path: str,
    dt_output_path: Optional[str] = None,
    target_paths: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Синхронизирует файл 1Cv8.1CD из рабочей базы (source_ib_path) во все зарегистрированные
    в ibases.v8i файловые базы (InfoBase, InfoBase1, БазаДемо и др.) и (опционально) выгружает .dt архив.
    Гарантирует, что какую бы базу из списка запуска ни открыл преподаватель/экзаменатор, там будет актуальное решение.
    """
    import re

    gui_1c.close_1c_processes(force=True)
    abs_src_dir = os.path.abspath(source_ib_path)
    src_1cd = abs_src_dir if abs_src_dir.lower().endswith(".1cd") else os.path.join(abs_src_dir, "1Cv8.1CD")
    if not os.path.exists(src_1cd):
        return {"ok": False, "error": f"Исходный файл 1Cv8.1CD не найден: {src_1cd}"}

    destinations = set()
    if target_paths:
        for p in target_paths:
            destinations.add(os.path.abspath(p))
    else:
        for entry in list_registered_infobases():
            conn = entry.get("Connect", "")
            m = re.search(r'File="([^"]+)"', conn, re.IGNORECASE)
            if m:
                destinations.add(os.path.abspath(m.group(1)))

    copied_to = []
    errors = []
    for dest_dir in sorted(destinations):
        dest_1cd = dest_dir if dest_dir.lower().endswith(".1cd") else os.path.join(dest_dir, "1Cv8.1CD")
        if os.path.normcase(os.path.abspath(dest_1cd)) == os.path.normcase(os.path.abspath(src_1cd)):
            continue
        try:
            os.makedirs(os.path.dirname(dest_1cd), exist_ok=True)
            shutil.copy2(src_1cd, dest_1cd)
            copied_to.append(dest_1cd)
        except Exception as e:
            errors.append({"target": dest_1cd, "error": str(e)})

    dt_res = None
    if dt_output_path:
        ib_folder = os.path.dirname(src_1cd) if abs_src_dir.lower().endswith(".1cd") else abs_src_dir
        dt_res = dump_dt(ib_folder, dt_output_path)

    return {
        "ok": len(errors) == 0,
        "source_1cd": src_1cd,
        "synced_infobases": copied_to,
        "dt_export": dt_res,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser(description="CLI-интеграция 1С:Предприятие 8.3 для колледжа")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="Показать статус установки 1С и список баз")

    p_create = sub.add_parser("create-ib", help="Создать новую информационную базу")
    p_create.add_argument("path", help="Путь к папке базы")
    p_create.add_argument("--name", help="Имя для регистрации в окне запуска 1С", default=None)
    p_create.add_argument(
        "--dump-xml",
        nargs="?",
        const=True,
        default=False,
        help="Сразу выгрузить пустую XML-конфигурацию (можно без аргумента или указать путь к папке XML)",
    )
    p_create.add_argument("--xml-dir", default=None, help="Путь к папке выгрузки XML (опционально)")

    p_dump = sub.add_parser("dump-xml", help="Выгрузить конфигурацию базы в XML")
    p_dump.add_argument("ib_path", help="Путь к базе 1С")
    p_dump.add_argument("xml_dir", help="Папка для выгрузки XML")
    p_dump.add_argument("--user", default=None)
    p_dump.add_argument("--password", default=None)
    p_dump.add_argument("--force-close", action="store_true", help="Автоматически закрыть открытые окна 1С перед выгрузкой")

    p_load = sub.add_parser("load-xml", help="Загрузить конфигурацию из XML в базу и обновить БД")
    p_load.add_argument("ib_path", help="Путь к базе 1С")
    p_load.add_argument("xml_dir", help="Папка с XML-файлами конфигурации")
    p_load.add_argument("--user", default=None)
    p_load.add_argument("--password", default=None)
    p_load.add_argument("--force-close", action="store_true", help="Автоматически закрыть открытые окна 1С перед загрузкой")

    p_val_forms = sub.add_parser("validate-forms", help="Проверить наличие Ext/Form.xml у всех форм метаданных")
    p_val_forms.add_argument("xml_dir", help="Папка с XML-файлами конфигурации")

    p_check = sub.add_parser("check", help="Проверить конфигурацию и модули")
    p_check.add_argument("ib_path", help="Путь к базе 1С")
    p_check.add_argument("--force-close", action="store_true", help="Автоматически закрыть открытые окна 1С перед проверкой")

    p_dt_out = sub.add_parser("dump-dt", help="Выгрузить базу в .dt")
    p_dt_out.add_argument("ib_path", help="Путь к базе 1С")
    p_dt_out.add_argument("dt_path", help="Путь к файлу .dt")

    p_dt_in = sub.add_parser("restore-dt", help="Загрузить базу из .dt")
    p_dt_in.add_argument("ib_path", help="Путь к базе 1С")
    p_dt_in.add_argument("dt_path", help="Путь к файлу .dt")

    p_insp = sub.add_parser("inspect-1cd", help="Прочитать структуру 1Cv8.1CD напрямую")
    p_insp.add_argument("ib_path", help="Путь к базе или файлу 1Cv8.1CD")
    p_insp.add_argument("xml_dir_pos", nargs="?", default=None, help="Необязательный путь к КонфигурацияXML")
    p_insp.add_argument("--xml-dir", default=None, help="Необязательный путь к КонфигурацияXML")

    p_lab = sub.add_parser("read-lab", help="Прочитать текст методички .doc/.docx")
    p_lab.add_argument("doc_path", help="Путь к файлу .doc или .docx")
    p_lab.add_argument("--max-chars", type=int, default=20000)

    p_launch = sub.add_parser("launch", help="Запустить окно 1С (DESIGNER или ENTERPRISE)")
    p_launch.add_argument("ib_path", help="Путь к базе 1С")
    p_launch.add_argument("--mode", choices=["DESIGNER", "ENTERPRISE"], default="DESIGNER")

    p_shot = sub.add_parser("screenshot", help="Сделать скриншот рабочего стола или окна 1С")
    p_shot.add_argument("--out", default=None, help="Путь сохранения PNG")
    p_shot.add_argument("--window", action="store_true", help="Только окно 1С")
    p_shot.add_argument("--title", default=None, help="Фильтр заголовка окна")

    p_wins = sub.add_parser("windows", help="Список открытых окон 1С")
    p_wins.add_argument("--all", action="store_true", help="Показать все окна Windows")

    p_focus = sub.add_parser("focus", help="Вывести окно 1С на передний план")
    p_focus.add_argument("--title", default=None, help="Фильтр заголовка окна")
    p_focus.add_argument("--maximize", action="store_true", help="Развернуть на весь экран")

    sub.add_parser("close-1c", help="Закрыть все запущенные процессы 1С")

    p_hk = sub.add_parser("hotkey", help="Отправить горячую клавишу в окно 1С (например F5, F7, CTRL+S)")
    p_hk.add_argument("keys", help="Комбинация клавиш")
    p_hk.add_argument("--title", default=None, help="Фильтр заголовка окна")

    p_click = sub.add_parser("click", help="Кликнуть мышью по координатам X Y")
    p_click.add_argument("x", type=int)
    p_click.add_argument("y", type=int)
    p_click.add_argument("--right", action="store_true")
    p_click.add_argument("--double", action="store_true")

    p_type = sub.add_parser("type", help="Ввести текст (поддерживает кириллицу)")
    p_type.add_argument("text", help="Текст для ввода")
    p_type.add_argument("--enter", action="store_true", help="Нажать Enter после ввода")

    p_dismiss = sub.add_parser("dismiss-dialog", help="Закрыть модальное окно '1С:Предприятие (учебная версия)'")
    p_dismiss.add_argument("--timeout", type=float, default=3.0)

    p_clean = sub.add_parser(
        "clean-startup",
        help="Очистить Ext/ManagedApplicationModule.bsl от ЗавершитьРаботуСистемы() и обновить БД",
    )
    p_clean.add_argument("ib_path", help="Путь к базе 1С")
    p_clean.add_argument("xml_dir", help="Папка с XML-файлами конфигурации")
    p_clean.add_argument("--wipe-all", action="store_true", help="Полностью очистить ManagedApplicationModule.bsl (включая ОткрытьФорму)")

    p_test_bsl = sub.add_parser(
        "test-bsl",
        help="Безопасно выполнить временный стартовый BSL-код с авто-очисткой ManagedApplicationModule.bsl",
    )
    p_test_bsl.add_argument("ib_path", help="Путь к базе 1С")
    p_test_bsl.add_argument("xml_dir", help="Папка с XML-файлами конфигурации")
    p_test_bsl.add_argument("bsl_code", help="Код BSL или путь к .bsl файлу")
    p_test_bsl.add_argument("--wait", type=int, default=6)
    p_test_bsl.add_argument("--screenshot", default=None, help="Путь для сохранения скриншота")

    p_sync = sub.add_parser(
        "sync-ib",
        help="Синхронизировать 1Cv8.1CD во все базы из ibases.v8i и (опционально) выгрузить .dt",
    )
    p_sync.add_argument("source_ib", help="Путь к исходной рабочей базе 1С")
    p_sync.add_argument("--dt", default=None, help="Путь для выгрузки архива 1Cv8.dt")

    p_er = sub.add_parser(
        "er-diagram",
        help="Сгенерировать ER-диаграмму БД (3НФ) в .drawio и экспортировать в .pdf по КонфигурацияXML",
    )
    p_er.add_argument("xml_dir", help="Папка КонфигурацияXML")
    p_er.add_argument("output_drawio", help="Путь сохранения .drawio")
    p_er.add_argument("--pdf", default=None, help="Путь сохранения .pdf (по умолчанию одноименный .pdf рядом с .drawio)")
    p_er.add_argument("--title", default=None, help="Заголовок диаграммы")

    p_drawio = sub.add_parser(
        "export-drawio",
        help="Экспортировать любой файл .drawio в .pdf или .png через draw.io.exe",
    )
    p_drawio.add_argument("drawio_path", help="Путь к входному файлу .drawio")
    p_drawio.add_argument("--out", default=None, help="Путь к выходному файлу (.pdf / .png)")
    p_drawio.add_argument("--format", default="pdf", choices=["pdf", "png", "svg"])

    args = parser.parse_args()
    if args.cmd == "status":
        exe = find_1c_executable()
        out = {
            "ok": bool(exe),
            "executable": exe,
            "drawio_executable": dg.find_drawio_executable(),
            "infobases": list_registered_infobases(),
            "open_1c_windows": gui_1c.list_windows(only_1c=True),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.cmd == "create-ib":
        custom_xml = args.xml_dir or (args.dump_xml if isinstance(args.dump_xml, str) else None)
        init_flag = bool(args.dump_xml) or bool(custom_xml)
        print(json.dumps(create_infobase(args.path, args.name, init_flag, custom_xml), ensure_ascii=False, indent=2))
    elif args.cmd == "dump-xml":
        print(json.dumps(dump_config_to_xml(args.ib_path, args.xml_dir, args.user, args.password, args.force_close), ensure_ascii=False, indent=2))
    elif args.cmd == "load-xml":
        print(json.dumps(load_config_from_xml(args.ib_path, args.xml_dir, True, args.user, args.password, args.force_close), ensure_ascii=False, indent=2))
    elif args.cmd == "validate-forms":
        print(json.dumps(validate_xml_forms(args.xml_dir), ensure_ascii=False, indent=2))
    elif args.cmd == "check":
        print(json.dumps(check_config(args.ib_path, force_close=args.force_close), ensure_ascii=False, indent=2))
    elif args.cmd == "dump-dt":
        print(json.dumps(dump_dt(args.ib_path, args.dt_path), ensure_ascii=False, indent=2))
    elif args.cmd == "restore-dt":
        print(json.dumps(restore_dt(args.ib_path, args.dt_path), ensure_ascii=False, indent=2))
    elif args.cmd == "inspect-1cd":
        insp_xml = args.xml_dir or args.xml_dir_pos
        print(json.dumps(inspect_1cd(args.ib_path, insp_xml), ensure_ascii=False, indent=2))
    elif args.cmd == "read-lab":
        print(json.dumps(read_lab_document(args.doc_path, args.max_chars), ensure_ascii=False, indent=2))
    elif args.cmd == "launch":
        print(json.dumps(launch_1c_gui(args.ib_path, args.mode), ensure_ascii=False, indent=2))
    elif args.cmd == "screenshot":
        print(json.dumps(gui_1c.take_screenshot(args.out, args.window, args.title), ensure_ascii=False, indent=2))
    elif args.cmd == "windows":
        print(json.dumps(gui_1c.list_windows(only_1c=not args.all), ensure_ascii=False, indent=2))
    elif args.cmd == "focus":
        print(json.dumps(gui_1c.focus_window(title_filter=args.title, maximize=args.maximize), ensure_ascii=False, indent=2))
    elif args.cmd == "close-1c":
        print(json.dumps(gui_1c.close_1c_processes(force=True), ensure_ascii=False, indent=2))
    elif args.cmd == "hotkey":
        print(json.dumps(gui_1c.send_hotkey(args.keys, focus_title=args.title), ensure_ascii=False, indent=2))
    elif args.cmd == "click":
        btn = "right" if args.right else "left"
        print(json.dumps(gui_1c.click_at(args.x, args.y, button=btn, double=args.double), ensure_ascii=False, indent=2))
    elif args.cmd == "type":
        print(json.dumps(gui_1c.paste_text(args.text, press_enter=args.enter), ensure_ascii=False, indent=2))
    elif args.cmd == "dismiss-dialog":
        print(json.dumps(gui_1c.dismiss_educational_dialog(timeout_sec=args.timeout), ensure_ascii=False, indent=2))
    elif args.cmd == "clean-startup":
        print(json.dumps(clean_startup_bsl(args.ib_path, args.xml_dir, wipe_all=args.wipe_all), ensure_ascii=False, indent=2))
    elif args.cmd == "test-bsl":
        code = args.bsl_code
        if os.path.exists(code):
            with open(code, "r", encoding="utf-8-sig") as f:
                code = f.read()
        print(json.dumps(run_temp_startup_bsl(args.ib_path, args.xml_dir, code, args.wait, args.screenshot), ensure_ascii=False, indent=2))
    elif args.cmd == "sync-ib":
        print(json.dumps(sync_all_infobases(args.source_ib, args.dt), ensure_ascii=False, indent=2))
    elif args.cmd == "er-diagram":
        pdf_out = args.pdf if args.pdf is not None else (os.path.splitext(args.output_drawio)[0] + ".pdf")
        print(json.dumps(dg.generate_er_diagram_from_xml(args.xml_dir, args.output_drawio, pdf_out, args.title), ensure_ascii=False, indent=2))
    elif args.cmd == "export-drawio":
        print(json.dumps(dg.export_drawio(args.drawio_path, args.out, fmt=args.format), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
