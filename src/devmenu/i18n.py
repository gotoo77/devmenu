"""
devmenu.i18n
------------
Internationalisation légère.
Les traductions viennent de DevMenuConfig.i18n (chargé depuis le JSON),
complétées automatiquement par DEFAULT_I18N si des clés manquent.
"""

from __future__ import annotations

from devmenu.core.constants import DEFAULT_I18N


class I18n:
    """
    Traducteur simple clé → chaîne avec support des paramètres nommés.

    Usage :
        i18n = I18n(config)
        i18n.t("FAILURE", code=1)   # → "Échec (code 1)."
        i18n.t("UNKNOWN_KEY")       # → "UNKNOWN_KEY" (fallback = la clé elle-même)
    """

    def __init__(self, lang: str, translations: dict[str, str]) -> None:
        self.lang = lang
        self._translations = translations

    @classmethod
    def from_config(cls, config: object) -> I18n:
        """
        Construit un I18n à partir d'un DevMenuConfig.
        Complète les clés manquantes avec DEFAULT_I18N.
        """
        from devmenu.core.models import DevMenuConfig

        assert isinstance(config, DevMenuConfig)

        lang = config.project.lang
        base = dict(DEFAULT_I18N.get(lang, DEFAULT_I18N.get("fr", {})))
        user = config.i18n.get(lang, {})
        # Les clés utilisateur écrasent les défauts
        merged = {**base, **user}
        return cls(lang=lang, translations=merged)

    def t(self, key: str, **kwargs: object) -> str:
        """Retourne la traduction de 'key', formatée avec kwargs."""
        text = self._translations.get(key, key)
        if not kwargs:
            return text
        try:
            return text.format(**kwargs)
        except (KeyError, ValueError):
            return text

    def set_lang(self, lang: str, translations: dict[str, str]) -> None:
        """Met à jour la langue à chaud (utilisé par action_switch_language)."""
        self.lang = lang
        self._translations = translations
