"""Frontend build files: pages are revalidated, other files keep default caching."""

from openclef.main import frontend_file, static_file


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


# --- Paths stay inside the build (openclef#98) --------------------------


def _build(tmp_path):
    root = tmp_path / "static"
    (root / "_app").mkdir(parents=True)
    (root / "index.html").write_text("<html></html>")
    (root / "_app" / "version.json").write_text("{}")
    (tmp_path / "secret.txt").write_text("not for the web")
    return root


def test_a_build_file_is_served(tmp_path):
    root = _build(tmp_path)
    assert frontend_file(root, "_app/version.json") == (root / "_app" / "version.json").resolve()


def test_client_routes_get_the_app_page(tmp_path):
    root = _build(tmp_path)
    assert frontend_file(root, "setlists/123").name == "index.html"
    assert frontend_file(root, "").name == "index.html"


def test_dot_dot_segments_never_leave_the_build(tmp_path):
    # The server decodes %2e and %2f before routing, so these all arrive
    # as plain `..` segments.
    root = _build(tmp_path)
    for path in ("../secret.txt", "_app/../../secret.txt", "./../secret.txt"):
        assert frontend_file(root, path) == root.resolve() / "index.html", path


def test_absolute_paths_never_leave_the_build(tmp_path):
    # `Path("/app/static") / "/etc/passwd"` is `/etc/passwd`.
    root = _build(tmp_path)
    secret = str((tmp_path / "secret.txt").resolve())
    assert frontend_file(root, secret) == root.resolve() / "index.html"


def test_a_symlink_out_of_the_build_is_not_followed(tmp_path):
    root = _build(tmp_path)
    (root / "escape.txt").symlink_to(tmp_path / "secret.txt")
    assert frontend_file(root, "escape.txt") == root.resolve() / "index.html"
