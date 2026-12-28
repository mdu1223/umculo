#!/bin/bash
# Runs the API test suites against a fresh Umculo with made-up sample music and mock services.
# Needs: python3, ffmpeg, mutagen, segno, shazamio, curl.  Usage: bash test/run_api_tests.sh
cd "$(dirname "$0")/.." || exit 1
OUT=${TMPDIR:-/tmp}/umculo-tests; FAIL=0
run() {  # name, port, command...
  local name=$1 port=$2; shift 2; local S=$OUT/$name
  bash test/v20_env.sh "$S" "$port" >/dev/null 2>&1
  for i in $(seq 60); do grep -q "library scan" "$S/app.log" 2>/dev/null && break; sleep 0.5; done
  local all r; all=$("$@" "$S" 2>&1 | grep -v "^Unclosed\|^client_session"); r=$(echo "$all" | tail -1)
  kill $(cat "$S/pids" 2>/dev/null) 2>/dev/null; sleep 1
  case "$r" in *OK*) echo "PASS $name: $r";; *) echo "FAIL $name: $r"; echo "$all" | tail -40 | sed 's/^/    /'; FAIL=1;; esac
}
python3 test/page_check.py || FAIL=1
if python3 test/unit_same_recording.py >/dev/null 2>&1; then echo "PASS same-recording"; else echo "FAIL same-recording"; FAIL=1; fi
if python3 test/unit_versions_fix.py >/dev/null 2>&1; then echo "PASS versions-fix"; else echo "FAIL versions-fix"; python3 test/unit_versions_fix.py; FAIL=1; fi
if python3 test/unit_song_merge.py >/dev/null 2>&1; then echo "PASS song-merge"; else echo "FAIL song-merge"; python3 test/unit_song_merge.py; FAIL=1; fi
if python3 test/unit_find_first.py >/dev/null 2>&1; then echo "PASS find-first"; else echo "FAIL find-first"; python3 test/unit_find_first.py; FAIL=1; fi
if python3 test/unit_find_resume.py >/dev/null 2>&1; then echo "PASS find-resume"; else echo "FAIL find-resume"; python3 test/unit_find_resume.py | tail -8; FAIL=1; fi
if python3 test/unit_radio_owned.py >/dev/null 2>&1; then echo "PASS radio-owned"; else echo "FAIL radio-owned"; python3 test/unit_radio_owned.py | tail -8; FAIL=1; fi
if python3 test/unit_ydl_plugins.py >/dev/null 2>&1; then echo "PASS ydl-plugins"; else echo "FAIL ydl-plugins"; python3 test/unit_ydl_plugins.py | tail -8; FAIL=1; fi
if python3 test/unit_song_video_pick.py >/dev/null 2>&1; then echo "PASS song-video-pick"; else echo "FAIL song-video-pick"; python3 test/unit_song_video_pick.py | tail -8; FAIL=1; fi
if timeout 300 python3 test/unit_mixget.py >/dev/null 2>&1; then echo "PASS mixget"; else echo "FAIL mixget"; timeout 300 python3 test/unit_mixget.py | tail -8; FAIL=1; fi
if timeout 120 python3 test/unit_sent_as_is.py >/dev/null 2>&1; then echo "PASS sent-as-is"; else echo "FAIL sent-as-is"; timeout 120 python3 test/unit_sent_as_is.py | tail -8; FAIL=1; fi
if python3 test/unit_signin_log.py >/dev/null 2>&1; then echo "PASS signin-log"; else echo "FAIL signin-log"; python3 test/unit_signin_log.py | tail -8; FAIL=1; fi
if python3 test/unit_room_key.py >/dev/null 2>&1; then echo "PASS room-key"; else echo "FAIL room-key"; python3 test/unit_room_key.py | tail -8; FAIL=1; fi
if python3 test/unit_family_delete.py >/dev/null 2>&1; then echo "PASS family-delete"; else echo "FAIL family-delete"; python3 test/unit_family_delete.py | tail -8; FAIL=1; fi
if python3 test/unit_family_owned.py >/dev/null 2>&1; then echo "PASS family-owned"; else echo "FAIL family-owned"; python3 test/unit_family_owned.py | tail -8; FAIL=1; fi
if timeout 60 python3 test/unit_mixfeed_cache.py >/dev/null 2>&1; then echo "PASS mixfeed-cache"; else echo "FAIL mixfeed-cache"; timeout 60 python3 test/unit_mixfeed_cache.py | tail -8; FAIL=1; fi
if python3 test/unit_iphone_copies.py >/dev/null 2>&1; then echo "PASS iphone-copies"; else echo "FAIL iphone-copies"; python3 test/unit_iphone_copies.py | tail -8; FAIL=1; fi
if python3 test/unit_delete_gets.py >/dev/null 2>&1; then echo "PASS delete-gets"; else echo "FAIL delete-gets"; python3 test/unit_delete_gets.py | tail -8; FAIL=1; fi
if python3 test/unit_title_letter.py >/dev/null 2>&1; then echo "PASS title-letter"; else echo "FAIL title-letter"; python3 test/unit_title_letter.py | tail -8; FAIL=1; fi
if python3 test/unit_list_maker.py >/dev/null 2>&1; then echo "PASS list-maker"; else echo "FAIL list-maker"; python3 test/unit_list_maker.py | tail -8; FAIL=1; fi
if python3 test/unit_features470.py >/dev/null 2>&1; then echo "PASS features470"; else echo "FAIL features470"; python3 test/unit_features470.py | tail -8; FAIL=1; fi
if python3 test/unit_kept_once.py >/dev/null 2>&1; then echo "PASS kept-once"; else echo "FAIL kept-once"; python3 test/unit_kept_once.py | tail -8; FAIL=1; fi
if python3 test/unit_clientlog.py >/dev/null 2>&1; then echo "PASS clientlog"; else echo "FAIL clientlog"; python3 test/unit_clientlog.py | tail -8; FAIL=1; fi
if python3 test/unit_song_cover.py >/dev/null 2>&1; then echo "PASS song-cover"; else echo "FAIL song-cover"; python3 test/unit_song_cover.py | tail -8; FAIL=1; fi
if python3 test/unit_internet_stream.py >/dev/null 2>&1; then echo "PASS internet-stream"; else echo "FAIL internet-stream"; python3 test/unit_internet_stream.py | tail -8; FAIL=1; fi
if timeout 120 python3 test/unit_fixes4101.py >/dev/null 2>&1; then echo "PASS fixes-4101"; else echo "FAIL fixes-4101"; timeout 120 python3 test/unit_fixes4101.py | tail -18; FAIL=1; fi
if timeout 60 python3 test/unit_person_gone.py >/dev/null 2>&1; then echo "PASS person-gone"; else echo "FAIL person-gone"; timeout 60 python3 test/unit_person_gone.py | tail -8; FAIL=1; fi
if python3 test/unit_mixdates.py >/dev/null 2>&1; then echo "PASS mixdates"; else echo "FAIL mixdates"; python3 test/unit_mixdates.py | tail -8; FAIL=1; fi
if python3 test/unit_ios_shell.py >/dev/null 2>&1; then echo "PASS ios-shell"; else echo "FAIL ios-shell"; python3 test/unit_ios_shell.py | tail -8; FAIL=1; fi
if python3 test/unit_mixtidy_radio.py >/dev/null 2>&1; then echo "PASS mixtidy-radio"; else echo "FAIL mixtidy-radio"; python3 test/unit_mixtidy_radio.py | tail -8; FAIL=1; fi
if python3 test/unit_stream_start.py >/dev/null 2>&1; then echo "PASS stream-start"; else echo "FAIL stream-start"; python3 test/unit_stream_start.py | tail -8; FAIL=1; fi
if timeout 200 python3 test/unit_hls.py >/dev/null 2>&1; then echo "PASS hls"; else echo "FAIL hls"; timeout 200 python3 test/unit_hls.py | tail -8; FAIL=1; fi
if python3 test/unit_like_mix_song.py >/dev/null 2>&1; then echo "PASS like-mix-song"; else echo "FAIL like-mix-song"; python3 test/unit_like_mix_song.py | tail -8; FAIL=1; fi
if python3 test/unit_ytsignin.py >/dev/null 2>&1; then echo "PASS ytsignin"; else echo "FAIL ytsignin"; python3 test/unit_ytsignin.py | tail -8; FAIL=1; fi
if python3 test/unit_ydl_cookies.py >/dev/null 2>&1; then echo "PASS ydl-cookies"; else echo "FAIL ydl-cookies"; python3 test/unit_ydl_cookies.py 2>&1 | grep -av WARNING | tail -8; FAIL=1; fi
if python3 test/unit_speakers_down.py >/dev/null 2>&1; then echo "PASS speakers-down"; else echo "FAIL speakers-down"; python3 test/unit_speakers_down.py | tail -8; FAIL=1; fi
if python3 test/unit_ready_copy.py >/dev/null 2>&1; then echo "PASS ready-copy"; else echo "FAIL ready-copy"; python3 test/unit_ready_copy.py | tail -8; FAIL=1; fi
if python3 test/unit_mix_library_copy.py >/dev/null 2>&1; then echo "PASS mix-library-copy"; else echo "FAIL mix-library-copy"; python3 test/unit_mix_library_copy.py | tail -8; FAIL=1; fi
if python3 test/unit_new_job.py >/dev/null 2>&1; then echo "PASS new-job"; else echo "FAIL new-job"; python3 test/unit_new_job.py; FAIL=1; fi
if python3 test/unit_owned_lock.py >/dev/null 2>&1; then echo "PASS owned-lock"; else echo "FAIL owned-lock"; python3 test/unit_owned_lock.py; FAIL=1; fi
if python3 test/unit_finder_save.py >/dev/null 2>&1; then echo "PASS finder-save"; else echo "FAIL finder-save"; python3 test/unit_finder_save.py; FAIL=1; fi
if python3 test/unit_proxy_refused.py >/dev/null 2>&1; then echo "PASS proxy-refused"; else echo "FAIL proxy-refused"; python3 test/unit_proxy_refused.py; FAIL=1; fi
run api      8098 python3 test/v20_api.py 8098 mdu ndpass
run family   8099 python3 test/v20_family.py 8099
run api21    8100 python3 test/v21_api.py 8100 mdu ndpass
run family22 8101 python3 test/v22_family.py 8101
run security 8102 python3 test/v23_security.py 8102
run cook     8103 python3 test/v24_cook.py 8103
run video    8104 python3 test/v26_video.py 8104
TEST_SHAZAM=1 run player 8105 python3 test/v27_player.py 8105
run together 8106 python3 test/v28_together.py 8106
GIGS_API=http://127.0.0.1:11107 run life 8107 python3 test/v29_life.py 8107
INBOX_EVERY=2 SLSK_WATCH_EVERY=1 SLSK_OFF_AFTER=2 SLSK_CANARY_EVERY=1 SLSK_SUSPECT_AFTER=1 run sources 8108 python3 test/v30_sources.py 8108
TEST_SHAZAM=1 TEST_MIXES=$PWD/test/mixes_fixture.json run mixfeed 8110 python3 test/v31_mixfeed.py 8110
run versions  8111 python3 test/v32_versions.py 8111
run loudness 8112 python3 test/v33_loudness.py 8112
run playlists 8113 python3 test/v34_playlists.py 8113
run mixcovers 8114 python3 test/v35_mixcovers.py 8114
exit $FAIL
