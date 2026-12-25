#!/usr/bin/env python3
"""Playwright smoke test verifying real embed playback advances past 0:00.

Usage:
    pip install playwright && playwright install chromium
    python scripts/smoke_test_players.py

Optional environment variables:
    SMOKE_EMBED_TIMEOUT_MS=15000
"""

import os
import sys
import time

TEST_TARGETS = [
    ("One Piece Ep 1180 (S23E25)", "https://vidfast.vc/tv/37854/23/25?autoPlay=false"),
    ("One Piece Ep 1 (S1E1)", "https://vidfast.vc/tv/37854/1/1?autoPlay=false"),
    ("The Gentlemen S1E1", "https://vidfast.vc/tv/236235/1/1?autoPlay=false"),
    ("The Dark Knight (Movie)", "https://vidfast.vc/movie/155?autoPlay=false"),
]


def main() -> int:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright is not installed. Run: pip install playwright && playwright install chromium")
        return 1

    timeout_ms = int(os.getenv("SMOKE_EMBED_TIMEOUT_MS", "15000"))
    failures = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()

        for label, url in TEST_TARGETS:
            page = context.new_page()
            fatal_errors = []
            page.on(
                "pageerror",
                lambda err: fatal_errors.append(str(err)),
            )
            page.on(
                "requestfailed",
                lambda req: fatal_errors.append(f"FAILED {req.url}")
                if any(ext in req.url for ext in (".m3u8", ".m4s", ".ts"))
                else None,
            )

            print(f"Checking: {label} -> {url}")
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
                page.wait_for_timeout(4000)

                # Attempt to start playback via common Play button or video element
                play_btn = page.locator("button[aria-label*='Play' i], .play-button").first
                if play_btn.count() > 0:
                    try:
                        play_btn.click(timeout=3000)
                    except Exception:
                        pass

                time.sleep(5)

                video_state = page.evaluate("""() => {
                    const v = document.querySelector('video');
                    if (!v) return { found: false };
                    return { found: true, currentTime: v.currentTime, duration: v.duration };
                }""")

                if not video_state.get("found"):
                    failures.append(f"{label}: no <video> element found")
                    print("  ✗ No <video> element found")
                elif (video_state.get("duration") or 0) <= 0:
                    failures.append(f"{label}: duration is 0")
                    print(f"  ✗ Duration is 0 (currentTime={video_state.get('currentTime')})")
                elif (video_state.get("currentTime") or 0) <= 0:
                    failures.append(f"{label}: stayed at 0:00 after Play")
                    print(f"  ! Duration={video_state['duration']:.1f}s but currentTime stayed 0")
                else:
                    print(
                        f"  ✓ Playing ({video_state['currentTime']:.1f}s / {video_state['duration']:.1f}s)"
                    )

                if fatal_errors:
                    print(f"  ! Media/JS errors: {len(fatal_errors)} (first: {fatal_errors[0][:120]})")
            except Exception as exc:
                failures.append(f"{label}: {exc}")
                print(f"  ✗ Error: {exc}")
            finally:
                page.close()

        browser.close()

    print(f"\nSmoke test complete: {len(TEST_TARGETS) - len(failures)}/{len(TEST_TARGETS)} passed.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
