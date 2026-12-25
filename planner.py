"""Offline bridge to the audited placement engine. Drawings never leave this process."""

from pathlib import Path
import io, sys, tempfile, threading
from PIL import Image, ImageDraw, ImageFont
from shapely import Point, Polygon, LineString

root = Path(__file__).resolve().parent
engine = root / "engine"
if not engine.exists():
    engine = root.parent / "place-location-beacons"
sys.path.insert(0, str(engine))
from scripts.scene_plan import scene_workflow
from scripts.scene_detect import floor_key
from scripts.plan_uwb import plan
from scripts.plan_bluetooth import survey
from scripts.render_preview import font
import cad as drawing

lock = threading.Lock()


def sample():
    """Fictional, scaled plan. Numbers are for demonstration only."""
    im = Image.new("RGB", (1600, 1080), "#f5f7f4")
    d = ImageDraw.Draw(im)

    def label(x, y, t, n=20):
        try:
            f = font(n)
        except ValueError:
            f = ImageFont.load_default()
        d.text((x, y), t, font=f, anchor="mm", fill="#506577")

    for x in range(0, 1600, 40):
        d.line((x, 0, x, 1080), "#ebefed")
    for y in range(0, 1080, 40):
        d.line((0, y, 1600, y), "#ebefed")
    d.rectangle((65, 60, 1535, 1020), outline="#9baeb2", width=3)
    for y, w in [(402, 60), (826, 100)]:
        d.rectangle((100, y, 1500, y + w), fill="#dce4e6")
        for yy in (y, y + w):
            d.line((100, yy, 1500, yy), "#748893", 3)
        for x in range(112, 1480, 45):
            d.line((x, y + w / 2, x + 23, y + w / 2), "white", 3)
    for x, y, w, h, name in [
        (155, 128, 368, 196, "01   综合楼"),
        (606, 128, 320, 196, "02   生产车间"),
        (158, 530, 390, 210, "03   仓储区"),
        (1030, 530, 388, 210, "04   装配车间"),
    ]:
        d.rectangle((x + 8, y + 9, x + w + 8, y + h + 9), fill="#d9e1e2")
        d.rectangle((x, y, x + w, y + h), fill="#e9eff3", outline="#748e9f", width=4)
        for j in range(x + 10, x + w - 20, 25):
            d.line((j, y + 4, j, y + h - 5), "#dbe5eb", 2)
        d.rectangle(
            (x + 10, y + 11, x + w - 10, y + h - 11), outline="#a2b4be", width=2
        )
        d.rectangle(
            (x + w / 2 - 97, y + h / 2 - 22, x + w / 2 + 97, y + h / 2 + 22),
            fill="#e9eff3",
        )
        label(x + w / 2, y + h / 2, name, 24)
        for j in range(x + 27, x + w - 30, 69):
            d.line((j, y + h, j + 28, y + h), "white", 5)
    for x, y in [(1100, 216), (1276, 216), (710, 635), (880, 635)]:
        for r in [71, 59, 16]:
            d.ellipse(
                (x - r, y - r, x + r, y + r), fill="#edf1f2", outline="#7b929f", width=3
            )
        d.line((x, y - 56, x, y + 56), "#9aafba", 2)
    for x in [95, 570, 975, 1480]:
        for y in [120, 164, 208, 252, 296, 332, 535, 579, 623, 667, 711, 755]:
            d.ellipse(
                (x - 13, y - 13, x + 13, y + 13),
                fill="#cfdfd2",
                outline="#a4c4af",
                width=2,
            )
    label(230, 974, "0               10              20 m")
    d.line((122, 994, 322, 994), "#53687c", 4)
    label(1310, 976, "N   ↑     /     示范园区总平面图", 23)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def parse(raw, ext, settings, demo=False):
    cad = ext in (".dwg", ".dxf")
    opts = {}
    if cad:
        opts["空间"] = settings.get("space", "Model")
        if settings.get("unit"):
            opts["每图单位米"] = settings["unit"]
    elif settings.get("mark"):
        m = list(settings["mark"])
        opts["标定线"] = [{"端点_像素": [m[:2], m[2:4]], "长度_米": m[4]}]
    if demo:
        opts = {
            "标定线": [{"端点_像素": [[100, 402], [1500, 402]], "长度_米": 140}],
            "OCR": False,
        }
    with tempfile.TemporaryDirectory() as folder, lock:
        src = Path(folder) / ("drawing" + ext)
        src.write_bytes(raw)
        media = {"include_cad": cad}
        r = scene_workflow(
            src, opts, "识图", settings["page"] if ext == ".pdf" else None, None, media
        )
        im = media["image"]
        buf = io.BytesIO()
        im.save(buf, "PNG")
    frame = r["底图变换"]
    x0, y0 = frame["原点像素"]
    k = frame["每单位像素"]
    cal = r.get("页面", [{}])[0].get("比例", {})
    scene = r["场景"]
    if demo:
        scene["道路"] = [
            dict(编号="R001", 坐标=[[10, 64.7], [150, 64.7]], 净宽=6, 等级="较强"),
            dict(编号="R002", 坐标=[[10, 20.3], [150, 20.3]], 净宽=10, 等级="较强"),
        ]
    info = dict(
        size=list(im.size),
        frame=[x0, y0, k],
        metric=r["坐标单位"] == "米",
        scene=scene,
        floor=r["本层"] or "",
        warnings=r["待核"],
        page=settings["page"],
        pages=r.get("总页数", 1),
        estimate=bool(cal and cal.get("可信度") != "已知尺寸"),
        interval=cal.get("每米像素参考范围"),
        demo=demo,
    )
    if cad:
        with lock:
            drawing.metadata(raw, ext, info, media["cad_doc"], settings)
    return info, buf.getvalue()


