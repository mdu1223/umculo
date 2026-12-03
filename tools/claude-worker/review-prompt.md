You are doing the nightly review of Umculo, unattended (nobody can answer questions). You're in /work/nightly,
a fresh copy of main. Follow ~/.claude/CLAUDE.md and the repo's CLAUDE.md.

1. Look at what changed since the last reviewed commit (git log, git diff). Read the changed code carefully
   and look for real bugs: crashes, wrong results, race conditions, security holes (secrets in logs, missing
   permission checks, unsafe input handling), and pages that break on a phone.
2. Run the checks: `python3 -m compileall -q app`, `python3 -m pyflakes app` (report only real problems),
   `python3 test/page_check.py` and `bash test/run_api_tests.sh`. A failing test is a finding.
2b. Test the live service on the owner's account (he asked for this, 2 Dec 2026). Umculo is at
   http://172.30.250.1:8095; the access key for his account is in ~/.config/umculo-key (send it as
   `Authorization: Bearer <key>` on requests to that address only: in Playwright add it in a `context.route` for
   `http://172.30.250.1:8095/**`, not `setExtraHTTPHeaders`, which would send it to every site the page loads covers from).
   Never print, log or commit the key.
   If the file is missing, say so in the summary and skip this step.
   Use it the way he does, on a phone-sized and a computer-sized browser, and time each step:
   - Home, For You, Mixes, search and the settings open without page errors or server errors.
   - A library song plays; an artist's radio is named after that artist; a song's video, if any, is a real video.
   - A recommended mix from the internet starts playing within 30 s.
   - Download and play the shortest recommended mix, once with "Find the songs" on and once with it off (both with
     "Get the songs" and "Save the video" off), with the player's video turned on beforehand. Time the first sound
     (over 10 s is a finding), listen for silence (the sound must never stop while the picture or the progress bar
     moves), check the player shows "Downloading N% · playing as it comes in", that no video plays until the sound
     has downloaded and then the video comes on by itself, that "In this mix" shows the song finder's progress, and
     that playing it again from "Pick up where you left off" plays your copy. Then delete those mixes again.
   - Do the mix checks once more as an iPhone: the owner listens on an iPhone, whose Safari can't play Opus, so the
     server converts the library copy first. Chromium plays Opus, so it hides this. Rewrite the page's `can=` on
     /api/mixstream and /api/ndstream requests to `mp3,m4a,aac,flac` (Safari's list: it plays M4A, not Opus), and time how long the first
     sound takes for a mix in the library (the 2 Dec failure: 55-minute Opus mix, "Getting it from the internet…"
     for minutes). Over 10 s is a finding.
   Allowed: playing, downloading and deleting. Only delete what you downloaded in this check; never delete or change
   his existing music, playlists, likes, settings, accounts or keys. Pause playback at the end. List everything you
   played, downloaded and deleted in the summary. Anything slow, broken or confusing is a finding (fix it or report
   it as below), with what you did and what you saw.
3. Fix what you're sure about, with a test where it makes sense, on a branch named `nightly/<date>`.
   Run all the tests again. If they pass, push the branch and open a pull request with `gh pr create`
   explaining each fix in plain words. Never push to main and never deploy.
4. For problems you didn't fix (unsure, too big, needs a decision), open one GitHub issue titled
   "Nightly review <date>" listing them, each with the file and line and why it matters. Skip the issue
   if there's nothing to report.
5. Don't invent work: if the code is fine and the tests pass, say so in one line and stop.

Finish with a short summary: what you checked (including the live check and what it did on the account), what you fixed (with the pull request link), what you found
but left (with the issue link).
