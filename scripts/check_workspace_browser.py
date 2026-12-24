"""Run the private workspace flow in Chromium, Firefox, and WebKit."""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from workspace.auth import issue_link
from workspace.store import Database, User

FIXTURE_PASSWORD = "a long browser test passphrase"


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def open_as(page, origin, token, sign_in_again=False):
    page.goto(f"{origin}/#sign-in={token}", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Before you enter")).to_be_visible()
    terms = page.get_by_role("checkbox", name="I agree to the Terms of use")
    privacy = page.get_by_role("checkbox", name="I acknowledge the Privacy notice")
    expect(terms).not_to_be_checked()
    expect(privacy).not_to_be_checked()
    terms.check()
    privacy.check()
    page.get_by_role("button", name="Enter workspace").click()
    expect(page.get_by_role("navigation", name="Your cases")).to_be_visible()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="Set your password")).to_be_visible()
    email = dialog.get_by_label("Work email").input_value()
    dialog.get_by_label("New password", exact=True).fill(FIXTURE_PASSWORD)
    dialog.get_by_label("Confirm new password").fill(FIXTURE_PASSWORD)
    dialog.get_by_role("button", name="Save password").click()
    dialog.get_by_role("button", name="Continue to workspace").click()
    if sign_in_again:
        page.get_by_role("button", name="Account").click()
        dialog.get_by_role("button", name="Sign out").click()
        page.locator("#email").fill(email)
        page.locator("#password").fill(FIXTURE_PASSWORD)
        page.locator("#sign-form").get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("navigation", name="Your cases")).to_be_visible()


def choose_light(page):
    page.get_by_role("button", name="Appearance").click()
    page.get_by_role("menuitemradio", name="Light").click()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")


def check_entry_fit(page):
    original = page.viewport_size
    for width, height in ((320, 667), (390, 844), (667, 375), (768, 1024), (1366, 768)):
        page.set_viewport_size({"width": width, "height": height})
        assert page.evaluate("document.scrollingElement.scrollWidth <= innerWidth"), (width, height)
        expect(page.get_by_text(re.compile("©.*TruthLens"))).to_be_visible()
        optics = page.locator(".optics")
        if 540 < width <= 800 and height > 850:
            assert optics.bounding_box()["y"] + optics.bounding_box()["height"] <= page.locator("#entry").bounding_box()["y"]
        elif width <= 800:
            expect(optics).to_be_hidden()
        if width >= 768:
            assert page.evaluate("document.scrollingElement.scrollHeight <= innerHeight + 1"), (width, height)
    page.set_viewport_size(original)


def measure_control_contrast(page):
    def luminance(color):
        channels = [channel / 255 for channel in color]
        linear = [channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
                  for channel in channels]
        return sum(weight * channel for weight, channel in zip((.2126, .7152, .0722), linear))

    image = Image.open(BytesIO(page.screenshot(animations="disabled"))).convert("RGB")
    for selector in ("#password", "#help"):
        control = page.locator(selector)
        bounds = control.bounding_box()
        left = round(bounds["x"])
        center = round(bounds["y"] + bounds["height"] / 2)
        expected = tuple(int(value) for value in re.findall(r"\d+", control.evaluate(
            "element => getComputedStyle(element).borderLeftColor"
        ))[:3])
        edge = min((image.getpixel((x, center)) for x in range(left - 1, left + 3)),
                   key=lambda color: sum((actual - target) ** 2 for actual, target in zip(color, expected)))
        adjacent = [image.getpixel((left + shift, center)) for shift in (-4, 4)]
        ratios = [(max(luminance(edge), luminance(color)) + .05) / (min(luminance(edge), luminance(color)) + .05)
                  for color in adjacent]
        theme = page.locator("html").get_attribute("data-theme")
        print(f"{theme} {selector} boundary contrast: {min(ratios):.2f}:1", flush=True)
        assert min(ratios) >= 3, (theme, selector, edge, adjacent, ratios)