def roads_for(info, intent):
    x0, y0, k = info["frame"]
    widths = intent.get("widths", {})
    rows = [
        {**r, "净宽": widths.get(r["编号"], r["净宽"])}
        for r in info["scene"]["道路"]
        if r["编号"] in intent.get("roads", [])
    ]
    for i, t in enumerate(intent.get("traces", []), 1):
        rows.append(
            {
                "编号": f"手绘{i}",
                "净宽": t["width"],
                "坐标": [[(x - x0) / k, (y0 - y) / k] for x, y in t["ends"]],
            }
        )
    return rows


def generate(
    info, selection, method, sites, height, area, traces=None, tighten=(), widths=None
):
    if not info["metric"]:
        raise ValueError("请先校准图纸比例")
    scene = info["scene"]
    if len({floor_key(v["楼层"]) for v in scene["楼层"]}) > 1:
        raise ValueError("发现多个楼层，请分图处理")
    x0, y0, k = info["frame"]

    def world(p):
        return [(p[0] - x0) / k, (y0 - p[1]) / k]

    def pixel(p):
        return [x0 + p[0] * k, y0 - p[1] * k]

    blocks = [Polygon(b["坐标"]) for b in scene["建筑"] if b["等级"] == "较强"]
    walls = [LineString(w["坐标"]) for w in scene["墙线"] if w["等级"] == "较强"]
    warnings = []
    result = []
    roads = []
    zone = None
    if method != "BL":
        if len(area) < 3 or len(sites) < 3:
            raise ValueError("先圈出重点区域，再标出至少三个可安装的 UWB 候选站")
        zone = Polygon(list(map(world, area)))
        if not zone.is_valid or not 0 < zone.area <= 5000:
            raise ValueError("区域需为有效多边形，超过 5000 平方米请分区")
        if not 0 < height <= 50:
            raise ValueError("请填写实测安装高度")
    if method != "UWB":
        rows = roads_for(
            info, dict(roads=selection, traces=traces or [], widths=widths or {})
        )
        if not rows or len(rows) != len(selection) + len(traces or []):
            raise ValueError("请选择图面上的有效道路")
        if info["floor"] and floor_key(info["floor"]) != "1":
            raise ValueError("请使用厂区全景图规划道路")
        borders = []
        for r in rows:
            w = r["净宽"]
            if r.get("等级") == "待辨认":
                warnings.append(
                    f"{r['编号']} 来自待辨认边线，请确认可安装面、拐角和实际走向"
                )
            if r["编号"] in (widths or {}):
                warnings.append(
                    f"{r['编号']} 采用实测净宽 {w:g} 米，中心线位置仍需核对"
                )
            if (
                r["编号"] not in (widths or {})
                and not r["编号"].startswith("手绘")
                and info["estimate"]
                and info["interval"]
                and w * k / info["interval"][1] < 10 <= w * k / info["interval"][0]
            ):
                raise ValueError("估算路宽跨过 10 米，请用已知实长重新标定")
            line = LineString(r["坐标"])
            if not 2.4 <= w <= 35 or not 0.1 <= line.length <= 10000:
                raise ValueError("请核实比例及道路净宽")
            footprint = line.buffer(w / 2, cap_style="flat")
            if any(
                footprint.intersects(q)
                for q in blocks + walls + borders + ([zone] if zone is not None else [])
            ):
                raise ValueError(
                    r["编号"] + " 涉及建筑、墙线、路口或混合区域重叠，请分段核对"
                )
            borders.append(footprint)
            roads.append(
                {
                    "名称": r["编号"],
                    "净宽_米": w,
                    "中心线_米": r["坐标"],
                    "独立起点": True,
                }
            )
        for road in roads:
            bl = survey({"道路": [road]})
            if not bl["点位"]:
                raise ValueError("、".join(bl["待核"][:2]) or "请复核路段")
            category = "wide" if road["净宽_米"] >= 10 else "narrow"
            if category in tighten:
                try:
                    option = survey({"道路": [road], "最大间距_米": 9})
                except ValueError:
                    option = None
                if (
                    option
                    and option["点位"]
                    and not any("安装面" not in msg for msg in option["待核"])
                ):
                    bl = option
                    warnings.append(
                        road["名称"] + " 已应用经验建议，间距上限 9 米，需现场验证"
                    )
                else:
                    warnings.append(
                        road["名称"] + " 不适合 9 米上限，已恢复默认 10 米上限"
                    )
            warnings.extend(t for t in bl["待核"] if "安装面" not in t)
            for p in bl["点位"]:
                result.append(
                    dict(
                        id=f"BL-{len(result) + 1:03d}",
                        kind="BL",
                        xy=pixel(p["坐标_米"]),
                        floor="全景",
                    )
                )
            if len(result) > 3000:
                raise ValueError("点数超过 3000，请分图处理")
        if not result:
            raise ValueError("无法按规定间距完成初排，请核对路宽和路段长度")
    if zone is not None:
        floor = info["floor"] or "全景"
        if any(not zone.covers(Point(world(s))) for s in sites):
            raise ValueError("请在重点区域范围内选择候选站")
        z = {
            "名称": "重点区域",
            "楼层": floor,
            "定位模式": "TOF",
            "定位维度": 2,
            "卡片高度_米": 1.4,
            "采样步长_米": 2,
            "轮廓_米": list(map(world, area)),
            "候选基站": [
                {"点号": f"UWB-{i:03d}", "坐标_米": world(p) + [height]}
                for i, p in enumerate(sites, 1)
            ],
        }
        uwb = plan(
            {
                "操作": "选址",
                "区域": [z],
                "楼层障碍": {
                    floor: [
                        {"墙线_米": list(g.coords)}
                        for g in walls + [b.exterior for b in blocks]
                    ]
                },
            }
        )
        warnings.extend(uwb["待核"])
        for s in uwb["区域"][0]["基站"]:
            result.append(
                dict(id=s["点号"], kind="UWB", xy=pixel(s["坐标_米"]), floor=floor)
            )
    return result, warnings + ["安装面、遮挡、楼梯与实际覆盖仍需现场核对"]


