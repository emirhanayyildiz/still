import pytest

from timetrack import config as cfgmod
from timetrack import db
from timetrack.categories import UNCATEGORIZED, Categorizer, recategorize
from timetrack.sites import clean_title, extract_site, label_for, should_redact

CFG = cfgmod.config()


@pytest.fixture(scope="module")
def cat():
    return Categorizer()


@pytest.mark.parametrize("title,site", [
    ("(3) Never Gonna Give You Up - YouTube — Mozilla Firefox", "youtube.com"),
    ("funny cat #shorts - YouTube — Mozilla Firefox", "youtube.com/shorts"),
    ("[youtube.com/shorts] Some short — Mozilla Firefox", "youtube.com/shorts"),
    ("[www.youtube.com/watch] Some video — Mozilla Firefox", "youtube.com"),
    ("[old.reddit.com/r] r/python — Mozilla Firefox", "old.reddit.com"),
    ("Instagram — Mozilla Firefox", "instagram.com"),
    ("GitHub — Mozilla Firefox", "github.com"),
    ("Two Sum - LeetCode — Mozilla Firefox", "leetcode.com"),
    ("Claude — Mozilla Firefox", "claude.ai"),
    ("Some random blog — Mozilla Firefox", None),
])
def test_site_from_firefox_title(title, site):
    assert extract_site("firefox", title, CFG) == site


def test_non_browser_has_no_site():
    assert extract_site("kitty", "GitHub stuff", CFG) is None


def test_clean_title_strips_prefix_suffix_and_counters():
    assert clean_title("[youtube.com/watch] (12) Lecture 5 - YouTube — Mozilla Firefox") == "Lecture 5 - YouTube"


@pytest.mark.parametrize("device,app,title,site,expected", [
    ("laptop", "com.microsoft.VSCode", "main.py - lapse - Visual Studio Code", None, "Work/Code"),
    ("laptop", "kitty", "~/Projects", None, "Work/Code"),
    ("laptop", "electron", "Claude", None, "Work/Code"),
    ("laptop", "firefox", "x — Mozilla Firefox", "github.com", "Work/Code"),
    ("laptop", "firefox", "MIT 6.006 Lecture 1 - YouTube — Mozilla Firefox", "youtube.com", "Learning"),
    ("laptop", "firefox", "Python tutorial for beginners - YouTube", "youtube.com", "Learning"),
    ("laptop", "firefox", "Top 10 fails - YouTube", "youtube.com", "Learning"),
    ("laptop", "firefox", "Lofi beats - YouTube Music", "music.youtube.com", "Entertainment"),
    ("laptop", "firefox", "cat #shorts - YouTube", "youtube.com/shorts", "Social/Distraction"),
    ("laptop", "firefox", "Instagram", "instagram.com", "Social/Distraction"),
    ("laptop", "firefox", "Inbox - Gmail", "mail.google.com", "Communication"),
    ("phone", "com.instagram.android", "Instagram", None, "Social/Distraction"),
    ("phone", "com.whatsapp", "WhatsApp", None, "Communication"),
    ("phone", "com.google.android.youtube", "YouTube", None, "Learning"),
    ("laptop", "some.unknown.app", "whatever", None, UNCATEGORIZED),
])
def test_default_rules(cat, device, app, title, site, expected):
    assert cat.classify(device, app, title, site, CFG)[0] == expected


def test_scores_follow_category(cat):
    assert cat.classify("phone", "com.instagram.android", "", None, CFG) == ("Social/Distraction", -2)
    assert cat.classify("laptop", "kitty", "", None, CFG) == ("Work/Code", 2)


def test_first_matching_category_wins_and_rules_are_anded():
    c = Categorizer({"categories": [
        {"name": "A", "score": 1, "rules": [{"app": "firefox", "title": "docs"}]},
        {"name": "B", "score": -1, "rules": [{"app": "firefox"}]},
    ]})
    assert c.match({"app": "firefox", "title": "python docs"}) == ("A", 1)
    assert c.match({"app": "firefox", "title": "memes"}) == ("B", -1)


def test_unknown_rule_field_is_rejected():
    with pytest.raises(ValueError):
        Categorizer({"categories": [{"name": "A", "rules": [{"apps": "x"}]}]})


def test_labels():
    assert label_for("phone", "com.instagram.android", "", None, CFG) == "Instagram"
    assert label_for("phone", "com.example.coolapp", "", None, CFG) == "Coolapp"
    assert label_for("laptop", "electron", "Claude", None, CFG) == "Claude"
    assert label_for("laptop", "firefox", "x", "github.com", CFG) == "github.com"
    assert label_for("laptop", "com.microsoft.VSCode", "x", None, CFG) == "VS Code"


