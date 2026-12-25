"""Run against the compiled local app in a fresh temporary database."""

import os, tempfile, subprocess, sys, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright, expect


def verify_capture(p, url):
    import io, ezdxf, json

    doc = ezdxf.new(units=6)
    doc.layers.add("ROAD")
    for y in (0, 6):
        doc.modelspace().add_line((0, y), (45, y), dxfattribs={"layer": "ROAD"})
    out = io.StringIO()
    doc.write(out)
    headers = {"X-Studio": "1"}
    j = p.request.post(
        url + "/api/projects",
        headers=headers,
        multipart={
            "name": "验收演示区",
            "settings": json.dumps({"unit": 1}),
            "file": {
                "name": "check.dxf",
                "mimeType": "application/dxf",
                "buffer": out.getvalue().encode(),
            },
        },
    ).json()
    path = url + "/api/projects/" + j["id"]
    intent = {"roads": ["R001"]}
    result = p.request.post(path + "/plan", headers=headers, data=intent).json()
    payload = {**result, "intent": intent, "revision": 1, "reason": "设计"}
    assert p.request.put(path, headers=headers, data=payload).ok
    assert p.request.post(path + "/history/2/approve", headers=headers).ok
    payload.update(revision=2, reason="现场")
    for x in payload["points"]:
        x["installed"] = True
    payload["points"][0]["xy"][0] += 14
    assert p.request.put(path, headers=headers, data=payload).ok
    p.reload()
    p.get_by_role("button", name="验收演示区").click()
    layers = p.get_by_role("button", name="CAD 图层 1/1")
    layers.click()
    p.get_by_role("checkbox", name="ROAD").uncheck()
    expect(p.get_by_role("button", name="CAD 图层 0/1")).to_be_visible()
    p.get_by_role("checkbox", name="ROAD").check()
    layers.click()
    p.get_by_role("button", name="捕捉关").click()
    expect(p.get_by_role("button", name="捕捉开")).to_be_visible()
    p.get_by_role("button", name="CAD", exact=True).click()
    with p.expect_download() as marked:
        p.get_by_role("button", name="下载带点位的 DXF").click()
    assert len(ezdxf.readfile(marked.value.path()).modelspace().query("CIRCLE")) == len(
        payload["points"]
    )
    p.get_by_role("button", name="版本", exact=True).click()
    p.get_by_role("button", name="项目验收与训练授权").click()
    modal = p.get_by_role("dialog", name="项目验收")
    modal.get_by_placeholder("记录核对结果或返工原因").fill("已现场核实")
    modal.get_by_role("button", name="通过验收").click()
    expect(modal.get_by_text("验收通过", exact=True).first).to_be_visible()
    modal.get_by_placeholder("同一站点固定使用同一代号").fill("DEMO-001")
    modal.get_by_role("checkbox").check()
    grant = modal.get_by_role("button", name="仅授权 R3")
    expect(grant).to_be_disabled()
    modal.get_by_role("combobox", name="3/BL-001 变更原因").select_option(
        label="排水沟"
    )
    expect(grant).to_be_enabled()
    grant.click()
    expect(modal.get_by_text("已授权导出", exact=True)).to_be_visible()
    if os.environ.get("STUDIO_CAPTURE_TEST"):
        p.screenshot(path=os.environ["STUDIO_CAPTURE_TEST"] + ".png")
    with p.expect_download() as job:
        modal.get_by_role("button", name="导出 JSONL").click()
    sample = json.loads(job.value.path().read_text(encoding="utf-8"))
    assert sample["changes"][0]["cause"] == "排水沟"
    p.set_viewport_size({"width": 390, "height": 844})
    assert modal.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    p.once("dialog", lambda d: d.accept())
    modal.get_by_role("button", name="撤回授权").click()
    expect(modal.get_by_text("未授权训练", exact=True)).to_be_visible()
    expect(modal.get_by_role("button", name="导出 JSONL")).to_have_count(0)
    if os.environ.get("STUDIO_CAPTURE_TEST"):
        p.screenshot(path=os.environ["STUDIO_CAPTURE_TEST"] + "-phone.png")


def main():
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("STUDIO_HOST", None)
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
            import io
            from PIL import Image

            photo = io.BytesIO()
            Image.new("RGB", (128, 96), "purple").save(photo, format="PNG")
            click("现场照片")
            canvas = p.locator("canvas")
            with p.expect_file_chooser() as chooser:
                canvas.click(position={"x": 240, "y": 230})
            chooser.value.set_files(
                {
                    "name": "field.png",
                    "mimeType": "image/png",
                    "buffer": photo.getvalue(),
                }
            )
            click("标方向")
            canvas.click(position={"x": 355, "y": 240})
            click("遮挡")
            p.get_by_placeholder("现场说明（选填）").fill("路口")
            p.get_by_placeholder("现场说明（选填）").press("Tab")
            expect(p.get_by_text("图上方为 0°", exact=False)).to_be_visible()
            click("关闭现场照片")
            click("一键初排")
            expect(p.get_by_text("已安装 0 / 49", exact=False)).to_be_visible()
            click("保存")
            expect(p.get_by_text("已保存至项目中心")).to_be_visible()
            p.reload()
            click("现场照片")
            click("1 · 遮挡")
            expect(p.get_by_placeholder("现场说明（选填）")).to_have_value("路口")
            expect(p.get_by_alt_text("现场照片预览")).to_be_visible()
            click("关闭现场照片")
            p.get_by_role("button", name="新建项目").click()
            p.keyboard.press("Escape")
            q = p.request.post(
                url + "/api/projects",
                headers={"x-studio": "1"},
                form={"name": "原流程", "demo": "true"},
            )
            assert q.ok
            p.reload()
            p.get_by_role("button", name="原流程").click()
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
            p.locator(".editCause").select_option(label="路缘变化")
            click("存本机")
            expect(p.get_by_text("已加密保存到本机")).to_be_visible()
            p.context.set_offline(False)
            click("联网同步")
            expect(p.get_by_text("已同步并清除本机副本")).to_be_visible()
            p.reload()
            expect(p.get_by_text("已安装 1 / 50", exact=False)).to_be_visible()
            project_id = p.request.get(url + "/api/projects").json()[0]["id"]
            audit = p.request.get(
                url + "/api/projects/" + project_id + "/capture"
            ).json()
            assert audit["initial"] == 49 and audit["photos"] == 1
            assert audit["events"][-1]["cause"] == "路缘变化"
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
            verify_capture(p, url)
            assert not errors, errors
            b.close()
            print("UI smoke passed")
        finally:
            proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
