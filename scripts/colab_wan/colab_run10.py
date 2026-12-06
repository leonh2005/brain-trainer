from playwright.sync_api import sync_playwright
import pathlib, time

prof = str(pathlib.Path.home() / ".local/share/colab-profile")
url = "https://colab.research.google.com/gist/leonh2005/f2f8df3ecd0174a0031681ed01827b76/wan_colab_gguf.ipynb"


def click_visible(pg, locator, label, timeout_click=True):
    for i in range(locator.count()):
        el = locator.nth(i)
        try:
            if el.is_visible():
                el.click(timeout=8000)
                print(label, "clicked", flush=True)
                return True
        except Exception as e:
            print(label, "click err", str(e)[:80], flush=True)
    return False


def dismiss_dialogs(pg):
    for _ in range(3):
        if pg.locator("md-dialog[open]").count():
            btns = pg.locator("md-dialog[open] button")
            for i in range(btns.count()):
                t = btns.nth(i).inner_text().strip()
                if t in ("Run anyway", "Connect", "OK", "Continue"):
                    btns.nth(i).click(timeout=6000)
                    print("dialog:", t, flush=True)
                    pg.wait_for_timeout(2000)
                    break
            else:
                break
        else:
            break


with sync_playwright() as p:
    ctx = p.firefox.launch_persistent_context(prof, headless=True, timeout=60000)
    pg = ctx.pages[0] if ctx.pages else ctx.new_page()
    pg.goto(url, timeout=90000, wait_until="domcontentloaded")
    pg.wait_for_timeout(9000)

    dismiss_dialogs(pg)

    txt = pg.locator("#connect").inner_text().strip()
    print("connect label:", txt[:40], flush=True)
    if "Connected" not in txt:
        pg.locator("#connect").click()
        print("connect clicked", flush=True)
        for i in range(40):
            pg.wait_for_timeout(3000)
            dismiss_dialogs(pg)
            txt = pg.locator("#connect").inner_text().strip()
            if "Connected" in txt or "RAM" in txt:
                print("connected at", i * 3, "s:", txt[:30], flush=True)
                break
        else:
            pg.screenshot(path="/tmp/colab_gguf_noconn.png")
            print("NOT CONNECTED", flush=True)

    pg.wait_for_timeout(2000)
    try:
        pg.locator("#toolbar-run-button").click(timeout=10000)
        print("run all clicked", flush=True)
    except Exception as e:
        print("run err", str(e)[:120], flush=True)
    pg.wait_for_timeout(5000)
    dismiss_dialogs(pg)
    pg.wait_for_timeout(4000)
    pg.screenshot(path="/tmp/colab_gguf_start2.png")
    print("final connect label:", pg.locator("#connect").inner_text().strip()[:30], flush=True)
    print("done", flush=True)
    ctx.close()