def test_redaction():
    assert should_redact("firefox", "Mozilla Firefox Private Browsing", CFG)
    assert should_redact("org.keepassxc.KeePassXC", "vault", CFG)
    assert not should_redact("firefox", "GitHub", CFG)


def test_recategorize_updates_rows(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.insert_session(conn, db.Session(0, 60, "laptop", "firefox", "Instagram — Mozilla Firefox"))
    db.insert_session(conn, db.Session(60, 120, "phone", "com.whatsapp", "WhatsApp", source="dumpsys"))
    changed = recategorize(conn, Categorizer(), CFG)
    assert changed == {"Social/Distraction": 1, "Communication": 1}
    rows = conn.execute("SELECT site, category, score FROM sessions ORDER BY start_ts").fetchall()
    assert tuple(rows[0]) == ("instagram.com", "Social/Distraction", -2)
    assert recategorize(conn, Categorizer(), CFG) == {}


def test_recategorize_leaves_afk_rows_alone(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.insert_session(conn, db.Session(0, 60, "laptop", "firefox", "Instagram — Mozilla Firefox"))
    db.insert_session(conn, db.Session(60, 120, "laptop", "firefox", "Instagram — Mozilla Firefox", afk=True))
    recategorize(conn, Categorizer(), CFG)
    afk = conn.execute("SELECT category, score FROM sessions WHERE afk = 1").fetchone()
    assert tuple(afk) == (None, None)


def test_add_rule_keeps_comments_and_takes_effect(tmp_path, monkeypatch):
    from timetrack import categories
    monkeypatch.setattr(cfgmod, "CONFIG_DIR", tmp_path)
    cfgmod.reload()
    path = categories.add_rule("Learning", "title", "^Some course page$")
    text = path.read_text()
    assert "# Category rules." in text and '{title: "^Some course page$"}' in text
    assert Categorizer().match({"title": "Some course page"}) == ("Learning", 1)
    categories.add_rule("Finance", "package", r"com\.example\.bank", score=0)
    assert Categorizer().match({"package": "com.example.bank"}) == ("Finance", 0)
    monkeypatch.undo()
    cfgmod.reload()


@pytest.mark.parametrize("title,site", [
    ("[127.0.0.1:8501] timetrack — Mozilla Firefox", "127.0.0.1"),
    ("[localhost:3000/app] Dev — Mozilla Firefox", "localhost"),
    ("[m.youtube.com/shorts] x — Mozilla Firefox", "youtube.com/shorts"),
])
def test_extension_prefix_variants(title, site):
    assert extract_site("firefox", title, CFG) == site


@pytest.mark.parametrize("app,title,project", [
    ("com.microsoft.VSCode", "main.py - lapse - Visual Studio Code", "lapse"),
    ("com.microsoft.VSCode", "● train.py - ocr-project - Visual Studio Code", "ocr-project"),
    ("com.microsoft.VSCode", "lapse - Visual Studio Code", "lapse"),
    ("kitty", "~/Projects/lapse: uv run pytest", "lapse"),
    ("kitty", "~", None),
    ("firefox", "main.py - lapse - Visual Studio Code", None),
])
def test_project_detection(app, title, project):
    from timetrack.sites import project_for
    assert project_for(app, title) == project


@pytest.mark.parametrize("pkg,expected", [
    ("app.revanced.android.youtube", "Learning"),
    ("com.android.chrome", "Browsing"),
    ("com.samsung.android.incallui", "Communication"),
    ("org.documentfoundation.libreoffice", "Work/Code"),
    ("com.lagradost.cloudstream3", "Entertainment"),
    ("com.google.android.apps.nbu.files", "Utilities"),
])
def test_s24_packages(cat, pkg, expected):
    assert cat.classify("phone", pkg, "", None, CFG)[0] == expected


def test_spotify_is_neutral_music_not_distracting():
    from timetrack.categories import Categorizer
    c = Categorizer()
    for device, app, site in (("phone", "com.spotify.music", None), ("laptop", "spotify", None),
                              ("laptop", "firefox", "open.spotify.com")):
        cat, score = c.classify(device, app, "", site, {})
        assert (cat, score) == ("Music", 0), (device, app, site, cat, score)
    # other streaming is still entertainment
    assert c.classify("phone", "com.netflix.mediaclient", "", None, {})[1] == -1
