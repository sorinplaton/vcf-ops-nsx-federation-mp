"""The install runbook, docs/INSTALL-RUNBOOK.html and its French version.

The runbook is one HTML page to open in a browser: the reader types the names of the site once and every command
is filled in. The two languages must give the same commands, the page must load nothing from the network (it is
read on sites without Internet access), and its release must be the one the quick guide names."""
import os
import re
from html.parser import HTMLParser

from conftest import ROOT

DOCS = os.path.join(ROOT, "docs")
EN = os.path.join(DOCS, "INSTALL-RUNBOOK.html")
FR = os.path.join(DOCS, "INSTALL-RUNBOOK.fr.html")


class Page(HTMLParser):
    """Collects the command templates, the inline templates, the ids of the steps and what the page loads."""

    def __init__(self):
        super().__init__()
        self.commands, self.inline, self.steps, self.loads, self.keys = [], [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-t" in a:
            (self.commands if tag == "pre" else self.inline).append(a["data-t"])
        if tag == "section" and a.get("id"):
            self.steps.append(a["id"])
        if tag == "input" and a.get("data-key"):
            self.keys.append((a["data-key"], a.get("value")))
        if tag in ("link", "img", "iframe") or (tag == "script" and a.get("src")):
            self.loads.append((tag, a.get("href") or a.get("src")))


def read(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    page = Page()
    page.feed(text)
    return text, page


def without_comments(command):
    """A command block without its shell comments, which are translated."""
    return "\n".join(line.split("  # ")[0].rstrip() for line in command.split("\n"))


def test_both_languages_give_the_same_commands():
    _, en = read(EN)
    _, fr = read(FR)
    assert len(en.commands) >= 8
    assert [without_comments(c) for c in en.commands] == [without_comments(c) for c in fr.commands]
    assert en.inline == fr.inline
    assert en.steps == fr.steps and {"a1", "a2", "s1", "s2", "s3", "s4", "s5", "s6"} <= set(en.steps)
    assert en.keys == fr.keys and len(en.keys) == 8  # the same fields, with the same example values


def test_the_page_loads_nothing_from_the_network():
    for path in (EN, FR):
        text, page = read(path)
        assert page.loads == [], path
        assert "@import" not in text and "url(" not in text, path
        assert "fetch(" not in text and "XMLHttpRequest" not in text, path


def test_every_placeholder_has_a_field():
    for path in (EN, FR):
        _, page = read(path)
        fields = {k for k, _ in page.keys}
        used = set(re.findall(r"\[\[([A-Z_]+)\]\]", "\n".join(page.commands + page.inline)))
        assert used and used <= fields, (path, used - fields)


def test_the_runbook_names_the_release_of_the_quick_guide():
    with open(os.path.join(DOCS, "INSTALL-QUICK.md"), encoding="utf-8") as f:
        quick = f.read()
    release = re.search(r"^RELEASE=(\d+\.\d+\.\d+)", quick, re.M).group(1)
    pak = re.search(r"NSXFederation_\d+\.\d+\.\d+\.pak", quick).group(0)
    for path in (EN, FR):
        text, page = read(path)
        commands = "\n".join(page.commands)
        assert set(re.findall(r"^RELEASE=(\S+)", commands, re.M)) == {release}, path
        assert set(re.findall(r"NSXFederation_\d+\.\d+\.\d+\.pak", text)) == {pak}, path
        assert release in re.search(r"<title>(.*?)</title>", text).group(1), path


def test_both_languages_give_the_same_two_digests():
    digests = []
    for path in (EN, FR):
        text, _ = read(path)
        digests.append(sorted(set(re.findall(r"sha256:[0-9a-f]{64}", text))))
    assert digests[0] == digests[1] and len(digests[0]) == 2  # the adapter image and the pack image


def test_the_guides_link_to_the_runbook():
    for guide, runbook in (("INSTALL-QUICK.md", "INSTALL-RUNBOOK.html"), ("INSTALL-QUICK.fr.md", "INSTALL-RUNBOOK.fr.html"),
                           ("INSTALL-ENTERPRISE.md", "INSTALL-RUNBOOK.html"),
                           ("INSTALL-ENTERPRISE.fr.md", "INSTALL-RUNBOOK.fr.html")):
        with open(os.path.join(DOCS, guide), encoding="utf-8") as f:
            assert f"]({runbook})" in f.read(), guide
