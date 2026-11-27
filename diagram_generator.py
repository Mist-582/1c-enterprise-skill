# -*- coding: utf-8 -*-
"""
Генератор ER-диаграмм (3НФ) и блок-схем алгоритмов в формате draw.io (.drawio)
с автоматическим экспортом в векторный PDF / PNG через установленный draw.io.exe
(включая пакет Microsoft Store в C:\\Program Files\\WindowsApps\\draw.io*).
Предназначен для Заданий 1 и 2 демонстрационного экзамена 09.02.07 по 1С:Предприятие 8.3.
"""

import glob
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

sys.dont_write_bytecode = True


def _esc(text: Any) -> str:
    s = str(text)
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    return s


def find_drawio_executable() -> Optional[str]:
    """
    Автоматически находит исполняемый файл draw.io.exe на Windows:
      1) переменная окружения DRAWIO_EXE;
      2) стандартные пути установки (Program Files, LocalAppData);
      3) пакет Microsoft Store в C:\\Program Files\\WindowsApps\\draw.io*\\app\\draw.io.exe
         (через glob и fallback Get-AppxPackage).
    """
    env_exe = os.environ.get("DRAWIO_EXE")
    if env_exe and os.path.exists(env_exe):
        return env_exe

    local_app = os.environ.get("LOCALAPPDATA", "")
    direct_candidates = [
        r"C:\Program Files\draw.io\draw.io.exe",
        r"C:\Program Files (x86)\draw.io\draw.io.exe",
        os.path.join(local_app, "Programs", "draw.io", "draw.io.exe"),
    ]
    for p in direct_candidates:
        if p and os.path.exists(p):
            return p

    try:
        store_matches = sorted(
            glob.glob(r"C:\Program Files\WindowsApps\draw.io*\app\draw.io.exe"),
            reverse=True,
        )
        for m in store_matches:
            if os.path.exists(m):
                return m
    except Exception:
        pass

    try:
        ps_cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-AppxPackage *draw* | Select-Object -First 1).InstallLocation",
        ]
        proc = subprocess.run(ps_cmd, capture_output=True, text=True, timeout=10, check=False)
        loc = (proc.stdout or "").strip()
        if loc:
            exe_candidate = os.path.join(loc, "app", "draw.io.exe")
            if os.path.exists(exe_candidate):
                return exe_candidate
    except Exception:
        pass

    return None


