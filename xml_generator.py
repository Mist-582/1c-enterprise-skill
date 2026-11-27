# -*- coding: utf-8 -*-
"""
Генератор и редактор XML-конфигурации 1С:Предприятие 8.3 (формат выгрузки 8.3.27, version="2.20").
Позволяет программно создавать и модифицировать объекты метаданных 1С для последующей загрузки
через 1cv8t.exe DESIGNER /LoadConfigFromFiles <dir> /UpdateDBCfg.
"""

import os
import re
import shutil
import sys
import uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape
from typing import List, Dict, Optional, Any

sys.dont_write_bytecode = True

XML_HEADER = '<?xml version="1.0" encoding="UTF-8"?>\n'

MD_NAMESPACES = (
    'xmlns="http://v8.1c.ru/8.3/MDClasses" '
    'xmlns:app="http://v8.1c.ru/8.2/managed-application/core" '
    'xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" '
    'xmlns:cmi="http://v8.1c.ru/8.2/managed-application/cmi" '
    'xmlns:ent="http://v8.1c.ru/8.1/data/enterprise" '
    'xmlns:lf="http://v8.1c.ru/8.2/managed-application/logform" '
    'xmlns:style="http://v8.1c.ru/8.1/data/ui/style" '
    'xmlns:sys="http://v8.1c.ru/8.1/data/ui/fonts/system" '
    'xmlns:v8="http://v8.1c.ru/8.1/data/core" '
    'xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" '
    'xmlns:web="http://v8.1c.ru/8.1/data/ui/colors/web" '
    'xmlns:win="http://v8.1c.ru/8.1/data/ui/colors/windows" '
    'xmlns:xen="http://v8.1c.ru/8.3/xcf/enums" '
    'xmlns:xpr="http://v8.1c.ru/8.3/xcf/predef" '
    'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
    'xmlns:xs="http://www.w3.ru/2001/XMLSchema" '
    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" '
    'version="2.20"'
).replace("http://www.w3.ru/2001/XMLSchema", "http://www.w3.org/2001/XMLSchema")

# Канонический порядок тегов в <ChildObjects> файла Configuration.xml
CHILD_OBJECTS_ORDER = [
    "Language",
    "Subsystem",
    "StyleItem",
    "Style",
    "CommonPicture",
    "Interface",
    "SessionParameter",
    "Role",
    "CommonTemplate",
    "FilterCriterion",
    "CommonModule",
    "CommonAttribute",
    "ExchangePlan",
    "XDTOPackage",
    "WebService",
    "HTTPService",
    "WSReference",
    "IntegrationService",
    "EventSubscription",
    "ScheduledJob",
    "Bot",
    "SettingsStorage",
    "FunctionalOption",
    "FunctionalOptionsParameter",
    "DefinedType",
    "CommonCommand",
    "CommandGroup",
    "Constant",
    "CommonForm",
    "Catalog",
    "Document",
    "DocumentNumerator",
    "Sequence",
    "DocumentJournal",
    "Enum",
    "Report",
    "DataProcessor",
    "InformationRegister",
    "AccumulationRegister",
    "ChartOfCharacteristicTypes",
    "ChartOfAccounts",
    "AccountingRegister",
    "ChartOfCalculationTypes",
    "CalculationRegister",
    "BusinessProcess",
    "Task",
    "ExternalDataSource",
]


def new_uuid() -> str:
    return str(uuid.uuid4())


def esc_xml(text: Any) -> str:
    """Безопасно экранирует спецсимволы XML (&, <, >), не дублируя уже экранированные сущности."""
    s = str(text)
    s = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", s)
    s = s.replace("<", "&lt;").replace(">", "&gt;")
    return s


def synonym_block(text: str, indent: str = "\t\t\t") -> str:
    if not text:
        return f"{indent}<Synonym/>"
    return (
        f"{indent}<Synonym>\n"
        f"{indent}\t<v8:item>\n"
        f"{indent}\t\t<v8:lang>ru</v8:lang>\n"
        f"{indent}\t\t<v8:content>{esc_xml(text)}</v8:content>\n"
        f"{indent}\t</v8:item>\n"
        f"{indent}</Synonym>"
    )


def format_type_xml(type_spec: Any, indent: str = "\t\t\t\t\t") -> str:
    """
    Преобразует описание типа в XML-блок <Type>.
    Поддерживаемые сокращения:
      - 'String' / 'String(50)' / 'Строка(100)'
      - 'Number(15,2)' / 'Число(15,3)' / 'Number(15,2,Any)'
      - 'Boolean' / 'Булево'
      - 'Date' / 'DateTime' / 'Time' / 'Дата' / 'ДатаВремя'
      - 'CatalogRef.Имя' / 'СправочникСсылка.Имя'
      - 'DocumentRef.Имя' / 'ДокументСсылка.Имя'
      - 'EnumRef.Имя' / 'ПеречислениеСсылка.Имя'
      - 'ChartOfCharacteristicTypesRef.Имя' / 'ПланВидовХарактеристикСсылка.Имя'
      - 'ChartOfAccountsRef.Имя'
      - 'ChartOfCalculationTypesRef.Имя'
      - 'Characteristic.Имя' (например Characteristic.ВидыСвойств)
      - 'AnyRef' / 'ЛюбаяСсылка'
      - список типов ['CatalogRef.Номенклатура', 'String(50)']
    """
    if isinstance(type_spec, list):
        inner = []
        for t in type_spec:
            block = format_type_xml(t, indent)
            lines = block.splitlines()[1:-1]
            inner.extend(lines)
        return f"{indent}<Type>\n" + "\n".join(inner) + f"\n{indent}</Type>"

    t_str = str(type_spec).strip()
    ru_map = {
        "СправочникСсылка.": "CatalogRef.",
        "ДокументСсылка.": "DocumentRef.",
        "ПеречислениеСсылка.": "EnumRef.",
        "ПланВидовХарактеристикСсылка.": "ChartOfCharacteristicTypesRef.",
        "ПланСчетовСсылка.": "ChartOfAccountsRef.",
        "ПланВидовРасчетаСсылка.": "ChartOfCalculationTypesRef.",
        "Характеристика.": "Characteristic.",
    }
    for ru_prefix, en_prefix in ru_map.items():
        if t_str.startswith(ru_prefix):
            t_str = en_prefix + t_str[len(ru_prefix):]

    low = t_str.lower()
    if low.startswith("string") or low.startswith("строка"):
        length = 50
        allowed = "Variable"
        if "(" in t_str and ")" in t_str:
            args = t_str[t_str.index("(") + 1 : t_str.rindex(")")].split(",")
            length = int(args[0].strip()) if args[0].strip() else 0
            if len(args) > 1:
                allowed = args[1].strip()
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>xs:string</v8:Type>\n"
            f"{indent}\t<v8:StringQualifiers>\n"
            f"{indent}\t\t<v8:Length>{length}</v8:Length>\n"
            f"{indent}\t\t<v8:AllowedLength>{allowed}</v8:AllowedLength>\n"
            f"{indent}\t</v8:StringQualifiers>\n"
            f"{indent}</Type>"
        )

    if low.startswith("number") or low.startswith("число") or low.startswith("decimal"):
        digits = 15
        fraction = 2
        sign = "Nonnegative"
        if "(" in t_str and ")" in t_str:
            args = t_str[t_str.index("(") + 1 : t_str.rindex(")")].split(",")
            if len(args) >= 1 and args[0].strip():
                digits = int(args[0].strip())
            if len(args) >= 2 and args[1].strip():
                fraction = int(args[1].strip())
            if len(args) >= 3 and args[2].strip():
                sign = args[2].strip()
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>xs:decimal</v8:Type>\n"
            f"{indent}\t<v8:NumberQualifiers>\n"
            f"{indent}\t\t<v8:Digits>{digits}</v8:Digits>\n"
            f"{indent}\t\t<v8:FractionDigits>{fraction}</v8:FractionDigits>\n"
            f"{indent}\t\t<v8:AllowedSign>{sign}</v8:AllowedSign>\n"
            f"{indent}\t</v8:NumberQualifiers>\n"
            f"{indent}</Type>"
        )

    if low in ("boolean", "bool", "булево"):
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>xs:boolean</v8:Type>\n"
            f"{indent}</Type>"
        )

    if low in ("valuestorage", "v8:valuestorage", "хранилищезначения", "хранилище"):
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>v8:ValueStorage</v8:Type>\n"
            f"{indent}</Type>"
        )

    if low in ("valuetable", "v8:valuetable", "таблицазначений"):
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>v8:ValueTable</v8:Type>\n"
            f"{indent}</Type>"
        )

    if low in ("valuetree", "v8:valuetree", "деревозначений"):
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>v8:ValueTree</v8:Type>\n"
            f"{indent}</Type>"
        )

    if low in ("valuelist", "v8:valuelisttype", "списокзначений"):
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>v8:ValueListType</v8:Type>\n"
            f"{indent}</Type>"
        )

    if low in ("spreadsheetdocument", "mxl:spreadsheetdocument", "табличныйдокумент"):
        return (
            f"{indent}<Type>\n"
            f'{indent}\t<v8:Type xmlns:mxl="http://v8.1c.ru/8.2/data/spreadsheet">mxl:SpreadsheetDocument</v8:Type>\n'
            f"{indent}</Type>"
        )

    if low in ("date", "дата", "datetime", "датавремя", "time", "время"):
        fractions = "Date"
        if low in ("datetime", "датавремя"):
            fractions = "DateTime"
        elif low in ("time", "время"):
            fractions = "Time"
        return (
            f"{indent}<Type>\n"
            f"{indent}\t<v8:Type>xs:dateTime</v8:Type>\n"
            f"{indent}\t<v8:DateQualifiers>\n"
            f"{indent}\t\t<v8:DateFractions>{fractions}</v8:DateFractions>\n"
            f"{indent}\t</v8:DateQualifiers>\n"
            f"{indent}</Type>"
        )

    if t_str.startswith("cfg:"):
        ref_type = t_str
    elif any(
        t_str.startswith(p)
        for p in (
            "CatalogRef.",
            "DocumentRef.",
            "EnumRef.",
            "ChartOfCharacteristicTypesRef.",
            "ChartOfAccountsRef.",
            "ChartOfCalculationTypesRef.",
            "Characteristic.",
            "BusinessProcessRef.",
            "TaskRef.",
            "ExchangePlanRef.",
            "DefinedType.",
            "AnyRef",
        )
    ):
        ref_type = f"cfg:{t_str}"
    else:
        ref_type = t_str

    return (
        f"{indent}<Type>\n"
        f"{indent}\t<v8:Type>{ref_type}</v8:Type>\n"
        f"{indent}</Type>"
    )


def build_attribute_xml(
    name: str,
    type_spec: Any = "String(50)",
    synonym: Optional[str] = None,
    for_tabular: bool = False,
    for_catalog: bool = False,
    indent: str = "\t\t\t",
) -> str:
    syn = synonym if synonym is not None else name
    type_block = format_type_xml(type_spec, indent + "\t\t")
    fill_from = "" if for_tabular else f"{indent}\t\t<FillFromFillingValue>false</FillFromFillingValue>\n{indent}\t\t<FillValue xsi:nil=\"true\"/>\n"
    use_tag = f"{indent}\t\t<Use>ForItem</Use>\n" if (for_catalog and not for_tabular) else ""
    return (
        f'{indent}<Attribute uuid="{new_uuid()}">\n'
        f"{indent}\t<Properties>\n"
        f"{indent}\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, indent + chr(9) + chr(9))}\n"
        f"{indent}\t\t<Comment/>\n"
        f"{type_block}\n"
        f"{indent}\t\t<PasswordMode>false</PasswordMode>\n"
        f"{indent}\t\t<Format/>\n"
        f"{indent}\t\t<EditFormat/>\n"
        f"{indent}\t\t<ToolTip/>\n"
        f"{indent}\t\t<MarkNegatives>false</MarkNegatives>\n"
        f"{indent}\t\t<Mask/>\n"
        f"{indent}\t\t<MultiLine>false</MultiLine>\n"
        f"{indent}\t\t<ExtendedEdit>false</ExtendedEdit>\n"
        f'{indent}\t\t<MinValue xsi:nil="true"/>\n'
        f'{indent}\t\t<MaxValue xsi:nil="true"/>\n'
        f"{fill_from}"
        f"{indent}\t\t<FillChecking>DontCheck</FillChecking>\n"
        f"{indent}\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
        f"{indent}\t\t<ChoiceParameterLinks/>\n"
        f"{indent}\t\t<ChoiceParameters/>\n"
        f"{indent}\t\t<QuickChoice>Auto</QuickChoice>\n"
        f"{indent}\t\t<CreateOnInput>Auto</CreateOnInput>\n"
        f"{indent}\t\t<ChoiceForm/>\n"
        f"{indent}\t\t<LinkByType/>\n"
        f"{indent}\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"{use_tag}"
        f"{indent}\t\t<Indexing>DontIndex</Indexing>\n"
        f"{indent}\t\t<FullTextSearch>Use</FullTextSearch>\n"
        f"{indent}\t\t<DataHistory>Use</DataHistory>\n"
        f"{indent}\t</Properties>\n"
        f"{indent}</Attribute>"
    )


