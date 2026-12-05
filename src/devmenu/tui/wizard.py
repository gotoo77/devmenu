"""
devmenu.tui.wizard
------------------
Assistant interactif TUI de création / édition de .devmenu.json.

Lancé automatiquement par main.py si aucun .devmenu.json n'est trouvé.
Peut aussi être appelé directement : devmenu-wizard [--edit]

Utilise exclusivement devmenu.core pour la validation et la persistance :
aucune logique de config dupliquée ici.
"""

from __future__ import annotations

import curses
import platform as _platform
import sys
from contextlib import suppress
from pathlib import Path

from devmenu.core.config import save_config
from devmenu.core.constants import (
    ALLOWED_ACTIONS,
    AUTO_SUBMENU_SPECS,
    CONFIG_FILE,
    PROJ_TYPES,
    RESERVED_KEYS,
    WIZARD_TEMPLATES,
)
from devmenu.core.models import (
    DevMenuConfig,
    Menu,
    MenuItem,
    ProjectConfig,
)

# ── Paires de couleurs (indices locaux au wizard) ─────────────────────────
_CP_TITLE = 1
_CP_SELECT = 2
_CP_SUCCESS = 3
_CP_WARNING = 4
_CP_TEXT = 5
_CP_DIM = 6
_CP_INPUT = 7
_CP_ERROR = 8


def _setup_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_CP_TITLE, curses.COLOR_CYAN, -1)
    curses.init_pair(_CP_SELECT, curses.COLOR_BLACK, curses.COLOR_CYAN)
    curses.init_pair(_CP_SUCCESS, curses.COLOR_GREEN, -1)
    curses.init_pair(_CP_WARNING, curses.COLOR_YELLOW, -1)
    curses.init_pair(_CP_TEXT, curses.COLOR_WHITE, -1)
    curses.init_pair(_CP_DIM, curses.COLOR_BLACK, -1)
    curses.init_pair(_CP_INPUT, curses.COLOR_WHITE, curses.COLOR_BLUE)
    curses.init_pair(_CP_ERROR, curses.COLOR_WHITE, curses.COLOR_RED)


# ── Helpers curses ────────────────────────────────────────────────────────


def _safe(win: object, y: int, x: int, text: str, attr: int = 0) -> None:
    h, w = win.getmaxyx()  # type: ignore[attr-defined]
    if y < 0 or y >= h or x < 0 or x >= w:
        return
    max_len = max(0, w - x - 1)
    with suppress(curses.error):
        win.addstr(y, x, str(text)[:max_len], attr)  # type: ignore[attr-defined]


def _draw_header(win: object, subtitle: str = "") -> None:
    h, w = win.getmaxyx()  # type: ignore[attr-defined]
    _safe(win, 0, 0, "═" * (w - 1), curses.color_pair(_CP_TITLE))
    _safe(win, 1, 2, "🛠️  devmenu wizard", curses.color_pair(_CP_TITLE) | curses.A_BOLD)
    if subtitle:
        _safe(win, 1, 22, f"— {subtitle}", curses.color_pair(_CP_DIM) | curses.A_DIM)
    _safe(win, 2, 0, "─" * (w - 1), curses.color_pair(_CP_TITLE))


def _draw_footer(win: object, msg: str = "ESC annuler  |  ↑↓ naviguer  |  Entrée valider") -> None:
    h, w = win.getmaxyx()  # type: ignore[attr-defined]
    _safe(win, h - 2, 0, "─" * (w - 1), curses.color_pair(_CP_DIM))
    _safe(win, h - 1, 2, msg[: w - 4], curses.color_pair(_CP_DIM) | curses.A_DIM)


