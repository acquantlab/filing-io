"""The portal: every section has its own address, served as the one page, with the tabs that lead to each."""
import re
from pathlib import Path

from app_client import client

WEB = Path(__file__).parent.parent / "web"


def test_portal_pages_are_served():
    c = client()
    for path in ("/compare", "/compare?c=AAPL,MSFT&m=revenue", "/ask", "/library", "/a/0123456789abcdef?p=3"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert '<nav class="tabs"' in r.text and re.search(r'src="/static/v\d+/app\.js"', r.text), path
    tabs = re.findall(r'<a [^>]*data-nav="(\w+)"', c.get("/").text)
    assert tabs == ["home", "compare", "ask", "library"]


def test_home_has_no_footer_and_settings_hold_appearance():
    page = client().get("/").text
    assert 'class="foot"' not in page
    settings = page[page.index('<dialog id="settings"'):]
    assert 'id="opt-lang"' in settings and 'class="sel-theme"' in settings


def test_settings_close_sits_in_the_header_above_every_section():
    page = client().get("/").text
    settings = page[page.index('<dialog id="settings"'):page.index("</dialog>", page.index('<dialog id="settings"'))]
    head = settings[:settings.index('data-i18n="set_look"')]
    assert 'id="set-close"' in head                    # reachable without scrolling to the end
    assert settings.count('id="set-close"') == 1



def test_reader_has_no_lens_and_shows_every_figure_at_once():
    page = client().get("/").text
    assert not (WEB / "lens.js").exists()
    for gone in ("lens", "marks", "caption", "play", "restart", "r-counter", "pagebtn"):
        assert f'id="{gone}"' not in page, gone
    app = (WEB / "app.js").read_text(encoding="utf-8")
    for gone in ("targetSeconds", "class Director", "lens.js"):
        assert gone not in app, gone


def test_loading_lists_the_steps_and_polls_every_100_ms():
    page = client().get("/").text
    box = page[page.index('<section id="loading"'):page.index("</section>", page.index('<section id="loading"'))]
    assert 'id="load-steps"' in box and 'id="i-check"' in page
    app = (WEB / "app.js").read_text(encoding="utf-8")
    follow = app[app.index("async function follow(job)"):]
    follow = follow[:follow.index("\n}\n")]
    assert "await sleep(100)" in follow and "stepTo(j.step)" in follow


def test_compare_clears_every_figure_at_once():
    js = (WEB / "compare.js").read_text("utf-8")
    assert 'id="cmp-clear"' in js and 'tr("cmp_clear")' in js
    assert "data-unkey" in js                          # each figure can still be removed on its own


def test_every_file_of_the_page_has_the_version_in_its_address():
    """The browser keeps a file by its address. compare.js, imported by app.js, had the same one in every version:
    after an update the browser went on running the old one."""
    c = client()
    page = c.get("/").text
    files = re.findall(r'(?:src|href)="(/static/[^"]+)"', page)
    assert files and all(re.match(r"/static/v\d+/", f) for f in files), files
    base = re.search(r'src="(/static/v\d+/)app\.js"', page)[1]
    for js in WEB.glob("*.js"):
        r = c.get(base + js.name)
        assert r.status_code == 200 and r.content == js.read_bytes(), js.name
        # a relative import stays under the same version
        assert all(m.startswith("./") for m in re.findall(r'^import .* from "([^"]+)"', r.text, re.M)), js.name
    css = c.get(base + "app.css").text
    fonts = re.findall(r"url\((fonts/[^)]+)\)", css)
    assert fonts and all(c.get(base + f).status_code == 200 for f in fonts)
    assert c.get(base + "../server.py").status_code == 404


def test_typefaces_are_bundled_with_their_licences_and_the_logo_keeps_its_own():
    css = (WEB / "app.css").read_text("utf-8")
    notice = (WEB.parent / "NOTICE").read_text("utf-8")
    families = set(re.findall(r'@font-face \{ font-family: "([^"]+)"', css))
    assert families == {"Figtree", "EB Garamond", "Public Sans"}
    used = set(re.findall(r"url\(fonts/([^)]+)\)", css))
    assert used == {p.name for p in (WEB / "fonts").glob("*.woff2")}        # none missing, none left over
    for f in families:
        assert f in notice and (WEB / "fonts" / f"OFL-{f.replace(' ', '')}.txt").exists(), f
    logo = re.search(r"^\.brand \{[^}]*\}", css, re.M)[0]
    assert "var(--logo)" in logo and '--logo: "Public Sans"' in css and css.count("var(--logo)") == 1


def test_a_narrow_bar_drops_words_and_keeps_their_names():
    """The bar was wider than the window below about 1000 px: what loses its word must keep it as a title."""
    page = (WEB / "index.html").read_text("utf-8")
    css = (WEB / "app.css").read_text("utf-8")
    assert "function fitBar()" in (WEB / "app.js").read_text("utf-8")
    for level in "123":
        assert f'.bar[data-tight~="{level}"]' in css
    for name in ("home", "compare", "ask", "library"):
        assert re.search(rf'data-nav="{name}" data-i18n-title="nav_{name}"', page), name
    assert re.search(r'id="open-settings"[^>]*data-i18n-title="settings"', page)