def register_in_configuration_xml(xml_dir: str, md_type: str, obj_name: str) -> None:
    """Добавляет <md_type>obj_name</md_type> в <ChildObjects> файла Configuration.xml в каноническом порядке."""
    cfg_path = os.path.join(xml_dir, "Configuration.xml")
    if not os.path.exists(cfg_path):
        raise FileNotFoundError(f"Configuration.xml не найден в {xml_dir}")

    with open(cfg_path, "r", encoding="utf-8") as f:
        content = f.read()

    tag_str = f"<{md_type}>{obj_name}</{md_type}>"
    if tag_str in content:
        return

    # Также удалим ConfigDumpInfo.xml, чтобы 1С пересканировала все файлы при загрузке
    dump_info = os.path.join(xml_dir, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        os.remove(dump_info)

    if "<ChildObjects/>" in content:
        content = content.replace(
            "<ChildObjects/>",
            f"<ChildObjects>\n\t\t\t{tag_str}\n\t\t</ChildObjects>",
        )
    elif "</ChildObjects>" in content:
        # Вставим перед закрывающим </ChildObjects> или в правильном порядке
        start_idx = content.index("<ChildObjects>") + len("<ChildObjects>")
        end_idx = content.index("</ChildObjects>")
        inner = content[start_idx:end_idx]
        existing_lines = [line.strip() for line in inner.splitlines() if line.strip()]
        existing_lines.append(tag_str)

        def sort_key(line: str) -> int:
            for i, t in enumerate(CHILD_OBJECTS_ORDER):
                if line.startswith(f"<{t}>"):
                    return i
            return 999

        existing_lines.sort(key=sort_key)
        new_inner = "\n" + "\n".join(f"\t\t\t{line}" for line in existing_lines) + "\n\t\t"
        content = content[:start_idx] + new_inner + content[end_idx:]

    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write(content)


def _remove_config_dump_info(xml_dir: str) -> None:
    dump_info = os.path.join(xml_dir, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        try:
            os.remove(dump_info)
        except OSError:
            pass


def _extract_preserved_forms(obj_xml_path: str, forms_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Считывает уже привязанные формы (<Form>...</Form>) и свойства <Default*Form> из существующего XML объекта,
    чтобы повторный вызов add_catalog / add_document / add_data_processor / add_report не затирал привязанные формы.
    """
    defaults: Dict[str, str] = {}
    forms: List[str] = []
    default_tags = (
        "DefaultForm",
        "DefaultObjectForm",
        "DefaultFolderForm",
        "DefaultListForm",
        "DefaultChoiceForm",
        "DefaultFolderChoiceForm",
        "AuxiliaryForm",
        "AuxiliaryObjectForm",
        "AuxiliaryListForm",
    )
    if os.path.exists(obj_xml_path):
        try:
            with open(obj_xml_path, "r", encoding="utf-8") as f:
                txt = f.read()
            for dtag in default_tags:
                m = re.search(rf"<{dtag}>([^<]+)</{dtag}>", txt)
                if m and m.group(1).strip():
                    defaults[dtag] = m.group(1).strip()
            for fm in re.finditer(r"<Form>([^<]+)</Form>", txt):
                fname = fm.group(1).strip()
                if fname and fname not in forms:
                    forms.append(fname)
        except Exception:
            pass

    if forms_dir and os.path.isdir(forms_dir):
        for fn in sorted(os.listdir(forms_dir)):
            if fn.endswith(".xml"):
                fname = os.path.splitext(fn)[0]
                ext_form_xml = os.path.join(forms_dir, fname, "Ext", "Form.xml")
                if os.path.exists(ext_form_xml) and fname not in forms:
                    forms.append(fname)

    return {"defaults": defaults, "forms": forms}


def _apply_preserved_forms(
    xml_str: str,
    preserved: Dict[str, Any],
    md_prefix: str = "",
    obj_name: str = "",
) -> str:
    """Восстанавливает <Default*Form> и <Form> теги в сгенерированном XML объекта метаданных."""
    if not preserved:
        return xml_str
    defaults: Dict[str, str] = preserved.get("defaults", {})
    forms: List[str] = preserved.get("forms", [])

    # Если на диске уже есть форма, а Default*Form еще не был заполнен — подставим автоматически
    if forms and md_prefix and obj_name and not defaults:
        for fname in forms:
            ref = f"{md_prefix}.{obj_name}.Form.{fname}"
            if md_prefix in ("DataProcessor", "Report"):
                defaults.setdefault("DefaultForm", ref)
            elif "Списка" in fname or "List" in fname:
                defaults.setdefault("DefaultListForm", ref)
            else:
                defaults.setdefault("DefaultObjectForm", ref)

    for dtag, dval in defaults.items():
        xml_str = re.sub(
            rf"<{dtag}>.*?</{dtag}>|<{dtag}/>",
            f"<{dtag}>{dval}</{dtag}>",
            xml_str,
            count=1,
        )

    for fname in forms:
        form_tag = f"<Form>{fname}</Form>"
        if form_tag not in xml_str:
            if "\t\t<ChildObjects/>" in xml_str:
                xml_str = xml_str.replace(
                    "\t\t<ChildObjects/>",
                    f"\t\t<ChildObjects>\n\t\t\t{form_tag}\n\t\t</ChildObjects>",
                    1,
                )
            elif "</ChildObjects>" in xml_str:
                last_idx = xml_str.rfind("</ChildObjects>")
                xml_str = xml_str[:last_idx] + f"\t{form_tag}\n\t\t" + xml_str[last_idx:]

    return xml_str


def set_configuration_properties(
    xml_dir: str,
    name: Optional[str] = None,
    synonym: Optional[str] = None,
    vendor: Optional[str] = None,
    version: Optional[str] = None,
    default_style: Optional[str] = None,
    compatibility_mode: Optional[str] = None,
) -> str:
    """
    Обновляет свойства корневой конфигурации в Configuration.xml (Имя, Синоним/заголовок приложения,
    Поставщик, Версия, Основной стиль, Режим совместимости), не затрагивая <InternalInfo> и <ChildObjects>.
    """
    cfg_path = os.path.join(xml_dir, "Configuration.xml")
    if not os.path.exists(cfg_path):
        raise FileNotFoundError(f"Configuration.xml не найден в {xml_dir}")

    with open(cfg_path, "r", encoding="utf-8") as f:
        txt = f.read()

    if name:
        txt = re.sub(r"(<Properties>\s*<Name>)[^<]*(</Name>)", rf"\g<1>{esc_xml(name)}\2", txt, count=1)
    if synonym is not None:
        syn_xml = synonym_block(synonym, "\t\t\t")
        txt = re.sub(
            r"\t*<Synonym>(?:.|\n)*?</Synonym>|\t*<Synonym/>",
            syn_xml,
            txt,
            count=1,
        )
    if vendor is not None:
        val = f"<Vendor>{esc_xml(vendor)}</Vendor>" if vendor else "<Vendor/>"
        txt = re.sub(r"<Vendor>.*?</Vendor>|<Vendor/>", val, txt, count=1)
    if version is not None:
        val = f"<Version>{esc_xml(version)}</Version>" if version else "<Version/>"
        txt = re.sub(r"<Version>.*?</Version>|<Version/>", val, txt, count=1)
    if default_style is not None:
        st_ref = default_style if default_style.startswith("Style.") or not default_style else f"Style.{default_style}"
        val = f"<DefaultStyle>{st_ref}</DefaultStyle>" if st_ref else "<DefaultStyle/>"
        txt = re.sub(r"<DefaultStyle>.*?</DefaultStyle>|<DefaultStyle/>", val, txt, count=1)
    if compatibility_mode:
        txt = re.sub(
            r"<CompatibilityMode>.*?</CompatibilityMode>|<CompatibilityMode/>",
            f"<CompatibilityMode>{compatibility_mode}</CompatibilityMode>",
            txt,
            count=1,
        )

    _remove_config_dump_info(xml_dir)
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write(txt)
    return cfg_path


def set_subsystem_command_interface(
    xml_dir: str,
    subsystem_name: str,
    include_in_command_interface: bool = False,
) -> str:
    """
    Включает или отключает отображение подсистемы в командном интерфейсе (<IncludeInCommandInterface>).
    Полезно в заданиях демоэкзамена со входом по логину без системных пользователей ИБ (V8USERS):
    установка include_in_command_interface=False скрывает верхнюю панель разделов от Гостя,
    оставляя доступ к данным строго через контролируемую форму Обработка.РабочееМесто.
    """
    sub_path = os.path.join(xml_dir, "Subsystems", f"{subsystem_name}.xml")
    if not os.path.exists(sub_path):
        raise FileNotFoundError(f"Файл подсистемы не найден: {sub_path}")
    with open(sub_path, "r", encoding="utf-8") as f:
        txt = f.read()
    flag = "true" if include_in_command_interface else "false"
    txt = re.sub(
        r"<IncludeInCommandInterface>.*?</IncludeInCommandInterface>|<IncludeInCommandInterface/>",
        f"<IncludeInCommandInterface>{flag}</IncludeInCommandInterface>",
        txt,
        count=1,
    )
    _remove_config_dump_info(xml_dir)
    with open(sub_path, "w", encoding="utf-8") as f:
        f.write(txt)
    return sub_path


def set_object_module(
    xml_dir: str,
    owner_type: str,  # "Document", "Catalog", "DataProcessor", "Report"
    owner_name: str,
    bsl_code: str,
) -> str:
    """Создает или обновляет модуль объекта (<Folder>/<Name>/Ext/ObjectModule.bsl) в кодировке UTF-8 with BOM."""
    folder_map = {
        "Catalog": "Catalogs",
        "Document": "Documents",
        "DataProcessor": "DataProcessors",
        "Report": "Reports",
    }
    folder = folder_map.get(owner_type, f"{owner_type}s")
    ext_dir = os.path.join(xml_dir, folder, owner_name, "Ext")
    os.makedirs(ext_dir, exist_ok=True)
    _remove_config_dump_info(xml_dir)
    bsl_path = os.path.join(ext_dir, "ObjectModule.bsl")
    with open(bsl_path, "w", encoding="utf-8-sig") as f:
        f.write(bsl_code)
    return bsl_path


def add_subsystem(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    content_items: Optional[List[str]] = None,
    include_in_command_interface: bool = True,
) -> str:
    """Создает Подсистему (Subsystem) и регистрирует её в Configuration.xml."""
    sub_dir = os.path.join(xml_dir, "Subsystems")
    os.makedirs(sub_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    if content_items:
        items_xml = "\n".join(
            f'\t\t\t\t<xr:Item xsi:type="xr:MDObjectRef">{item}</xr:Item>'
            for item in content_items
        )
        content_tag = f"\t\t\t<Content>\n{items_xml}\n\t\t\t</Content>"
    else:
        content_tag = "\t\t\t<Content/>"

    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Subsystem uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<IncludeHelpInContents>true</IncludeHelpInContents>\n"
        f"\t\t\t<IncludeInCommandInterface>{str(include_in_command_interface).lower()}</IncludeInCommandInterface>\n"
        f"\t\t\t<UseOneCommand>false</UseOneCommand>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<Picture/>\n"
        f"{content_tag}\n"
        f"\t\t</Properties>\n"
        f"\t\t<ChildObjects/>\n"
        f"\t</Subsystem>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(sub_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "Subsystem", name)
    return out_path


def add_common_module(
    xml_dir: str,
    name: str,
    bsl_code: str = "",
    synonym: Optional[str] = None,
    server: bool = True,
    server_call: bool = True,
    client_managed: bool = False,
    global_module: bool = False,
) -> str:
    """Создает ОбщийМодуль (CommonModule) и файл Ext/Module.bsl."""
    mod_dir = os.path.join(xml_dir, "CommonModules")
    ext_dir = os.path.join(mod_dir, name, "Ext")
    os.makedirs(ext_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<CommonModule uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<Global>{str(global_module).lower()}</Global>\n"
        f"\t\t\t<ClientManagedApplication>{str(client_managed).lower()}</ClientManagedApplication>\n"
        f"\t\t\t<Server>{str(server).lower()}</Server>\n"
        f"\t\t\t<ExternalConnection>false</ExternalConnection>\n"
        f"\t\t\t<ClientOrdinaryApplication>false</ClientOrdinaryApplication>\n"
        f"\t\t\t<ServerCall>{str(server_call).lower()}</ServerCall>\n"
        f"\t\t\t<Privileged>false</Privileged>\n"
        f"\t\t\t<ReturnValuesReuse>DontUse</ReturnValuesReuse>\n"
        f"\t\t</Properties>\n"
        f"\t</CommonModule>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(mod_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    bsl_path = os.path.join(ext_dir, "Module.bsl")
    with open(bsl_path, "w", encoding="utf-8-sig") as f:
        f.write(bsl_code)
    register_in_configuration_xml(xml_dir, "CommonModule", name)
    return out_path


def add_enum(
    xml_dir: str,
    name: str,
    values: List[Any],
    synonym: Optional[str] = None,
) -> str:
    """Создает Перечисление (Enum) со значениями."""
    enum_dir = os.path.join(xml_dir, "Enums")
    os.makedirs(enum_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    val_blocks = []
    for v in values:
        if isinstance(v, dict):
            v_name = v["name"]
            v_syn = v.get("synonym", v_name)
        else:
            v_name = str(v)
            v_syn = v_name
        val_blocks.append(
            f'\t\t\t<EnumValue uuid="{new_uuid()}">\n'
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{v_name}</Name>\n"
            f"{synonym_block(v_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"\t\t\t\t</Properties>\n"
            f"\t\t\t</EnumValue>"
        )
    children_xml = "\n".join(val_blocks)
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Enum uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="EnumRef.{name}" category="Ref">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="EnumManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="EnumList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>false</UseStandardCommands>\n"
        f"\t\t\t<Characteristics/>\n"
        f"\t\t\t<QuickChoice>true</QuickChoice>\n"
        f"\t\t\t<ChoiceMode>BothWays</ChoiceMode>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<DefaultChoiceForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<AuxiliaryChoiceForm/>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"\t\t</Properties>\n"
        f"\t\t<ChildObjects>\n{children_xml}\n\t\t</ChildObjects>\n"
        f"\t</Enum>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(enum_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "Enum", name)
    return out_path


def add_catalog(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    hierarchical: bool = False,
    hierarchy_type: str = "HierarchyFoldersAndItems",
    code_length: int = 9,
    description_length: int = 100,
    attributes: Optional[List[Dict[str, Any]]] = None,
    tabular_sections: Optional[List[Dict[str, Any]]] = None,
    owners: Optional[List[str]] = None,
    object_module_bsl: Optional[str] = None,
    preserve_forms: bool = True,
) -> str:
    """Создает Справочник (Catalog) с реквизитами и табличными частями (сохраняя уже привязанные формы при preserve_forms=True)."""
    cat_dir = os.path.join(xml_dir, "Catalogs")
    os.makedirs(cat_dir, exist_ok=True)
    out_path = os.path.join(cat_dir, f"{name}.xml")
    preserved = _extract_preserved_forms(out_path, os.path.join(cat_dir, name, "Forms")) if preserve_forms else {}
    syn = synonym if synonym is not None else name

    if owners:
        owners_xml = (
            "\t\t\t<Owners>\n"
            + "\n".join(
                f'\t\t\t\t<xr:Item xsi:type="xr:MDObjectRef">{o}</xr:Item>' for o in owners
            )
            + "\n\t\t\t</Owners>"
        )
    else:
        owners_xml = "\t\t\t<Owners/>"

    child_blocks = []
    for attr in attributes or []:
        child_blocks.append(
            build_attribute_xml(
                name=attr["name"],
                type_spec=attr.get("type", "String(50)"),
                synonym=attr.get("synonym"),
                for_tabular=False,
                for_catalog=True,
            )
        )

    for ts in tabular_sections or []:
        ts_name = ts["name"]
        ts_syn = ts.get("synonym", ts_name)
        ts_attrs = []
        for attr in ts.get("attributes", []):
            ts_attrs.append(
                build_attribute_xml(
                    name=attr["name"],
                    type_spec=attr.get("type", "String(50)"),
                    synonym=attr.get("synonym"),
                    for_tabular=True,
                    for_catalog=True,
                    indent="\t\t\t\t\t",
                )
            )
        ts_children = (
            f"\t\t\t\t<ChildObjects>\n" + "\n".join(ts_attrs) + "\n\t\t\t\t</ChildObjects>"
            if ts_attrs
            else "\t\t\t\t<ChildObjects/>"
        )
        child_blocks.append(
            f'\t\t\t<TabularSection uuid="{new_uuid()}">\n'
            f"\t\t\t\t<InternalInfo>\n"
            f'\t\t\t\t\t<xr:GeneratedType name="CatalogTabularSection.{name}.{ts_name}" category="TabularSection">\n'
            f"\t\t\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
            f"\t\t\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
            f"\t\t\t\t\t</xr:GeneratedType>\n"
            f'\t\t\t\t\t<xr:GeneratedType name="CatalogTabularSectionRow.{name}.{ts_name}" category="TabularSectionRow">\n'
            f"\t\t\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
            f"\t\t\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
            f"\t\t\t\t\t</xr:GeneratedType>\n"
            f"\t\t\t\t</InternalInfo>\n"
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{ts_name}</Name>\n"
            f"{synonym_block(ts_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<Use>ForItem</Use>\n"
            f"\t\t\t\t</Properties>\n"
            f"{ts_children}\n"
            f"\t\t\t</TabularSection>"
        )

    children_tag = (
        "\t\t<ChildObjects>\n" + "\n".join(child_blocks) + "\n\t\t</ChildObjects>"
        if child_blocks
        else "\t\t<ChildObjects/>"
    )

    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Catalog uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="CatalogObject.{name}" category="Object">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="CatalogRef.{name}" category="Ref">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="CatalogSelection.{name}" category="Selection">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="CatalogList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="CatalogManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<Hierarchical>{str(hierarchical).lower()}</Hierarchical>\n"
        f"\t\t\t<HierarchyType>{hierarchy_type}</HierarchyType>\n"
        f"\t\t\t<LimitLevelCount>false</LimitLevelCount>\n"
        f"\t\t\t<LevelCount>2</LevelCount>\n"
        f"\t\t\t<FoldersOnTop>true</FoldersOnTop>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"{owners_xml}\n"
        f"\t\t\t<SubordinationUse>ToItems</SubordinationUse>\n"
        f"\t\t\t<CodeLength>{code_length}</CodeLength>\n"
        f"\t\t\t<DescriptionLength>{description_length}</DescriptionLength>\n"
        f"\t\t\t<CodeType>String</CodeType>\n"
        f"\t\t\t<CodeAllowedLength>Variable</CodeAllowedLength>\n"
        f"\t\t\t<CodeSeries>WholeCatalog</CodeSeries>\n"
        f"\t\t\t<CheckUnique>true</CheckUnique>\n"
        f"\t\t\t<Autonumbering>true</Autonumbering>\n"
        f"\t\t\t<DefaultPresentation>AsDescription</DefaultPresentation>\n"
        f"\t\t\t<Characteristics/>\n"
        f"\t\t\t<PredefinedDataUpdate>Auto</PredefinedDataUpdate>\n"
        f"\t\t\t<EditType>InDialog</EditType>\n"
        f"\t\t\t<QuickChoice>false</QuickChoice>\n"
        f"\t\t\t<ChoiceMode>BothWays</ChoiceMode>\n"
        f"\t\t\t<InputByString>\n"
        f"\t\t\t\t<xr:Field>Catalog.{name}.StandardAttribute.Description</xr:Field>\n"
        f"\t\t\t\t<xr:Field>Catalog.{name}.StandardAttribute.Code</xr:Field>\n"
        f"\t\t\t</InputByString>\n"
        f"\t\t\t<SearchStringModeOnInputByString>Begin</SearchStringModeOnInputByString>\n"
        f"\t\t\t<FullTextSearchOnInputByString>DontUse</FullTextSearchOnInputByString>\n"
        f"\t\t\t<ChoiceDataGetModeOnInputByString>Directly</ChoiceDataGetModeOnInputByString>\n"
        f"\t\t\t<DefaultObjectForm/>\n"
        f"\t\t\t<DefaultFolderForm/>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<DefaultChoiceForm/>\n"
        f"\t\t\t<DefaultFolderChoiceForm/>\n"
        f"\t\t\t<AuxiliaryObjectForm/>\n"
        f"\t\t\t<AuxiliaryFolderForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<AuxiliaryChoiceForm/>\n"
        f"\t\t\t<AuxiliaryFolderChoiceForm/>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<BasedOn/>\n"
        f"\t\t\t<DataLockFields/>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
        f"\t\t\t<ObjectPresentation/>\n"
        f"\t\t\t<ExtendedObjectPresentation/>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<CreateOnInput>Use</CreateOnInput>\n"
        f"\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"\t\t\t<DataHistory>DontUse</DataHistory>\n"
        f"\t\t\t<UpdateDataHistoryImmediatelyAfterWrite>false</UpdateDataHistoryImmediatelyAfterWrite>\n"
        f"\t\t\t<ExecuteAfterWriteDataHistoryVersionProcessing>false</ExecuteAfterWriteDataHistoryVersionProcessing>\n"
        f"\t\t</Properties>\n"
        f"{children_tag}\n"
        f"\t</Catalog>\n"
        f"</MetaDataObject>"
    )
    if preserve_forms:
        xml = _apply_preserved_forms(xml, preserved, "Catalog", name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    if object_module_bsl is not None:
        set_object_module(xml_dir, "Catalog", name, object_module_bsl)
    register_in_configuration_xml(xml_dir, "Catalog", name)
    return out_path


def add_document(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    attributes: Optional[List[Dict[str, Any]]] = None,
    tabular_sections: Optional[List[Dict[str, Any]]] = None,
    register_records: Optional[List[str]] = None,
    object_module_bsl: Optional[str] = None,
    preserve_forms: bool = True,
) -> str:
    """Создает Документ (Document) с реквизитами, табличными частями, движениями и модулем объекта (сохраняя привязанные формы)."""
    doc_dir = os.path.join(xml_dir, "Documents")
    os.makedirs(doc_dir, exist_ok=True)
    out_path = os.path.join(doc_dir, f"{name}.xml")
    preserved = _extract_preserved_forms(out_path, os.path.join(doc_dir, name, "Forms")) if preserve_forms else {}
    syn = synonym if synonym is not None else name

    if register_records:
        rr_items = "\n".join(
            f'\t\t\t\t<xr:Item xsi:type="xr:MDObjectRef">{r}</xr:Item>'
            for r in register_records
        )
        rr_xml = f"\t\t\t<RegisterRecords>\n{rr_items}\n\t\t\t</RegisterRecords>"
    else:
        rr_xml = "\t\t\t<RegisterRecords/>"

    child_blocks = []
    for attr in attributes or []:
        child_blocks.append(
            build_attribute_xml(
                name=attr["name"],
                type_spec=attr.get("type", "String(50)"),
                synonym=attr.get("synonym"),
                for_tabular=False,
                for_catalog=False,
            )
        )

    for ts in tabular_sections or []:
        ts_name = ts["name"]
        ts_syn = ts.get("synonym", ts_name)
        ts_attrs = []
        for attr in ts.get("attributes", []):
            ts_attrs.append(
                build_attribute_xml(
                    name=attr["name"],
                    type_spec=attr.get("type", "String(50)"),
                    synonym=attr.get("synonym"),
                    for_tabular=True,
                    for_catalog=False,
                    indent="\t\t\t\t\t",
                )
            )
        ts_children = (
            f"\t\t\t\t<ChildObjects>\n" + "\n".join(ts_attrs) + "\n\t\t\t\t</ChildObjects>"
            if ts_attrs
            else "\t\t\t\t<ChildObjects/>"
        )
        child_blocks.append(
            f'\t\t\t<TabularSection uuid="{new_uuid()}">\n'
            f"\t\t\t\t<InternalInfo>\n"
            f'\t\t\t\t\t<xr:GeneratedType name="DocumentTabularSection.{name}.{ts_name}" category="TabularSection">\n'
            f"\t\t\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
            f"\t\t\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
            f"\t\t\t\t\t</xr:GeneratedType>\n"
            f'\t\t\t\t\t<xr:GeneratedType name="DocumentTabularSectionRow.{name}.{ts_name}" category="TabularSectionRow">\n'
            f"\t\t\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
            f"\t\t\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
            f"\t\t\t\t\t</xr:GeneratedType>\n"
            f"\t\t\t\t</InternalInfo>\n"
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{ts_name}</Name>\n"
            f"{synonym_block(ts_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<LineNumberLength>9</LineNumberLength>\n"
            f"\t\t\t\t</Properties>\n"
            f"{ts_children}\n"
            f"\t\t\t</TabularSection>"
        )

    children_tag = (
        "\t\t<ChildObjects>\n" + "\n".join(child_blocks) + "\n\t\t</ChildObjects>"
        if child_blocks
        else "\t\t<ChildObjects/>"
    )

    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Document uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="DocumentObject.{name}" category="Object">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="DocumentRef.{name}" category="Ref">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="DocumentSelection.{name}" category="Selection">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="DocumentList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="DocumentManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<Numerator/>\n"
        f"\t\t\t<NumberType>String</NumberType>\n"
        f"\t\t\t<NumberLength>9</NumberLength>\n"
        f"\t\t\t<NumberAllowedLength>Variable</NumberAllowedLength>\n"
        f"\t\t\t<NumberPeriodicity>Nonperiodical</NumberPeriodicity>\n"
        f"\t\t\t<CheckUnique>true</CheckUnique>\n"
        f"\t\t\t<Autonumbering>true</Autonumbering>\n"
        f"\t\t\t<Characteristics/>\n"
        f"\t\t\t<BasedOn/>\n"
        f"\t\t\t<InputByString>\n"
        f"\t\t\t\t<xr:Field>Document.{name}.StandardAttribute.Number</xr:Field>\n"
        f"\t\t\t</InputByString>\n"
        f"\t\t\t<CreateOnInput>Use</CreateOnInput>\n"
        f"\t\t\t<SearchStringModeOnInputByString>Begin</SearchStringModeOnInputByString>\n"
        f"\t\t\t<FullTextSearchOnInputByString>DontUse</FullTextSearchOnInputByString>\n"
        f"\t\t\t<ChoiceDataGetModeOnInputByString>Directly</ChoiceDataGetModeOnInputByString>\n"
        f"\t\t\t<DefaultObjectForm/>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<DefaultChoiceForm/>\n"
        f"\t\t\t<AuxiliaryObjectForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<AuxiliaryChoiceForm/>\n"
        f"\t\t\t<Posting>Allow</Posting>\n"
        f"\t\t\t<RealTimePosting>Allow</RealTimePosting>\n"
        f"\t\t\t<RegisterRecordsDeletion>AutoDeleteOnUnpost</RegisterRecordsDeletion>\n"
        f"\t\t\t<RegisterRecordsWritingOnPost>WriteSelected</RegisterRecordsWritingOnPost>\n"
        f"\t\t\t<SequenceFilling>AutoFill</SequenceFilling>\n"
        f"{rr_xml}\n"
        f"\t\t\t<PostInPrivilegedMode>true</PostInPrivilegedMode>\n"
        f"\t\t\t<UnpostInPrivilegedMode>true</UnpostInPrivilegedMode>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<DataLockFields/>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
        f"\t\t\t<ObjectPresentation/>\n"
        f"\t\t\t<ExtendedObjectPresentation/>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"\t\t\t<DataHistory>DontUse</DataHistory>\n"
        f"\t\t\t<UpdateDataHistoryImmediatelyAfterWrite>false</UpdateDataHistoryImmediatelyAfterWrite>\n"
        f"\t\t\t<ExecuteAfterWriteDataHistoryVersionProcessing>false</ExecuteAfterWriteDataHistoryVersionProcessing>\n"
        f"\t\t</Properties>\n"
        f"{children_tag}\n"
        f"\t</Document>\n"
        f"</MetaDataObject>"
    )
    if preserve_forms:
        xml = _apply_preserved_forms(xml, preserved, "Document", name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)

    if object_module_bsl is not None:
        set_object_module(xml_dir, "Document", name, object_module_bsl)

    register_in_configuration_xml(xml_dir, "Document", name)
    return out_path


def add_accumulation_register(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    register_type: str = "Balance",  # "Balance" (Остатки) или "Turnovers" (Обороты)
    dimensions: Optional[List[Dict[str, Any]]] = None,
    resources: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Создает РегистрНакопления (AccumulationRegister)."""
    reg_dir = os.path.join(xml_dir, "AccumulationRegisters")
    os.makedirs(reg_dir, exist_ok=True)
    syn = synonym if synonym is not None else name

    child_blocks = []
    for res in resources or []:
        r_name = res["name"]
        r_syn = res.get("synonym", r_name)
        r_type = format_type_xml(res.get("type", "Number(15,2,Any)"), "\t\t\t\t\t")
        child_blocks.append(
            f'\t\t\t<Resource uuid="{new_uuid()}">\n'
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{r_name}</Name>\n"
            f"{synonym_block(r_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"{r_type}\n"
            f"\t\t\t\t\t<PasswordMode>false</PasswordMode>\n"
            f"\t\t\t\t\t<Format/>\n"
            f"\t\t\t\t\t<EditFormat/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<MarkNegatives>false</MarkNegatives>\n"
            f"\t\t\t\t\t<Mask/>\n"
            f"\t\t\t\t\t<MultiLine>false</MultiLine>\n"
            f"\t\t\t\t\t<ExtendedEdit>false</ExtendedEdit>\n"
            f'\t\t\t\t\t<MinValue xsi:nil="true"/>\n'
            f'\t\t\t\t\t<MaxValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
            f"\t\t\t\t\t<ChoiceParameterLinks/>\n"
            f"\t\t\t\t\t<ChoiceParameters/>\n"
            f"\t\t\t\t\t<QuickChoice>Auto</QuickChoice>\n"
            f"\t\t\t\t\t<CreateOnInput>Auto</CreateOnInput>\n"
            f"\t\t\t\t\t<ChoiceForm/>\n"
            f"\t\t\t\t\t<LinkByType/>\n"
            f"\t\t\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
            f"\t\t\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
            f"\t\t\t\t</Properties>\n"
            f"\t\t\t</Resource>"
        )

    for dim in dimensions or []:
        d_name = dim["name"]
        d_syn = dim.get("synonym", d_name)
        d_type = format_type_xml(dim.get("type", "String(50)"), "\t\t\t\t\t")
        use_in_totals = str(dim.get("use_in_totals", True)).lower()
        child_blocks.append(
            f'\t\t\t<Dimension uuid="{new_uuid()}">\n'
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{d_name}</Name>\n"
            f"{synonym_block(d_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"{d_type}\n"
            f"\t\t\t\t\t<PasswordMode>false</PasswordMode>\n"
            f"\t\t\t\t\t<Format/>\n"
            f"\t\t\t\t\t<EditFormat/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<MarkNegatives>false</MarkNegatives>\n"
            f"\t\t\t\t\t<Mask/>\n"
            f"\t\t\t\t\t<MultiLine>false</MultiLine>\n"
            f"\t\t\t\t\t<ExtendedEdit>false</ExtendedEdit>\n"
            f'\t\t\t\t\t<MinValue xsi:nil="true"/>\n'
            f'\t\t\t\t\t<MaxValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
            f"\t\t\t\t\t<ChoiceParameterLinks/>\n"
            f"\t\t\t\t\t<ChoiceParameters/>\n"
            f"\t\t\t\t\t<QuickChoice>Auto</QuickChoice>\n"
            f"\t\t\t\t\t<CreateOnInput>Auto</CreateOnInput>\n"
            f"\t\t\t\t\t<ChoiceForm/>\n"
            f"\t\t\t\t\t<LinkByType/>\n"
            f"\t\t\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
            f"\t\t\t\t\t<DenyIncompleteValues>false</DenyIncompleteValues>\n"
            f"\t\t\t\t\t<Indexing>DontIndex</Indexing>\n"
            f"\t\t\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
            f"\t\t\t\t\t<UseInTotals>{use_in_totals}</UseInTotals>\n"
            f"\t\t\t\t</Properties>\n"
            f"\t\t\t</Dimension>"
        )

    children_tag = (
        "\t\t<ChildObjects>\n" + "\n".join(child_blocks) + "\n\t\t</ChildObjects>"
        if child_blocks
        else "\t\t<ChildObjects/>"
    )
    enable_totals = "true" if register_type == "Balance" else "false"
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<AccumulationRegister uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterRecord.{name}" category="Record">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterSelection.{name}" category="Selection">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterRecordSet.{name}" category="RecordSet">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="AccumulationRegisterRecordKey.{name}" category="RecordKey">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<RegisterType>{register_type}</RegisterType>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<FullTextSearch>DontUse</FullTextSearch>\n"
        f"\t\t\t<EnableTotalsSplitting>{enable_totals}</EnableTotalsSplitting>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t</Properties>\n"
        f"{children_tag}\n"
        f"\t</AccumulationRegister>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(reg_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "AccumulationRegister", name)
    return out_path


def add_information_register(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    periodicity: str = "Nonperiodical",  # Nonperiodical, Second, Day, Month, Quarter, Year
    write_mode: str = "Independent",  # Independent, RecorderSubordinate
    dimensions: Optional[List[Dict[str, Any]]] = None,
    resources: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Создает РегистрСведений (InformationRegister)."""
    reg_dir = os.path.join(xml_dir, "InformationRegisters")
    os.makedirs(reg_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    main_filter_period = "true" if periodicity != "Nonperiodical" else "false"

    child_blocks = []
    for res in resources or []:
        r_name = res["name"]
        r_syn = res.get("synonym", r_name)
        r_type = format_type_xml(res.get("type", "Number(15,2)"), "\t\t\t\t\t")
        child_blocks.append(
            f'\t\t\t<Resource uuid="{new_uuid()}">\n'
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{r_name}</Name>\n"
            f"{synonym_block(r_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"{r_type}\n"
            f"\t\t\t\t\t<PasswordMode>false</PasswordMode>\n"
            f"\t\t\t\t\t<Format/>\n"
            f"\t\t\t\t\t<EditFormat/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<MarkNegatives>false</MarkNegatives>\n"
            f"\t\t\t\t\t<Mask/>\n"
            f"\t\t\t\t\t<MultiLine>false</MultiLine>\n"
            f"\t\t\t\t\t<ExtendedEdit>false</ExtendedEdit>\n"
            f'\t\t\t\t\t<MinValue xsi:nil="true"/>\n'
            f'\t\t\t\t\t<MaxValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillFromFillingValue>false</FillFromFillingValue>\n"
            f'\t\t\t\t\t<FillValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
            f"\t\t\t\t\t<ChoiceParameterLinks/>\n"
            f"\t\t\t\t\t<ChoiceParameters/>\n"
            f"\t\t\t\t\t<QuickChoice>Auto</QuickChoice>\n"
            f"\t\t\t\t\t<CreateOnInput>Auto</CreateOnInput>\n"
            f"\t\t\t\t\t<ChoiceForm/>\n"
            f"\t\t\t\t\t<LinkByType/>\n"
            f"\t\t\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
            f"\t\t\t\t\t<Indexing>DontIndex</Indexing>\n"
            f"\t\t\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
            f"\t\t\t\t\t<DataHistory>Use</DataHistory>\n"
            f"\t\t\t\t</Properties>\n"
            f"\t\t\t</Resource>"
        )

    for dim in dimensions or []:
        d_name = dim["name"]
        d_syn = dim.get("synonym", d_name)
        d_type = format_type_xml(dim.get("type", "String(50)"), "\t\t\t\t\t")
        master = str(dim.get("master", False)).lower()
        main_filter = str(dim.get("main_filter", True)).lower()
        child_blocks.append(
            f'\t\t\t<Dimension uuid="{new_uuid()}">\n'
            f"\t\t\t\t<Properties>\n"
            f"\t\t\t\t\t<Name>{d_name}</Name>\n"
            f"{synonym_block(d_syn, chr(9)*5)}\n"
            f"\t\t\t\t\t<Comment/>\n"
            f"{d_type}\n"
            f"\t\t\t\t\t<PasswordMode>false</PasswordMode>\n"
            f"\t\t\t\t\t<Format/>\n"
            f"\t\t\t\t\t<EditFormat/>\n"
            f"\t\t\t\t\t<ToolTip/>\n"
            f"\t\t\t\t\t<MarkNegatives>false</MarkNegatives>\n"
            f"\t\t\t\t\t<Mask/>\n"
            f"\t\t\t\t\t<MultiLine>false</MultiLine>\n"
            f"\t\t\t\t\t<ExtendedEdit>false</ExtendedEdit>\n"
            f'\t\t\t\t\t<MinValue xsi:nil="true"/>\n'
            f'\t\t\t\t\t<MaxValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillFromFillingValue>{master}</FillFromFillingValue>\n"
            f'\t\t\t\t\t<FillValue xsi:nil="true"/>\n'
            f"\t\t\t\t\t<FillChecking>DontCheck</FillChecking>\n"
            f"\t\t\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
            f"\t\t\t\t\t<ChoiceParameterLinks/>\n"
            f"\t\t\t\t\t<ChoiceParameters/>\n"
            f"\t\t\t\t\t<QuickChoice>Auto</QuickChoice>\n"
            f"\t\t\t\t\t<CreateOnInput>Auto</CreateOnInput>\n"
            f"\t\t\t\t\t<ChoiceForm/>\n"
            f"\t\t\t\t\t<LinkByType/>\n"
            f"\t\t\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
            f"\t\t\t\t\t<Master>{master}</Master>\n"
            f"\t\t\t\t\t<MainFilter>{main_filter}</MainFilter>\n"
            f"\t\t\t\t\t<DenyIncompleteValues>false</DenyIncompleteValues>\n"
            f"\t\t\t\t\t<Indexing>DontIndex</Indexing>\n"
            f"\t\t\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
            f"\t\t\t\t\t<DataHistory>Use</DataHistory>\n"
            f"\t\t\t\t\t<TypeReductionMode>TransformValues</TypeReductionMode>\n"
            f"\t\t\t\t</Properties>\n"
            f"\t\t\t</Dimension>"
        )

    children_tag = (
        "\t\t<ChildObjects>\n" + "\n".join(child_blocks) + "\n\t\t</ChildObjects>"
        if child_blocks
        else "\t\t<ChildObjects/>"
    )
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<InformationRegister uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterRecord.{name}" category="Record">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterSelection.{name}" category="Selection">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterRecordSet.{name}" category="RecordSet">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterRecordKey.{name}" category="RecordKey">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="InformationRegisterRecordManager.{name}" category="RecordManager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<EditType>InDialog</EditType>\n"
        f"\t\t\t<DefaultRecordForm/>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<AuxiliaryRecordForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<InformationRegisterPeriodicity>{periodicity}</InformationRegisterPeriodicity>\n"
        f"\t\t\t<WriteMode>{write_mode}</WriteMode>\n"
        f"\t\t\t<MainFilterOnPeriod>{main_filter_period}</MainFilterOnPeriod>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<FullTextSearch>DontUse</FullTextSearch>\n"
        f"\t\t\t<EnableTotalsSliceFirst>false</EnableTotalsSliceFirst>\n"
        f"\t\t\t<EnableTotalsSliceLast>false</EnableTotalsSliceLast>\n"
        f"\t\t\t<RecordPresentation/>\n"
        f"\t\t\t<ExtendedRecordPresentation/>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<DataHistory>DontUse</DataHistory>\n"
        f"\t\t\t<UpdateDataHistoryImmediatelyAfterWrite>false</UpdateDataHistoryImmediatelyAfterWrite>\n"
        f"\t\t\t<ExecuteAfterWriteDataHistoryVersionProcessing>false</ExecuteAfterWriteDataHistoryVersionProcessing>\n"
        f"\t\t</Properties>\n"
        f"{children_tag}\n"
        f"\t</InformationRegister>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(reg_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "InformationRegister", name)
    return out_path


def add_role(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
) -> str:
    """
    Создает Роль (Role) для администрирования пользователей.
    ВАЖНО: удаляет подпапку Roles/<Name>/Ext, если она существовала с пустым Rights.xml,
    так как пустой Rights.xml вызывает ошибку XDTO при пакетной загрузке.
    """
    role_dir = os.path.join(xml_dir, "Roles")
    os.makedirs(role_dir, exist_ok=True)
    stale_ext = os.path.join(role_dir, name)
    if os.path.isdir(stale_ext):
        shutil.rmtree(stale_ext, ignore_errors=True)
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Role uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t</Properties>\n"
        f"\t</Role>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(role_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "Role", name)
    return out_path


def add_constant(
    xml_dir: str,
    name: str,
    type_spec: Any = "String(100)",
    synonym: Optional[str] = None,
) -> str:
    """Создает Константу (Constant)."""
    const_dir = os.path.join(xml_dir, "Constants")
    os.makedirs(const_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    type_block = format_type_xml(type_spec, "\t\t\t")
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Constant uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="ConstantManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ConstantValueManager.{name}" category="ValueManager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ConstantValueKey.{name}" category="ValueKey">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"{type_block}\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<DefaultForm/>\n"
        f"\t\t\t<ExtendedPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<PasswordMode>false</PasswordMode>\n"
        f"\t\t\t<Format/>\n"
        f"\t\t\t<EditFormat/>\n"
        f"\t\t\t<ToolTip/>\n"
        f"\t\t\t<MarkNegatives>false</MarkNegatives>\n"
        f"\t\t\t<Mask/>\n"
        f"\t\t\t<MultiLine>false</MultiLine>\n"
        f"\t\t\t<ExtendedEdit>false</ExtendedEdit>\n"
        f'\t\t\t<MinValue xsi:nil="true"/>\n'
        f'\t\t\t<MaxValue xsi:nil="true"/>\n'
        f"\t\t\t<FillChecking>DontCheck</FillChecking>\n"
        f"\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n"
        f"\t\t\t<ChoiceParameterLinks/>\n"
        f"\t\t\t<ChoiceParameters/>\n"
        f"\t\t\t<QuickChoice>Auto</QuickChoice>\n"
        f"\t\t\t<ChoiceForm/>\n"
        f"\t\t\t<LinkByType/>\n"
        f"\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<DataHistory>DontUse</DataHistory>\n"
        f"\t\t\t<UpdateDataHistoryImmediatelyAfterWrite>false</UpdateDataHistoryImmediatelyAfterWrite>\n"
        f"\t\t\t<ExecuteAfterWriteDataHistoryVersionProcessing>false</ExecuteAfterWriteDataHistoryVersionProcessing>\n"
        f"\t\t</Properties>\n"
        f"\t</Constant>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(const_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "Constant", name)
    return out_path


def add_report(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    preserve_forms: bool = True,
) -> str:
    """Создает Отчет (Report), сохраняя уже привязанные формы при preserve_forms=True."""
    rep_dir = os.path.join(xml_dir, "Reports")
    os.makedirs(rep_dir, exist_ok=True)
    out_path = os.path.join(rep_dir, f"{name}.xml")
    preserved = _extract_preserved_forms(out_path, os.path.join(rep_dir, name, "Forms")) if preserve_forms else {}
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Report uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="ReportObject.{name}" category="Object">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ReportManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<DefaultForm/>\n"
        f"\t\t\t<AuxiliaryForm/>\n"
        f"\t\t\t<MainDataCompositionSchema/>\n"
        f"\t\t\t<DefaultSettingsForm/>\n"
        f"\t\t\t<AuxiliarySettingsForm/>\n"
        f"\t\t\t<DefaultVariantForm/>\n"
        f"\t\t\t<VariantsStorage/>\n"
        f"\t\t\t<SettingsStorage/>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<ExtendedPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t</Properties>\n"
        f"\t\t<ChildObjects/>\n"
        f"\t</Report>\n"
        f"</MetaDataObject>"
    )
    if preserve_forms:
        xml = _apply_preserved_forms(xml, preserved, "Report", name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "Report", name)
    return out_path


def add_data_processor(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    object_module_bsl: Optional[str] = None,
    preserve_forms: bool = True,
) -> str:
    """Создает Обработку (DataProcessor), сохраняя уже привязанные формы при preserve_forms=True."""
    dp_dir = os.path.join(xml_dir, "DataProcessors")
    os.makedirs(dp_dir, exist_ok=True)
    out_path = os.path.join(dp_dir, f"{name}.xml")
    preserved = _extract_preserved_forms(out_path, os.path.join(dp_dir, name, "Forms")) if preserve_forms else {}
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<DataProcessor uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="DataProcessorObject.{name}" category="Object">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="DataProcessorManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<DefaultForm/>\n"
        f"\t\t\t<AuxiliaryForm/>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<ExtendedPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t</Properties>\n"
        f"\t\t<ChildObjects/>\n"
        f"\t</DataProcessor>\n"
        f"</MetaDataObject>"
    )
    if preserve_forms:
        xml = _apply_preserved_forms(xml, preserved, "DataProcessor", name)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    if object_module_bsl is not None:
        set_object_module(xml_dir, "DataProcessor", name, object_module_bsl)
    register_in_configuration_xml(xml_dir, "DataProcessor", name)
    return out_path


def add_chart_of_characteristic_types(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    characteristic_ext_values: Optional[str] = None,
    type_list: Optional[List[str]] = None,
) -> str:
    """Создает ПланВидовХарактеристик (ChartOfCharacteristicTypes) — Лаб. работа №10."""
    pvh_dir = os.path.join(xml_dir, "ChartsOfCharacteristicTypes")
    os.makedirs(pvh_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    types_specs = type_list or ["String(50)", "Number(15,2)", "Boolean", "Date"]
    type_block = format_type_xml(types_specs, "\t\t\t")
    ext_val = (
        f"\t\t\t<CharacteristicExtValues>{characteristic_ext_values}</CharacteristicExtValues>"
        if characteristic_ext_values
        else "\t\t\t<CharacteristicExtValues/>"
    )
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<ChartOfCharacteristicTypes uuid="{new_uuid()}">\n'
        f"\t\t<InternalInfo>\n"
        f'\t\t\t<xr:GeneratedType name="ChartOfCharacteristicTypesObject.{name}" category="Object">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ChartOfCharacteristicTypesRef.{name}" category="Ref">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ChartOfCharacteristicTypesSelection.{name}" category="Selection">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ChartOfCharacteristicTypesList.{name}" category="List">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="Characteristic.{name}" category="Characteristic">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f'\t\t\t<xr:GeneratedType name="ChartOfCharacteristicTypesManager.{name}" category="Manager">\n'
        f"\t\t\t\t<xr:TypeId>{new_uuid()}</xr:TypeId>\n"
        f"\t\t\t\t<xr:ValueId>{new_uuid()}</xr:ValueId>\n"
        f"\t\t\t</xr:GeneratedType>\n"
        f"\t\t</InternalInfo>\n"
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<UseStandardCommands>true</UseStandardCommands>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"{ext_val}\n"
        f"{type_block}\n"
        f"\t\t\t<Hierarchical>false</Hierarchical>\n"
        f"\t\t\t<FoldersOnTop>true</FoldersOnTop>\n"
        f"\t\t\t<CodeLength>9</CodeLength>\n"
        f"\t\t\t<CodeAllowedLength>Variable</CodeAllowedLength>\n"
        f"\t\t\t<DescriptionLength>50</DescriptionLength>\n"
        f"\t\t\t<CheckUnique>true</CheckUnique>\n"
        f"\t\t\t<Autonumbering>true</Autonumbering>\n"
        f"\t\t\t<DefaultPresentation>AsDescription</DefaultPresentation>\n"
        f"\t\t\t<Characteristics/>\n"
        f"\t\t\t<PredefinedDataUpdate>Auto</PredefinedDataUpdate>\n"
        f"\t\t\t<EditType>InDialog</EditType>\n"
        f"\t\t\t<QuickChoice>false</QuickChoice>\n"
        f"\t\t\t<ChoiceMode>BothWays</ChoiceMode>\n"
        f"\t\t\t<InputByString>\n"
        f"\t\t\t\t<xr:Field>ChartOfCharacteristicTypes.{name}.StandardAttribute.Description</xr:Field>\n"
        f"\t\t\t\t<xr:Field>ChartOfCharacteristicTypes.{name}.StandardAttribute.Code</xr:Field>\n"
        f"\t\t\t</InputByString>\n"
        f"\t\t\t<CreateOnInput>DontUse</CreateOnInput>\n"
        f"\t\t\t<SearchStringModeOnInputByString>Begin</SearchStringModeOnInputByString>\n"
        f"\t\t\t<ChoiceDataGetModeOnInputByString>Directly</ChoiceDataGetModeOnInputByString>\n"
        f"\t\t\t<FullTextSearchOnInputByString>DontUse</FullTextSearchOnInputByString>\n"
        f"\t\t\t<ChoiceHistoryOnInput>Auto</ChoiceHistoryOnInput>\n"
        f"\t\t\t<DefaultObjectForm/>\n"
        f"\t\t\t<DefaultFolderForm/>\n"
        f"\t\t\t<DefaultListForm/>\n"
        f"\t\t\t<DefaultChoiceForm/>\n"
        f"\t\t\t<DefaultFolderChoiceForm/>\n"
        f"\t\t\t<AuxiliaryObjectForm/>\n"
        f"\t\t\t<AuxiliaryFolderForm/>\n"
        f"\t\t\t<AuxiliaryListForm/>\n"
        f"\t\t\t<AuxiliaryChoiceForm/>\n"
        f"\t\t\t<AuxiliaryFolderChoiceForm/>\n"
        f"\t\t\t<BasedOn/>\n"
        f"\t\t\t<DataLockFields/>\n"
        f"\t\t\t<DataLockControlMode>Managed</DataLockControlMode>\n"
        f"\t\t\t<FullTextSearch>Use</FullTextSearch>\n"
        f"\t\t\t<ObjectPresentation/>\n"
        f"\t\t\t<ExtendedObjectPresentation/>\n"
        f"\t\t\t<ListPresentation/>\n"
        f"\t\t\t<ExtendedListPresentation/>\n"
        f"\t\t\t<Explanation/>\n"
        f"\t\t\t<DataHistory>DontUse</DataHistory>\n"
        f"\t\t\t<UpdateDataHistoryImmediatelyAfterWrite>false</UpdateDataHistoryImmediatelyAfterWrite>\n"
        f"\t\t\t<ExecuteAfterWriteDataHistoryVersionProcessing>false</ExecuteAfterWriteDataHistoryVersionProcessing>\n"
        f"\t\t</Properties>\n"
        f"\t\t<ChildObjects/>\n"
        f"\t</ChartOfCharacteristicTypes>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(pvh_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "ChartOfCharacteristicTypes", name)
    return out_path


def set_managed_app_module(xml_dir: str, bsl_code: str) -> str:
    """
    Создает или обновляет Модуль управляемого приложения (Ext/ManagedApplicationModule.bsl).
    Код внутри Процедура ПриНачалеРаботыСистемы() выполняется автоматически при запуске 1С:Предприятие,
    что позволяет программно открывать любые формы, заполнять тестовые данные, проводить документы и делать скриншоты.
    ВАЖНО: После завершения тестов обязательно вызывай clear_managed_app_module(xml_dir) и load-xml,
    чтобы не оставить ЗавершитьРаботуСистемы() в базе (иначе клавиша F5 в Конфигураторе будет сразу закрывать 1С!).
    """
    ext_dir = os.path.join(xml_dir, "Ext")
    os.makedirs(ext_dir, exist_ok=True)
    dump_info = os.path.join(xml_dir, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        try:
            os.remove(dump_info)
        except OSError:
            pass
    bsl_path = os.path.join(ext_dir, "ManagedApplicationModule.bsl")
    with open(bsl_path, "w", encoding="utf-8-sig") as f:
        f.write(bsl_code)
    return bsl_path


def clear_managed_app_module(xml_dir: str) -> str:
    """
    Очищает Модуль управляемого приложения (Ext/ManagedApplicationModule.bsl) от временного
    тестового кода и вызовов ЗавершитьРаботуСистемы(), чтобы запуск по F5 работал штатно.
    """
    return set_managed_app_module(xml_dir, "")


def add_style_item(
    xml_dir: str,
    name: str,
    color_hex: str = "#67BA80",
    synonym: Optional[str] = None,
) -> str:
    """
    Создает ЭлементСтиля (StyleItem) типа Цвет (например, #67BA80 или #F4E8D3 по брендбуку демоэкзамена)
    и регистрирует его в Configuration.xml.
    """
    si_dir = os.path.join(xml_dir, "StyleItems")
    os.makedirs(si_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<StyleItem uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<Type>Color</Type>\n"
        f'\t\t\t<Value xsi:type="v8ui:Color">{color_hex}</Value>\n'
        f"\t\t</Properties>\n"
        f"\t</StyleItem>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(si_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    register_in_configuration_xml(xml_dir, "StyleItem", name)
    return out_path


def add_style(
    xml_dir: str,
    name: str = "ОсновнойСтиль",
    colors: Optional[Dict[str, str]] = None,
    synonym: Optional[str] = None,
    set_as_default: bool = True,
) -> str:
    """
    Создает Стиль (Style) конфигурации с цветами брендбука (по умолчанию цвета «Мастер Пол»:
    ActivityColor=#67BA80, NavigationColor=#F4E8D3, FieldBackColor=#FFFFFF) и назначает его
    Основным стилем (<DefaultStyle>) в Configuration.xml.
    """
    st_dir = os.path.join(xml_dir, "Styles")
    ext_dir = os.path.join(st_dir, name, "Ext")
    os.makedirs(ext_dir, exist_ok=True)
    syn = synonym if synonym is not None else name

    color_map = colors or {
        "ActivityColor": "#67BA80",
        "NavigationColor": "#F4E8D3",
        "FieldBackColor": "#FFFFFF",
    }

    meta_xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Style uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t</Properties>\n"
        f"\t</Style>\n"
        f"</MetaDataObject>"
    )
    meta_path = os.path.join(st_dir, f"{name}.xml")
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(meta_xml)

    items_blocks = []
    for k, v in color_map.items():
        items_blocks.append(
            f'\t<Item name="{k}">\n'
            f"\t\t<Color>{v}</Color>\n"
            f"\t</Item>"
        )
    style_body = (
        f"{XML_HEADER}"
        f'<Style xmlns="http://v8.1c.ru/8.3/xcf/extrnprops" '
        f'xmlns:style="http://v8.1c.ru/8.1/data/ui/style" '
        f'xmlns:sys="http://v8.1c.ru/8.1/data/ui/fonts/system" '
        f'xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" '
        f'xmlns:web="http://v8.1c.ru/8.1/data/ui/colors/web" '
        f'xmlns:win="http://v8.1c.ru/8.1/data/ui/colors/windows" '
        f'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
        f'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.20">\n'
        + "\n".join(items_blocks)
        + "\n</Style>"
    )
    with open(os.path.join(ext_dir, "Style.xml"), "w", encoding="utf-8") as f:
        f.write(style_body)

    register_in_configuration_xml(xml_dir, "Style", name)
    if set_as_default:
        cfg_path = os.path.join(xml_dir, "Configuration.xml")
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg_txt = f.read()
            cfg_txt = re.sub(
                r"<DefaultStyle>.*?</DefaultStyle>|<DefaultStyle/>",
                f"<DefaultStyle>Style.{name}</DefaultStyle>",
                cfg_txt,
            )
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write(cfg_txt)
    return meta_path


def add_common_picture(
    xml_dir: str,
    name: str,
    synonym: Optional[str] = None,
    image_path: Optional[str] = None,
    load_transparent: bool = False,
) -> str:
    """
    Создает ОбщуюКартинку (CommonPicture) в строгом формате выгрузки 1С 8.3.27:
      1) CommonPictures/<Name>.xml (метаданные с AvailabilityForChoice / AvailabilityForAppearance)
      2) CommonPictures/<Name>/Ext/Picture.xml (дескриптор <ExtPicture><Picture><xr:Abs>Picture.<ext></xr:Abs>...)
      3) CommonPictures/<Name>/Ext/Picture/Picture.<ext> (сам бинарный файл изображения в подпапке Picture!)
    Благодаря этому БиблиотекаКартинок.<Имя> корректно отображается на формах и возвращает двоичные данные!
    """
    pic_dir = os.path.join(xml_dir, "CommonPictures")
    os.makedirs(pic_dir, exist_ok=True)
    syn = synonym if synonym is not None else name
    xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<CommonPicture uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<AvailabilityForChoice>true</AvailabilityForChoice>\n"
        f"\t\t\t<AvailabilityForAppearance>true</AvailabilityForAppearance>\n"
        f"\t\t</Properties>\n"
        f"\t</CommonPicture>\n"
        f"</MetaDataObject>"
    )
    out_path = os.path.join(pic_dir, f"{name}.xml")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(xml)
    if image_path and os.path.exists(image_path):
        ext = (os.path.splitext(image_path)[1] or ".png").lower()
        ext_dir = os.path.join(pic_dir, name, "Ext")
        pic_bin_dir = os.path.join(ext_dir, "Picture")
        os.makedirs(pic_bin_dir, exist_ok=True)
        # Удаляем старый ошибочный файл CommonPictures/<Name>/Ext/Picture.<ext> (если лежал не в подпапке Picture)
        for fn in os.listdir(ext_dir):
            full_fn = os.path.join(ext_dir, fn)
            if os.path.isfile(full_fn) and fn.lower().startswith("picture.") and fn.lower() != "picture.xml":
                try:
                    os.remove(full_fn)
                except OSError:
                    pass
        pic_filename = f"Picture{ext}"
        shutil.copy2(image_path, os.path.join(pic_bin_dir, pic_filename))
        ext_pic_xml = (
            f"{XML_HEADER}"
            f'<ExtPicture xmlns="http://v8.1c.ru/8.3/xcf/extrnprops" '
            f'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
            f'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
            f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.20">\n'
            f"\t<Picture>\n"
            f"\t\t<xr:Abs>{pic_filename}</xr:Abs>\n"
            f"\t\t<xr:LoadTransparent>{str(load_transparent).lower()}</xr:LoadTransparent>\n"
            f"\t</Picture>\n"
            f"</ExtPicture>"
        )
        with open(os.path.join(ext_dir, "Picture.xml"), "w", encoding="utf-8") as f:
            f.write(ext_pic_xml)
    register_in_configuration_xml(xml_dir, "CommonPicture", name)
    return out_path


def add_attribute_to_existing(
    xml_dir: str,
    owner_type: str,  # "Catalog" или "Document"
    owner_name: str,
    name: str,
    type_spec: Any = "String(50)",
    synonym: Optional[str] = None,
) -> str:
    """
    Добавляет реквизит (<Attribute>) в уже существующий Справочник или Документ (например, при нормализации до 3НФ),
    сохраняя канонический порядок тегов в <ChildObjects> (перед <TabularSection> и <Form>).
    Если реквизит с таким именем уже существует в объекте, повторно не дублирует его.
    """
    folder_map = {"Catalog": "Catalogs", "Document": "Documents"}
    folder = folder_map.get(owner_type, f"{owner_type}s")
    obj_xml_path = os.path.join(xml_dir, folder, f"{owner_name}.xml")
    if not os.path.exists(obj_xml_path):
        raise FileNotFoundError(f"Файл объекта не найден: {obj_xml_path}")

    with open(obj_xml_path, "r", encoding="utf-8") as f:
        txt = f.read()

    if f"<Name>{name}</Name>" in txt:
        return obj_xml_path

    attr_xml = build_attribute_xml(
        name=name,
        type_spec=type_spec,
        synonym=synonym,
        for_tabular=False,
        for_catalog=(owner_type == "Catalog"),
        indent="\t\t\t",
    )

    if "<ChildObjects/>" in txt:
        txt = txt.replace("<ChildObjects/>", f"<ChildObjects>\n{attr_xml}\n\t\t</ChildObjects>", 1)
    elif "<ChildObjects>" in txt:
        # Вставляем перед первым <TabularSection или <Form, либо перед закрывающим </ChildObjects> корня
        m_ts = re.search(r"\n\t\t\t<(TabularSection|Form)\b", txt)
        if m_ts:
            pos = m_ts.start()
            txt = txt[:pos] + "\n" + attr_xml + txt[pos:]
        else:
            last_idx = txt.rfind("</ChildObjects>")
            if last_idx != -1:
                txt = txt[:last_idx] + attr_xml + "\n\t\t" + txt[last_idx:]

    dump_info = os.path.join(xml_dir, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        try:
            os.remove(dump_info)
        except OSError:
            pass

    with open(obj_xml_path, "w", encoding="utf-8") as f:
        f.write(txt)
    return obj_xml_path


add_attribute_to_object = add_attribute_to_existing


def attach_form_to_object(
    xml_dir: str,
    owner_type: str,  # "Catalog", "Document", "DataProcessor", "Report"
    owner_name: str,
    form_name: str,
    default_tag: Optional[str] = None,
) -> str:
    """
    Регистрирует управляемую форму (<Form>form_name</Form>) в существующем объекте метаданных
    (Справочнике, Документе, Обработке или Отчете) и прописывает её в качестве основной формы
    (<DefaultForm>, <DefaultListForm> или <DefaultObjectForm>).
    """
    folder_map = {
        "Catalog": "Catalogs",
        "Document": "Documents",
        "DataProcessor": "DataProcessors",
        "Report": "Reports",
    }
    folder = folder_map.get(owner_type, f"{owner_type}s")
    obj_xml_path = os.path.join(xml_dir, folder, f"{owner_name}.xml")
    if not os.path.exists(obj_xml_path):
        raise FileNotFoundError(f"Файл объекта не найден: {obj_xml_path}")

    if not default_tag:
        if owner_type in ("DataProcessor", "Report"):
            default_tag = "DefaultForm"
        elif "Списка" in form_name or "List" in form_name:
            default_tag = "DefaultListForm"
        else:
            default_tag = "DefaultObjectForm"

    _register_form_in_object_xml(obj_xml_path, owner_type, owner_name, form_name, default_tag)
    dump_info = os.path.join(xml_dir, "ConfigDumpInfo.xml")
    if os.path.exists(dump_info):
        try:
            os.remove(dump_info)
        except OSError:
            pass
    return obj_xml_path


add_form_to_object = attach_form_to_object


def _register_form_in_object_xml(
    obj_xml_path: str,
    md_prefix: str,
    obj_name: str,
    form_name: str,
    default_tag: str = "DefaultListForm",
) -> None:
    """Регистрирует <Form>form_name</Form> в <ChildObjects> объекта и прописывает <Default...Form>."""
    if not os.path.exists(obj_xml_path):
        return
    with open(obj_xml_path, "r", encoding="utf-8") as f:
        txt = f.read()

    full_form_ref = f"{md_prefix}.{obj_name}.Form.{form_name}"
    txt = re.sub(
        rf"<{default_tag}>.*?</{default_tag}>|<{default_tag}/>",
        f"<{default_tag}>{full_form_ref}</{default_tag}>",
        txt,
    )

    form_tag = f"<Form>{form_name}</Form>"
    if form_tag not in txt:
        if "<ChildObjects/>" in txt:
            txt = txt.replace("<ChildObjects/>", f"<ChildObjects>\n\t\t\t{form_tag}\n\t\t</ChildObjects>")
        elif "</ChildObjects>" in txt:
            # Заменяем только последнее закрытие </ChildObjects>, принадлежащее корню объекта,
            # чтобы случайно не вставить <Form> внутрь <TabularSection><ChildObjects>
            last_idx = txt.rfind("</ChildObjects>")
            txt = txt[:last_idx] + f"\t{form_tag}\n\t\t" + txt[last_idx:]

    with open(obj_xml_path, "w", encoding="utf-8") as f:
        f.write(txt)


def add_managed_list_form(
    xml_dir: str,
    owner_type: str,  # "Catalog" или "Document"
    owner_name: str,
    form_name: str = "ФормаСписка",
    columns: Optional[List[Dict[str, str]]] = None,
    bsl_code: str = "",
    synonym: Optional[str] = None,
    set_default: bool = True,
) -> str:
    """
    Создает управляемую форму списка (DynamicList) для Справочника или Документа, строго совместимую с XDTO.
    ВАЖНО: В Form.xml генерируется плоский список <LabelField> внутри <Table name="Список">.
    Любую карточную компоновку (ВидГруппыФормы.ГруппаКолонок, отключение Шапка/ГоризонтальныеЛинии,
    ПроизвольныйЗапрос Список.ТекстЗапроса, шрифты и отборы) выполняй программно в процедуре
    ПриСозданииНаСервере в bsl_code!
    """
    folder_map = {"Catalog": "Catalogs", "Document": "Documents"}
    folder = folder_map.get(owner_type, f"{owner_type}s")
    forms_dir = os.path.join(xml_dir, folder, owner_name, "Forms")
    ext_form_dir = os.path.join(forms_dir, form_name, "Ext", "Form")
    os.makedirs(ext_form_dir, exist_ok=True)
    syn = synonym if synonym is not None else form_name

    meta_xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Form uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{form_name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<FormType>Managed</FormType>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<UsePurposes>\n"
        f'\t\t\t\t<v8:Value xsi:type="app:ApplicationUsePurpose">PlatformApplication</v8:Value>\n'
        f'\t\t\t\t<v8:Value xsi:type="app:ApplicationUsePurpose">MobilePlatformApplication</v8:Value>\n'
        f"\t\t\t</UsePurposes>\n"
        f"\t\t</Properties>\n"
        f"\t</Form>\n"
        f"</MetaDataObject>"
    )
    meta_path = os.path.join(forms_dir, f"{form_name}.xml")
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(meta_xml)

    cols = columns or [
        {"name": "Наименование", "data_path": "Список.Description"},
        {"name": "Код", "data_path": "Список.Code"},
    ]
    col_xml_blocks = []
    next_id = 16
    for c in cols:
        c_name = c["name"]
        c_path = c["data_path"]
        cid = next_id
        col_xml_blocks.append(
            f'\t\t\t\t<LabelField name="{c_name}" id="{cid}">\n'
            f"\t\t\t\t\t<DataPath>{c_path}</DataPath>\n"
            f'\t\t\t\t\t<ContextMenu name="{c_name}КонтекстноеМеню" id="{cid + 1}"/>\n'
            f'\t\t\t\t\t<ExtendedTooltip name="{c_name}РасширеннаяПодсказка" id="{cid + 2}"/>\n'
            f"\t\t\t\t</LabelField>"
        )
        next_id += 3

    events_block = ""
    if "ПриСозданииНаСервере" in bsl_code:
        events_block = (
            "\t<Events>\n"
            '\t\t<Event name="OnCreateAtServer">ПриСозданииНаСервере</Event>\n'
            "\t</Events>\n"
        )

    form_xml = (
        f"{XML_HEADER}"
        f'<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" '
        f'xmlns:app="http://v8.1c.ru/8.2/managed-application/core" '
        f'xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" '
        f'xmlns:dcscor="http://v8.1c.ru/8.1/data-composition-system/core" '
        f'xmlns:dcsset="http://v8.1c.ru/8.1/data-composition-system/settings" '
        f'xmlns:ent="http://v8.1c.ru/8.1/data/enterprise" '
        f'xmlns:lf="http://v8.1c.ru/8.2/managed-application/logform" '
        f'xmlns:style="http://v8.1c.ru/8.1/data/ui/style" '
        f'xmlns:sys="http://v8.1c.ru/8.1/data/ui/fonts/system" '
        f'xmlns:v8="http://v8.1c.ru/8.1/data/core" '
        f'xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" '
        f'xmlns:web="http://v8.1c.ru/8.1/data/ui/colors/web" '
        f'xmlns:win="http://v8.1c.ru/8.1/data/ui/colors/windows" '
        f'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
        f'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.20">\n'
        f"\t<AutoCommandBar name=\"ФормаКоманднаяПанель\" id=\"-1\"/>\n"
        f"{events_block}"
        f"\t<ChildItems>\n"
        f'\t\t<Table name="Список" id="1">\n'
        f"\t\t\t<Representation>List</Representation>\n"
        f"\t\t\t<CommandBarLocation>None</CommandBarLocation>\n"
        f"\t\t\t<UseAlternationRowColor>true</UseAlternationRowColor>\n"
        f"\t\t\t<InitialTreeView>ExpandTopLevel</InitialTreeView>\n"
        f"\t\t\t<EnableStartDrag>true</EnableStartDrag>\n"
        f"\t\t\t<DataPath>Список</DataPath>\n"
        f'\t\t\t<AutoRefresh>false</AutoRefresh>\n'
        f'\t\t\t<AutoRefreshPeriod>60</AutoRefreshPeriod>\n'
        f'\t\t\t<Period>\n'
        f'\t\t\t\t<v8:variant xsi:type="v8:StandardPeriodVariant">Custom</v8:variant>\n'
        f'\t\t\t\t<v8:startDate>0001-01-01T00:00:00</v8:startDate>\n'
        f'\t\t\t\t<v8:endDate>0001-01-01T00:00:00</v8:endDate>\n'
        f'\t\t\t</Period>\n'
        f'\t\t\t<ChoiceFoldersAndItems>Items</ChoiceFoldersAndItems>\n'
        f'\t\t\t<RestoreCurrentRow>false</RestoreCurrentRow>\n'
        f'\t\t\t<TopLevelParent xsi:nil="true"/>\n'
        f'\t\t\t<ShowRoot>true</ShowRoot>\n'
        f'\t\t\t<AllowRootChoice>false</AllowRootChoice>\n'
        f'\t\t\t<UpdateOnDataChange>Auto</UpdateOnDataChange>\n'
        f'\t\t\t<AllowGettingCurrentRowURL>true</AllowGettingCurrentRowURL>\n'
        f'\t\t\t<ContextMenu name="СписокКонтекстноеМеню" id="2"/>\n'
        f'\t\t\t<AutoCommandBar name="СписокКоманднаяПанель" id="3">\n'
        f"\t\t\t\t<Autofill>false</Autofill>\n"
        f"\t\t\t</AutoCommandBar>\n"
        f'\t\t\t<ExtendedTooltip name="СписокРасширеннаяПодсказка" id="4"/>\n'
        f'\t\t\t<SearchStringAddition name="СписокСтрокаПоиска" id="5">\n'
        f'\t\t\t\t<AdditionSource>\n'
        f"\t\t\t\t\t<Item>Список</Item>\n"
        f"\t\t\t\t\t<Type>SearchStringRepresentation</Type>\n"
        f"\t\t\t\t</AdditionSource>\n"
        f'\t\t\t\t<ContextMenu name="СписокСтрокаПоискаКонтекстноеМеню" id="6"/>\n'
        f'\t\t\t\t<ExtendedTooltip name="СписокСтрокаПоискаРасширеннаяПодсказка" id="7"/>\n'
        f"\t\t\t</SearchStringAddition>\n"
        f'\t\t\t<ViewStatusAddition name="СписокСостояниеПросмотра" id="8">\n'
        f'\t\t\t\t<AdditionSource>\n'
        f"\t\t\t\t\t<Item>Список</Item>\n"
        f"\t\t\t\t\t<Type>ViewStatusRepresentation</Type>\n"
        f"\t\t\t\t</AdditionSource>\n"
        f'\t\t\t\t<ContextMenu name="СписокСостояниеПросмотраКонтекстноеМеню" id="9"/>\n'
        f'\t\t\t\t<ExtendedTooltip name="СписокСостояниеПросмотраРасширеннаяПодсказка" id="10"/>\n'
        f"\t\t\t</ViewStatusAddition>\n"
        f'\t\t\t<SearchControlAddition name="СписокУправлениеПоиском" id="11">\n'
        f'\t\t\t\t<AdditionSource>\n'
        f"\t\t\t\t\t<Item>Список</Item>\n"
        f"\t\t\t\t\t<Type>SearchControl</Type>\n"
        f"\t\t\t\t</AdditionSource>\n"
        f'\t\t\t\t<ContextMenu name="СписокУправлениеПоискомКонтекстноеМеню" id="12"/>\n'
        f'\t\t\t\t<ExtendedTooltip name="СписокУправлениеПоискомРасширеннаяПодсказка" id="13"/>\n'
        f"\t\t\t</SearchControlAddition>\n"
        f"\t\t\t<ChildItems>\n"
        + "\n".join(col_xml_blocks)
        + "\n\t\t\t</ChildItems>\n"
        f"\t\t</Table>\n"
        f"\t</ChildItems>\n"
        f"\t<Attributes>\n"
        f'\t\t<Attribute name="Список" id="1">\n'
        f"\t\t\t<Type>\n"
        f"\t\t\t\t<v8:Type>cfg:DynamicList</v8:Type>\n"
        f"\t\t\t</Type>\n"
        f"\t\t\t<MainAttribute>true</MainAttribute>\n"
        f'\t\t\t<Settings xsi:type="DynamicList">\n'
        f"\t\t\t\t<ManualQuery>false</ManualQuery>\n"
        f"\t\t\t\t<DynamicDataRead>true</DynamicDataRead>\n"
        f"\t\t\t\t<MainTable>{owner_type}.{owner_name}</MainTable>\n"
        f"\t\t\t\t<ListSettings>\n"
        f"\t\t\t\t\t<dcsset:filter>\n"
        f"\t\t\t\t\t\t<dcsset:viewMode>Normal</dcsset:viewMode>\n"
        f"\t\t\t\t\t\t<dcsset:userSettingID>dfcece9d-5077-440b-b6b3-45a5cb4538eb</dcsset:userSettingID>\n"
        f"\t\t\t\t\t</dcsset:filter>\n"
        f"\t\t\t\t\t<dcsset:order>\n"
        f"\t\t\t\t\t\t<dcsset:viewMode>Normal</dcsset:viewMode>\n"
        f"\t\t\t\t\t\t<dcsset:userSettingID>88619765-ccb3-46c6-ac52-38e9c992ebd4</dcsset:userSettingID>\n"
        f"\t\t\t\t\t</dcsset:order>\n"
        f"\t\t\t\t\t<dcsset:conditionalAppearance>\n"
        f"\t\t\t\t\t\t<dcsset:viewMode>Normal</dcsset:viewMode>\n"
        f"\t\t\t\t\t\t<dcsset:userSettingID>b75fecce-942b-4aed-abc9-e6a02e460fb3</dcsset:userSettingID>\n"
        f"\t\t\t\t\t</dcsset:conditionalAppearance>\n"
        f"\t\t\t\t</ListSettings>\n"
        f"\t\t\t</Settings>\n"
        f"\t\t</Attribute>\n"
        f"\t</Attributes>\n"
        f"</Form>"
    )
    with open(os.path.join(forms_dir, form_name, "Ext", "Form.xml"), "w", encoding="utf-8") as f:
        f.write(form_xml)
    with open(os.path.join(ext_form_dir, "Module.bsl"), "w", encoding="utf-8-sig") as f:
        f.write(bsl_code)

    obj_xml_path = os.path.join(xml_dir, folder, f"{owner_name}.xml")
    if set_default:
        _register_form_in_object_xml(obj_xml_path, owner_type, owner_name, form_name, "DefaultListForm")
    return meta_path




# ==============================================================================
# УНИВЕРСАЛЬНЫЙ КОНСТРУКТОР УПРАВЛЯЕМЫХ ФОРМ 1С 8.3 (Form.xml + Module.bsl)
# ==============================================================================

class _FormIdCounter:
    def __init__(self, start: int = 1) -> None:
        self._val = start

    def next(self) -> int:
        v = self._val
        self._val += 1
        return v


def _form_title_xml(text: Optional[str], indent: str, strip_colon: bool = False) -> str:
    if not text:
        return ""
    clean = str(text).strip()
    if strip_colon and clean.endswith(":") and not clean.endswith("::"):
        clean = clean[:-1].strip()
    if not clean:
        return ""
    return (
        f"{indent}<Title>\n"
        f"{indent}\t<v8:item>\n"
        f"{indent}\t\t<v8:lang>ru</v8:lang>\n"
        f"{indent}\t\t<v8:content>{esc_xml(clean)}</v8:content>\n"
        f"{indent}\t</v8:item>\n"
        f"{indent}</Title>\n"
    )


def _form_events_xml(events: Optional[Dict[str, str]], indent: str) -> str:
    if not events:
        return ""
    lines = [f'{indent}\t<Event name="{esc_xml(ev)}">{esc_xml(handler)}</Event>' for ev, handler in events.items() if handler]
    if not lines:
        return ""
    return f"{indent}<Events>\n" + "\n".join(lines) + f"\n{indent}</Events>\n"


def _render_form_element(item: Dict[str, Any], id_gen: _FormIdCounter, indent: str = "\t\t") -> str:
    """
    Рекурсивно строит XDTO-валидный XML элемента управляемой формы со сквозной нумерацией id.
    Поддерживаемые kind/type:
      - UsualGroup / Group
      - Pages / Page
      - CommandBar
      - InputField / LabelField / CheckBoxField / PictureField / SpreadsheetDocumentField
      - LabelDecoration
      - Button
      - Table (как для ValueTable, так и для TabularSection Объект.<ТЧ>)
    """
    raw_kind = str(item.get("kind") or item.get("type") or "InputField").strip()
    kind_map = {
        "group": "UsualGroup",
        "usualgroup": "UsualGroup",
        "pages": "Pages",
        "page": "Page",
        "commandbar": "CommandBar",
        "input": "InputField",
        "inputfield": "InputField",
        "label": "LabelField",
        "labelfield": "LabelField",
        "decoration": "LabelDecoration",
        "labeldecoration": "LabelDecoration",
        "checkbox": "CheckBoxField",
        "checkboxfield": "CheckBoxField",
        "picture": "PictureField",
        "picturefield": "PictureField",
        "spreadsheet": "SpreadsheetDocumentField",
        "spreadsheetdocumentfield": "SpreadsheetDocumentField",
        "button": "Button",
        "table": "Table",
    }
    kind = kind_map.get(raw_kind.lower(), raw_kind)
    name = item["name"]
    eid = id_gen.next()

    if kind == "UsualGroup":
        grp_dir = item.get("group", "Vertical")
        repr_val = item.get("representation", "None")
        show_title = item.get("show_title", bool(item.get("title")))
        title_block = _form_title_xml(item.get("title"), indent + "\t")
        vis_line = f"{indent}\t<Visible>{str(bool(item['visible'])).lower()}</Visible>\n" if "visible" in item else ""
        tt_id = id_gen.next()
        children = item.get("children") or item.get("items") or []
        child_xml = (
            f"{indent}\t<ChildItems>\n"
            + "\n".join(_render_form_element(ch, id_gen, indent + "\t\t") for ch in children)
            + f"\n{indent}\t</ChildItems>\n"
            if children
            else f"{indent}\t<ChildItems/>\n"
        )
        return (
            f'{indent}<UsualGroup name="{esc_xml(name)}" id="{eid}">\n'
            f"{title_block}"
            f"{vis_line}"
            f"{indent}\t<Group>{grp_dir}</Group>\n"
            f"{indent}\t<Representation>{repr_val}</Representation>\n"
            f"{indent}\t<ShowTitle>{str(bool(show_title)).lower()}</ShowTitle>\n"
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{child_xml}"
            f"{indent}</UsualGroup>"
        )

    if kind == "Pages":
        pages_repr = item.get("pages_representation", "None")
        tt_id = id_gen.next()
        pages = item.get("pages") or item.get("children") or []
        child_xml = (
            f"{indent}\t<ChildItems>\n"
            + "\n".join(_render_form_element({**p, "kind": "Page"}, id_gen, indent + "\t\t") for p in pages)
            + f"\n{indent}\t</ChildItems>\n"
            if pages
            else f"{indent}\t<ChildItems/>\n"
        )
        return (
            f'{indent}<Pages name="{esc_xml(name)}" id="{eid}">\n'
            f"{indent}\t<PagesRepresentation>{pages_repr}</PagesRepresentation>\n"
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{child_xml}"
            f"{indent}</Pages>"
        )

    if kind == "Page":
        title_block = _form_title_xml(item.get("title", name), indent + "\t")
        vis_line = f"{indent}\t<Visible>{str(bool(item['visible'])).lower()}</Visible>\n" if "visible" in item else ""
        tt_id = id_gen.next()
        children = item.get("children") or item.get("items") or []
        child_xml = (
            f"{indent}\t<ChildItems>\n"
            + "\n".join(_render_form_element(ch, id_gen, indent + "\t\t") for ch in children)
            + f"\n{indent}\t</ChildItems>\n"
            if children
            else f"{indent}\t<ChildItems/>\n"
        )
        return (
            f'{indent}<Page name="{esc_xml(name)}" id="{eid}">\n'
            f"{title_block}"
            f"{vis_line}"
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{child_xml}"
            f"{indent}</Page>"
        )

    if kind == "CommandBar":
        tt_id = id_gen.next()
        children = item.get("children") or item.get("items") or []
        child_xml = (
            f"{indent}\t<ChildItems>\n"
            + "\n".join(
                _render_form_element({** {"button_type": "CommandBarButton"}, **ch}, id_gen, indent + "\t\t")
                for ch in children
            )
            + f"\n{indent}\t</ChildItems>\n"
            if children
            else f"{indent}\t<ChildItems/>\n"
        )
        return (
            f'{indent}<CommandBar name="{esc_xml(name)}" id="{eid}">\n'
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{child_xml}"
            f"{indent}</CommandBar>"
        )

    if kind == "Button":
        btn_type = item.get("button_type", "UsualButton")
        cmd_raw = item.get("command") or item.get("command_name") or name
        cmd_ref = cmd_raw if "." in cmd_raw else f"Form.Command.{cmd_raw}"
        def_btn = f"{indent}\t<DefaultButton>true</DefaultButton>\n" if item.get("default_button") else ""
        vis_line = f"{indent}\t<Visible>{str(bool(item['visible'])).lower()}</Visible>\n" if "visible" in item else ""
        title_block = _form_title_xml(item.get("title"), indent + "\t")
        tt_id = id_gen.next()
        return (
            f'{indent}<Button name="{esc_xml(name)}" id="{eid}">\n'
            f"{indent}\t<Type>{btn_type}</Type>\n"
            f"{vis_line}"
            f"{def_btn}"
            f"{indent}\t<CommandName>{esc_xml(cmd_ref)}</CommandName>\n"
            f"{title_block}"
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{indent}</Button>"
        )

    if kind == "LabelDecoration":
        font_line = ""
        if item.get("font_height") or item.get("bold"):
            fh = int(item.get("font_height", 12))
            fb = str(bool(item.get("bold", False))).lower()
            font_line = f'{indent}\t<Font ref="sys:DefaultGUIFont" height="{fh}" bold="{fb}" kind="WindowsFont"/>\n'
        title_block = _form_title_xml(item.get("title", name), indent + "\t")
        cm_id = id_gen.next()
        tt_id = id_gen.next()
        ev_block = _form_events_xml(item.get("events"), indent + "\t")
        return (
            f'{indent}<LabelDecoration name="{esc_xml(name)}" id="{eid}">\n'
            f"{font_line}"
            f"{title_block}"
            f'{indent}\t<ContextMenu name="{esc_xml(name)}КонтекстноеМеню" id="{cm_id}"/>\n'
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{ev_block}"
            f"{indent}</LabelDecoration>"
        )

    if kind == "PictureField":
        data_path = item["data_path"]
        t_loc = item.get("title_location", "None")
        title_block = _form_title_xml(item.get("title"), indent + "\t", strip_colon=not item.get("keep_colon", False))
        w_line = f"{indent}\t<Width>{int(item['width'])}</Width>\n" if "width" in item else ""
        h_line = f"{indent}\t<Height>{int(item['height'])}</Height>\n" if "height" in item else ""
        psize = item.get("picture_size", "Proportionally")
        cm_id = id_gen.next()
        tt_id = id_gen.next()
        ev_block = _form_events_xml(item.get("events"), indent + "\t")
        return (
            f'{indent}<PictureField name="{esc_xml(name)}" id="{eid}">\n'
            f"{indent}\t<DataPath>{esc_xml(data_path)}</DataPath>\n"
            f"{title_block}"
            f"{indent}\t<TitleLocation>{t_loc}</TitleLocation>\n"
            f"{w_line}{h_line}"
            f"{indent}\t<PictureSize>{psize}</PictureSize>\n"
            f'{indent}\t<ContextMenu name="{esc_xml(name)}КонтекстноеМеню" id="{cm_id}"/>\n'
            f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
            f"{ev_block}"
            f"{indent}</PictureField>"
        )

    if kind == "Table":
        data_path = item["data_path"]
        is_tabular_section = data_path.startswith("Объект.")
        ev_block = _form_events_xml(item.get("events"), indent + "\t")
        cm_id = id_gen.next()
        acb_id = id_gen.next()
        tt_id = id_gen.next()

        cols = item.get("columns") or item.get("children") or []
        col_blocks = []
        for col in cols:
            col_copy = dict(col)
            if "kind" not in col_copy and "type" not in col_copy:
                col_copy["kind"] = "InputField" if is_tabular_section else "LabelField"
            if "." not in col_copy.get("data_path", ""):
                col_copy["data_path"] = f"{data_path}.{col_copy.get('data_path') or col_copy['name']}"
            col_blocks.append(_render_form_element(col_copy, id_gen, indent + "\t\t"))

        child_xml = (
            f"{indent}\t<ChildItems>\n" + "\n".join(col_blocks) + f"\n{indent}\t</ChildItems>\n"
            if col_blocks
            else f"{indent}\t<ChildItems/>\n"
        )

        if is_tabular_section and not item.get("read_only", False):
            ro_line = f"{indent}\t<ReadOnly>true</ReadOnly>\n" if item.get("read_only") else ""
            cmd_loc = f"{indent}\t<CommandBarLocation>{item['command_bar_location']}</CommandBarLocation>\n" if "command_bar_location" in item else ""
            return (
                f'{indent}<Table name="{esc_xml(name)}" id="{eid}">\n'
                f"{ro_line}"
                f"{cmd_loc}"
                f"{indent}\t<AutoInsertNewRow>true</AutoInsertNewRow>\n"
                f"{indent}\t<EnableStartDrag>true</EnableStartDrag>\n"
                f"{indent}\t<EnableDrag>true</EnableDrag>\n"
                f"{indent}\t<DataPath>{esc_xml(data_path)}</DataPath>\n"
                f"{ev_block}"
                f'{indent}\t<ContextMenu name="{esc_xml(name)}КонтекстноеМеню" id="{cm_id}"/>\n'
                f'{indent}\t<AutoCommandBar name="{esc_xml(name)}КоманднаяПанель" id="{acb_id}"/>\n'
                f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
                f"{child_xml}"
                f"{indent}</Table>"
            )
        else:
            ro_val = str(bool(item.get("read_only", True))).lower()
            cbar_loc = item.get("command_bar_location", "None")
            autofill_bar = str(bool(item.get("autofill_command_bar", cbar_loc != "None"))).lower()
            return (
                f'{indent}<Table name="{esc_xml(name)}" id="{eid}">\n'
                f"{indent}\t<Representation>List</Representation>\n"
                f"{indent}\t<ReadOnly>{ro_val}</ReadOnly>\n"
                f"{indent}\t<CommandBarLocation>{cbar_loc}</CommandBarLocation>\n"
                f"{indent}\t<UseAlternationRowColor>true</UseAlternationRowColor>\n"
                f"{indent}\t<DataPath>{esc_xml(data_path)}</DataPath>\n"
                f"{ev_block}"
                f'{indent}\t<ContextMenu name="{esc_xml(name)}КонтекстноеМеню" id="{cm_id}"/>\n'
                f'{indent}\t<AutoCommandBar name="{esc_xml(name)}КоманднаяПанель" id="{acb_id}"><Autofill>{autofill_bar}</Autofill></AutoCommandBar>\n'
                f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
                f"{child_xml}"
                f"{indent}</Table>"
            )

    # Поля ввода / надписи / флажки / табличный документ (InputField, LabelField, CheckBoxField, SpreadsheetDocumentField)
    data_path = item["data_path"]
    t_loc = item.get("title_location")
    strip_colon = not item.get("keep_colon", False) and (t_loc in (None, "Left", "Auto"))
    title_block = _form_title_xml(item.get("title"), indent + "\t", strip_colon=strip_colon)
    ro_line = f"{indent}\t<ReadOnly>{str(bool(item['read_only'])).lower()}</ReadOnly>\n" if "read_only" in item else ""
    vis_line = f"{indent}\t<Visible>{str(bool(item['visible'])).lower()}</Visible>\n" if "visible" in item else ""
    tloc_line = f"{indent}\t<TitleLocation>{t_loc}</TitleLocation>\n" if t_loc else ""
    w_line = f"{indent}\t<Width>{int(item['width'])}</Width>\n" if "width" in item else ""
    h_line = f"{indent}\t<Height>{int(item['height'])}</Height>\n" if "height" in item else ""
    extra_lines = ""
    if kind == "InputField":
        if item.get("password_mode"):
            extra_lines += f"{indent}\t<PasswordMode>true</PasswordMode>\n"
        if item.get("multi_line"):
            extra_lines += f"{indent}\t<MultiLine>true</MultiLine>\n"
        if item.get("list_choice_mode"):
            extra_lines += f"{indent}\t<ListChoiceMode>true</ListChoiceMode>\n"
        if item.get("clear_button"):
            extra_lines += f"{indent}\t<ClearButton>true</ClearButton>\n"
    elif kind == "CheckBoxField":
        extra_lines += f"{indent}\t<CheckBoxType>Auto</CheckBoxType>\n"

    cm_id = id_gen.next()
    tt_id = id_gen.next()
    ev_block = _form_events_xml(item.get("events"), indent + "\t")
    return (
        f'{indent}<{kind} name="{esc_xml(name)}" id="{eid}">\n'
        f"{indent}\t<DataPath>{esc_xml(data_path)}</DataPath>\n"
        f"{vis_line}{ro_line}"
        f"{title_block}"
        f"{tloc_line}{w_line}{h_line}{extra_lines}"
        f'{indent}\t<ContextMenu name="{esc_xml(name)}КонтекстноеМеню" id="{cm_id}"/>\n'
        f'{indent}\t<ExtendedTooltip name="{esc_xml(name)}РасширеннаяПодсказка" id="{tt_id}"/>\n'
        f"{ev_block}"
        f"{indent}</{kind}>"
    )


def add_managed_form(
    xml_dir: str,
    owner_type: str,  # "DataProcessor", "Document", "Catalog", "Report"
    owner_name: str,
    form_name: str = "Форма",
    elements: Optional[List[Dict[str, Any]]] = None,
    attributes: Optional[List[Dict[str, Any]]] = None,
    commands: Optional[List[Dict[str, Any]]] = None,
    events: Optional[Dict[str, str]] = None,
    bsl_code: str = "",
    synonym: Optional[str] = None,
    window_opening_mode: Optional[str] = None,
    autofill_command_bar: Optional[bool] = None,
    main_attribute_name: str = "Объект",
    set_default: bool = True,
    default_tag: Optional[str] = None,
) -> str:
    """
    Универсальный генератор управляемой формы (Forms/<FormName>.xml + Ext/Form.xml + Ext/Form/Module.bsl)
    для Обработок (РабочееМесто, Аналитика, Импорт), Документов, Справочников и Отчетов.
    Поддерживает вложенные Pages/Page, UsualGroup, Table (ValueTable и TabularSection),
    InputField, LabelField, LabelDecoration, PictureField, CheckBoxField, Button, CommandBar,
    автоматическую нумерацию id, регистрацию команд и событий.
    """
    folder_map = {
        "Catalog": "Catalogs",
        "Document": "Documents",
        "DataProcessor": "DataProcessors",
        "Report": "Reports",
    }
    object_type_map = {
        "Catalog": f"cfg:CatalogObject.{owner_name}",
        "Document": f"cfg:DocumentObject.{owner_name}",
        "DataProcessor": f"cfg:DataProcessorObject.{owner_name}",
        "Report": f"cfg:ReportObject.{owner_name}",
    }
    folder = folder_map.get(owner_type, f"{owner_type}s")
    forms_dir = os.path.join(xml_dir, folder, owner_name, "Forms")
    ext_dir = os.path.join(forms_dir, form_name, "Ext")
    ext_form_dir = os.path.join(ext_dir, "Form")
    os.makedirs(ext_form_dir, exist_ok=True)
    syn = synonym if synonym is not None else form_name

    # ВАЖНО: В метаданных Form НЕ должно быть <ExtendedPresentation/> (вызывает предупреждение в 8.3.27)
    meta_xml = (
        f"{XML_HEADER}"
        f"<MetaDataObject {MD_NAMESPACES}>\n"
        f'\t<Form uuid="{new_uuid()}">\n'
        f"\t\t<Properties>\n"
        f"\t\t\t<Name>{form_name}</Name>\n"
        f"{synonym_block(syn, chr(9)*3)}\n"
        f"\t\t\t<Comment/>\n"
        f"\t\t\t<FormType>Managed</FormType>\n"
        f"\t\t\t<IncludeHelpInContents>false</IncludeHelpInContents>\n"
        f"\t\t\t<UsePurposes>\n"
        f'\t\t\t\t<v8:Value xsi:type="app:ApplicationUsePurpose">PlatformApplication</v8:Value>\n'
        f'\t\t\t\t<v8:Value xsi:type="app:ApplicationUsePurpose">MobilePlatformApplication</v8:Value>\n'
        f"\t\t\t</UsePurposes>\n"
        f"\t\t</Properties>\n"
        f"\t</Form>\n"
        f"</MetaDataObject>"
    )
    meta_path = os.path.join(forms_dir, f"{form_name}.xml")
    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(meta_xml)

    # Автоопределение стандартных событий формы по тексту Module.bsl (если events явно не передан)
    form_events: Dict[str, str] = dict(events or {})
    auto_event_map = [
        ("OnCreateAtServer", "ПриСозданииНаСервере"),
        ("OnReadAtServer", "ПриЧтенииНаСервере"),
        ("BeforeWriteAtServer", "ПередЗаписьюНаСервере"),
        ("AfterWriteAtServer", "ПослеЗаписиНаСервере"),
        ("OnOpen", "ПриОткрытии"),
    ]
    for ev_key, proc_name in auto_event_map:
        if ev_key not in form_events and re.search(rf"\bПроцедура\s+{proc_name}\s*\(", bsl_code):
            form_events[ev_key] = proc_name

    if autofill_command_bar is None:
        autofill_command_bar = owner_type in ("Document", "Catalog")

    cmd_bar_xml = (
        '\t<AutoCommandBar name="ФормаКоманднаяПанель" id="-1"/>\n'
        if autofill_command_bar
        else '\t<AutoCommandBar name="ФормаКоманднаяПанель" id="-1">\n\t\t<Autofill>false</Autofill>\n\t</AutoCommandBar>\n'
    )
    win_mode_xml = f"\t<WindowOpeningMode>{window_opening_mode}</WindowOpeningMode>\n" if window_opening_mode else ""
    events_xml = _form_events_xml(form_events, "\t")

    id_gen = _FormIdCounter(start=1)
    rendered_items = [_render_form_element(el, id_gen, "\t\t") for el in (elements or [])]
    child_items_xml = (
        "\t<ChildItems>\n" + "\n".join(rendered_items) + "\n\t</ChildItems>\n"
        if rendered_items
        else "\t<ChildItems/>\n"
    )

    # Основной реквизит формы (Объект) + дополнительные реквизиты (включая ValueTable с колонками)
    saved_data_xml = "\t\t\t<SavedData>true</SavedData>\n" if owner_type in ("Document", "Catalog") else ""
    main_obj_type = object_type_map.get(owner_type, f"cfg:{owner_type}Object.{owner_name}")
    attr_blocks = [
        f'\t\t<Attribute name="{esc_xml(main_attribute_name)}" id="1">\n'
        f"\t\t\t<Type>\n"
        f"\t\t\t\t<v8:Type>{main_obj_type}</v8:Type>\n"
        f"\t\t\t</Type>\n"
        f"\t\t\t<MainAttribute>true</MainAttribute>\n"
        f"{saved_data_xml}"
        f"\t\t</Attribute>"
    ]
    attr_id = 2
    for attr in attributes or []:
        a_name = attr["name"]
        a_type = attr.get("type", "String(100)")
        a_cols = attr.get("columns")
        if str(a_type).lower() in ("valuetable", "v8:valuetable", "таблицазначений") or a_cols:
            col_xmls = []
            col_id = 1
            for col in a_cols or []:
                c_type_xml = format_type_xml(col.get("type", "String(100)"), "\t\t\t\t\t")
                c_title = _form_title_xml(col.get("title"), "\t\t\t\t\t")
                col_xmls.append(
                    f'\t\t\t\t<Column name="{esc_xml(col["name"])}" id="{col_id}">\n'
                    f"{c_title}"
                    f"{c_type_xml}\n"
                    f"\t\t\t\t</Column>"
                )
                col_id += 1
            cols_section = (
                "\t\t\t<Columns>\n" + "\n".join(col_xmls) + "\n\t\t\t</Columns>\n"
                if col_xmls
                else "\t\t\t<Columns/>\n"
            )
            attr_blocks.append(
                f'\t\t<Attribute name="{esc_xml(a_name)}" id="{attr_id}">\n'
                f"\t\t\t<Type>\n"
                f"\t\t\t\t<v8:Type>v8:ValueTable</v8:Type>\n"
                f"\t\t\t</Type>\n"
                f"{cols_section}"
                f"\t\t</Attribute>"
            )
        else:
            t_block = format_type_xml(a_type, "\t\t\t")
            a_title = _form_title_xml(attr.get("title"), "\t\t\t")
            attr_blocks.append(
                f'\t\t<Attribute name="{esc_xml(a_name)}" id="{attr_id}">\n'
                f"{a_title}"
                f"{t_block}\n"
                f"\t\t</Attribute>"
            )
        attr_id += 1

    attributes_xml = "\t<Attributes>\n" + "\n".join(attr_blocks) + "\n\t</Attributes>\n"

    # Секция <Commands>
    cmd_blocks = []
    cmd_id = 1
    for cmd in commands or []:
        if isinstance(cmd, str):
            c_name, c_action, c_title = cmd, cmd, None
        else:
            c_name = cmd["name"]
            c_action = cmd.get("action", c_name)
            c_title = cmd.get("title")
        c_title_xml = _form_title_xml(c_title, "\t\t\t")
        cmd_blocks.append(
            f'\t\t<Command name="{esc_xml(c_name)}" id="{cmd_id}">\n'
            f"{c_title_xml}"
            f"\t\t\t<Action>{esc_xml(c_action)}</Action>\n"
            f"\t\t</Command>"
        )
        cmd_id += 1
    commands_xml = "\t<Commands>\n" + "\n".join(cmd_blocks) + "\n\t</Commands>\n" if cmd_blocks else ""

    form_xml = (
        f"{XML_HEADER}"
        f'<Form xmlns="http://v8.1c.ru/8.3/xcf/logform" '
        f'xmlns:app="http://v8.1c.ru/8.2/managed-application/core" '
        f'xmlns:cfg="http://v8.1c.ru/8.1/data/enterprise/current-config" '
        f'xmlns:dcscor="http://v8.1c.ru/8.1/data-composition-system/core" '
        f'xmlns:dcsset="http://v8.1c.ru/8.1/data-composition-system/settings" '
        f'xmlns:ent="http://v8.1c.ru/8.1/data/enterprise" '
        f'xmlns:lf="http://v8.1c.ru/8.2/managed-application/logform" '
        f'xmlns:style="http://v8.1c.ru/8.1/data/ui/style" '
        f'xmlns:sys="http://v8.1c.ru/8.1/data/ui/fonts/system" '
        f'xmlns:v8="http://v8.1c.ru/8.1/data/core" '
        f'xmlns:v8ui="http://v8.1c.ru/8.1/data/ui" '
        f'xmlns:web="http://v8.1c.ru/8.1/data/ui/colors/web" '
        f'xmlns:win="http://v8.1c.ru/8.1/data/ui/colors/windows" '
        f'xmlns:xr="http://v8.1c.ru/8.3/xcf/readable" '
        f'xmlns:xs="http://www.w3.org/2001/XMLSchema" '
        f'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" version="2.20">\n'
        f"{win_mode_xml}"
        f"{cmd_bar_xml}"
        f"{events_xml}"
        f"{child_items_xml}"
        f"{attributes_xml}"
        f"{commands_xml}"
        f"</Form>"
    )

    with open(os.path.join(ext_dir, "Form.xml"), "w", encoding="utf-8") as f:
        f.write(form_xml)
    with open(os.path.join(ext_form_dir, "Module.bsl"), "w", encoding="utf-8-sig") as f:
        f.write(bsl_code)

    _remove_config_dump_info(xml_dir)
    if set_default:
        attach_form_to_object(xml_dir, owner_type, owner_name, form_name, default_tag=default_tag)
    else:
        obj_xml_path = os.path.join(xml_dir, folder, f"{owner_name}.xml")
        if os.path.exists(obj_xml_path):
            with open(obj_xml_path, "r", encoding="utf-8") as f:
                otxt = f.read()
            ftag = f"<Form>{form_name}</Form>"
            if ftag not in otxt:
                if "<ChildObjects/>" in otxt:
                    otxt = otxt.replace("<ChildObjects/>", f"<ChildObjects>\n\t\t\t{ftag}\n\t\t</ChildObjects>", 1)
                elif "</ChildObjects>" in otxt:
                    lidx = otxt.rfind("</ChildObjects>")
                    otxt = otxt[:lidx] + f"\t{ftag}\n\t\t" + otxt[lidx:]
                with open(obj_xml_path, "w", encoding="utf-8") as f:
                    f.write(otxt)

    return meta_path


def add_data_processor_form(
    xml_dir: str,
    processor_name: str,
    form_name: str = "Форма",
    elements: Optional[List[Dict[str, Any]]] = None,
    attributes: Optional[List[Dict[str, Any]]] = None,
    commands: Optional[List[Dict[str, Any]]] = None,
    events: Optional[Dict[str, str]] = None,
    bsl_code: str = "",
    synonym: Optional[str] = None,
    autofill_command_bar: bool = False,
    set_default: bool = True,
) -> str:
    """Создает управляемую форму для Обработки (например, РабочееМесто, Аналитика, ЗагрузкаДанныхИзExcel)."""
    return add_managed_form(
        xml_dir=xml_dir,
        owner_type="DataProcessor",
        owner_name=processor_name,
        form_name=form_name,
        elements=elements,
        attributes=attributes,
        commands=commands,
        events=events,
        bsl_code=bsl_code,
        synonym=synonym,
        autofill_command_bar=autofill_command_bar,
        set_default=set_default,
        default_tag="DefaultForm",
    )


def add_catalog_object_form(
    xml_dir: str,
    catalog_name: str,
    form_name: str = "ФормаЭлемента",
    elements: Optional[List[Dict[str, Any]]] = None,
    attributes: Optional[List[Dict[str, Any]]] = None,
    commands: Optional[List[Dict[str, Any]]] = None,
    events: Optional[Dict[str, str]] = None,
    bsl_code: str = "",
    synonym: Optional[str] = None,
    window_opening_mode: Optional[str] = "LockOwnerWindow",
    set_default: bool = True,
) -> str:
    """Создает управляемую форму элемента справочника (Catalog.<Имя>.Form.<ИмяФормы>)."""
    return add_managed_form(
        xml_dir=xml_dir,
        owner_type="Catalog",
        owner_name=catalog_name,
        form_name=form_name,
        elements=elements,
        attributes=attributes,
        commands=commands,
        events=events,
        bsl_code=bsl_code,
        synonym=synonym,
        window_opening_mode=window_opening_mode,
        autofill_command_bar=True,
        set_default=set_default,
        default_tag="DefaultObjectForm",
    )


add_catalog_element_form = add_catalog_object_form


def add_document_form(
    xml_dir: str,
    document_name: str,
    form_name: str = "ФормаДокумента",
    header_fields: Optional[List[Dict[str, Any]]] = None,
    tabular_sections: Optional[List[Dict[str, Any]]] = None,
    extra_attributes: Optional[List[Dict[str, Any]]] = None,
    commands: Optional[List[Dict[str, Any]]] = None,
    events: Optional[Dict[str, str]] = None,
    bsl_code: Optional[str] = None,
    total_attr: Optional[str] = None,
    auto_calc_sum: bool = True,
    generate_object_module: bool = True,
    set_default: bool = True,
) -> str:
    """
    Создает управляемую форму документа (ФормаДокумента) с авто-построением полей шапки и табличных частей
    из Documents/<document_name>.xml (если header_fields / tabular_sections не заданы вручную),
    привязкой событий OnChange на Количество / Цена и AfterDeleteRow на ТЧ для автоматического пересчета
    Сумма = Количество * Цена и реквизита итога документа (ИтоговаяСумма / СуммаДокумента),
    а также (при generate_object_module=True) генерацией ПередЗаписью в Ext/ObjectModule.bsl.
    """
    doc_xml_path = os.path.join(xml_dir, "Documents", f"{document_name}.xml")
    parsed_attrs: List[str] = []
    parsed_ts: List[Dict[str, Any]] = []

    if os.path.exists(doc_xml_path):
        try:
            tree = ET.parse(doc_xml_path)
            root = tree.getroot()
            doc_el = list(root)[0]
            for ch in doc_el:
                if ch.tag.endswith("ChildObjects"):
                    for co in ch:
                        if co.tag.endswith("Attribute"):
                            for pr in co:
                                if pr.tag.endswith("Properties"):
                                    for np in pr:
                                        if np.tag.endswith("Name") and np.text:
                                            parsed_attrs.append(np.text.strip())
                        elif co.tag.endswith("TabularSection"):
                            ts_name = ""
                            ts_cols: List[str] = []
                            for sub in co:
                                if sub.tag.endswith("Properties"):
                                    for np in sub:
                                        if np.tag.endswith("Name") and np.text:
                                            ts_name = np.text.strip()
                                elif sub.tag.endswith("ChildObjects"):
                                    for tco in sub:
                                        if tco.tag.endswith("Attribute"):
                                            for pr in tco:
                                                if pr.tag.endswith("Properties"):
                                                    for np in pr:
                                                        if np.tag.endswith("Name") and np.text:
                                                            ts_cols.append(np.text.strip())
                            if ts_name:
                                parsed_ts.append({"name": ts_name, "columns": ts_cols})
        except Exception:
            pass

    if total_attr is None:
        for cand in ("ИтоговаяСумма", "СуммаДокумента", "ОбщаяСумма", "Сумма"):
            if cand in parsed_attrs:
                total_attr = cand
                break

    elements: List[Dict[str, Any]] = []
    if header_fields is not None:
        elements.extend(header_fields)
    else:
        elements.append({"kind": "InputField", "name": "Номер", "data_path": "Объект.Number"})
        elements.append({"kind": "InputField", "name": "Дата", "data_path": "Объект.Date"})
        for aname in parsed_attrs:
            f_dict: Dict[str, Any] = {"kind": "InputField", "name": aname, "data_path": f"Объект.{aname}"}
            if total_attr and aname == total_attr:
                f_dict["read_only"] = True
            elements.append(f_dict)

    ts_specs = tabular_sections if tabular_sections is not None else parsed_ts
    auto_bsl_parts: List[str] = []
    obj_mod_parts: List[str] = []

    for ts in ts_specs:
        ts_name = ts["name"]
        raw_cols = ts.get("columns", [])
        col_names = [c["name"] if isinstance(c, dict) else str(c) for c in raw_cols]
        has_calc_triplet = auto_calc_sum and ("Количество" in col_names and "Цена" in col_names and "Сумма" in col_names)

        table_cols: List[Dict[str, Any]] = [
            {"kind": "LabelField", "name": f"{ts_name}НомерСтроки", "data_path": f"Объект.{ts_name}.LineNumber"}
        ]
        for c in raw_cols:
            if isinstance(c, dict):
                c_dict = dict(c)
                c_raw_name = c_dict["name"]
                c_dict.setdefault("kind", "InputField")
                c_dict["name"] = f"{ts_name}{c_raw_name}" if not c_raw_name.startswith(ts_name) else c_raw_name
                c_dict.setdefault("data_path", f"Объект.{ts_name}.{c_raw_name}")
            else:
                c_raw_name = str(c)
                c_dict = {
                    "kind": "InputField",
                    "name": f"{ts_name}{c_raw_name}",
                    "data_path": f"Объект.{ts_name}.{c_raw_name}",
                }
                if has_calc_triplet and c_raw_name in ("Количество", "Цена"):
                    c_dict["events"] = {"OnChange": f"{ts_name}{c_raw_name}ПриИзменении"}
                elif has_calc_triplet and c_raw_name == "Сумма":
                    c_dict["read_only"] = True
            table_cols.append(c_dict)

        t_events = dict(ts.get("events") or {})
        if has_calc_triplet and total_attr:
            t_events.setdefault("AfterDeleteRow", f"{ts_name}ПослеУдаления")

        elements.append({
            "kind": "Table",
            "name": ts_name,
            "data_path": f"Объект.{ts_name}",
            "read_only": False,
            "events": t_events,
            "columns": table_cols,
        })

        if has_calc_triplet and bsl_code is None:
            tot_line = f'\tОбъект.{total_attr} = Объект.{ts_name}.Итог("Сумма");\n' if total_attr else ""
            auto_bsl_parts.append(
                f"&НаКлиенте\n"
                f"Процедура {ts_name}КоличествоПриИзменении(Элемент)\n"
                f"\tСтр = Элементы.{ts_name}.ТекущиеДанные;\n"
                f"\tЕсли Стр <> Неопределено Тогда\n"
                f"\t\tСтр.Сумма = Стр.Количество * Стр.Цена;\n"
                f"\tКонецЕсли;\n"
                f"{tot_line}"
                f"КонецПроцедуры\n\n"
                f"&НаКлиенте\n"
                f"Процедура {ts_name}ЦенаПриИзменении(Элемент)\n"
                f"\tСтр = Элементы.{ts_name}.ТекущиеДанные;\n"
                f"\tЕсли Стр <> Неопределено Тогда\n"
                f"\t\tСтр.Сумма = Стр.Количество * Стр.Цена;\n"
                f"\tКонецЕсли;\n"
                f"{tot_line}"
                f"КонецПроцедуры\n"
            )
            if total_attr:
                auto_bsl_parts.append(
                    f"&НаКлиенте\n"
                    f"Процедура {ts_name}ПослеУдаления(Элемент)\n"
                    f'\tОбъект.{total_attr} = Объект.{ts_name}.Итог("Сумма");\n'
                    f"КонецПроцедуры\n"
                )
            obj_mod_parts.append(
                f"\tДля Каждого Стр Из {ts_name} Цикл\n"
                f"\t\tСтр.Сумма = Стр.Количество * Стр.Цена;\n"
                f"\tКонецЦикла;"
            )
            if total_attr:
                obj_mod_parts.append(f'\t{total_attr} = {ts_name}.Итог("Сумма");')

    final_bsl = bsl_code if bsl_code is not None else "\n".join(auto_bsl_parts)

    if generate_object_module and obj_mod_parts:
        obj_mod_path = os.path.join(xml_dir, "Documents", document_name, "Ext", "ObjectModule.bsl")
        if not os.path.exists(obj_mod_path):
            default_obj_bsl = (
                "Процедура ПередЗаписью(Отказ, РежимЗаписи, РежимПроведения)\n"
                + "\n".join(obj_mod_parts)
                + "\nКонецПроцедуры\n"
            )
            set_object_module(xml_dir, "Document", document_name, default_obj_bsl)

    return add_managed_form(
        xml_dir=xml_dir,
        owner_type="Document",
        owner_name=document_name,
        form_name=form_name,
        elements=elements,
        attributes=extra_attributes,
        commands=commands,
        events=events,
        bsl_code=final_bsl,
        autofill_command_bar=True,
        set_default=set_default,
        default_tag="DefaultObjectForm",
    )