def _inline_input(
    win: object,
    y: int,
    x: int,
    width: int,
    initial: str = "",
    label: str = "",
    password: bool = False,
) -> str | None:
    """Saisie inline. Retourne la valeur ou None si Échap."""
    curses.curs_set(1)
    h, ww = win.getmaxyx()  # type: ignore[attr-defined]
    if label:
        _safe(win, y, x, label, curses.color_pair(_CP_TITLE) | curses.A_BOLD)
        x += len(label) + 1
    width = min(width, ww - x - 2)
    buf = list(initial)
    pos = len(buf)

    def redraw() -> None:
        visible = "".join("*" if password else c for c in buf)
        padded = (visible + " " * width)[:width]
        _safe(win, y, x, padded, curses.color_pair(_CP_INPUT))
        with suppress(curses.error):
            win.move(y, min(x + pos, x + width - 1))  # type: ignore[attr-defined]
        win.refresh()  # type: ignore[attr-defined]

    while True:
        redraw()
        key = win.getch()  # type: ignore[attr-defined]
        if key == 27:
            curses.curs_set(0)
            return None
        if key in (curses.KEY_ENTER, ord("\n")):
            curses.curs_set(0)
            return "".join(buf)
        if key in (curses.KEY_BACKSPACE, 127, 8):
            if pos > 0:
                buf.pop(pos - 1)
                pos -= 1
        elif key == curses.KEY_DC:
            if pos < len(buf):
                buf.pop(pos)
        elif key == curses.KEY_LEFT:
            pos = max(0, pos - 1)
        elif key == curses.KEY_RIGHT:
            pos = min(len(buf), pos + 1)
        elif key == curses.KEY_HOME:
            pos = 0
        elif key == curses.KEY_END:
            pos = len(buf)
        elif 32 <= key <= 126:
            buf.insert(pos, chr(key))
            pos += 1


def _pick_from_list(
    win: object,
    title: str,
    options: list[str],
    current: int = 0,
    subtitle: str = "",
) -> int | None:
    """Liste de sélection plein écran. Retourne l'index ou None si Échap."""
    sel = current
    while True:
        win.erase()  # type: ignore[attr-defined]
        h, w = win.getmaxyx()  # type: ignore[attr-defined]
        _draw_header(win, subtitle)
        _safe(win, 4, 2, title, curses.color_pair(_CP_TITLE) | curses.A_BOLD)
        for i, opt in enumerate(options):
            y = 6 + i
            if y >= h - 3:
                break
            if i == sel:
                _safe(win, y, 2, f"▶ {opt}", curses.color_pair(_CP_SELECT) | curses.A_BOLD)
            else:
                _safe(win, y, 4, opt, curses.color_pair(_CP_TEXT))
        _draw_footer(win)
        win.refresh()  # type: ignore[attr-defined]
        key = win.getch()  # type: ignore[attr-defined]
        if key in (curses.KEY_UP, ord("k")):
            sel = (sel - 1) % len(options)
        elif key in (curses.KEY_DOWN, ord("j")):
            sel = (sel + 1) % len(options)
        elif key in (curses.KEY_ENTER, ord("\n"), curses.KEY_RIGHT):
            return sel
        elif key in (27, ord("q"), curses.KEY_LEFT):
            return None


# ════════════════════════════════════════════════════════════
# Wizard
# ════════════════════════════════════════════════════════════