def export_drawio(
    drawio_path: str,
    output_path: Optional[str] = None,
    fmt: str = "pdf",
    crop: bool = True,
    border: int = 10,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Экспортирует файл .drawio в PDF или PNG через CLI draw.io.exe --export."""
    abs_in = os.path.abspath(drawio_path)
    if not os.path.exists(abs_in):
        return {"ok": False, "error": f"Входной файл .drawio не найден: {abs_in}"}

    exe = find_drawio_executable()
    if not exe:
        return {
            "ok": False,
            "error": "draw.io.exe не найден на ПК. Файл .drawio сохранен, откройте его в https://app.diagrams.net для экспорта в PDF.",
            "drawio_path": abs_in,
        }

    fmt_clean = fmt.lower().lstrip(".")
    if not output_path:
        output_path = os.path.splitext(abs_in)[0] + f".{fmt_clean}"
    abs_out = os.path.abspath(output_path)
    os.makedirs(os.path.dirname(abs_out), exist_ok=True)

    cmd = [exe, "--export", "--format", fmt_clean, "--border", str(border)]
    if crop and fmt_clean == "pdf":
        cmd.append("--crop")
    cmd.extend(["--output", abs_out, abs_in])

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        exists = os.path.exists(abs_out) and os.path.getsize(abs_out) > 0
        return {
            "ok": exists,
            "executable": exe,
            "drawio_path": abs_in,
            "output_path": abs_out,
            "size_bytes": os.path.getsize(abs_out) if exists else 0,
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "").strip(),
        }
    except Exception as e:
        return {"ok": False, "error": f"Ошибка запуска draw.io.exe: {e}", "drawio_path": abs_in}


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _parse_1c_entity_xml(xml_path: str) -> Optional[Dict[str, Any]]:
    """Извлекает структуру объекта метаданных 1С из XML-файла выгрузки."""
    try:
        tree = ET.parse(xml_path)
        root = tree.getroot()
    except Exception:
        return None

    obj_elem = None
    for ch in root:
        obj_elem = ch
        break
    if obj_elem is None:
        return None

    md_kind = _strip_ns(obj_elem.tag)
    props = None
    child_objs = None
    for ch in obj_elem:
        t = _strip_ns(ch.tag)
        if t == "Properties":
            props = ch
        elif t == "ChildObjects":
            child_objs = ch

    if props is None:
        return None

    obj_name = ""
    for p in props:
        if _strip_ns(p.tag) == "Name" and p.text:
            obj_name = p.text.strip()
            break
    if not obj_name:
        return None

    rows: List[Dict[str, Any]] = []
    tabular_sections: List[Dict[str, Any]] = []

    if md_kind == "Catalog":
        rows.append({"kind": "pk", "label": "PK  Ссылка (UUID)", "field": "Ссылка"})
        rows.append({"kind": "std", "label": "    Код", "field": "Код"})
        rows.append({"kind": "std", "label": "    Наименование", "field": "Наименование"})
    elif md_kind == "Document":
        rows.append({"kind": "pk", "label": "PK  Ссылка (UUID)", "field": "Ссылка"})
        rows.append({"kind": "std", "label": "    Номер / Дата", "field": "Номер"})
    elif md_kind == "Enum":
        rows.append({"kind": "pk", "label": "PK  Ссылка (EnumRef)", "field": "Ссылка"})
    elif md_kind in ("InformationRegister", "AccumulationRegister"):
        rows.append({"kind": "pk", "label": "PK  Запись регистра", "field": "Период"})

    def _extract_attr_info(attr_el: ET.Element) -> Tuple[str, Optional[Tuple[str, str]], str]:
        a_name = ""
        fk_target: Optional[Tuple[str, str]] = None
        type_hint = ""
        for sub in attr_el:
            if _strip_ns(sub.tag) == "Properties":
                for sp in sub:
                    st = _strip_ns(sp.tag)
                    if st == "Name" and sp.text:
                        a_name = sp.text.strip()
                    elif st == "Type":
                        for tv in sp:
                            if _strip_ns(tv.tag) == "Type" and tv.text:
                                raw_t = tv.text.strip()
                                if "CatalogRef." in raw_t:
                                    tname = raw_t.split("CatalogRef.", 1)[1]
                                    fk_target = ("Catalog", tname)
                                elif "DocumentRef." in raw_t:
                                    tname = raw_t.split("DocumentRef.", 1)[1]
                                    fk_target = ("Document", tname)
                                elif "EnumRef." in raw_t:
                                    tname = raw_t.split("EnumRef.", 1)[1]
                                    fk_target = ("Enum", tname)
                                elif "ValueStorage" in raw_t:
                                    type_hint = " (ХранилищеЗначения)"
        return a_name, fk_target, type_hint

    if child_objs is not None:
        for co in child_objs:
            ct = _strip_ns(co.tag)
            if ct in ("Attribute", "Dimension", "Resource"):
                a_name, fk_target, type_hint = _extract_attr_info(co)
                if not a_name:
                    continue
                if fk_target:
                    rows.append({
                        "kind": "fk",
                        "label": f"FK  {a_name} -> {fk_target[1]}",
                        "field": a_name,
                        "target": fk_target,
                    })
                else:
                    prefix = "DIM " if ct == "Dimension" else ("RES " if ct == "Resource" else "    ")
                    rows.append({"kind": "attr", "label": f"{prefix}{a_name}{type_hint}", "field": a_name})
            elif ct == "EnumValue":
                ev_name = ""
                for sub in co:
                    if _strip_ns(sub.tag) == "Properties":
                        for sp in sub:
                            if _strip_ns(sp.tag) == "Name" and sp.text:
                                ev_name = sp.text.strip()
                if ev_name:
                    rows.append({"kind": "attr", "label": f"    {ev_name}", "field": ev_name})
            elif ct == "TabularSection":
                ts_name = ""
                ts_rows: List[Dict[str, Any]] = [
                    {"kind": "pk", "label": "PK  (Ссылка, НомерСтроки)", "field": "НомерСтроки"},
                    {
                        "kind": "fk",
                        "label": f"FK  Ссылка -> {obj_name}",
                        "field": "Ссылка",
                        "target": (md_kind, obj_name),
                    },
                ]
                for sub in co:
                    st = _strip_ns(sub.tag)
                    if st == "Properties":
                        for sp in sub:
                            if _strip_ns(sp.tag) == "Name" and sp.text:
                                ts_name = sp.text.strip()
                    elif st == "ChildObjects":
                        for tco in sub:
                            if _strip_ns(tco.tag) == "Attribute":
                                a_name, fk_target, type_hint = _extract_attr_info(tco)
                                if not a_name:
                                    continue
                                if fk_target:
                                    ts_rows.append({
                                        "kind": "fk",
                                        "label": f"FK  {a_name} -> {fk_target[1]}",
                                        "field": a_name,
                                        "target": fk_target,
                                    })
                                else:
                                    ts_rows.append({
                                        "kind": "attr",
                                        "label": f"    {a_name}{type_hint}",
                                        "field": a_name,
                                    })
                if ts_name:
                    tabular_sections.append({
                        "md_kind": "TabularSection",
                        "key": ("TabularSection", f"{obj_name}.{ts_name}"),
                        "title": f"ТЧ: {obj_name}.{ts_name}",
                        "rows": ts_rows,
                    })

    prefix_ru = {
        "Catalog": "Справочник",
        "Document": "Документ",
        "Enum": "Перечисление",
        "InformationRegister": "РегистрСведений",
        "AccumulationRegister": "РегистрНакопления",
    }.get(md_kind, md_kind)

    return {
        "md_kind": md_kind,
        "key": (md_kind, obj_name),
        "name": obj_name,
        "title": f"{prefix_ru}.{obj_name}",
        "rows": rows,
        "tabular_sections": tabular_sections,
    }


def generate_er_diagram_from_xml(
    xml_dir: str,
    output_drawio: str,
    output_pdf: Optional[str] = None,
    title: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Автоматически строит ER-диаграмму (3НФ) по выгрузке КонфигурацияXML 1С 8.3
    с цветовой легендой, swimlane-таблицами, PK/FK полями и связями 1:N,
    сохраняет .drawio и (при наличии draw.io.exe) экспортирует в векторный PDF.
    """
    abs_xml = os.path.abspath(xml_dir)
    if not os.path.isdir(abs_xml):
        return {"ok": False, "error": f"Папка XML не найдена: {abs_xml}"}

    if not title:
        cfg_title = "Информационная база 1С"
        cfg_path = os.path.join(abs_xml, "Configuration.xml")
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8", errors="replace") as f:
                ctxt = f.read()
            m_syn = re.search(r"<v8:content>([^<]+)</v8:content>", ctxt)
            m_name = re.search(r"<Properties>\s*<Name>([^<]+)</Name>", ctxt)
            cfg_title = (m_syn.group(1).strip() if m_syn else (m_name.group(1).strip() if m_name else cfg_title))
        title = f"ER-диаграмма базы данных «{cfg_title}» (3НФ, 1С:Предприятие 8.3)"

    entities: List[Dict[str, Any]] = []
    scan_order = [
        ("Catalogs", "Catalog"),
        ("Enums", "Enum"),
        ("Documents", "Document"),
        ("InformationRegisters", "InformationRegister"),
        ("AccumulationRegisters", "AccumulationRegister"),
    ]
    for folder, _ in scan_order:
        fdir = os.path.join(abs_xml, folder)
        if not os.path.isdir(fdir):
            continue
        for fn in sorted(os.listdir(fdir)):
            if not fn.endswith(".xml"):
                continue
            parsed = _parse_1c_entity_xml(os.path.join(fdir, fn))
            if parsed:
                entities.append(parsed)
                for ts in parsed.get("tabular_sections", []):
                    entities.append(ts)

    # Распределяем сущности по 3 колонкам без наложений
    col_left: List[Dict[str, Any]] = []
    col_mid: List[Dict[str, Any]] = []
    col_right: List[Dict[str, Any]] = []

    for ent in entities:
        mk = ent["md_kind"]
        has_fks = any(r["kind"] == "fk" for r in ent["rows"])
        if mk in ("Document", "TabularSection", "AccumulationRegister", "InformationRegister"):
            col_right.append(ent)
        elif mk == "Enum" or (mk == "Catalog" and not has_fks):
            col_left.append(ent)
        else:
            col_mid.append(ent)

    # Балансировка левой и средней колонок, если одна из них пуста или перегружена
    while len(col_left) > len(col_mid) + 2:
        col_mid.insert(0, col_left.pop())

    palette = {
        "Catalog": ("#f8cecc", "#b85450"),
        "Document": ("#dae8fc", "#6c8ebf"),
        "TabularSection": ("#d5e8d4", "#82b366"),
        "Enum": ("#ffe6cc", "#d79b00"),
        "InformationRegister": ("#e1d5e7", "#9673a6"),
        "AccumulationRegister": ("#e1d5e7", "#9673a6"),
    }

    cells: List[str] = [
        '        <mxCell id="0" />',
        '        <mxCell id="1" parent="0" />',
        f'        <mxCell id="2" value="{_esc(title)}" style="text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;whiteSpace=wrap;rounded=0;fontSize=21;fontStyle=1;fontFamily=Calibri;fontColor=#1B3B3A;" vertex="1" parent="1"><mxGeometry x="40" y="20" width="1100" height="40" as="geometry" /></mxCell>',
        '        <mxCell id="3" value="Легенда (цветовое обозначение типов объектов БД)" style="swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;startSize=28;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;marginBottom=0;fillColor=#F5F5F5;strokeColor=#666666;fontFamily=Calibri;fontSize=13;" vertex="1" parent="1"><mxGeometry x="40" y="70" width="460" height="148" as="geometry" /></mxCell>',
        '        <mxCell id="4" value="Справочники (Catalog) — нормализованные сущности БД" style="text;strokeColor=#b85450;fillColor=#f8cecc;align=left;verticalAlign=middle;spacingLeft=10;spacingRight=4;overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;fontFamily=Calibri;fontSize=12;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="28" width="460" height="30" as="geometry" /></mxCell>',
        '        <mxCell id="5" value="Документы (Document) — хозяйственные операции / заказы" style="text;strokeColor=#6c8ebf;fillColor=#dae8fc;align=left;verticalAlign=middle;spacingLeft=10;spacingRight=4;overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;fontFamily=Calibri;fontSize=12;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="58" width="460" height="30" as="geometry" /></mxCell>',
        '        <mxCell id="6" value="Табличные части (TabularSection) — строки документа" style="text;strokeColor=#82b366;fillColor=#d5e8d4;align=left;verticalAlign=middle;spacingLeft=10;spacingRight=4;overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;fontFamily=Calibri;fontSize=12;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="88" width="460" height="30" as="geometry" /></mxCell>',
        '        <mxCell id="7" value="Перечисления (Enum) / Регистры — виды и движения" style="text;strokeColor=#d79b00;fillColor=#ffe6cc;align=left;verticalAlign=middle;spacingLeft=10;spacingRight=4;overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;fontFamily=Calibri;fontSize=12;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="118" width="460" height="30" as="geometry" /></mxCell>',
    ]

    next_id = 10
    pk_cell_by_key: Dict[Tuple[str, str], Tuple[int, int]] = {}  # key -> (pk_cell_id, col_idx)
    fk_links: List[Tuple[Tuple[str, str], int, int, str]] = []   # (target_key, fk_cell_id, fk_col_idx, stroke)

    col_specs = [
        (0, 40, 250, 320, col_left),
        (1, 490, 250, 350, col_mid),
        (2, 980, 90, 350, col_right),
    ]
    max_y = 900

    for col_idx, x_pos, start_y, box_w, col_entities in col_specs:
        curr_y = start_y
        for ent in col_entities:
            fill_c, stroke_c = palette.get(ent["md_kind"], ("#f5f5f5", "#666666"))
            rows = ent["rows"]
            box_h = 30 + 24 * len(rows)
            box_id = next_id
            next_id += 1
            cells.append(
                f'        <mxCell id="{box_id}" value="{_esc(ent["title"])}" '
                f'style="swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;startSize=30;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;marginBottom=0;fillColor={fill_c};strokeColor={stroke_c};fontFamily=Calibri;fontSize=13;" '
                f'vertex="1" parent="1"><mxGeometry x="{x_pos}" y="{curr_y}" width="{box_w}" height="{box_h}" as="geometry" /></mxCell>'
            )
            row_y = 30
            for r in rows:
                rid = next_id
                next_id += 1
                if r["kind"] == "pk":
                    fstyle, fcolor = 1, "#0D5C58"
                    pk_cell_by_key[ent["key"]] = (rid, col_idx)
                elif r["kind"] == "fk":
                    fstyle, fcolor = 0, "#990000"
                    fk_links.append((r["target"], rid, col_idx, stroke_c))
                else:
                    fstyle, fcolor = 0, "#222222"
                cells.append(
                    f'        <mxCell id="{rid}" value="{_esc(r["label"])}" '
                    f'style="text;strokeColor=none;fillColor=#FFFFFF;align=left;verticalAlign=middle;spacingLeft=8;spacingRight=4;overflow=hidden;rotatable=0;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;fontFamily=Calibri;fontSize=11;fontStyle={fstyle};fontColor={fcolor};" '
                    f'vertex="1" parent="{box_id}"><mxGeometry y="{row_y}" width="{box_w}" height="24" as="geometry" /></mxCell>'
                )
                row_y += 24
            curr_y += box_h + 48
            if curr_y > max_y:
                max_y = curr_y

    for target_key, fk_cell_id, fk_col_idx, stroke_c in fk_links:
        if target_key not in pk_cell_by_key:
            continue
        pk_cell_id, pk_col_idx = pk_cell_by_key[target_key]
        eid = next_id
        next_id += 1
        if pk_col_idx < fk_col_idx:
            exit_x, entry_x = 1, 0
        elif pk_col_idx > fk_col_idx:
            exit_x, entry_x = 0, 1
        else:
            exit_x, entry_x = (1, 1) if pk_col_idx == 2 else (0, 0)
        cells.append(
            f'        <mxCell id="{eid}" value="1:N" '
            f'style="edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;strokeColor={stroke_c};strokeWidth=2;startArrow=ERone;endArrow=ERmany;startFill=0;endFill=0;exitX={exit_x};exitY=0.5;exitDx=0;exitDy=0;entryX={entry_x};entryY=0.5;entryDx=0;entryDy=0;fontFamily=Calibri;fontSize=11;fontStyle=1;" '
            f'edge="1" parent="1" source="{pk_cell_id}" target="{fk_cell_id}"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )

    page_h = max(950, max_y + 60)
    drawio_xml = (
        '<mxfile host="Electron" agent="draw.io" version="24.0.0">\n'
        '  <diagram id="er_3nf" name="ER-диаграмма (3НФ)">\n'
        f'    <mxGraphModel dx="1422" dy="794" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1450" pageHeight="{page_h}" math="0" shadow="0">\n'
        "      <root>\n"
        + "\n".join(cells)
        + "\n      </root>\n"
        "    </mxGraphModel>\n"
        "  </diagram>\n"
        "</mxfile>\n"
    )

    abs_drawio = os.path.abspath(output_drawio)
    os.makedirs(os.path.dirname(abs_drawio), exist_ok=True)
    with open(abs_drawio, "w", encoding="utf-8") as f:
        f.write(drawio_xml)

    res: Dict[str, Any] = {
        "ok": True,
        "drawio_path": abs_drawio,
        "entities_count": len(entities),
        "relations_count": len(fk_links),
    }
    if output_pdf:
        res["pdf_export"] = export_drawio(abs_drawio, output_pdf, fmt="pdf")
    return res


def generate_flowchart_drawio(
    title: str,
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    output_drawio: str,
    output_pdf: Optional[str] = None,
    include_legend: bool = True,
) -> Dict[str, Any]:
    """
    Генерирует блок-схему алгоритма по ГОСТ 19.701 / ISO 5807 в формате .drawio и экспортирует в PDF.
    Поддерживаемые типы узлов (kind):
      - 'start' / 'end' (терминатор — скругленный эллипс)
      - 'process' (действие — прямоугольник)
      - 'io' (ввод-вывод / БД — параллелограмм)
      - 'decision' (условие — ромб)
      - 'warning' (ограничение — красный блок)
      - 'label' (текстовый подзаголовок)
    """
    shape_styles = {
        "start": "ellipse;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;fontStyle=1;fontFamily=Calibri;fontSize=12;",
        "end": "ellipse;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;fontStyle=1;fontFamily=Calibri;fontSize=12;",
        "process": "rounded=1;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;fontFamily=Calibri;fontSize=12;",
        "io": "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;fixedSize=1;fillColor=#e1d5e7;strokeColor=#9673a6;fontFamily=Calibri;fontSize=12;",
        "decision": "rhombus;whiteSpace=wrap;html=1;fillColor=#fff2cc;strokeColor=#d6b656;fontFamily=Calibri;fontSize=12;",
        "warning": "rounded=1;whiteSpace=wrap;html=1;fillColor=#f8cecc;strokeColor=#b85450;fontFamily=Calibri;fontSize=12;",
        "label": "text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;fontSize=16;fontStyle=1;fontFamily=Calibri;fontColor=#1B3B3A;",
    }

    cells = [
        '        <mxCell id="0" />',
        '        <mxCell id="1" parent="0" />',
        f'        <mxCell id="2" value="{_esc(title)}" style="text;html=1;strokeColor=none;fillColor=none;align=left;verticalAlign=middle;whiteSpace=wrap;rounded=0;fontSize=21;fontStyle=1;fontFamily=Calibri;fontColor=#1B3B3A;" vertex="1" parent="1"><mxGeometry x="40" y="20" width="1100" height="40" as="geometry" /></mxCell>',
    ]

    if include_legend:
        cells.extend([
            '        <mxCell id="3" value="Легенда блок-схемы" style="swimlane;fontStyle=1;align=center;verticalAlign=top;childLayout=stackLayout;horizontal=1;startSize=28;horizontalStack=0;resizeParent=1;resizeParentMax=0;resizeLast=0;collapsible=0;fillColor=#F5F5F5;strokeColor=#666666;fontFamily=Calibri;fontSize=12;" vertex="1" parent="1"><mxGeometry x="1090" y="75" width="330" height="148" as="geometry" /></mxCell>',
            '        <mxCell id="4" value="Начало / Конец (терминатор)" style="text;strokeColor=#82b366;fillColor=#d5e8d4;align=left;verticalAlign=middle;spacingLeft=10;fontFamily=Calibri;fontSize=11;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="28" width="330" height="30" as="geometry" /></mxCell>',
            '        <mxCell id="5" value="Этап / Вычислительное действие" style="text;strokeColor=#6c8ebf;fillColor=#dae8fc;align=left;verticalAlign=middle;spacingLeft=10;fontFamily=Calibri;fontSize=11;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="58" width="330" height="30" as="geometry" /></mxCell>',
            '        <mxCell id="6" value="Условие / Логическое ветвление" style="text;strokeColor=#d6b656;fillColor=#fff2cc;align=left;verticalAlign=middle;spacingLeft=10;fontFamily=Calibri;fontSize=11;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="88" width="330" height="30" as="geometry" /></mxCell>',
            '        <mxCell id="7" value="Ввод-вывод / Запрос к БД" style="text;strokeColor=#9673a6;fillColor=#e1d5e7;align=left;verticalAlign=middle;spacingLeft=10;fontFamily=Calibri;fontSize=11;fontStyle=1;" vertex="1" parent="3"><mxGeometry y="118" width="330" height="30" as="geometry" /></mxCell>',
        ])

    id_map: Dict[str, int] = {}
    next_id = 20
    max_x, max_y = 1460, 900

    for idx, n in enumerate(nodes):
        nid = next_id
        next_id += 1
        key = str(n.get("id", idx))
        id_map[key] = nid
        kind = n.get("kind", "process")
        st = n.get("style") or shape_styles.get(kind, shape_styles["process"])
        x = int(n.get("x", 100))
        y = int(n.get("y", 120 + idx * 95))
        w = int(n.get("width", 320 if kind != "decision" else 220))
        h = int(n.get("height", 55 if kind not in ("decision", "start", "end") else (75 if kind == "decision" else 50)))
        max_x = max(max_x, x + w + 60)
        max_y = max(max_y, y + h + 60)
        cells.append(
            f'        <mxCell id="{nid}" value="{_esc(n.get("label", ""))}" style="{st}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry" /></mxCell>'
        )

    for e in edges:
        src = id_map.get(str(e["source"]))
        dst = id_map.get(str(e["target"]))
        if not src or not dst:
            continue
        eid = next_id
        next_id += 1
        lbl = _esc(e.get("label", ""))
        cells.append(
            f'        <mxCell id="{eid}" value="{lbl}" '
            f'style="edgeStyle=orthogonalEdgeStyle;rounded=0;html=1;strokeColor=#333333;strokeWidth=1.5;endArrow=classic;fontFamily=Calibri;fontSize=11;fontStyle=1;" '
            f'edge="1" parent="1" source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry" /></mxCell>'
        )

    drawio_xml = (
        '<mxfile host="Electron" agent="draw.io" version="24.0.0">\n'
        '  <diagram id="flowchart_1" name="Блок-схема алгоритма">\n'
        f'    <mxGraphModel dx="1422" dy="794" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{max_x}" pageHeight="{max_y}" math="0" shadow="0">\n'
        "      <root>\n"
        + "\n".join(cells)
        + "\n      </root>\n"
        "    </mxGraphModel>\n"
        "  </diagram>\n"
        "</mxfile>\n"
    )

    abs_drawio = os.path.abspath(output_drawio)
    os.makedirs(os.path.dirname(abs_drawio), exist_ok=True)
    with open(abs_drawio, "w", encoding="utf-8") as f:
        f.write(drawio_xml)

    res: Dict[str, Any] = {"ok": True, "drawio_path": abs_drawio, "nodes_count": len(nodes)}
    if output_pdf:
        res["pdf_export"] = export_drawio(abs_drawio, output_pdf, fmt="pdf")
    return res
