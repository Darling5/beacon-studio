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
            expect(p.get_by_text("输入已齐", exact=False)).to_be_visible()
            click("定位 R001")
            width = p.get_by_placeholder("选填，保留原中心线")
            width.fill("10")
            width.press("Tab")
            expect(p.get_by_text("图上净宽 6.00 米 · 两侧安装")).to_be_visible()
            width.fill("")
            width.press("Tab")
            expect(p.get_by_text("图上净宽 6.00 米 · 两侧交错")).to_be_visible()
            expect(p.get_by_text("输入已齐", exact=False)).to_be_visible()
            if os.getenv("STUDIO_TEST_GUIDE"):
                p.screenshot(path=os.environ["STUDIO_TEST_GUIDE"])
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
            p.set_viewport_size({"width": 1440, "height": 900})
            click("保存")
            expect(p.get_by_text("已保存至项目中心")).to_be_visible()
            p.wait_for_function("!!navigator.serviceWorker.controller")
            click("离线作业")
            p.get_by_placeholder("离线口令，至少 10 位").fill("testing-only-qr")
            click("下载已保存版本")
            expect(p.get_by_text("联网同步")).to_be_visible()
            p.context.set_offline(True)
            p.reload()
            p.get_by_placeholder("离线口令", exact=True).fill("testing-only-qr")
            click("解锁副本")
            expect(p.get_by_text("联网同步")).to_be_visible()
            click("蓝牙")
            p.locator("canvas").click(position={"x": 175, "y": 254})
            qr = Path(data) / "device.png"
            subprocess.run(
                [
                    "node",
                    "-e",
                    "require('qrcode').toFile(process.argv[1],'DEV-1008')",
                    str(qr),
                ],
                check=True,
            )
            captures = p.locator("input[capture]")
            captures.nth(0).set_input_files(qr)
            expect(p.get_by_placeholder("手动输入或扫码")).to_have_value("DEV-1008")
            captures.nth(1).set_input_files(qr)
            expect(p.get_by_alt_text("现场照片")).to_be_visible()
            p.get_by_text("现场已安装").click()
            click("存本机")
            expect(p.get_by_text("已加密保存到本机")).to_be_visible()
            p.context.set_offline(False)
            click("联网同步")
            expect(p.get_by_text("已同步并清除本机副本")).to_be_visible()
            p.reload()
            expect(p.get_by_text("已安装 1 / 50", exact=False)).to_be_visible()
            click("版本")
            p.get_by_role("button", name="对比与导出").nth(1).click()
            expect(p.get_by_text("共 1 个点位变更", exact=False)).to_be_visible()
            with p.expect_download() as download:
                p.get_by_text("导出图纸和清单").click()
            import zipfile

            with zipfile.ZipFile(download.value.path()) as z:
                assert z.testzip() is None
                if os.getenv("STUDIO_TEST_PDF"):
                    Path(os.environ["STUDIO_TEST_PDF"]).write_bytes(z.read("draft.pdf"))
            assert not errors, errors
            b.close()
            print("UI smoke passed")
        finally:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
