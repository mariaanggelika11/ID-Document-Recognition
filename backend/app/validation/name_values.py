"""Compare printed name strings without choosing a cultural name order."""

import unicodedata


def name_key(value):
    text = unicodedata.normalize("NFC", value or "").replace("’", "'").replace("‘", "'")
    return " ".join(text.casefold().strip(" ,").split())


def same_name_characters(first, second):
    return name_key(first).replace(" ", "").replace(",", "") == name_key(second).replace(" ", "").replace(",", "")
