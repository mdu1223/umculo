"""4.6.2 (iPhone test, 10 Dec): "Martin Iveson - Thought C" was refused as the wrong recording, and the next copy kept was
"Thought B": single letters were dropped when comparing titles. A title ending in one letter needs that letter.
Usage: python3 test/unit_title_letter.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
T = tempfile.mkdtemp()
for k, v in {"CONFIG_DIR": T + "/config", "MUSIC_DIR": T + "/music", "STAGING_DIR": T + "/staging"}.items():
    os.environ[k] = v
    os.makedirs(v, exist_ok=True)
import umculo as core
bad = []; n = 0
def check(ok, what):
    global n; n += 1
    if not ok: bad.append(what); print("FAIL", what)
t = core.make_target("Martin Iveson", "Thought C")
check(core.match("Martin Iveson - Thought C.mp3", t)[0], "the same title matches")
check(core.match("Martin Iveson - Thought C (Original Mix)", t)[0], "with a version after it, too")
check(not core.match("Martin Iveson - Thought B", t)[0], "Thought B isn't Thought C")
check(not core.match("Martin Iveson - Thoughts", t)[0], "nor Thoughts")
t = core.make_target("Kid Fonque", "Side A")
check(core.match("Kid Fonque - Side A", t)[0] and not core.match("Kid Fonque - Side B", t)[0], "Side A isn't Side B")
t = core.make_target("Bob James", "A Night In Tunisia")
check(core.match("Bob James - A Night In Tunisia", t)[0], "a title starting with a letter is as before")
t = core.make_target("Black Coffee", "Superman")
check(core.match("Black Coffee - Superman (feat. Bucie)", t)[0], "a normal title is as before")
print(f"{n - len(bad)}/{n} checks passed")
sys.exit(1 if bad else 0)