class Wizard:
    """
    Assistant de création / édition de .devmenu.json.

    Toutes les données sont validées via les modèles core avant sauvegarde.
    """

    def __init__(self, stdscr: object, existing: DevMenuConfig | None = None) -> None:
        self.win = stdscr
        _setup_colors()
        curses.curs_set(0)

        if existing:
            p = existing.project
            self.proj_name = p.name
            self.proj_type = p.type
            self.proj_icon = p.icon
            self.proj_lang = p.lang
            self.proj_timeout = str(p.timeout)
            self.items: list[dict] = [
                i.to_dict() for i in existing.menus.get("main", Menu(title="")).items
            ]
        else:
            self.proj_name = "mon_projet"
            self.proj_type = "node"
            self.proj_icon = "🧩"
            self.proj_lang = "fr"
            self.proj_timeout = "600"
            self.items = [dict(i) for i in WIZARD_TEMPLATES["node"]]

    # ── Validation des items ──────────────────────────────────────────────

    def _validate_items(self) -> list[str]:
        errors: list[str] = []
        seen: set[str] = set()
        for i, raw in enumerate(self.items):
            p = f"Item {i + 1} ({raw.get('label', '?')})"
            for req in ("label", "key", "icon"):
                if not raw.get(req):
                    errors.append(f"{p} : '{req}' manquant")
            if not any(k in raw for k in ("command", "action", "submenu")):
                errors.append(f"{p} : ni command, ni action, ni submenu")
            k = raw.get("key", "").lower()
            if k in RESERVED_KEYS:
                errors.append(f"{p} : clé '{k}' réservée")
            if k in seen:
                errors.append(f"{p} : raccourci '{k}' dupliqué")
            if k:
                seen.add(k)
            if "action" in raw and raw["action"] not in ALLOWED_ACTIONS:
                errors.append(f"{p} : action '{raw['action']}' inconnue")
        return errors

    # ── Étapes ───────────────────────────────────────────────────────────

    def step_project(self) -> bool:
        fields = [
            ("Nom du projet", "proj_name", False),
            ("Icône (emoji)", "proj_icon", False),
            ("Timeout subprocess (s)", "proj_timeout", False),
        ]
        sel = 0
        while True:
            self.win.erase()
            h, w = self.win.getmaxyx()
            _draw_header(self.win, "Étape 1/4 — Projet")
            _safe(
                self.win,
                4,
                2,
                "Informations du projet",
                curses.color_pair(_CP_TITLE) | curses.A_BOLD,
            )
            values = [self.proj_name, self.proj_icon, self.proj_timeout]
            for i, (label, _, _) in enumerate(fields):
                y = 6 + i * 2
                prefix = "▶ " if i == sel else "  "
                attr = (
                    (curses.color_pair(_CP_SELECT) | curses.A_BOLD)
                    if i == sel
                    else curses.color_pair(_CP_TEXT)
                )
                _safe(self.win, y, 2, f"{prefix}{label}", attr)
                _safe(self.win, y + 1, 6, f"→ {values[i]}", curses.color_pair(_CP_WARNING))
            y0 = 6 + len(fields) * 2 + 1
            _safe(
                self.win,
                y0,
                2,
                f"  Langue → {self.proj_lang}  (étape 3)",
                curses.color_pair(_CP_DIM) | curses.A_DIM,
            )
            _safe(
                self.win,
                y0 + 1,
                2,
                f"  Type   → {self.proj_type}  (étape 2)",
                curses.color_pair(_CP_DIM) | curses.A_DIM,
            )
            _draw_footer(self.win, "↑↓ champ  |  Entrée éditer  |  → suivant  |  ESC annuler")
            self.win.refresh()
            key = self.win.getch()
            if key in (curses.KEY_UP, ord("k")):
                sel = (sel - 1) % len(fields)
            elif key in (curses.KEY_DOWN, ord("j")):
                sel = (sel + 1) % len(fields)
            elif key in (27, ord("q")):
                return False
            elif key == curses.KEY_RIGHT:
                return True
            elif key in (curses.KEY_ENTER, ord("\n")):
                label, attr_name, pw = fields[sel]
                self.win.erase()
                _draw_header(self.win, "Étape 1/4 — Projet")
                val = _inline_input(
                    self.win,
                    8,
                    4,
                    w - 8,
                    initial=getattr(self, attr_name),
                    label=f"{label}: ",
                    password=pw,
                )
                if val is not None:
                    val = val.strip()
                    if attr_name == "proj_timeout":
                        val = val if val.isdigit() and int(val) > 0 else "600"
                    if val:
                        setattr(self, attr_name, val)

    def step_type(self) -> bool:
        idx = list(PROJ_TYPES).index(self.proj_type) if self.proj_type in PROJ_TYPES else 0
        r = _pick_from_list(
            self.win, "Type de projet :", list(PROJ_TYPES), current=idx, subtitle="Étape 2/4 — Type"
        )
        if r is None:
            return False
        chosen = PROJ_TYPES[r]
        if chosen != self.proj_type:
            self.proj_type = chosen
            self.items = [dict(i) for i in WIZARD_TEMPLATES[chosen]]
        return True

    def step_lang(self) -> bool:
        langs = ["fr", "en"]
        labels = ["🇫🇷  fr — Français", "🇬🇧  en — English"]
        cur = langs.index(self.proj_lang) if self.proj_lang in langs else 0
        r = _pick_from_list(
            self.win, "Langue de l'interface :", labels, current=cur, subtitle="Étape 3/4 — Langue"
        )
        if r is None:
            return False
        self.proj_lang = langs[r]
        return True

    def step_items(self) -> bool:
        sel = 0
        msg = ""
        while True:
            self.win.erase()
            h, w = self.win.getmaxyx()
            _draw_header(self.win, "Étape 4/4 — Items du menu")
            errors = self._validate_items()
            status_attr = curses.color_pair(_CP_ERROR if errors else _CP_SUCCESS) | curses.A_BOLD
            status_text = (
                f"⚠ {len(errors)} erreur(s)" if errors else f"✅ {len(self.items)} items — OK"
            )
            _safe(self.win, 4, 2, status_text, status_attr)
            if msg:
                _safe(self.win, 4, 30, msg, curses.color_pair(_CP_WARNING))
                msg = ""
            y = 6
            for i, item in enumerate(self.items):
                if y >= h - 4:
                    _safe(
                        self.win,
                        y,
                        4,
                        f"… ({len(self.items) - i} de plus)",
                        curses.color_pair(_CP_DIM) | curses.A_DIM,
                    )
                    break
                prefix = "▶ " if i == sel else "  "
                env_badge = " ⚡" if item.get("env") else ""
                if "action" in item:
                    typ, col = f"[action:{item['action']}]", _CP_SUCCESS
                elif "submenu" in item:
                    typ, col = f"[→{item['submenu']}]", _CP_WARNING
                else:
                    cmd = item.get("command", "")
                    typ = f"[{cmd[:28]}{'…' if len(cmd) > 28 else ''}]"
                    col = _CP_TEXT
                _safe(
                    self.win,
                    y,
                    2,
                    f"{prefix}[{item.get('key', '?')}] {item.get('icon', '')} "
                    f"{item.get('label', '')}{env_badge}",
                    curses.color_pair(_CP_SELECT) | curses.A_BOLD
                    if i == sel
                    else curses.color_pair(_CP_TEXT),
                )
                _safe(self.win, y, 36, typ, curses.color_pair(col) | curses.A_DIM)
                y += 1
            _draw_footer(
                self.win,
                "↑↓ nav  |  e éditer  |  a ajouter  |  d supp  |  → terminer  |  ESC retour",
            )
            self.win.refresh()
            key = self.win.getch()
            if key in (curses.KEY_UP, ord("k")):
                sel = (sel - 1) % max(1, len(self.items))
            elif key in (curses.KEY_DOWN, ord("j")):
                sel = (sel + 1) % max(1, len(self.items))
            elif key in (27, curses.KEY_LEFT):
                return False
            elif key == curses.KEY_RIGHT:
                if errors:
                    msg = "Corrigez les erreurs d'abord"
                else:
                    return True
            elif key == ord("a"):
                self.items.insert(
                    sel + 1,
                    {
                        "label": "Nouvelle commande",
                        "icon": "🚀",
                        "key": "",
                        "command": "",
                    },
                )
                sel = min(sel + 1, len(self.items) - 1)
            elif key == ord("d") and self.items:
                self.items.pop(sel)
                sel = min(sel, max(0, len(self.items) - 1))
            elif key == ord("e") and self.items:
                self._edit_item(sel)

    def _edit_item(self, idx: int) -> None:
        item = dict(self.items[idx])
        itype = "action" if "action" in item else "submenu" if "submenu" in item else "command"
        fsel = 0

        while True:
            self.win.erase()
            h, w = self.win.getmaxyx()
            _draw_header(self.win, f"Édition item {idx + 1}")
            _safe(self.win, 4, 2, "Type :", curses.color_pair(_CP_TITLE) | curses.A_BOLD)
            for ti, t in enumerate(["command", "action", "submenu"]):
                _safe(
                    self.win,
                    4,
                    10 + ti * 12,
                    f"[{t}]",
                    curses.color_pair(_CP_SELECT) | curses.A_BOLD
                    if t == itype
                    else curses.color_pair(_CP_DIM),
                )
            rows = [
                (6, "Label", item.get("label", "")),
                (8, "Icône", item.get("icon", "")),
                (10, "Raccourci", item.get("key", "")),
            ]
            if itype == "command":
                rows += [
                    (12, "Commande", item.get("command", "")),
                    (14, "Desc", item.get("desc", "")),
                    (16, "Env", ", ".join(f"{k}={v}" for k, v in (item.get("env") or {}).items())),
                ]
            elif itype == "action":
                rows.append((12, "Action", item.get("action", "exit")))
            else:
                rows.append((12, "Submenu", item.get("submenu", "")))
            rows.append((18, "──", ""))
            for ri, (ry, rlabel, rval) in enumerate(rows):
                prefix = "▶ " if ri == fsel else "  "
                _safe(
                    self.win,
                    ry,
                    2,
                    f"{prefix}{rlabel:<10}: {str(rval)[: w - 20]}",
                    curses.color_pair(_CP_SELECT) | curses.A_BOLD
                    if ri == fsel
                    else curses.color_pair(_CP_TEXT),
                )
            _safe(
                self.win,
                20,
                2,
                "[ Sauvegarder ]" if fsel == len(rows) - 1 else "  Sauvegarder  ",
                curses.color_pair(_CP_SUCCESS) | curses.A_BOLD
                if fsel == len(rows) - 1
                else curses.color_pair(_CP_DIM),
            )
            if itype == "submenu":
                _safe(
                    self.win,
                    h - 4,
                    2,
                    "Auto: " + "  ".join(AUTO_SUBMENU_SPECS),
                    curses.color_pair(_CP_DIM) | curses.A_DIM,
                )
            _draw_footer(self.win, "↑↓ champ  |  Entrée éditer  |  t changer type  |  ESC annuler")
            self.win.refresh()
            key = self.win.getch()
            if key in (curses.KEY_UP, ord("k")):
                fsel = (fsel - 1) % len(rows)
            elif key in (curses.KEY_DOWN, ord("j")):
                fsel = (fsel + 1) % len(rows)
            elif key == ord("t"):
                types = ["command", "action", "submenu"]
                itype = types[(types.index(itype) + 1) % len(types)]
                for k in ("command", "action", "submenu", "desc", "env"):
                    item.pop(k, None)
                if itype == "command":
                    item["command"] = ""
                elif itype == "action":
                    item["action"] = "exit"
                else:
                    item["submenu"] = ""
                fsel = 0
            elif key == 27:
                return
            elif key in (curses.KEY_ENTER, ord("\n")):
                if fsel == len(rows) - 1:
                    self.items[idx] = item
                    return
                ry, rlabel, rval = rows[fsel]
                fk = rlabel.lower()
                if fk == "action":
                    actions = list(ALLOWED_ACTIONS)
                    r = _pick_from_list(
                        self.win,
                        "Action :",
                        actions,
                        current=actions.index(item.get("action", "exit"))
                        if item.get("action") in actions
                        else 0,
                        subtitle="Action",
                    )
                    if r is not None:
                        item["action"] = actions[r]
                elif fk == "submenu":
                    opts = list(AUTO_SUBMENU_SPECS) + ["(saisie libre)"]
                    r = _pick_from_list(self.win, "Sous-menu :", opts, subtitle="Submenu")
                    if r is not None:
                        if opts[r] == "(saisie libre)":
                            self.win.erase()
                            _draw_header(self.win, "Submenu — saisie libre")
                            v = _inline_input(
                                self.win,
                                6,
                                4,
                                w - 8,
                                initial=item.get("submenu", ""),
                                label="Submenu: ",
                            )
                            if v is not None:
                                item["submenu"] = v.strip()
                        else:
                            item["submenu"] = opts[r]
                elif fk == "──":
                    pass
                else:
                    attr_map = {
                        "label": "label",
                        "icône": "icon",
                        "raccourci": "key",
                        "commande": "command",
                        "desc": "desc",
                    }
                    attr_key = attr_map.get(fk, fk)
                    self.win.erase()
                    _draw_header(self.win, f"Édition — {rlabel}")
                    v = _inline_input(self.win, 8, 4, w - 8, initial=str(rval), label=f"{rlabel}: ")
                    if v is not None:
                        if attr_key == "key":
                            v = v.strip()[:1].lower()
                        item[attr_key] = v.strip() if attr_key != "icon" else v

    def step_confirm(self) -> bool:
        errors = self._validate_items()
        while True:
            self.win.erase()
            h, w = self.win.getmaxyx()
            _draw_header(self.win, "Confirmation")
            lines = [
                ("Nom", self.proj_name),
                ("Type", self.proj_type),
                ("Icône", self.proj_icon),
                ("Langue", self.proj_lang),
                ("Timeout", f"{self.proj_timeout}s"),
                ("Items", str(len(self.items))),
                ("Fichier", str(Path.cwd() / CONFIG_FILE)),
            ]
            for i, (label, val) in enumerate(lines):
                _safe(self.win, 4 + i, 4, f"{label:<10}: {val}", curses.color_pair(_CP_TEXT))
            if errors:
                _safe(
                    self.win,
                    4 + len(lines) + 1,
                    4,
                    f"⚠  {len(errors)} erreur(s) — retournez corriger les items.",
                    curses.color_pair(_CP_ERROR) | curses.A_BOLD,
                )
                _draw_footer(self.win, "ESC retour")
                self.win.refresh()
                self.win.getch()
                return False
            _safe(
                self.win,
                4 + len(lines) + 1,
                4,
                "✅  Configuration valide. Créer .devmenu.json ?",
                curses.color_pair(_CP_SUCCESS) | curses.A_BOLD,
            )
            _safe(
                self.win,
                4 + len(lines) + 3,
                4,
                "[ Entrée = Créer ]    [ ESC = Annuler ]",
                curses.color_pair(_CP_TITLE),
            )
            _draw_footer(self.win, "Entrée créer  |  ESC annuler")
            self.win.refresh()
            key = self.win.getch()
            if key in (curses.KEY_ENTER, ord("\n")):
                return True
            if key in (27, ord("q")):
                return False

    # ── Construction et sauvegarde ────────────────────────────────────────

    def _build_config(self) -> DevMenuConfig:
        """Construit un DevMenuConfig validé à partir de l'état du wizard."""
        menu_items = [MenuItem.from_dict(raw) for raw in self.items]
        return DevMenuConfig(
            project=ProjectConfig(
                name=self.proj_name,
                type=self.proj_type,
                icon=self.proj_icon,
                lang=self.proj_lang,
                timeout=int(self.proj_timeout),
            ),
            menus={"main": Menu(title="Menu Principal", items=menu_items)},
            profiles={},
            i18n={},
        )

    def _save(self) -> None:
        cfg = self._build_config()
        save_config(cfg, Path(CONFIG_FILE))

    # ── Boucle principale ─────────────────────────────────────────────────

    def run(self) -> bool:
        steps = [
            self.step_project,
            self.step_type,
            self.step_lang,
            self.step_items,
            self.step_confirm,
        ]
        idx = 0
        while 0 <= idx < len(steps):
            ok = steps[idx]()
            idx += 1 if ok else -1

        if idx >= len(steps):
            self._save()
            return True
        return False


