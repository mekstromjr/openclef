"""Frontend build files: pages are revalidated, other files keep default caching."""

from openclef.main import static_file


def test_pages_are_revalidated_on_every_load(tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<html></html>")
    assert static_file(page).headers["cache-control"] == "no-cache"


def test_other_files_keep_default_caching(tmp_path):
    asset = tmp_path / "favicon.svg"
    asset.write_text("<svg/>")
    assert "cache-control" not in static_file(asset).headers


def test_midi_sounds_are_cached_for_a_day(tmp_path):
    # Kept out of the service worker (openclef#95), so the browser cache
    # keeps the 8 MB soundfont between MIDI tracks.
    (tmp_path / "midi").mkdir()
    sounds = tmp_path / "midi" / "GeneralUserGS.sf3"
    sounds.write_bytes(b"RIFF")
    assert static_file(sounds).headers["cache-control"] == "max-age=86400"
