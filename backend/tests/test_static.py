"""Frontend build files: pages are revalidated, other files keep default caching."""

from openclef.main import frontend_file, static_file


def test_pages_are_revalidated_on_every_load(tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<html></html>")
    assert static_file(tmp_path, page).headers["cache-control"] == "no-cache"


def test_other_files_keep_default_caching(tmp_path):
    asset = tmp_path / "favicon.svg"
    asset.write_text("<svg/>")
    assert "cache-control" not in static_file(tmp_path, asset).headers


def test_midi_files_are_kept_a_year_under_their_versioned_folder(tmp_path):
    # Kept out of the service worker (openclef#95), so the browser cache
    # keeps the 8 MB soundfont between MIDI tracks. The folder name changes
    # with the synthesizer or the sounds, so the files never change in place.
    folder = tmp_path / "midi" / "4.4.13-e2ed326ff44d"
    folder.mkdir(parents=True)
    for name in ("GeneralUserGS.sf3", "spessasynth_processor.min.js"):
        (folder / name).write_bytes(b"x")
        headers = static_file(
            tmp_path, frontend_file(tmp_path, f"midi/{folder.name}/{name}")
        ).headers
        assert headers["cache-control"] == "public, max-age=31536000, immutable"


def test_only_the_midi_folder_is_kept_a_year(tmp_path):
    # A file merely named like the folder elsewhere keeps default caching.
    (tmp_path / "docs" / "midi").mkdir(parents=True)
    other = tmp_path / "docs" / "midi" / "notes.txt"
    other.write_text("x")
    assert "cache-control" not in static_file(tmp_path, other).headers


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
