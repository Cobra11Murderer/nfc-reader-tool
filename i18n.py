"""Minimal multi-language support.

A flat dict of {key: {lang: text}}. `tr(key, **fmt)` looks up the current
language (set with `set_language`), falling back to English for any key a
language doesn't have, then to the key itself if even English is missing --
so a missing translation never crashes the UI, it just shows in English or
shows the raw key.
"""
from __future__ import annotations

LANGUAGES = {
    "en": "English",
    "es": "Español",
    "fr": "Français",
    "de": "Deutsch",
    "zh": "中文",
}

_current = "en"

STRINGS: dict[str, dict[str, str]] = {
    "app_title": {"en": "NFC Reader Tool", "es": "Herramienta de Lectura NFC", "fr": "Outil Lecteur NFC", "de": "NFC-Lesegerät-Tool", "zh": "NFC 读卡工具"},
    "connect": {"en": "Connect", "es": "Conectar", "fr": "Connecter", "de": "Verbinden", "zh": "连接"},
    "disconnect": {"en": "Disconnect", "es": "Desconectar", "fr": "Déconnecter", "de": "Trennen", "zh": "断开连接"},
    "read_card": {"en": "Read Card", "es": "Leer Tarjeta", "fr": "Lire la Carte", "de": "Karte Lesen", "zh": "读取卡片"},
    "copy_last_uid": {"en": "Copy Last UID", "es": "Copiar Último UID", "fr": "Copier le Dernier UID", "de": "Letzte UID Kopieren", "zh": "复制最后的UID"},
    "copy_uid": {"en": "Copy UID", "es": "Copiar UID", "fr": "Copier l'UID", "de": "UID Kopieren", "zh": "复制UID"},
    "clear_log": {"en": "Clear Log", "es": "Borrar Registro", "fr": "Effacer le Journal", "de": "Protokoll Löschen", "zh": "清除日志"},
    "dark_mode": {"en": "Dark Mode", "es": "Modo Oscuro", "fr": "Mode Sombre", "de": "Dunkler Modus", "zh": "深色模式"},
    "live_watch": {"en": "Live Watch", "es": "Vigilancia en Vivo", "fr": "Surveillance en Direct", "de": "Live-Überwachung", "zh": "实时监控"},
    "check_updates": {"en": "Check for Updates", "es": "Buscar Actualizaciones", "fr": "Vérifier les Mises à Jour", "de": "Nach Updates Suchen", "zh": "检查更新"},
    "donate": {"en": "Donate", "es": "Donar", "fr": "Faire un Don", "de": "Spenden", "zh": "捐赠"},
    "tab_read": {"en": "Read & Clone", "es": "Leer y Clonar", "fr": "Lire et Cloner", "de": "Lesen & Klonen", "zh": "读取与克隆"},
    "tab_library": {"en": "Card Library", "es": "Biblioteca de Tarjetas", "fr": "Bibliothèque de Cartes", "de": "Kartenbibliothek", "zh": "卡片库"},
    "tab_dump": {"en": "Full Dump & Keys", "es": "Volcado Completo y Claves", "fr": "Vidage Complet et Clés", "de": "Vollständiger Dump & Schlüssel", "zh": "完整转储与密钥"},
    "tab_editor": {"en": "Block Editor", "es": "Editor de Bloques", "fr": "Éditeur de Blocs", "de": "Block-Editor", "zh": "块编辑器"},
    "tab_log": {"en": "Log", "es": "Registro", "fr": "Journal", "de": "Protokoll", "zh": "日志"},
    "not_connected": {"en": "Not connected", "es": "No conectado", "fr": "Non connecté", "de": "Nicht verbunden", "zh": "未连接"},
    "connected": {"en": "Connected", "es": "Conectado", "fr": "Connecté", "de": "Verbunden", "zh": "已连接"},
    "settings": {"en": "Settings...", "es": "Configuración...", "fr": "Paramètres...", "de": "Einstellungen...", "zh": "设置..."},
    "language": {"en": "Language", "es": "Idioma", "fr": "Langue", "de": "Sprache", "zh": "语言"},
    "full_dump_read": {"en": "Read Full Card Dump", "es": "Leer Volcado Completo", "fr": "Lire le Vidage Complet", "de": "Vollständigen Dump Lesen", "zh": "读取完整卡片"},
    "full_dump_restore": {"en": "Restore Full Dump to Card", "es": "Restaurar Volcado a la Tarjeta", "fr": "Restaurer le Vidage sur la Carte", "de": "Dump auf Karte Wiederherstellen", "zh": "恢复完整转储到卡片"},
    "batch_clone": {"en": "Batch Clone Mode", "es": "Modo de Clonación por Lotes", "fr": "Mode de Clonage par Lots", "de": "Stapel-Klon-Modus", "zh": "批量克隆模式"},
    "export_labels": {"en": "Print Labels...", "es": "Imprimir Etiquetas...", "fr": "Imprimer les Étiquettes...", "de": "Etiketten Drucken...", "zh": "打印标签..."},
    "export_csv": {"en": "Export CSV...", "es": "Exportar CSV...", "fr": "Exporter en CSV...", "de": "CSV Exportieren...", "zh": "导出CSV..."},

    # Read & Clone tab
    "hint_read": {
        "en": "Connect first, then place a tag/card on the reader and click \"Read Card\" to read its UID and (if possible) sector 0 data.",
        "es": "Conecte primero, luego coloque una tarjeta en el lector y haga clic en \"Leer Tarjeta\" para leer su UID y (si es posible) los datos del sector 0.",
        "fr": "Connectez-vous d'abord, puis placez une carte sur le lecteur et cliquez sur \"Lire la Carte\" pour lire son UID et (si possible) les données du secteur 0.",
        "de": "Zuerst verbinden, dann eine Karte auf das Lesegerät legen und auf \"Karte Lesen\" klicken, um die UID und (wenn möglich) die Sektor-0-Daten zu lesen.",
        "zh": "先连接，然后将卡片放在读卡器上，点击“读取卡片”以读取其UID和（如果可能）扇区0数据。",
    },
    "clone_frame_title": {"en": "  \U0001F9EC  Clone card number (UID)  ", "es": "  \U0001F9EC  Clonar número de tarjeta (UID)  ", "fr": "  \U0001F9EC  Cloner le numéro de carte (UID)  ", "de": "  \U0001F9EC  Kartennummer Klonen (UID)  ", "zh": "  \U0001F9EC  克隆卡号 (UID)  "},
    "clone_step1": {"en": "1. Read Source Card", "es": "1. Leer Tarjeta Fuente", "fr": "1. Lire la Carte Source", "de": "1. Quellkarte Lesen", "zh": "1. 读取源卡"},
    "clone_step2": {"en": "2. Write to Blank Card", "es": "2. Escribir en Tarjeta en Blanco", "fr": "2. Écrire sur une Carte Vierge", "de": "2. Auf Leerkarte Schreiben", "zh": "2. 写入空白卡"},
    "reset_uid_btn": {"en": "Reset This Card to a Fresh Blank UID", "es": "Restablecer Esta Tarjeta a un UID en Blanco", "fr": "Réinitialiser cette Carte avec un UID Vierge", "de": "Diese Karte auf Neue Leere UID Zurücksetzen", "zh": "将此卡重置为全新空白UID"},
    "write_uid_label": {"en": "Write a specific UID (hex, e.g. FF001234):", "es": "Escribir un UID específico (hex, ej. FF001234):", "fr": "Écrire un UID spécifique (hex, ex. FF001234):", "de": "Eine bestimmte UID schreiben (hex, z.B. FF001234):", "zh": "写入指定UID（十六进制，如 FF001234）："},
    "write_uid_btn": {"en": "Write This UID", "es": "Escribir Este UID", "fr": "Écrire cet UID", "de": "Diese UID Schreiben", "zh": "写入此UID"},
    "erase_frame_title": {"en": "  ⚠  Erase / format card  ", "es": "  ⚠  Borrar / formatear tarjeta  ", "fr": "  ⚠  Effacer / formater la carte  ", "de": "  ⚠  Karte Löschen / Formatieren  ", "zh": "  ⚠  擦除/格式化卡片  "},
    "erase_btn": {"en": "\U0001F5D1 Erase This Card (MIFARE Classic 1K)", "es": "\U0001F5D1 Borrar Esta Tarjeta (MIFARE Classic 1K)", "fr": "\U0001F5D1 Effacer cette Carte (MIFARE Classic 1K)", "de": "\U0001F5D1 Diese Karte Löschen (MIFARE Classic 1K)", "zh": "\U0001F5D1 擦除此卡 (MIFARE Classic 1K)"},

    # Library tab
    "library_frame_title": {"en": "  \U0001F4DA  Card library  ", "es": "  \U0001F4DA  Biblioteca de tarjetas  ", "fr": "  \U0001F4DA  Bibliothèque de cartes  ", "de": "  \U0001F4DA  Kartenbibliothek  ", "zh": "  \U0001F4DA  卡片库  "},
    "lib_save_btn": {"en": "\U0001F4BE Save Current Card...", "es": "\U0001F4BE Guardar Tarjeta Actual...", "fr": "\U0001F4BE Enregistrer la Carte Actuelle...", "de": "\U0001F4BE Aktuelle Karte Speichern...", "zh": "\U0001F4BE 保存当前卡片..."},
    "lib_restore_btn": {"en": "♻ Restore Selected", "es": "♻ Restaurar Seleccionada", "fr": "♻ Restaurer la Sélection", "de": "♻ Auswahl Wiederherstellen", "zh": "♻ 恢复所选"},
    "lib_rename_btn": {"en": "✏ Rename Selected", "es": "✏ Renombrar Seleccionada", "fr": "✏ Renommer la Sélection", "de": "✏ Auswahl Umbenennen", "zh": "✏ 重命名所选"},
    "lib_delete_btn": {"en": "\U0001F5D1 Delete", "es": "\U0001F5D1 Eliminar", "fr": "\U0001F5D1 Supprimer", "de": "\U0001F5D1 Löschen", "zh": "\U0001F5D1 删除"},
    "include_full_dump": {"en": "Include full dump", "es": "Incluir volcado completo", "fr": "Inclure le vidage complet", "de": "Vollständigen Dump Einschließen", "zh": "包含完整转储"},
    "import_library": {"en": "\U0001F4E5 Import Library...", "es": "\U0001F4E5 Importar Biblioteca...", "fr": "\U0001F4E5 Importer la Bibliothèque...", "de": "\U0001F4E5 Bibliothek Importieren...", "zh": "\U0001F4E5 导入库..."},

    # Dialogs
    "confirm": {"en": "Confirm", "es": "Confirmar", "fr": "Confirmer", "de": "Bestätigen", "zh": "确认"},
    "cancel": {"en": "Cancel", "es": "Cancelar", "fr": "Annuler", "de": "Abbrechen", "zh": "取消"},
    "save": {"en": "Save", "es": "Guardar", "fr": "Enregistrer", "de": "Speichern", "zh": "保存"},
    "not_a_card_reader_error": {
        "en": "Could not open the reader. Make sure it is plugged in, that no other program has it open, and that it is not passed through to a VM.",
        "es": "No se pudo abrir el lector. Asegúrese de que esté conectado, que ningún otro programa lo tenga abierto, y que no esté pasado a una VM.",
        "fr": "Impossible d'ouvrir le lecteur. Vérifiez qu'il est branché, qu'aucun autre programme ne l'utilise, et qu'il n'est pas transmis à une VM.",
        "de": "Lesegerät konnte nicht geöffnet werden. Stellen Sie sicher, dass es angeschlossen ist, kein anderes Programm es geöffnet hat und es nicht an eine VM durchgereicht wird.",
        "zh": "无法打开读卡器。请确保已插入、未被其他程序占用，且未透传给虚拟机。",
    },
}


def set_language(lang: str) -> None:
    global _current
    _current = lang if lang in LANGUAGES else "en"


def get_language() -> str:
    return _current


def tr(key: str, **fmt) -> str:
    entry = STRINGS.get(key)
    if entry is None:
        return key
    text = entry.get(_current) or entry.get("en") or key
    return text.format(**fmt) if fmt else text
