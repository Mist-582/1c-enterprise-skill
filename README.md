# 1C:Enterprise 8.3 Agent Skill & MCP Server (`1c-enterprise`)

[![Platform](https://img.shields.io/badge/1C%3AEnterprise-8.3.27%20(1cv8%20%2F%201cv8t)-FFCC00?style=flat-square&logo=1c&logoColor=black)](https://1c.ru/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![MCP](https://img.shields.io/badge/MCP%20Server-26%20Tools-6B4FBB?style=flat-square)](https://modelcontextprotocol.io/)
[![OS](https://img.shields.io/badge/OS-Windows-0078D6?style=flat-square&logo=windows&logoColor=white)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-2EA44F?style=flat-square)](./LICENSE)

Универсальный **Agent Skill**, **MCP-сервер** и **Python CLI-инструментарий** для полностью автономной разработки, конфигурирования, тестирования и визуальной проверки прикладных решений на платформе **1С:Предприятие 8.3** (поддерживаются как коммерческая `1cv8.exe`, так и учебная версия `1cv8t.exe`).

Скилл разработан и проверен на реальных комплектах **Демонстрационного экзамена по специальности 09.02.07** («Мастер Пол», ДЭ-2026 «ООО Обувь», КИМ-2027 «Чудо Обувь») и лабораторных работах по 1С:Предприятие 8.3.

---

## Основные возможности

### 1. Прямая интеграция с платформой 1С 8.3 (`cli_1c.py` + `mcp_1c_server.py`)
- Автоматический поиск установленной платформы `1cv8t.exe` / `1cv8.exe` и регистрация информационных баз в `ibases.v8i`.
- Создание новых файловых ИБ (`CREATEINFOBASE`) с мгновенной выгрузкой стартового XML.
- Пакетная выгрузка (`/DumpConfigToFiles`) и загрузка (`/LoadConfigFromFiles` + `/UpdateDBCfg`) XML-конфигурации с автоматической проверкой путей `Ext/Form.xml` (защита от «немых» пустых форм) и флагом `--force-close` для снятия блокировки.
- Полный синтаксический и логический контроль конфигурации и модулей BSL (`/CheckConfig`, `/CheckModules`).
- **Безопасное runtime-тестирование (`test-bsl`)**: временное внедрение тестового кода в `Ext/ManagedApplicationModule.bsl`, проверка синтаксиса, ожидание завершения загрузки конфигурации, чтение вывода из `%TEMP%\1c_test_result.txt`, снятие скриншота и **гарантированное восстановление** исходного модуля в блоке `finally` (защита клавиши `F5`).
- Прямое чтение таблиц `1Cv8.1CD` без запуска 1С через `onec_dtools` с сопоставлением логических объектов из `КонфигурацияXML`.
- Выгрузка и загрузка архивов `.dt` (`/DumpIB`, `/RestoreIB`), синхронизация баз и чтение заданий `.docx`/`.doc`.

### 2. Программный генератор метаданных и управляемых форм (`xml_generator.py`, формат `version="2.20"`)
- **Все основные объекты метаданных**: `Subsystem`, `Catalog`, `Document` (с табличными частями, движениями и `ObjectModule.bsl`), `Enum`, `AccumulationRegister`, `InformationRegister`, `CommonModule`, `Role` (без XDTO-ошибок с `Rights.xml`), `Constant`, `Report`, `DataProcessor`, `ChartOfCharacteristicTypes`, `StyleItem`, `Style`, `CommonPicture` (с корректным `Ext/Picture.xml` и `Ext/Picture/Picture.png`).
- **Модификация существующих объектов без потерь**:
  - `add_attribute_to_existing` — добавление реквизитов (включая `ValueStorage` / `ХранилищеЗначения`) в существующие справочники и документы;
  - `preserve_forms=True` по умолчанию — повторная генерация объекта не затирает привязанные формы;
  - `set_configuration_properties` — настройка имени, синонима (заголовка окна приложения), поставщика и стиля;
  - `set_subsystem_command_interface` — скрытие командного интерфейса подсистем (защита от доступа Гостя к справочникам без системных пользователей `V8USERS`).
- **Универсальный конструктор управляемых форм (`Form.xml` + `Module.bsl`)**:
  - `add_managed_form` и `add_data_processor_form` — многостраничные рабочие места (`Pages`/`Page`, `UsualGroup`, `Table` на `ValueTable` и `TabularSection`, `InputField`, `LabelField`, `LabelDecoration`, `PictureField`, `CheckBoxField`, `Button`, `CommandBar`, `Commands`, `Events`) со сквозной нумерацией `id` и автоочисткой лишних двоеточий в заголовках;
  - `add_document_form` — автопостроение формы документа с событиями `OnChange`/`AfterDeleteRow` для пересчёта `Сумма = Количество * Цена` и `ИтоговаяСумма` + автогенерация `ПередЗаписью` в `ObjectModule.bsl`;
  - `add_managed_list_form` и `add_catalog_object_form` — XDTO-безопасные формы списков и элементов.

### 3. Автогенерация ER-диаграмм (3НФ) и блок-схем алгоритмов (`diagram_generator.py`)
- Автоматический парсинг `КонфигурацияXML` (справочники, документы, табличные части, перечисления, регистры, `PK`/`FK`-связи) и построение ER-диаграммы (3НФ) в `.drawio` с цветовой легендой и связями `1:N`.
- Построение блок-схем алгоритмов по ГОСТ 19.701 / ISO 5807.
- Автопоиск `draw.io.exe` (включая пакет Microsoft Store в `WindowsApps`) и CLI-экспорт `.drawio` -> векторный `.pdf` / `.png`.

### 4. Визуальный контроль и GUI-автоматизация (`gui_1c.py`)
- Автоматическое закрытие модального окна `«1С:Предприятие (учебная версия)»` (`dismiss_educational_dialog`).
- Умное ожидание исчезновения стартовой заставки `«Загрузка конфигурационной информации...»` (`wait_for_1c_ready`).
- Скриншоты окна 1С (`Win32 PrintWindow`) и Рабочего стола, управление фокусом, горячие клавиши (`F5`, `F7`, `Ctrl+S`), клики и ввод кириллицы через буфер обмена.

---

## Структура репозитория

```text
.
├── SKILL.md                   # Основное описание скилла (Agent Skill specification)
├── AGENTS.md                  # Протокол самопроверки и правила работы ИИ-агента с 1С 8.3
├── README.md                  # Документация проекта
├── LICENSE                    # Лицензия MIT
├── requirements.txt           # Зависимости Python (только реально используемые пакеты)
├── install.py                 # Автоустановщик скилла и MCP-сервера в 1 команду
├── cli_1c.py                  # Консольная утилита и библиотека управления платформой 1С
├── xml_generator.py           # Генератор XML-метаданных 1С 8.3 и конструктор управляемых форм
├── diagram_generator.py       # Генератор ER-диаграмм (3НФ) и блок-схем (.drawio -> .pdf)
├── gui_1c.py                  # GUI-автоматизация, ожидание загрузки и скриншоты окон 1С
├── mcp_1c_server.py           # MCP-сервер (26 инструментов onec_*)
└── references/
    ├── demo_exam_guide.md     # Полное руководство по ДЭ 09.02.07 (ловушки и готовые шаблоны BSL)
    ├── bsl_patterns.md        # Шаблоны кода BSL, проведение, пересчёт ТЧ, чек-лист 1С 8.3.27
    └── college_labs_guide.md  # Навигатор по типовым лабораторным работам (№1–13)
```

---

## Быстрая установка (Windows + Python 3.10+ + 1С:Предприятие 8.3)

1. Клонируйте репозиторий:
   ```powershell
   git clone https://github.com/Mist-582/1c-enterprise-skill.git
   cd 1c-enterprise-skill
   ```
2. Запустите автоматический установщик:
   ```powershell
   python install.py
   ```
   Скрипт установит зависимости из `requirements.txt`, найдёт установленную платформу `1cv8t.exe` / `1cv8.exe`, скопирует чистый скилл в `~/.gemini/config/skills/1c-enterprise` и зарегистрирует MCP-сервер `1c-enterprise` в `~/.gemini/config/mcp_config.json`.
3. Перезапустите агент / IDE (Antigravity, Claude Code, Cursor и др.) и выполните проверку статуса:
   ```powershell
   python cli_1c.py status
   ```

---

## Примеры команд CLI (`cli_1c.py`)

```powershell
# Проверка установленной 1С, draw.io, списка баз и открытых окон
python cli_1c.py status

# Создать новую файловую ИБ, зарегистрировать в списке 1С и выгрузить стартовый XML
python cli_1c.py create-ib "C:\Work\MyBase" --name "Учебная база" --dump-xml "C:\Work\КонфигурацияXML"

# Загрузить XML-конфигурацию в базу (с автопроверкой Ext/Form.xml и закрытием Конфигуратора)
python cli_1c.py load-xml "C:\Work\MyBase" "C:\Work\КонфигурацияXML" --force-close

# Проверить конфигурацию и синтаксис модулей BSL (/CheckConfig + /CheckModules)
python cli_1c.py check "C:\Work\MyBase" --force-close

# Безопасно выполнить runtime-тест в 1С:Предприятие со скриншотом и автовосстановлением ManagedApplicationModule.bsl
python cli_1c.py test-bsl "C:\Work\MyBase" "C:\Work\КонфигурацияXML" "%TEMP%\test_startup.bsl" --screenshot "%TEMP%\screen.png"

# Очистить ЗавершитьРаботуСистемы() (защита клавиши F5 с сохранением ОткрытьФорму)
python cli_1c.py clean-startup "C:\Work\MyBase" "C:\Work\КонфигурацияXML"

# Прочитать таблицы 1Cv8.1CD без запуска 1С с сопоставлением объектов метаданных
python cli_1c.py inspect-1cd "C:\Work\MyBase" --xml-dir "C:\Work\КонфигурацияXML"

# Автоматически построить ER-диаграмму (3НФ) по КонфигурацияXML и экспортировать в PDF
python cli_1c.py er-diagram "C:\Work\КонфигурацияXML" "C:\Work\ER_diagram.drawio" --pdf "C:\Work\ER_diagram.pdf"

# Выгрузить базу в архив .dt
python cli_1c.py dump-dt "C:\Work\MyBase" "C:\Work\1Cv8.dt"
```

---

## Инструменты MCP-сервера (`1c-enterprise`)

| Категория | Инструменты MCP |
|---|---|
| **Платформа и БД** | `onec_status`, `onec_create_infobase`, `onec_dump_xml`, `onec_load_xml`, `onec_check_config`, `onec_inspect_1cd`, `onec_dump_dt`, `onec_restore_dt`, `onec_sync_infobases` |
| **Генерация метаданных и УФ** | `onec_generate_metadata` (`Catalog`, `Document`, `Enum`, `AccumulationRegister`, `InformationRegister`, `CommonModule`, `Role`, `Constant`, `Report`, `DataProcessor`, `Subsystem`, `Style`, `CommonPicture`, `ListForm`, `ManagedForm`, `DataProcessorForm`, `DocumentForm`, `CatalogObjectForm`, `Attribute`, `AttachForm`, `ConfigurationProperties`, `SubsystemCommandInterface`, `ObjectModule`) |
| **Запуск, тесты и GUI** | `onec_launch`, `onec_verify_in_enterprise`, `onec_test_startup_bsl`, `onec_clean_startup_bsl`, `onec_set_startup_bsl`, `onec_screenshot`, `onec_list_windows`, `onec_focus_window`, `onec_close_processes`, `onec_dismiss_edu_dialog`, `onec_send_hotkey`, `onec_click`, `onec_type_text` |
| **Документация и диаграммы** | `onec_read_lab_doc`, `onec_generate_er_diagram`, `onec_export_drawio` |

---

## База знаний и справочники

- **[SKILL.md](./SKILL.md)** — точка входа скилла, рабочий процесс и строгие правила чистоты рабочего каталога (`%TEMP%`).
- **[AGENTS.md](./AGENTS.md)** — протокол самопроверки скилла (Verification Protocol) и свод обязательных правил для ИИ-агентов.
- **[references/demo_exam_guide.md](./references/demo_exam_guide.md)** — разбор 8 главных ловушек 1С 8.3.27 (`XDTO`, `ХранилищеЗначения`, `Поля` vs `ОформляемыеПоля`, `ЗавершитьРаботуСистемы`, клиентский контекст старта, ограничение PDF в учебной лицензии `1cv8t.exe`, скрытие командного интерфейса от Гостя) и готовые шаблоны BSL (А–И).
- **[references/bsl_patterns.md](./references/bsl_patterns.md)** — типовые обработчики проведения с блокировкой данных, прогрессивная скидка, автопересчёт ТЧ документов и чек-лист ограничений BSL/УФ.
- **[references/college_labs_guide.md](./references/college_labs_guide.md)** — навигатор по учебным лабораторным работам (№1–13).

---

## Совместимость с ИИ-агентами

Скилл соответствует стандарту **Agent Skills (`SKILL.md` + `AGENTS.md` + MCP)** и совместим с:
- **Antigravity / Gemini CLI**
- **Claude Code**
- **Cursor / Windsurf**
- **OpenAI Codex CLI**

## Лицензия

Распространяется под лицензией [MIT](./LICENSE).