def check_footer_dialogs(page, engine, output):
    dialog = page.get_by_role("dialog")
    original = page.viewport_size
    for width, height in ((1440, 900), (320, 568)):
        page.set_viewport_size({"width": width, "height": height})
        for title, heading, fragment in (
            ("Terms of use", "Terms of use", "terms"),
            ("Privacy notice", "Privacy notice", "privacy"),
            ("Cookie settings", "Cookie settings", "cookies"),
            ("About", "About TruthLens", "about"),
        ):
            link = page.locator(".site-footer").get_by_role("link", name=title, exact=True)
            expect(link).to_have_attribute("href", f"#{fragment}")
            link.press("Enter")
            expect(dialog.get_by_role("heading", name=heading, exact=True)).to_be_visible()
            expect(dialog.locator(".policy-section").first).to_be_visible()
            assert dialog.evaluate("""element => {
                const style = getComputedStyle(element);
                const bounds = element.getBoundingClientRect();
                return style.borderLeftWidth === '0px' && style.borderRightWidth === '0px'
                    && getComputedStyle(element, '::backdrop').backdropFilter === 'none'
                    && element.scrollWidth === element.clientWidth
                    && bounds.left >= 0 && bounds.right <= innerWidth;
            }""")
            if engine == "chromium" and output and title == "Terms of use":
                page.screenshot(path=output / f"truthlens-policy-{width}.png", animations="disabled")
            if width == 320 and title == "Terms of use":
                document_body = dialog.locator("#dialog-body")
                expect(document_body).to_have_css("cursor", "auto")
                document_body.evaluate("(body) => { body.scrollTop = body.scrollHeight; }")
                assert document_body.evaluate("(body) => body.scrollTop > 0")
                expect(dialog.get_by_role("button", name="Close")).to_be_in_viewport()
            dialog.get_by_role("button", name="Close").click()
            expect(link).to_be_focused()
    page.set_viewport_size(original)


