"""Run against the compiled local app in a fresh temporary database."""

import os, tempfile, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def main():
    url = "http://127.0.0.1:18765"
    with tempfile.TemporaryDirectory() as data, sync_playwright() as pw:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "studio:app",
                "--port",
                "18765",
                "--log-level",
                "error",
            ],
            env={**os.environ, "STUDIO_DATA": data},
        )
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen(url, timeout=0.4).close()
                    break
                except Exception:
                    time.sleep(0.25)
            b = pw.chromium.launch(
                channel="msedge" if sys.platform == "win32" else None
            )
            p = b.new_page(viewport={"width": 1440, "height": 900})
            p.set_default_timeout(5500)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))

            def click(s):
                p.get_by_role("button", name=s).first.click()

            p.goto(url)
            click("用示范园区")
            click("选择定位目标")
            click("知道人员")
            click("查看推荐方案")
            click("生成初排方案")
            expect(p.get_by_text("方案复核")).to_be_visible()
            click("保存")
            expect(p.get_by_text("已保存至项目中心")).to_be_visible()
            p.reload()
            expect(p.get_by_text("方案复核")).to_be_visible()
            p.locator("canvas").wait_for()
            p.wait_for_function("document.querySelector('canvas').width>100")
            p.screenshot(path="dist/check.png")
            click("蓝牙")
            p.locator("canvas").click(position={"x": 175, "y": 254})
            expect(p.get_by_text("BL-050", exact=True)).to_be_visible()
            click("删除点位")
            click("撤销")
            click("重做")
            p.set_viewport_size({"width": 390, "height": 844})
            expect(p.locator("canvas")).to_be_visible()
            p.screenshot(path="dist/phone.png")
            assert not errors, errors
            b.close()
            print("UI smoke passed")
        finally:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
