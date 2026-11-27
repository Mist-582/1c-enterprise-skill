# -*- coding: utf-8 -*-
"""
MCP-сервер для прямой интеграции Antigravity с платформой 1С:Предприятие 8.3.
Позволяет агенту управлять информационными базами 1С, выгружать и загружать XML-конфигурации,
генерировать объекты метаданных (Справочники, Документы, Регистры, Подсистемы, Отчеты, ОбщиеМодули, Роли, ПВХ),
проверять синтаксис BSL, инспектировать 1Cv8.1CD и читать методички лабораторных работ (.doc/.docx).
"""

import json
import os
import sys
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

try:
    from mcp.server.mcpserver import MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as MCPServer

import cli_1c
import gui_1c
import xml_generator as xg
import diagram_generator as dg

mcp = MCPServer("1c-enterprise")


@mcp.tool()
def onec_status() -> str:
    """
    Возвращает статус установки 1С:Предприятие 8.3, путь к 1cv8t.exe/1cv8.exe
    и список всех зарегистрированных информационных баз из ibases.v8i.
    """
    exe = cli_1c.find_1c_executable()
    bases = cli_1c.list_registered_infobases()
    return json.dumps(
        {
            "ok": bool(exe),
            "executable": exe,
            "default_college_workspace": r"g:\УКГП\ТРиЗБД\Практическая по 1С\Демо",
            "registered_infobases": bases,
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def onec_create_infobase(
    ib_path: str,
    register_name: Optional[str] = None,
    init_default_xml: bool = True,
    xml_dir: Optional[str] = None,
) -> str:
    """
    Создает новую файловую информационную базу 1С по пути ib_path и (опционально)
    регистрирует её в окне запуска 1С под именем register_name и выгружает XML в xml_dir.
    """
    res = cli_1c.create_infobase(ib_path, register_name, init_default_xml, xml_dir=xml_dir)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_dump_xml(
    ib_path: str,
    xml_dir: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> str:
    """
    Выгружает конфигурацию информационной базы 1С (ib_path) в иерархические XML-файлы (xml_dir).
    """
    res = cli_1c.dump_config_to_xml(ib_path, xml_dir, user, password, force_close=force_close)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_load_xml(
    ib_path: str,
    xml_dir: str,
    update_db: bool = True,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> str:
    """
    Загружает конфигурацию из папки XML-файлов (xml_dir) в информационную базу 1С (ib_path)
    (предварительно проверяя наличие Ext/Form.xml для всех привязанных форм) и выполняет /UpdateDBCfg.
    """
    res = cli_1c.load_config_from_xml(ib_path, xml_dir, update_db, user, password, force_close=force_close)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_check_config(
    ib_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
    force_close: bool = False,
) -> str:
    """
    Выполняет проверку конфигурации (/CheckConfig) и синтаксический контроль модулей BSL (/CheckModules)
    в информационной базе 1С (ib_path).
    """
    res = cli_1c.check_config(ib_path, user, password, force_close=force_close)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_inspect_1cd(ib_path: str, xml_dir: Optional[str] = None) -> str:
    """
    Читает структуру таблиц и количество записей напрямую из бинарного файла 1Cv8.1CD
    с помощью библиотеки onec_dtools (без запуска 1С) + сопоставляет с метаданными из xml_dir.
    """
    res = cli_1c.inspect_1cd(ib_path, xml_dir=xml_dir)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_dump_dt(
    ib_path: str,
    dt_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
) -> str:
    """
    Выгружает информационную базу 1С (ib_path) в архивный файл .dt (dt_path).
    """
    res = cli_1c.dump_dt(ib_path, dt_path, user, password)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_restore_dt(
    ib_path: str,
    dt_path: str,
    user: Optional[str] = None,
    password: Optional[str] = None,
) -> str:
    """
    Восстанавливает информационную базу 1С (ib_path) из архивного файла .dt (dt_path).
    """
    res = cli_1c.restore_dt(ib_path, dt_path, user, password)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_generate_metadata(
    xml_dir: str,
    object_type: str,
    name: str,
    synonym: Optional[str] = None,
    spec_json: str = "{}",
) -> str:
    """
    Генерирует XML-объект метаданных 1С 8.3 в папке xml_dir и регистрирует его в Configuration.xml.
    Поддерживаемые object_type:
      - 'Subsystem' (spec_json: {"content_items": ["Catalog.Клиенты", ...]})
      - 'Catalog' (spec_json: {"hierarchical": false, "attributes": [{"name": "...", "type": "String(50)"}], "tabular_sections": [...]})
      - 'Document' (spec_json: {"attributes": [...], "tabular_sections": [...], "register_records": [...], "object_module_bsl": "..."})
      - 'Enum' (spec_json: {"values": ["Материал", "Услуга"]})
      - 'AccumulationRegister' (spec_json: {"register_type": "Balance", "dimensions": [...], "resources": [...]})
      - 'InformationRegister' (spec_json: {"periodicity": "Second", "write_mode": "Independent", "dimensions": [...], "resources": [...]})
      - 'CommonModule' (spec_json: {"bsl_code": "...", "server": true, "server_call": true})
      - 'Role' (spec_json: {})
      - 'Constant' (spec_json: {"type": "String(100)"})
      - 'Report' (spec_json: {})
      - 'DataProcessor' (spec_json: {"object_module_bsl": "..."})
      - 'ChartOfCharacteristicTypes' (spec_json: {"characteristic_ext_values": "Catalog.ЗначенияСвойств", "type_list": ["String(50)", "Number(15,2)"]})
      - 'StyleItem' (spec_json: {"color_hex": "#67BA80"})
      - 'Style' (spec_json: {"colors": {"ActivityColor": "#67BA80", "NavigationColor": "#F4E8D3", "FieldBackColor": "#FFFFFF"}, "set_as_default": true})
      - 'CommonPicture' (spec_json: {"image_path": "C:/path/to/logo.png"})
      - 'ListForm' (spec_json: {"owner_type": "Catalog", "owner_name": "Партнеры", "columns": [...], "bsl_code": "...", "set_default": true})
      - 'Attribute' (spec_json: {"owner_type": "Catalog", "owner_name": "Товары", "type": "ValueStorage"})
      - 'AttachForm' (spec_json: {"owner_type": "DataProcessor", "owner_name": "РабочееМесто", "default_tag": "DefaultForm"})
    """
    spec: Dict[str, Any] = json.loads(spec_json) if spec_json else {}
    ot = object_type.strip()
    if ot == "Subsystem":
        path = xg.add_subsystem(xml_dir, name, synonym, spec.get("content_items"))
    elif ot == "Catalog":
        path = xg.add_catalog(
            xml_dir,
            name,
            synonym,
            hierarchical=bool(spec.get("hierarchical", False)),
            hierarchy_type=spec.get("hierarchy_type", "HierarchyFoldersAndItems"),
            code_length=int(spec.get("code_length", 9)),
            description_length=int(spec.get("description_length", 100)),
            attributes=spec.get("attributes"),
            tabular_sections=spec.get("tabular_sections"),
            owners=spec.get("owners"),
        )
    elif ot == "Document":
        path = xg.add_document(
            xml_dir,
            name,
            synonym,
            attributes=spec.get("attributes"),
            tabular_sections=spec.get("tabular_sections"),
            register_records=spec.get("register_records"),
            object_module_bsl=spec.get("object_module_bsl"),
        )
    elif ot == "Enum":
        path = xg.add_enum(xml_dir, name, spec.get("values", []), synonym)
    elif ot == "AccumulationRegister":
        path = xg.add_accumulation_register(
            xml_dir,
            name,
            synonym,
            register_type=spec.get("register_type", "Balance"),
            dimensions=spec.get("dimensions"),
            resources=spec.get("resources"),
        )
    elif ot == "InformationRegister":
        path = xg.add_information_register(
            xml_dir,
            name,
            synonym,
            periodicity=spec.get("periodicity", "Nonperiodical"),
            write_mode=spec.get("write_mode", "Independent"),
            dimensions=spec.get("dimensions"),
            resources=spec.get("resources"),
        )
    elif ot == "CommonModule":
        path = xg.add_common_module(
            xml_dir,
            name,
            bsl_code=spec.get("bsl_code", ""),
            synonym=synonym,
            server=bool(spec.get("server", True)),
            server_call=bool(spec.get("server_call", True)),
            client_managed=bool(spec.get("client_managed", False)),
            global_module=bool(spec.get("global_module", False)),
        )
    elif ot == "Role":
        path = xg.add_role(xml_dir, name, synonym)
    elif ot == "Constant":
        path = xg.add_constant(xml_dir, name, spec.get("type", "String(100)"), synonym)
    elif ot == "Report":
        path = xg.add_report(xml_dir, name, synonym)
    elif ot == "DataProcessor":
        path = xg.add_data_processor(xml_dir, name, synonym, spec.get("object_module_bsl"))
    elif ot == "ChartOfCharacteristicTypes":
        path = xg.add_chart_of_characteristic_types(
            xml_dir,
            name,
            synonym,
            characteristic_ext_values=spec.get("characteristic_ext_values"),
            type_list=spec.get("type_list"),
        )
    elif ot == "StyleItem":
        path = xg.add_style_item(xml_dir, name, spec.get("color_hex", "#67BA80"), synonym)
    elif ot == "Style":
        path = xg.add_style(
            xml_dir,
            name,
            colors=spec.get("colors"),
            synonym=synonym,
            set_as_default=bool(spec.get("set_as_default", True)),
        )
    elif ot == "CommonPicture":
        path = xg.add_common_picture(xml_dir, name, synonym, image_path=spec.get("image_path"))
    elif ot == "ListForm":
        path = xg.add_managed_list_form(
            xml_dir,
            owner_type=spec.get("owner_type", "Catalog"),
            owner_name=spec.get("owner_name", ""),
            form_name=name,
            columns=spec.get("columns"),
            bsl_code=spec.get("bsl_code", ""),
            synonym=synonym,
            set_default=bool(spec.get("set_default", True)),
        )
    elif ot in ("Attribute", "AddAttribute"):
        path = xg.add_attribute_to_existing(
            xml_dir,
            owner_type=spec.get("owner_type", "Catalog"),
            owner_name=spec.get("owner_name", ""),
            name=name,
            type_spec=spec.get("type", "String(50)"),
            synonym=synonym,
        )
    elif ot in ("AttachForm", "AddForm"):
        path = xg.attach_form_to_object(
            xml_dir,
            owner_type=spec.get("owner_type", "Catalog"),
            owner_name=spec.get("owner_name", ""),
            form_name=name,
            default_tag=spec.get("default_tag"),
        )
    elif ot in ("ManagedForm", "DataProcessorForm"):
        path = xg.add_managed_form(
            xml_dir,
            owner_type=spec.get("owner_type", "DataProcessor" if ot == "DataProcessorForm" else "Catalog"),
            owner_name=spec.get("owner_name", ""),
            form_name=name,
            elements=spec.get("elements"),
            attributes=spec.get("attributes"),
            commands=spec.get("commands"),
            events=spec.get("events"),
            bsl_code=spec.get("bsl_code", ""),
            synonym=synonym,
            window_opening_mode=spec.get("window_opening_mode"),
            autofill_command_bar=spec.get("autofill_command_bar"),
            set_default=bool(spec.get("set_default", True)),
            default_tag=spec.get("default_tag"),
        )
    elif ot == "DocumentForm":
        path = xg.add_document_form(
            xml_dir,
            document_name=spec.get("owner_name") or spec.get("document_name", ""),
            form_name=name,
            header_fields=spec.get("header_fields"),
            tabular_sections=spec.get("tabular_sections"),
            extra_attributes=spec.get("attributes"),
            commands=spec.get("commands"),
            events=spec.get("events"),
            bsl_code=spec.get("bsl_code"),
            total_attr=spec.get("total_attr"),
            auto_calc_sum=bool(spec.get("auto_calc_sum", True)),
            generate_object_module=bool(spec.get("generate_object_module", True)),
            set_default=bool(spec.get("set_default", True)),
        )
    elif ot in ("CatalogObjectForm", "CatalogElementForm"):
        path = xg.add_catalog_object_form(
            xml_dir,
            catalog_name=spec.get("owner_name") or spec.get("catalog_name", ""),
            form_name=name,
            elements=spec.get("elements"),
            attributes=spec.get("attributes"),
            commands=spec.get("commands"),
            events=spec.get("events"),
            bsl_code=spec.get("bsl_code", ""),
            synonym=synonym,
            set_default=bool(spec.get("set_default", True)),
        )
    elif ot == "ConfigurationProperties":
        path = xg.set_configuration_properties(
            xml_dir,
            name=name or spec.get("name"),
            synonym=synonym if synonym is not None else spec.get("synonym"),
            vendor=spec.get("vendor"),
            version=spec.get("version"),
            default_style=spec.get("default_style"),
            compatibility_mode=spec.get("compatibility_mode"),
        )
    elif ot == "SubsystemCommandInterface":
        path = xg.set_subsystem_command_interface(
            xml_dir,
            subsystem_name=name,
            include_in_command_interface=bool(spec.get("include_in_command_interface", False)),
        )
    elif ot == "ObjectModule":
        path = xg.set_object_module(
            xml_dir,
            owner_type=spec.get("owner_type", "Document"),
            owner_name=name,
            bsl_code=spec.get("bsl_code", ""),
        )
    else:
        return json.dumps({"ok": False, "error": f"Неизвестный тип объекта: {ot}"}, ensure_ascii=False)

    return json.dumps({"ok": True, "object_type": ot, "name": name, "xml_path": path}, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_read_lab_doc(
    doc_path: Optional[str] = None,
    max_chars: int = 25000,
    file_path: Optional[str] = None,
) -> str:
    """
    Извлекает текст методички или задания лабораторной работы из файла .doc или .docx.
    Принимает путь в аргументе doc_path или file_path.
    """
    res = cli_1c.read_lab_document(doc_path=doc_path, max_chars=max_chars, file_path=file_path)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_launch(ib_path: str, mode: str = "DESIGNER") -> str:
    """
    Открывает графическое окно 1С (mode='DESIGNER' для Конфигуратора или mode='ENTERPRISE' для 1С:Предприятие).
    """
    res = cli_1c.launch_1c_gui(ib_path, mode)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_screenshot(
    output_path: Optional[str] = None,
    window_only: bool = False,
    title_filter: Optional[str] = None,
) -> str:
    """
    Делает скриншот всего Рабочего стола или окна 1С (при window_only=True) и возвращает путь к PNG-файлу.
    """
    res = gui_1c.take_screenshot(output_path, window_only, title_filter)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_list_windows(only_1c: bool = True) -> str:
    """
    Возвращает список видимых окон 1С (или всех окон Windows при only_1c=False) с их координатами.
    """
    res = gui_1c.list_windows(only_1c=only_1c)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_focus_window(title_filter: Optional[str] = None, maximize: bool = False) -> str:
    """
    Активирует и выводит на передний план окно 1С (Конфигуратор или 1С:Предприятие).
    """
    res = gui_1c.focus_window(title_filter=title_filter, maximize=maximize)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_close_processes(force: bool = True) -> str:
    """
    Закрывает все запущенные процессы 1С (снимает блокировку базы перед пакетной загрузкой XML).
    """
    res = gui_1c.close_1c_processes(force=force)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_send_hotkey(hotkey: str, focus_title: Optional[str] = None) -> str:
    """
    Отправляет горячие клавиши в окно 1С (например: 'F5', 'F7', 'CTRL+S', 'ALT+F4', 'ENTER').
    """
    res = gui_1c.send_hotkey(hotkey, focus_title=focus_title)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_click(x: int, y: int, button: str = "left", double: bool = False) -> str:
    """
    Выполняет клик мышью по координатам экрана (x, y).
    """
    res = gui_1c.click_at(x, y, button=button, double=double)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_type_text(text: str, press_enter: bool = False) -> str:
    """
    Вводит текст (включая русский язык/кириллицу) через буфер обмена в активное поле 1С.
    """
    res = gui_1c.paste_text(text, press_enter=press_enter)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_set_startup_bsl(xml_dir: str, bsl_code: str) -> str:
    """
    Записывает код BSL в Модуль управляемого приложения (Ext/ManagedApplicationModule.bsl).
    Используется для автоматического открытия форм (ОткрытьФорму(...)), вывода сообщений и
    вызова серверных процедур заполнения тестовых данных при старте 1С:Предприятие.
    ВНИМАНИЕ: Если код содержит ЗавершитьРаботуСистемы(), используй вместо этого onec_test_startup_bsl
    или обязательно вызови onec_clean_startup_bsl после проверки, иначе клавиша F5 в Конфигураторе будет закрывать 1С!
    """
    path = xg.set_managed_app_module(xml_dir, bsl_code)
    return json.dumps({"ok": True, "path": path}, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_test_startup_bsl(
    ib_path: str,
    xml_dir: str,
    bsl_code: str,
    wait_seconds: int = 6,
    screenshot_path: Optional[str] = None,
) -> str:
    """
    Безопасно выполняет временный BSL-код в ПриНачалеРаботыСистемы() (Ext/ManagedApplicationModule.bsl),
    выполняет синтаксис-контроль (/CheckModules), читает вывод из %TEMP%\\1c_test_result.txt,
    делает скриншот (если указан screenshot_path) и ГАРАНТИРОВАННО восстанавливает исходный
    ManagedApplicationModule.bsl и обновляет БД в блоке finally, чтобы не сломать запуск по F5 в Конфигураторе.
    ВАЖНО: ManagedApplicationModule.bsl выполняется в КЛИЕНТСКОМ контексте! Для работы со Справочниками,
    Документами, Запросами и ТабличнымДокументом вызывай экспортные процедуры серверного ОбщегоМодуля (Сервер=Истина, ВызовСервера=Истина).
    """
    res = cli_1c.run_temp_startup_bsl(ib_path, xml_dir, bsl_code, wait_seconds, screenshot_path)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_clean_startup_bsl(ib_path: str, xml_dir: str, wipe_all: bool = False) -> str:
    """
    Очищает Ext/ManagedApplicationModule.bsl от временного кода / ЗавершитьРаботуСистемы()
    (при wipe_all=False сохраняет вызов ОткрытьФорму(...) для стартового рабочего места)
    и обновляет конфигурацию БД, чтобы база запускалась по F5 штатно.
    """
    res = cli_1c.clean_startup_bsl(ib_path, xml_dir, wipe_all=wipe_all)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_sync_infobases(source_ib_path: str, dt_output_path: Optional[str] = None) -> str:
    """
    Копирует актуальный файл 1Cv8.1CD из рабочей базы во все зарегистрированные в ibases.v8i
    файловые базы (InfoBase, InfoBase1, БазаДемо и др.) и опционально выгружает архив .dt.
    """
    res = cli_1c.sync_all_infobases(source_ib_path, dt_output_path)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_dismiss_edu_dialog(timeout_sec: float = 3.0) -> str:
    """
    Автоматически закрывает модальное диалоговое окно '1С:Предприятие (учебная версия)'.
    """
    res = gui_1c.dismiss_educational_dialog(timeout_sec=timeout_sec)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_verify_in_enterprise(
    ib_path: str,
    screenshot_path: Optional[str] = None,
    wait_seconds: int = 5,
    close_after: bool = True,
) -> str:
    """
    Запускает базу в режиме 1С:Предприятие, автоматически закрывает окно учебной версии,
    ждет wait_seconds секунд, делает скриншот окна 1С и закрывает 1С (если close_after=True).
    """
    res = cli_1c.run_enterprise_with_screenshot(ib_path, screenshot_path, wait_seconds, close_after)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_generate_er_diagram(
    xml_dir: str,
    output_drawio: str,
    output_pdf: Optional[str] = None,
    title: Optional[str] = None,
) -> str:
    """
    Автоматически генерирует ER-диаграмму (3НФ) по папке КонфигурацияXML в формате .drawio
    с цветовой легендой, PK/FK полями и связями 1:N, и экспортирует в векторный PDF через draw.io.exe.
    """
    pdf_target = output_pdf if output_pdf is not None else (os.path.splitext(output_drawio)[0] + ".pdf")
    res = dg.generate_er_diagram_from_xml(xml_dir, output_drawio, pdf_target, title)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def onec_export_drawio(
    drawio_path: str,
    output_path: Optional[str] = None,
    fmt: str = "pdf",
) -> str:
    """
    Экспортирует диаграмму .drawio (ER-диаграмму или блок-схему алгоритма) в .pdf / .png через draw.io.exe.
    """
    res = dg.export_drawio(drawio_path, output_path, fmt=fmt)
    return json.dumps(res, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    mcp.run()