def public_account_flow(page, name, output):
    dialog = page.get_by_role("dialog")
    banner = page.get_by_role("complementary", name="Cookies and preferences")
    expect(banner).to_be_visible()
    assert page.evaluate("localStorage.getItem('truthlens-appearance')") is None
    page.set_viewport_size({"width": 390, "height": 844})
    for selector in ("#help", "#cookie-essential", "#cookie-allow", ".cookie-heading a",
                     "#recover-tab", "#password-visibility", "#signup-tab"):
        bounds = page.locator(selector).bounding_box()
        assert bounds["height"] >= 44 and bounds["width"] >= 44, (selector, bounds)
    page.set_viewport_size({"width": 1440, "height": 1000})
    check_entry_fit(page)
    banner.get_by_role("button", name="Essential only").click()
    expect(banner).to_be_hidden()
    page.reload()
    expect(page.locator("#signin-panel")).to_be_visible()
    expect(banner).to_be_hidden()
    check_entry_fit(page)
    expect(page.get_by_role("button", name="Administrator", exact=True)).to_have_count(0)
    sign_in = page.locator("#sign-form").get_by_role("button", name="Sign in", exact=True)
    page.locator("#email").fill("")
    sign_in.click()
    expect(page.locator("#sign-message")).to_have_text("Enter your work email.")
    page.locator("#email").fill("qa-audit@example.invalid")
    page.locator("#password").fill("wrong password")
    sign_in.click()
    expect(page.locator("#sign-message")).to_have_text("Enter a valid email address.")
    page.locator("#email").fill(f"{name}-owner@example.org")
    page.locator("#password").fill("wrong password")
    page.get_by_role("button", name="Show password").click()
    expect(page.locator("#password")).to_have_attribute("type", "text")
    expect(page.get_by_role("button", name="Show password")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("button", name="Show password").click()
    expect(page.locator("#password")).to_have_attribute("type", "password")
    with page.expect_request(lambda request: request.url.endswith("/auth/password")) as request:
        page.locator("#sign-form").get_by_role("button", name="Sign in", exact=True).click()
    assert "role" not in request.value.post_data_json
    expect(page.locator("#sign-message")).to_contain_text("Email or password is incorrect")
    page.get_by_role("button", name="Set or reset password").click()
    expect(page.get_by_role("button", name="Send password link")).to_be_disabled()
    expect(page.locator("#recovery-notice")).to_contain_text("Email delivery is unavailable.")
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page.locator("#signup-notice")).to_be_visible()
    page.get_by_role("button", name="Sign in", exact=True).click()
    check_entry_fit(page)
    trigger = page.get_by_role("button", name="Appearance")
    trigger.press("ArrowDown")
    expect(page.get_by_role("menuitemradio", name="Dark")).to_be_focused()
    page.keyboard.press("End")
    expect(page.get_by_role("menuitemradio", name="System")).to_be_focused()
    if output:
        page.screenshot(path=output / f"truthlens-{name}-appearance.png", animations="disabled")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    page.get_by_role("button", name="Sign-in help").click()
    expect(dialog.get_by_text("Password setup and recovery")).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    check_footer_dialogs(page, name, output)
    page.get_by_role("link", name="About", exact=True).click()
    expect(dialog.get_by_role("heading", name="About TruthLens")).to_be_visible()
    expect(dialog.get_by_text("A private evidence workspace for research teams.")).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    page.get_by_role("link", name="Cookie settings").click()
    preferences = dialog.get_by_role("checkbox", name="Remember appearance and most recent case on this device")
    expect(preferences).not_to_be_checked()
    preferences.check()
    dialog.get_by_role("button", name="Save choice").click()
    expect(dialog.get_by_role("status")).to_have_text("Device preferences enabled.")
    dialog.get_by_role("button", name="Close").click()
    choose_light(page)
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    if name == "chromium" and output:
        expect(page.locator("#signin-panel")).to_be_visible()
        measure_control_contrast(page)
        page.screenshot(path=output / "truthlens-sign-in-light.png", animations="disabled")
    page.get_by_role("link", name="Cookie settings").click()
    dialog.get_by_role("button", name="Essential only").click()
    expect(preferences).not_to_be_checked()
    assert page.evaluate("localStorage.getItem('truthlens-appearance')") is None
    dialog.get_by_role("button", name="Close").click()
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "dark")
    page.get_by_role("button", name="Create account", exact=True).click()
    expect(page.get_by_role("heading", name="Create an account")).to_be_visible()
    check_entry_fit(page)
    if name == "chromium" and output:
        page.screenshot(path=output / "truthlens-sign-up.png", animations="disabled")
    page.set_viewport_size({"width": 320, "height": 568})
    if name == "chromium" and output:
        page.screenshot(path=output / "truthlens-sign-up-mobile.png", full_page=True, animations="disabled")
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.get_by_label("Display name").fill("Fixture applicant")
    page.locator("#register-form").get_by_label("Work email", exact=True).fill(f"{name}-applicant@example.org")
    page.get_by_role("button", name="Request account").click()
    expect(page.get_by_role("heading", name="Account request received")).to_be_visible()
    expect(page.locator("#result-message")).to_contain_text("workspace administrator")
    expect(page.locator("#result-message")).to_contain_text("Email delivery is unavailable")
    page.get_by_role("button", name="Back to sign in").click()
    expect(page.get_by_role("heading", name="Welcome back")).to_be_focused()


