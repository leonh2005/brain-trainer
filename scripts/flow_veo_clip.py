#!/usr/bin/env python3
"""在 Google Flow 專案送出 Veo 3.1 Lite 影片生成、核准 10 點、等待完成並下載 720p。
用法: flow_veo_clip.py <out.mp4> <prompt>
"""
import asyncio, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

PROJECT = "https://flow.google.com/project/c929f938-b863-4a75-9871-77e18daff794"
PROFILE = Path.home() / ".local/share/flow-pw"


async def count_videos(pg):
    return await pg.locator("flow-video-tile img.thumbnail").count()


async def main(out_path: str, prompt: str):
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(PROFILE), headless=True, accept_downloads=True,
            viewport={"width": 1440, "height": 900}, locale="zh-TW",
            args=["--disable-blink-features=AutomationControlled"],
        )
        pg = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await pg.goto(PROJECT, wait_until="domcontentloaded", timeout=60000)
        await pg.wait_for_timeout(7000)
        v0 = await count_videos(pg)
        print("videos before:", v0, flush=True)

        # submit prompt
        pb = pg.locator("flow-base-prompt-box").first
        ce = pb.locator("[contenteditable='true']").first
        await ce.click()
        await pg.keyboard.insert_text(prompt)
        await pg.wait_for_timeout(1000)
        await pb.locator("button[aria-label='開始生成']").first.click()
        print("submitted", flush=True)

        # wait for approval radio and click it
        approved = False
        t0 = time.time()
        while time.time() - t0 < 90:
            r = pg.locator("[role=radio][aria-label='核准']:not([aria-disabled='true'])")
            if await r.count():
                await r.last.click()
                approved = True
                print("approved at", round(time.time() - t0, 1), "s", flush=True)
                break
            # maybe an option button appears to switch to Veo 8s
            await pg.wait_for_timeout(2000)
        if not approved:
            print("NO APPROVAL FOUND; tail:",
                  (await pg.locator("body").inner_text())[-500:].replace("\n", " | "), flush=True)
            await ctx.close()
            sys.exit(2)

        # wait for generation by reloading until new video tile appears
        t0 = time.time()
        done = False
        while time.time() - t0 < 900:
            await pg.wait_for_timeout(10000)
            try:
                await pg.reload(wait_until="domcontentloaded", timeout=60000)
                await pg.wait_for_timeout(5000)
                v = await count_videos(pg)
            except Exception as e:
                print("reload err", str(e)[:120], flush=True)
                continue
            print(f"wait {int(time.time()-t0)}s videos={v}", flush=True)
            if v > v0:
                done = True
                break
        if not done:
            print("TIMEOUT waiting video", flush=True)
            await ctx.close()
            sys.exit(3)

        # open newest video tile (first) and download 720p
        await pg.wait_for_timeout(2000)
        await pg.locator("flow-video-tile img.thumbnail").first.click(force=True)
        await pg.wait_for_timeout(3000)
        await pg.locator("button[aria-label='下載媒體']").first.click()
        await pg.wait_for_timeout(1200)
        item = pg.locator("[role=menuitem]", has_text="720p").first
        async with pg.expect_download(timeout=120000) as d:
            await item.click()
        download = await d.value
        await download.save_as(str(out))
        print("SAVED", out, out.stat().st_size, "in", round(time.time() - t0, 1), "s", flush=True)
        await ctx.close()


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