def guide(info, intent):
    """Advice only. Consumers cannot bypass the geometric checks in generate()."""
    scene = info["scene"]
    strong = sum(r["等级"] == "较强" for r in scene["道路"])
    pending = len(scene["道路"]) - strong
    scope = bool(intent["roads"] or intent["traces"])
    precise = intent["goal"] == "precise" or intent["preference"] == "accuracy"
    if precise:
        method = "MIX" if scope else "UWB"
        why = "精度优先，重点区域需核对可安装基站和遮挡。" + (
            "已选道路继续用蓝牙。" if scope else ""
        )
    elif (
        scope
        and any(b["等级"] == "较强" for b in scene["建筑"])
        and intent["goal"] == "unknown"
        and intent["preference"] == "balanced"
    ):
        method = "MIX"
        why = "已选道路且图中有明确建筑边界。若只需人员区域信息，可改选蓝牙。"
    else:
        method = "BL"
        why = "可先按区域覆盖规划蓝牙。需要重点区域精细定位时，再考虑 UWB。"

    def reply(action, message):
        return dict(
            recommended=method,
            reason=why,
            action=action,
            message=message,
            ready=action == "preview",
            strong=strong,
            pending=pending,
        )

    if len({floor_key(v["楼层"]) for v in scene["楼层"]}) > 1:
        return reply("split", "图中有多个楼层，请先拆分为单层图。")
    if not info["metric"]:
        return reply("scale", "请先确认绘图单位或点选一段已知长度。")
    if intent["method"] != "UWB":
        if info["floor"] and floor_key(info["floor"]) != "1":
            return reply("panorama", "请换用全景图规划道路。")
        if not scope:
            if scene["道路"]:
                return reply("select", "请定位并勾选实际道路。待辨认边线不会自动采用。")
            return reply("trace", "请补画直路的中心线，输入实测净宽。")
        if info["estimate"] and info.get("interval"):
            low, high = info["interval"]
            for road in scene["道路"]:
                key = road["编号"]
                if key in intent["roads"] and key not in intent["widths"]:
                    px = road["净宽"] * info["frame"][2]
                    if px / high < 10 <= px / low:
                        return reply(
                            "width", key + " 的估算净宽跨过 10 米，请填实测净宽。"
                        )
    if intent["method"] != "BL":
        if len(intent["area"]) < 3:
            return reply("area", "请圈出重点区域，至少点选三个拐角。")
        if len(intent["sites"]) < 3:
            return reply("sites", "请在区域内标出至少三个可安装的候选站。")
        if not 0 < intent["height"] <= 50:
            return reply("height", "请填写实测安装高度，单位为米。")
    return reply("preview", "输入已齐，可生成初排并检查几何冲突。")
