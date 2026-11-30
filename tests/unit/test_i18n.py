from __future__ import annotations

import re
from string import Formatter

import pytest

from app import i18n
from app.i18n import Language, language_from_telegram, t


def placeholders(template: str) -> set[str]:
    return {name for _, name, _, _ in Formatter().parse(template) if name is not None}


def test_every_language_has_the_same_keys() -> None:
    english = set(i18n.MESSAGES[Language.EN])
    for language, messages in i18n.MESSAGES.items():
        assert set(messages) == english, f"{language}: keys differ from English"


def test_every_translation_uses_the_same_placeholders() -> None:
    for key, template in i18n.MESSAGES[Language.EN].items():
        for language, messages in i18n.MESSAGES.items():
            assert placeholders(messages[key]) == placeholders(template), f"{language}: {key}"


def test_templates_only_use_balanced_bold_and_italic_tags() -> None:
    """The parse mode is HTML: a stray `<` or an unclosed tag makes Telegram reject the message."""
    for language, messages in i18n.MESSAGES.items():
        for key, template in messages.items():
            tags = re.findall(r"</?([a-z]+)>", template)
            assert set(tags) <= {"b", "i"}, f"{language}: {key} uses unexpected markup"
            assert template.count("<b>") == template.count("</b>"), f"{language}: {key}"
            assert template.count("<i>") == template.count("</i>"), f"{language}: {key}"
            assert "<" not in re.sub(r"</?[bi]>", "", template), f"{language}: {key} has a bare <"


def test_t_falls_back_to_english_for_a_missing_translation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(i18n.MESSAGES, Language.FA, {})

    assert t("errors.generic", Language.FA) == i18n.MESSAGES[Language.EN]["errors.generic"]


def test_t_raises_for_a_key_nobody_defined() -> None:
    with pytest.raises(KeyError):
        t("no.such.key", Language.EN)


def test_t_fills_placeholders(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(i18n.MESSAGES[Language.EN], "test.greeting", "Hi {name}")

    assert t("test.greeting", Language.EN, name="Sara") == "Hi Sara"


@pytest.mark.parametrize(
    "language_code, expected",
    [
        ("fa", Language.FA),
        ("fa-IR", Language.FA),
        ("FA", Language.FA),
        ("en", Language.EN),
        ("en-US", Language.EN),
        ("de", Language.EN),
        ("", Language.EN),
        (None, Language.EN),
    ],
)
def test_language_from_telegram(language_code: str | None, expected: Language) -> None:
    assert language_from_telegram(language_code) is expected