# ════════════════════════════════════════════════════════════
# Points d'entrée
# ════════════════════════════════════════════════════════════


def _wizard_main(stdscr: object, edit: bool = False) -> bool:
    from devmenu.core.config import load_config

    existing: DevMenuConfig | None = None
    if edit:
        with suppress(Exception):
            existing = load_config(CONFIG_FILE)

    wizard = Wizard(stdscr, existing=existing)
    saved = wizard.run()
    curses.endwin()
    if saved:
        print(f"\n✅  .devmenu.json créé dans {Path.cwd()}\n")
    else:
        print("\n⚠️   Wizard annulé — aucun fichier créé.\n")
    return saved


def main() -> int:
    """Entry point : devmenu-wizard [--edit]"""

    import sys as _sys

    if (
        _platform.system() == "Windows"
        and not (_sys.stdin.isatty() and _sys.stdout.isatty())
    ):
        print("❌ Terminal interactif requis. Lance devmenu-wizard dans PowerShell/cmd.")
        return 1

    try:
        import curses as _curses
    except ImportError as err:
        print("❌ curses indisponible. Sous Windows : pip install windows-curses")
        raise SystemExit(1) from err

    edit = "--edit" in sys.argv

    try:
        result = _curses.wrapper(_wizard_main, edit=edit)
        return 0 if result else 1

    except KeyboardInterrupt:
        with suppress(Exception):
            _curses.endwin()
        print("\n⚠️   Wizard interrompu.\n")
        return 1

    except _curses.error as err:
        with suppress(Exception):
            _curses.endwin()

        if Path(CONFIG_FILE).exists():
            print("\n⚠️  Fin du wizard avec fermeture curses imparfaite, mais config créée.\n")
            return 0

        print("\n⚠️   Wizard annulé — aucun fichier créé.\n")
        print(f"Erreur curses: {err}")
        return 1