def profile_flow(page, engine, output):
    dialog = page.get_by_role("dialog")
    page.get_by_role("button", name="Account").click()
    name = dialog.get_by_label("Display name")
    expect(name).to_have_value("Owner")
    name.fill("Research lead")
    dialog.get_by_role("button", name="Save profile").click()
    expect(dialog.get_by_role("status")).to_have_text("Profile saved.")
    expect(page.get_by_role("button", name="Account")).to_have_text("RL")
    dialog.get_by_role("tab", name="Sessions").click()
    expect(dialog.get_by_text("This browser", exact=True)).to_be_visible()
    dialog.get_by_role("tab", name="Privacy", exact=True).click()
    expect(dialog.get_by_role("link", name="Download profile data")).to_be_visible()
    dialog.get_by_role("link", name="Privacy notice").click()
    expect(dialog.get_by_role("heading", name="Requests to join")).to_be_visible()
    dialog.get_by_role("button", name="Back to profile").click()
    expect(dialog.get_by_role("link", name="Download profile data")).to_be_visible()
    dialog.get_by_role("tab", name="Profile", exact=True).click()
    expect(dialog.get_by_label("Display name")).to_have_value("Research lead")
    if output:
        page.screenshot(path=output / "truthlens-profile.png")
    dialog.get_by_role("button", name="Administration").click()
    dialog.get_by_role("button", name="Access requests").click()
    expect(dialog.get_by_text(f"{engine}-applicant@example.org", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Approve and invite").click()
    expect(dialog.get_by_text("There are no pending access requests.")).to_be_visible()
    dialog.get_by_role("button", name="Back to administration").click()
    dialog.get_by_role("button", name="Team members").click()
    expect(dialog.get_by_text(f"{engine}-applicant@example.org · Member", exact=True)).to_be_visible()
    dialog.get_by_label("Work email").fill(f"{engine}-admin-invite@example.org")
    dialog.get_by_role("button", name="Account role").click()
    dialog.get_by_role("menuitemradio", name="Administrator").click()
    dialog.get_by_role("button", name="Send invitation").click()
    expect(dialog.get_by_text(f"{engine}-admin-invite@example.org · Administrator", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Close").click()


def exercise(browser, name, origin, tokens, output):
    context = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    teammate_context = browser.new_context()
    page = context.new_page()
    colleague = teammate_context.new_page()
    page.set_default_timeout(14000)
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.add_init_script("""
      window.truthlensPolicyViolations = [];
      document.addEventListener('securitypolicyviolation', event =>
        window.truthlensPolicyViolations.push(event.violatedDirective));
    """)
    page.goto(origin)
    page.bring_to_front()
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    expect(page.locator("body")).to_have_css("background-color", "rgb(0, 0, 0)")
    expect(page.locator(".glass-skin")).to_have_css("filter", re.compile("url.*"))
    if name == "chromium" and output:
        measure_control_contrast(page)
        page.screenshot(path=output / "truthlens-sign-in.png", full_page=True, animations="disabled")
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=output / "truthlens-entry-mobile.png", full_page=True, animations="disabled")
        page.set_viewport_size({"width": 1440, "height": 1000})
    public_account_flow(page, name, output)
    open_as(page, origin, tokens[name, "owner"], sign_in_again=True)
    colleague.goto(origin)
    colleague.get_by_role("button", name="Allow preferences").click()
    expect(colleague.locator("#cookie-banner")).to_be_hidden()
    assert colleague.evaluate("localStorage.getItem('truthlens-device-prefs-v1')") == "allow"
    open_as(colleague, origin, tokens[name, "peer"], sign_in_again=True)
    profile_flow(page, name, output if name == "chromium" else None)
    page.get_by_role("button", name="Create case", exact=True).first.click()
    dialog = page.get_by_role("dialog")
    case_title = "North Harbor rail investigation"
    dialog.get_by_label("Case name").fill(case_title)
    dialog.get_by_label("Case notes").fill("Fixture case. Verify the date of the public night rail launch.")
    dialog.get_by_role("button", name="Create case").click()
    expect(page.get_by_role("heading", name=case_title)).to_be_visible()
    draft = page.get_by_label("Claim to verify")
    draft.fill("North Harbor night rail began public operation in May 2024.")
    page.get_by_role("tab", name="Image", exact=True).click()
    image_input = page.get_by_label("Image attachment")
    image_input.set_input_files(ROOT / "frontend/assets/truthlens-lens.webp")
    page.get_by_role("tab", name="Link", exact=True).click()
    page.get_by_role("tab", name="Image", exact=True).click()
    assert image_input.evaluate("input => input.files[0].name") == "truthlens-lens.webp"
    page.get_by_role("tab", name="Claim", exact=True).click()
    expect(draft).to_have_value("North Harbor night rail began public operation in May 2024.")
    page.get_by_role("button", name="Case actions").click()
    page.get_by_role("menuitem", name="Rename case").click()
    expect(dialog.get_by_label("Case name")).to_have_value(case_title)
    case_title = "North Harbor timetable review"
    dialog.get_by_label("Case name").fill(case_title)
    dialog.get_by_label("Case notes").fill("Verify the opening date against published rail timetables.")
    dialog.get_by_role("button", name="Save case").click()
    expect(page.get_by_text("Verify the opening date against published rail timetables.")).to_be_visible()
    expect(page.get_by_role("heading", name=case_title)).to_be_visible()
    expect(draft).to_have_value("North Harbor night rail began public operation in May 2024.")
    case_id = page.url.split("#case=", 1)[1]
    expect(colleague.request.get(f"{origin}/api/workspace/cases/{case_id}")).not_to_be_ok()
    page.get_by_role("button", name="Share", exact=True).click()
    shared_url = f"{origin}/#case={case_id}"
    expect(dialog.get_by_label("Private case link")).to_have_value(shared_url)
    if name == "chromium":
        context.grant_permissions(["clipboard-read", "clipboard-write"], origin=origin)
        dialog.get_by_role("button", name="Copy case link").click()
        expect(dialog.get_by_role("status")).to_have_text("Private case link copied.")
        assert page.evaluate("navigator.clipboard.readText()") == shared_url
    dialog.get_by_label("Workspace member email").fill(f"{name}-peer@example.org")
    dialog.get_by_role("button", name="Assign teammate").click()
    expect(dialog.get_by_text("Assigned", exact=False)).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    colleague.request.post(f"{origin}/api/workspace/auth/sign-out")
    colleague.goto(shared_url)
    colleague.locator("#email").fill(f"{name}-peer@example.org")
    colleague.locator("#password").fill(FIXTURE_PASSWORD)
    colleague.locator("#sign-form").get_by_role("button", name="Sign in", exact=True).click()
    expect(colleague.get_by_role("heading", name=case_title)).to_be_visible()
    colleague.get_by_label("Claim to verify").fill("An independent investigation draft.")
    page.get_by_role("button", name="Start investigation").click()
    expect(page.get_by_text("Investigation queued", exact=False).first).to_be_visible()
    colleague.bring_to_front()
    expect(colleague.get_by_label("Live investigation activity").get_by_text("Running", exact=True)).to_be_visible(timeout=14000)
    expect(colleague.get_by_label("Claim to verify")).to_have_value("An independent investigation draft.")
    colleague.reload()
    expect(colleague.get_by_role("heading", name="Evidence report")).to_be_visible(timeout=20000)
    page.bring_to_front()
    expect(page.get_by_role("heading", name="Evidence report")).to_be_visible(timeout=20000)
    expect(page.get_by_role("heading", name="Likely true", exact=True)).to_be_visible()
    expect(page.get_by_text("2 independent publisher groups support the claim.").first).to_be_visible()
    page.get_by_role("button", name="Evidence [1] for claim 1").click()
    expect(page.locator(".evidence-card").first).to_be_focused()
    with page.expect_download() as exported:
        page.get_by_role("link", name="JSON", exact=True).click()
    with Path(exported.value.path()).open(encoding="utf-8") as source:
        data = json.load(source)
    assert len(data["report"]["citations"]) == 2
    stored = colleague.request.get(f"{origin}/api/workspace/runs/{data['run_id']}/events?once=true").json()
    assert stored["state"] == "completed" and stored["cursor"] >= 8
    page.get_by_role("button", name="Graph", exact=True).click()
    expect(dialog.get_by_text("transport-review.example.org", exact=False).first).to_be_visible()
    publisher = dialog.locator(".graph-publisher").filter(has_text="transport-review.example.org")
    publisher.locator("summary").click()
    expect(publisher.get_by_role("link", name="Published operating timetable")).to_be_visible()
    if name == "chromium" and output:
        page.screenshot(path=output / "truthlens-graph.png", animations="disabled")
    expect(dialog.get_by_role("button", name="Select claim")).to_be_visible()
    dialog.get_by_role("searchbox", name="Find a claim").fill("nothing-matches")
    expect(dialog.get_by_text("No claims match this search.")).to_be_visible()
    dialog.get_by_role("searchbox", name="Find a claim").fill("North Harbor")
    selector = dialog.get_by_role("button", name="Select claim")
    selector.press("ArrowDown")
    expect(dialog.get_by_role("menuitemradio").first).to_be_focused()
    page.keyboard.press("Enter")
    dialog.get_by_role("searchbox", name="Find a publisher").fill("transport-review")
    expect(dialog.locator(".graph-publisher")).to_have_count(1)
    original_size = page.viewport_size
    page.set_viewport_size({"width": 320, "height": 700})
    expect(selector).to_be_visible()
    assert dialog.locator("#dialog-body").evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    expect(dialog.locator("select")).to_have_count(0)
    # Check the old desktop placement before the next animation frame can update it.
    safe_on_open = selector.evaluate("""trigger => {
        trigger.click();
        const menu = trigger.popoverTargetElement;
        const bounds = menu.getBoundingClientRect();
        return menu.matches(":popover-open") && (getComputedStyle(menu).visibility === "hidden" ||
            (bounds.left >= 0 && bounds.right <= innerWidth));
    }""")
    assert safe_on_open, name
    claim_menu = dialog.get_by_role("menu", name="Select claim")
    expect(claim_menu.get_by_role("menuitemradio").first).to_be_visible()
    menu_bounds = claim_menu.bounding_box()
    assert menu_bounds and menu_bounds["x"] >= 0 and menu_bounds["x"] + menu_bounds["width"] <= 320, (name, menu_bounds)
    assert claim_menu.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.keyboard.press("Escape")
    expect(selector).to_have_attribute("aria-expanded", "false")
    page.set_viewport_size(original_size)
    dialog.get_by_role("button", name="Open investigation report").click()
    expect(page.get_by_role("heading", name="Evidence report")).to_be_visible()
    page.get_by_role("button", name="Open quiz or worksheet").click()
    dialog.get_by_role("button", name="Material").click()
    expect(dialog.get_by_role("menuitemradio", name="Quiz")).to_be_focused()
    page.keyboard.press("w")
    page.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Material")).to_have_text("Worksheet")
    dialog.get_by_role("button", name="Generate").click()
    expect(dialog.locator(".learning-result li").first).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Open quiz or worksheet").click()
    dialog.get_by_role("button", name="Material").click()
    dialog.get_by_role("menuitemradio", name="Worksheet").click()
    expect(dialog.locator(".learning-result li").first).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    expect(page.get_by_role("button", name="Worker online")).to_be_visible()
    page.get_by_role("button", name="Worker online").click()
    expect(dialog.get_by_text("Investigation worker", exact=True)).to_be_visible()
    expect(dialog.get_by_text("SearchGrid", exact=True)).to_be_visible()
    dialog.get_by_role("button", name="Close").click()
    page.evaluate("""
      window.workerUpdates = 0;
      new MutationObserver(changes => { window.workerUpdates += changes.length; })
        .observe(document.querySelector('#service-control'), { childList: true, subtree: true, attributes: true });
    """)
    initial_badge_color = page.locator("#service-control").evaluate("node => getComputedStyle(node).backgroundColor")
    choose_light(page)
    for selector in (".case-nav-row .menu-trigger", ".examples .secondary", ".mode-tabs [aria-selected=true]",
                     "#case-toolbar .secondary", "#service-control"):
        edge = page.locator(selector).first
        if edge.count():
            assert edge.evaluate("node => getComputedStyle(node).borderTopColor === getComputedStyle(node).borderBottomColor"), selector
    light_badge_color = page.locator("#service-control").evaluate("node => getComputedStyle(node).backgroundColor")
    assert initial_badge_color != light_badge_color
    assert page.locator("#service-control").evaluate("node => getComputedStyle(node).transitionDuration") == "0s"
    page.get_by_role("button", name="Appearance").click()
    page.get_by_role("menuitemradio", name="Dark").click()
    assert page.evaluate("window.workerUpdates") == 0
    page.get_by_role("button", name="Actions for " + case_title).click()
    expect(page.get_by_role("menuitem", name="Rename case")).to_be_visible()
    page.keyboard.press("Escape")
    second_title = "Separate case for isolation check"
    second = page.request.post(f"{origin}/api/workspace/cases", data={"title": second_title})
    assert second.ok
    second_case_id = second.json()["id"]
    case_search = page.get_by_role("searchbox", name="Find a case")
    case_search.fill("Separate")
    expect(page.get_by_role("button", name=second_title, exact=True)).to_be_visible()
    held = []
    target = f"{origin}/api/workspace/cases/{second_case_id}"
    page.route(target, lambda route: held.append(route))
    page.get_by_role("button", name=second_title, exact=True).click()
    expect(page.get_by_text("Opening case…", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Evidence report")).to_have_count(0)
    expect(page.get_by_role("heading", name="Research activity")).to_have_count(0)
    assert len(held) == 1
    held[0].continue_()
    page.unroute(target)
    expect(page.get_by_role("heading", name=second_title)).to_be_visible()
    if name == "chromium":
        mode_tabs = page.get_by_role("tablist", name="Investigation input")
        expect(mode_tabs.get_by_role("tab")).to_have_count(5)
        page.get_by_role("checkbox", name="Search the public web").uncheck()
        for mode, label, value, expected in [
            ("Link", "Public URL", "https://transport-review.example.org/archive", "Verdicts by claim"),
            ("Text", "Source text", "A station opened in May 2024. A second station opened in 2021.", "Verdicts by claim"),
            ("Image", "Image attachment", None, "Image authenticity undetermined"),
            ("Batch", "Public links", "https://transport-review.example.org/archive\nhttps://rail-register.example.net/archive",
             "Verdicts by link"),
        ]:
            mode_tabs.get_by_role("tab", name=mode, exact=True).click()
            control = page.get_by_label(label)
            if value is None:
                control.set_input_files(ROOT / "frontend/assets/truthlens-lens.webp")
            else:
                control.fill(value)
            page.get_by_role("button", name="Start investigation").click()
            expect(page.get_by_role("heading", name=expected, exact=True)).to_be_visible(timeout=16000)
        print("chromium: Link, Text, Image, and Batch submitted through the browser", flush=True)
    page.get_by_role("button", name="Clear case search").click()
    page.get_by_role("button", name=case_title, exact=True).click()
    expect(page.get_by_role("heading", name="Evidence report")).to_be_visible()
    assert page.request.delete(target).status == 204
    if name == "chromium" and output:
        expect(page.locator("#toast")).to_be_hidden(timeout=7000)
        page.evaluate("window.scrollTo(0, 0)")
        page.screenshot(path=output / "truthlens-workspace-dark.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=output / "truthlens-workspace-mobile-dark.png", full_page=True)
        page.set_viewport_size({"width": 1440, "height": 1000})
        choose_light(page)
        page.screenshot(path=output / "truthlens-workspace-light.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path=output / "truthlens-workspace-mobile.png", full_page=True)
    page.set_viewport_size({"width": 320, "height": 740})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    browse = page.get_by_role("button", name="Browse cases")
    browse.click()
    expect(page.get_by_role("navigation", name="Your cases")).to_be_visible()
    browse.click()
    expect(page.get_by_role("navigation", name="Your cases")).to_be_hidden()
    page.get_by_role("tab", name="Claim").focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("tab", name="Link")).to_have_attribute("aria-selected", "true")
    page.get_by_role("button", name="Case actions").click()
    page.get_by_role("menuitem", name="Archive case").click()
    expect(page.get_by_text("Restore this case to start another investigation.")).to_be_visible()
    page.get_by_role("button", name="Case actions").click()
    page.get_by_role("menuitem", name="Restore case").click()
    expect(page.get_by_role("button", name="Start investigation")).to_be_visible()
    page.get_by_role("button", name="Case actions").click()
    page.get_by_role("menuitem", name="Delete case").click()
    expect(dialog.get_by_role("heading", name="Permanently delete this case?")).to_be_visible()
    dialog.get_by_role("button", name="Keep case").click()
    expect(page.get_by_role("heading", name=case_title)).to_be_visible()
    page.get_by_role("button", name="Case actions").click()
    page.get_by_role("menuitem", name="Delete case").click()
    dialog.get_by_role("button", name="Delete case", exact=True).click()
    expect(page.get_by_role("heading", name="Start an investigation")).to_be_visible()
    assert colleague.request.get(f"{origin}/api/workspace/cases/{case_id}").status == 404
    page.get_by_role("button", name="Account").click()
    dialog.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Welcome back")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), name
    assert not errors, errors
    assert not page.evaluate("window.truthlensPolicyViolations"), page.evaluate("window.truthlensPolicyViolations")
    teammate_context.close()
    context.close()
    print(f"{name}: signup, cookie preferences, acknowledgements, profile, case assignment, live run, reconnect, evidence, export, graph and mobile passed", flush=True)


def main():
    output = os.getenv("TL_BROWSER_SCREENSHOTS")
    output = Path(output) if output else None
    engines = tuple(os.getenv("TL_BROWSER_ENGINES", "chromium,firefox,webkit").split(","))
    with tempfile.TemporaryDirectory(prefix="truthlens-browser-") as directory:
        db = Database(f"sqlite:///{Path(directory, 'workspace.db').as_posix()}")
        db.initialize()
        tokens = {}
        with db.session() as session:
            for name in engines:
                for role in ("owner", "peer"):
                    user = User(email=f"{name}-{role}@example.org", name=role.title(), admin=role == "owner")
                    session.add(user)
                    session.flush()
                    tokens[name, role] = issue_link(session, user)
        port = available_port()
        origin = f"http://127.0.0.1:{port}"
        env = {**os.environ, "PYTHON_DOTENV_DISABLED": "1", "TL_WORKSPACE_DATABASE_URL": str(db.engine.url),
               "TL_WORKSPACE_ORIGIN": origin, "TL_BROWSER_TEST_PORT": str(port),
               "TL_WORKSPACE_EMBEDDED_WORKER": "1", "TL_LEGACY_LOCAL_API": "0", "TL_WORKSPACE_SMTP_HOST": ""}
        env.pop("NVIDIA_API_KEY", None)
        with open(Path(directory, "server.log"), "w+", encoding="utf-8") as log:
            server = subprocess.Popen(
                [sys.executable, str(ROOT / "backend/tests/workspace_browser_fixture.py")], cwd=ROOT,
                env=env, stdout=log, stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            try:
                for _ in range(50):
                    try:
                        with urlopen(origin + "/api/health", timeout=1):
                            break
                    except OSError:
                        time.sleep(.2)
                else:
                    log.seek(0)
                    raise RuntimeError(log.read())
                with sync_playwright() as playwright:
                    for name in engines:
                        options = {"channel": "chrome", "args": ["--no-sandbox"]} if name == "chromium" and os.name == "nt" else {}
                        with getattr(playwright, name).launch(**options) as browser:
                            exercise(browser, name, origin, tokens, output)
            finally:
                server.terminate()
                server.wait(timeout=15)
                db.engine.dispose()


if __name__ == "__main__":
    main()
