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
