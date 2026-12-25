"""Local CAD bridge. Preview geometry is independent of placement evidence."""

import hashlib, json, math, re, subprocess, tempfile
from collections import OrderedDict
from pathlib import Path
from itertools import islice

from ezdxf.path import from_hatch, make_path
from scripts.cad_inventory import open_drawing

# Access is serialized by planner.lock. No vector data in revision or training JSON.
cache = OrderedDict()
METERS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}


def key(raw, info):
    return (
        hashlib.sha256(raw).digest(),
        info["cad"]["space"],
        info["cad"]["unit"],
        tuple(info["frame"]),
    )


def vectors(doc, info):
    space = info["cad"]["space"]
    x0, y0, k = info["frame"]
    k *= info["cad"]["unit"] or 1
    hidden = {l.dxf.name.casefold() for l in doc.layers if l.is_off() or l.is_frozen()}
    layers = {}
    count = skipped = vertices = 0

    def xy(p):
        return [x0 + p[0] * k, y0 - p[1] * k]

    def visit(e, parent="0", depth=0):
        nonlocal count, skipped, vertices
        count += 1
        if count > 250000 or vertices > 600000:
            raise OverflowError("图纸过密")
        name = e.dxf.get("layer", "0")
        name = parent if name == "0" else name
        if name.casefold() in hidden or e.dxf.get("invisible", 0):
            return
        t = e.dxftype()
        if t in ("INSERT", "DIMENSION", "LEADER", "MLEADER", "MULTILEADER"):
            if depth >= 9 or (
                t == "INSERT"
                and (not e.block() or e.block().block.is_xref or e.mcount > 1)
            ):
                skipped += 1
                return
            for sub in e.virtual_entities():
                safe(sub, name, depth + 1)
            for a in getattr(e, "attribs", []):
                safe(a, name, depth + 1)
            return
        row = layers.setdefault(name, dict(name=name, paths=[], texts=[], snaps=[]))
        if t in ("TEXT", "ATTRIB", "MTEXT"):
            text = e.plain_text()[:1500].strip()
            if not text:
                return
            m = t == "MTEXT"
            if m:
                pos = e.dxf.insert
                rot = e.get_rotation()
                h = e.dxf.char_height
                anchor = e.dxf.get("attachment_point", 1)
            else:
                align, pos, _ = e.get_placement()
                pos = e.ocs().to_wcs(pos)
                rot = e.dxf.get("rotation", 0)
                h = e.dxf.height
                a = align.name
                anchor = (0 if "TOP" in a else 3 if "MIDDLE" in a else 6) + (
                    2 if "CENTER" in a or a == "MIDDLE" else 3 if "RIGHT" in a else 1
                )
            row["texts"].append(
                [*xy(pos), abs(h * k), -math.radians(rot), anchor, text]
            )
            return
        if t not in (
            "LINE",
            "LWPOLYLINE",
            "POLYLINE",
            "ARC",
            "CIRCLE",
            "ELLIPSE",
            "SPLINE",
            "HATCH",
            "SOLID",
            "TRACE",
            "3DFACE",
        ):
            skipped += 1
            return
        paths = from_hatch(e) if t == "HATCH" else (make_path(e),)
        for path in paths:
            pts = []
            for p in islice(path.flattening(0.015 / k, segments=6), 600001):
                vertices += 1
                if vertices > 600000:
                    raise OverflowError("图纸过密")
                pts.extend(xy(p))
            if len(pts) >= 4:
                row["paths"].append(pts)
                if t == "LINE":
                    row["snaps"].extend(
                        [pts[:2], pts[-2:], xy(e.dxf.start.lerp(e.dxf.end))]
                    )
                elif t == "LWPOLYLINE":
                    row["snaps"].extend(xy(p) for p in e.vertices_in_wcs())
                elif t in ("ARC", "CIRCLE"):
                    row["snaps"].append(xy(e.ocs().to_wcs(e.dxf.center)))
                    if t == "ARC":
                        row["snaps"].extend([pts[:2], pts[-2:]])

    def safe(e, parent="0", depth=0):
        nonlocal skipped
        try:
            visit(e, parent, depth)
        except OverflowError:
            raise
        except Exception:
            skipped += 1

    for entity in doc.layouts.get(space):
        safe(entity)
    rows = sorted(
        (r for r in layers.values() if r["paths"] or r["texts"]),
        key=lambda r: r["name"],
    )
    if not rows:
        raise ValueError("无矢量图元")
    return json.dumps(
        dict(layers=rows, skipped=skipped, unitHint=read_hint(doc, space)),
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()


def view(raw, ext, info, doc=None):
    token = key(raw, info)
    if token not in cache:
        if doc is None:
            with tempfile.TemporaryDirectory() as td:
                src = Path(td) / ("drawing" + ext)
                src.write_bytes(raw)
                doc, _ = open_drawing(src)
        data = vectors(doc, info)
        if len(data) > 48 * 1024**2:
            raise ValueError("矢量图过大")
        cache[token] = data
        while len(cache) > 3:
            cache.popitem(last=False)
    cache.move_to_end(token)
    return cache[token]


def unit_hint(doc, space):
    # INSUNITS is an insertion setting. A note can describe paper dimensions.
    # Surface evidence for confirmation; neither source silently sets a scale.
    if space.lower() != "model":
        return None, "布局请按当前空间标定。"
    hints = {}
    factors = {"米": 1, "毫米": 0.001, "厘米": 0.01, "m": 1, "mm": 0.001, "cm": 0.01}
    pattern = re.compile(
        r"(?:本图|图中|本工程)(?:标注的|所有|全部)?尺寸(?:、(?:坐标|标高|高程))*(?:均)?(?:单位均以|单位以|以|单位为|单位[:：])(?:为)?(毫米|厘米|米|mm|cm|m)(?:为单位|计|为计量单位)?(?=$|[。；，,;.!！])",
        re.I,
    )
    for layout in doc.layouts:
        for entity in layout.query("TEXT MTEXT"):
            for m in pattern.finditer(re.sub(r"[ \t]", "", entity.plain_text())):
                hints[factors[m[1].lower()]] = layout.name + "「" + m[0] + "」"
    header = METERS.get(doc.units)
    if len(hints) > 1 or (header and hints and header not in hints):
        return None, "图纸单位依据冲突，请核实模型空间比例。"
    if header:
        return header, "图头 INSUNITS"
    if hints and doc.units == 0:
        return next(iter(hints.items()))
    return None, "图头未提供可用比例，请填单位或量取已知长度。"


def read_hint(doc, space):
    try:
        return unit_hint(doc, space)
    except Exception:
        return None, "单位信息不可用，请核实比例。"


def metadata(raw, ext, info, doc, settings):
    unit = settings.get("unit")
    space = settings.get("space", "Model")
    suggested, evidence = read_hint(doc, space)
    info["cad"] = dict(
        space=space,
        unit=unit,
        header=doc.units,
        suggested=suggested,
        evidence=evidence,
        spaces=doc.layouts.names(),
    )
    try:
        view(raw, ext, info, doc)
    except Exception:
        info["warnings"].append("矢量底图生成失败，保留简图。请核实外参和图元数量。")


def marked(raw, ext, info, points):
    meta = info.get("cad", {})
    unit = meta.get("unit")
    if (
        ext not in (".dwg", ".dxf")
        or meta.get("space", "").lower() != "model"
        or not unit
        or not info["metric"]
        or not points
    ):
        raise ValueError("请在已标定的模型空间保存点位")
    x0, y0, k = info["frame"]
    planned = []
    for pt in points:
        name = pt["id"]
        if pt["kind"] not in ("BL", "UWB") or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,48}", name
        ):
            raise ValueError("无效编号")
        x, y = pt["xy"]
        pos = ((x - x0) / (k * unit), (y0 - y) / (k * unit))
        if not all(math.isfinite(v) for v in pos):
            raise ValueError("坐标无效")
        planned.append(("STUDIO_" + pt["kind"], name, pos))
    radius, height = 0.18 / unit, 0.25 / unit
    layers = {layer: (5 if layer == "STUDIO_BL" else 30) for layer, _, _ in planned}
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        src = root / ("marked" + ext)
        src.write_bytes(raw)
        original, _ = open_drawing(src)
        if any(layer in original.layers for layer in layers):
            raise ValueError("原图已有同名点位层，请使用未标点的原图")
        if ext == ".dwg":
            engines = sorted(
                Path("C:/Program Files/Autodesk").glob("AutoCAD */accoreconsole.exe")
            )
            if not engines:
                raise ValueError("未找到本机 AutoCAD 核心")
            commands = ['(setvar "TILEMODE" 1)']
            for layer, color in layers.items():
                commands.append(
                    f"""(entmake '((0 . "LAYER")(100 . "AcDbSymbolTableRecord")(100 . "AcDbLayerTableRecord")(2 . "{layer}")(70 . 0)(62 . {color})(6 . "Continuous")))"""
                )
            for layer, name, (x, y) in planned:
                commands.append(
                    f"""(entmake '((0 . "CIRCLE")(8 . "{layer}")(10 {x:.12f} {y:.12f} 0.0)(40 . {radius:.12f})))"""
                )
                commands.append(
                    f"""(entmake '((0 . "TEXT")(8 . "{layer}")(10 {x + 2 * radius:.12f} {y + radius:.12f} 0.0)(40 . {height:.12f})(1 . "{name}")))"""
                )
            script = root / "mark.scr"
            script.write_text(
                "\n".join(commands + ["_.QSAVE", "_.QUIT", "_N", ""]), encoding="ascii"
            )
            subprocess.run(
                [str(engines[-1]), "/i", str(src), "/s", str(script), "/l", "en-US"],
                cwd=root,
                check=True,
                timeout=120,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            doc = original
            for layer, color in layers.items():
                doc.layers.add(layer, color=color)
            for layer, name, (x, y) in planned:
                attr = {"layer": layer}
                doc.modelspace().add_circle((x, y), radius, dxfattribs=attr)
                doc.modelspace().add_text(
                    name, height=height, dxfattribs=attr
                ).set_placement((x + 2 * radius, y + radius))
            doc.saveas(src)
        check, _ = open_drawing(src)
        if check.units != original.units or not set(original.layouts.names()) <= set(
            check.layouts.names()
        ):
            raise ValueError("输出图纸单位或布局不一致")
        for layer in layers:
            rows = [e for e in check.modelspace() if e.dxf.layer == layer]
            circles = [e.dxf.center for e in rows if e.dxftype() == "CIRCLE"]
            labels = [e.dxf.text for e in rows if e.dxftype() == "TEXT"]
            expected = [(name, xy) for l, name, xy in planned if l == layer]
            if (
                len(circles) != len(expected)
                or labels != [n for n, _ in expected]
                or any(
                    math.dist((pos.x, pos.y), xy) * unit > 0.0001
                    for pos, (_, xy) in zip(circles, expected)
                )
            ):
                raise ValueError("CAD 回读点号或坐标不符，已停止导出")
        return src.read_bytes()
