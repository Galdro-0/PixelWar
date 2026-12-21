"""Défi en navigateur sur la plateforme locale. Crée une manche et la joue jusqu'au bout."""
import os
from playwright.sync_api import expect, sync_playwright

host = os.getenv("PIXEL_URL", "http://127.0.0.1:8765")
with sync_playwright() as pw:
    browser = pw.chromium.launch()
    page = browser.new_page(viewport={"width": 1366, "height": 930})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(host)
    page.get_by_text("En ligne", exact=True).wait_for()
    page.get_by_role("button", name="Emerald").click()
    page.get_by_role("button", name="Défi 60 s").click()
    page.get_by_text("Confirmer le lancement").click()
    expect(page.locator(".objective")).to_contain_text("Emerald")
    expect(page.locator(".pick:disabled")).to_have_count(3)
    field = page.locator(".surface")
    viewport = page.locator(".viewport")
    assert field.bounding_box()["width"] > viewport.bounding_box()["width"] * 6.9
    # Un coup au clavier et la persistance du défi après rechargement.
    field.focus()
    with page.expect_response("**/api/play") as resp:
        page.keyboard.press("Enter")
    assert resp.value.status == 202
    page.reload()
    expect(page.locator(".objective")).to_contain_text("Emerald")
    # Un geste en dehors de la cible ne change pas la fresque.
    v = viewport.bounding_box()
    page.mouse.click(v["x"] + 20, v["y"] + 20)
    expect(page.locator(".toast")).to_contain_text("Visez la zone")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".objective")).to_be_visible()
    expect(page.locator(".target-sector")).to_be_in_viewport(ratio=0.99)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.set_viewport_size({"width": 1366, "height": 930})
    expect(page.locator(".target-sector")).to_be_in_viewport(ratio=0.99)
    rect = field.bounding_box()
    # Occuper la zone par deux passages espacés pour dépasser 25 cases à la fin.
    def paint():
        for y in range(40, 50):
            for x in range(40, 50):
                page.mouse.click(rect["x"] + rect["width"] * (x+.5)/100,
                                 rect["y"] + rect["height"] * (y+.5)/100)
    paint()
    expect(page.locator(".objective.reached")).to_be_visible(timeout=10000)
    expect(page.locator(".timer")).to_have_text("00:15", timeout=52000)
    paint()
    expect(page.locator(".objective")).to_contain_text("Défi réussi", timeout=24000)
    state = page.request.get(host+"/api/state").json()
    assert state["challenge_team"] == 2 and state["actions"] == 381, state["actions"]
    assert state["players"] == 4 and state["board"].count("3") >= 25
    assert not state["pending_moves"] and not state["challenge_interrupted"]
    page.locator(".objective").get_by_role("button", name="Replay").click()
    expect(page.locator(".matchlist .chosen")).to_contain_text("Défi 60 s")
    page.get_by_role("button", name="Fin", exact=True).click()
    expect(page.locator(".free b")).to_have_text("0 / 100")
    expect(page.locator(".rank").first.locator(".mono")).to_have_text(str(state["board"].count("3")))
    expect(page.locator(".target-sector")).to_be_in_viewport(ratio=0.99)
    assert not errors, errors
    browser.close()
    print("OK · défi complet, clavier, mobile, recharge, 180 coups automatiques, 201 coups humains.")
