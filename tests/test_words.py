import ast
import re
from pathlib import Path

from words import SPANISH, translate

APP = Path(__file__).parent.parent / "app"
PANEL = (APP / "static/app.js").read_text()


def server_texts():
    """Messages of errors: what a person may read outside the log."""
    for path in APP.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if (
                isinstance(node, ast.Call)
                and getattr(node.func, "id", "") == "ValueError"
                and node.args
            ):
                text = node.args[0]
                if isinstance(text, ast.Constant):
                    yield text.value


def test_every_text_has_a_translation():
    used = {
        ast.literal_eval(found)
        for found in re.findall(r'\bt\(\s*("(?:[^"\\]|\\.)*")', PANEL)
    }
    assert len(used) > 300
    assert used - set(SPANISH) == set()
    assert set(server_texts()) - set(SPANISH) == set()


def test_translations_keep_their_blanks():
    assert [k for k, v in SPANISH.items() if k.count("{}") != v.count("{}")] == []
    assert len(set(SPANISH.values())) == len(SPANISH)


def test_server_answers_in_the_language_of_the_reader():
    text = "No connection. Next attempt in 5 s."
    assert translate(text, "en") == text
    assert translate(text, None) == text
    assert translate(text, "es-419") == "Sin conexión. Nuevo intento en 5 s."
    assert translate("Lobby", "es") == "Lobby"
