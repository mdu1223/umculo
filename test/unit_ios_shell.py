"""App 0.3.1 (issue #18): the app's offline copy of the page put `<script>window.__umcShell = true</script>` before the
page's doctype, which opens it in quirks (old-browser) mode. The marker now goes right after the doctype
(`WebShell.marked`). There's no Swift on the server, so this checks the source; the build is checked on the test Mac.
Usage: python3 test/unit_ios_shell.py"""
import os, re, sys
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "ios", "Umculo", "WebShell.swift")).read()
bad = []
if 'loadHTMLString("<script>window.__umcShell = true</script>" + page' in src:
    bad.append("the marker still goes before the doctype")
if "loadHTMLString(WebShell.marked(page)" not in src:
    bad.append("the kept page isn't loaded through WebShell.marked")
m = re.search(r"static func marked\(_ page: String\) -> String \{(.*?)\n    \}", src, re.S)
if not m or '"<!doctype"' not in m.group(1) or ".caseInsensitive" not in m.group(1) or "page[..<cut]) + tag" not in m.group(1):
    bad.append("WebShell.marked doesn't put the marker after the doctype")
for b in bad:
    print("FAIL", b)
print(f"IOS SHELL {'OK' if not bad else 'PROBLEMS'}")
sys.exit(1 if bad else 0)
