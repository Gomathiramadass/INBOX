"""Static guards for the single-file frontend.

These exist because a broken JS string in InboxPilot.html silently kills the
entire app script: the landing page still renders, but every click falls back
to the browser default (the page scrolls) because no listeners were attached.
Run on every test suite so that can never ship unnoticed again.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HTML_PATH = Path(__file__).resolve().parents[2] / "InboxPilot.html"


def _scripts(html: str) -> list[str]:
    return re.findall(
        r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I
    )


@pytest.fixture(scope="module")
def html() -> str:
    assert HTML_PATH.is_file(), f"Frontend not found at {HTML_PATH}"
    return HTML_PATH.read_text(encoding="utf-8")


def test_frontend_exists_and_has_app_script(html: str) -> None:
    blocks = _scripts(html)
    assert len(blocks) >= 5
    assert any("document.addEventListener('click'" in b for b in blocks)


def test_frontend_route_disables_stale_cache() -> None:
    app_init = HTML_PATH.parent / "backend" / "app" / "__init__.py"
    source = app_init.read_text(encoding="utf-8")
    assert 'response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"' in source


def test_every_inline_script_parses(tmp_path: Path, html: str) -> None:
    """Compile each inline block as a classic script, like a browser does.

    ``node --check`` wraps files as CommonJS, which wrongly allows a top-level
    ``return``; ``vm.Script`` does not, so it matches browser behaviour.
    """
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed; cannot syntax-check the frontend")

    checker = (
        "const vm=require('vm'),fs=require('fs');"
        "const code=fs.readFileSync(process.argv[1],'utf8');"
        "try{new vm.Script(code,{filename:process.argv[1]})}"
        "catch(e){console.error(e.message);process.exit(1)}"
    )

    blocks = _scripts(html)
    failures: list[str] = []
    for index, code in enumerate(blocks, 1):
        target = tmp_path / f"block_{index}.js"
        target.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [node, "-e", checker, str(target)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            failures.append(f"block {index}:\n{proc.stderr.strip()}")

    assert not failures, "Frontend JS does not parse:\n\n" + "\n\n".join(failures)


def test_every_data_a_action_has_a_handler(html: str) -> None:
    actions = set(re.findall(r'data-a="([a-zA-Z0-9_-]+)"', html))
    assert actions, "no data-a actions found"
    handlers = set(re.findall(r"a\s*===\s*'([a-zA-Z0-9_-]+)'", html))
    handlers |= set(re.findall(r'a\s*===\s*"([a-zA-Z0-9_-]+)"', html))
    missing = sorted(actions - handlers)
    assert not missing, f"buttons with no click handler: {missing}"


def test_settings_and_connect_renderers_use_exported_user_helper(html: str) -> None:
    """Settings/onboarding renderers must use the exported auth helper."""
    assert "window.currentUser().name" in html
    # View renderers execute outside the auth IIFE. Bare currentUser() threw
    # ReferenceError and made Settings (including Gmail Connect) unusable.
    settings_start = html.index("V.settings=()=>{")
    settings_end = html.index("// ── Train screen", settings_start)
    settings_source = html[settings_start:settings_end]
    assert "${currentUser().name}" not in settings_source
    onboard_start = html.index("V.onboard=()=>")
    onboard_end = html.index("V.onboardP=", onboard_start)
    onboard_source = html[onboard_start:onboard_end]
    assert "${currentUser().name}" not in onboard_source


def test_frontend_api_uses_current_origin_by_default(html: str) -> None:
    assert 'location.origin + "/api/v1"' in html


def test_compose_send_calls_the_backend(html: str) -> None:
    # The composer used to show "Sent" without sending anything.
    assert "api('/messages/send'" in html
    assert "if(DEMO){" in html


def test_send_reconnects_google_and_resumes(html: str) -> None:
    """A send without gmail.send must reopen consent, then finish the send."""
    assert "function gmailSendConsent(" in html
    assert "async function resumePendingSend()" in html
    assert "err.code==='send_scope_missing'" in html
    assert "err.code==='no_account'" in html
    assert "ip_pending_send" in html
    # An abandoned consent screen must never send an old message later.
    assert "15*60*1000" in html


def test_empty_inbox_guides_missing_gmail_connection(html: str) -> None:
    """A login with no Gmail must say so instead of looking like zero mail."""
    assert "const noGmail=()=>" in html
    assert "Connect Gmail to load your real inbox." in html
    assert "!hasLiveGoogle()?noGmail()" in html


def test_onboarding_sync_finishes_and_never_locks_navigation(html: str) -> None:
    """Sync step must always reach 100%, keep Back clickable, and never loop.

    draw() calls V.onboardP on every render, so a completed poll used to restart
    itself through loadAccounts()/loadMail() and pin the UI on step 3. The
    terminal syncDone flag and a single interval stop that cycle.
    """
    assert "const finishOnboardSync=(msg,refresh)=>{" in html
    assert "S.syncDone=1;S.syncPending=0;S.syncJob=null;stopOnboardSync();" in html
    assert "if(S.v!=='onboard'||S.ob!==2||S.syncDone)return;" in html
    assert "if(ST.iv)return;" in html
    # Every failure/timeout path unlocks Continue instead of leaving it disabled.
    start = html.index("V.onboardP_tick=()=>{")
    end = html.index("/* palette + shortcuts */", start)
    tick = html[start:end]
    assert tick.count("finishOnboardSync(") >= 6
    assert "S.syncTries>=45" in tick
    assert "S.syncTries>=5" in tick
    # Back always decrements and leaves the sync step; it is never disabled.
    assert "if(k==='back'){S.ob=Math.max(0,S.ob-1);if(S.ob!==2)stopOnboardSync()}" in html
    # The loading UI is a real animated spinner + progress bar updated in place.
    assert 'id="sp"' in html and "PIL('lg')" in html
    assert 'id="sbi"' in html and "sb.style.width=pct+'%'" in html
    assert "sp.hidden=pct>=100" in html and "b.disabled=pct<100" in html


def test_settings_sync_polls_without_redrawing_the_page(html: str) -> None:
    """Settings sync updates the button/note in place instead of draw() per tick."""
    assert "function paintSync(id)" in html
    assert "const isSyncing = st =>" in html
    handler_start = html.index("if(a==='gsync'){")
    handler_end = html.index("if(a==='gdisconnect')", handler_start)
    handler = html[handler_start:handler_end]
    assert "paintSync(id)" in handler
    assert "pollJob(" in handler
    assert "draw()" not in handler
    assert "setInterval(" not in handler
    # Expired in-memory jobs stop the poll instead of holding the button 60s.
    assert 'err.status === 404' in html
    assert 'The sync job was not found.' in html


def test_cookie_banner_never_covers_workspace_controls(html: str) -> None:
    """On mobile the fixed cookie banner intercepted Continue/Back clicks."""
    assert "body.inws .cookie-banner{display:none!important}" in html


def test_onboarding_does_not_fake_a_send(html: str) -> None:
    """Finishing setup is a preview, never a fake 'Sent to Maya' success."""
    onboard_start = html.index("V.onboard=()=>")
    onboard_end = html.index("V.onboardP=", onboard_start)
    onboard_source = html[onboard_start:onboard_end]
    assert "Preview only" in onboard_source
    assert "data-ob=\"fin\">Finish setup</button>" in onboard_source
    assert "touch($('#og')" not in html
    assert "Sent to Maya" not in html
    assert "Setup complete. Nothing was sent." in html


def test_every_view_has_a_renderer(html: str) -> None:
    views = set(re.findall(r'data-v="([a-zA-Z0-9_-]+)"', html))
    views |= set(re.findall(r"\bgo\('([a-zA-Z0-9_-]+)'\)", html))
    renderers = set(re.findall(r"V\.([a-zA-Z0-9_]+)\s*=", html))
    missing = sorted(views - renderers)
    assert not missing, f"views with no V.* renderer: {missing}"


def test_api_helper_paths_are_not_double_prefixed(html: str) -> None:
    """`api()` already adds /api/v1; a second prefix 404s (and froze onboarding)."""
    assert "api('/api/v1" not in html
    assert 'api("/api/v1' not in html


def test_reader_loads_full_body_and_inbox_self_refreshes(html: str) -> None:
    """Long mails need a full-body fetch, and new mail needs no manual reload."""
    assert "async function loadBody" in html
    assert 'data-a="bodyMore"' in html
    assert "Loading the full message" in html
    assert "async function refreshMail" in html
    assert "function startPolling" in html
    assert "startPolling()" in html
    # SSE must be opened for the workspace (live push from sync).
    assert "new EventSource" in html


def test_no_stale_drive_paths_in_source() -> None:
    """The app lives on C:\\INBOX; D:\\INBOX copies caused silent regressions."""
    root = HTML_PATH.parent
    offenders: list[str] = []
    for path in [HTML_PATH, *sorted((root / "backend" / "scripts").glob("*.py"))]:
        text = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"[Dd]:\\\\INBOX|[Dd]:/INBOX", text):
            offenders.append(str(path))
    assert not offenders, f"files still point at the abandoned D: drive: {offenders}"


def test_iife_functions_used_in_other_blocks_are_exported(html: str) -> None:
    """A helper declared inside an IIFE is invisible to the other script blocks.

    The click handler lives in block 1 while auth helpers live in a later IIFE.
    Calling one without ``window.X = X`` throws a ReferenceError *inside the
    handler*, so the button silently does nothing (Sign out did exactly this).
    """
    blocks = _scripts(html)
    exports = set(re.findall(r"window\.([A-Za-z_$][\w$]*)\s*=", html))

    local_only: set[str] = set()
    for code in blocks:
        stripped = code.strip()
        if not (stripped.startswith("(()=>") or stripped.startswith("(function")):
            continue
        for match in re.finditer(
            r"(?<![=(,:=?!&|])\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", code
        ):
            local_only.add(match.group(1))

    unresolved: list[str] = []
    for name in sorted(local_only - exports):
        for index, code in enumerate(blocks, 1):
            if re.search(r"\bfunction\s+" + re.escape(name) + r"\s*\(", code):
                continue
            if re.search(r"(?<![\w$.])" + re.escape(name) + r"\s*\(", code):
                unresolved.append(f"{name} (block {index})")
                break

    assert not unresolved, (
        "function declared inside an IIFE is called from another script block "
        "without an export; add window.<name> = <name>:\n" + "\n".join(unresolved)
    )
