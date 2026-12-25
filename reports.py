"""Compare persisted revisions and export local-coordinate drawing sets."""

import csv, io, math, zipfile
import ezdxf
from PIL import Image, ImageDraw, ImageFont
from fastapi import HTTPException
from planner import font


def point_index(v):
    return {x["id"]: x for x in v.state["points"]}


def compare(a, b):
    if any(
        a.info.get(k) != b.info.get(k)
        for k in ("page", "size", "frame", "metric", "floor", "scene")
    ):
        raise HTTPException(409, "底图范围、比例或识别图层不同，无法直接对比")
    old, new = point_index(a), point_index(b)
    rows = []
    for key in sorted(old.keys() | new.keys()):
        x, y = old.get(key), new.get(key)
        flags = []
        d = None
        if not x:
            flags.append("新增")
        elif not y:
            flags.append("删除")
        else:
            if x["xy"] != y["xy"]:
                flags.append("移位")
                if b.info["metric"]:
                    d = round(math.dist(x["xy"], y["xy"]) / b.info["frame"][2], 3)
            for k, label in (
                ("kind", "类型"),
                ("floor", "楼层"),
                ("device", "设备"),
                ("installed", "安装"),
                ("note", "备注"),
                ("photo", "照片"),
            ):
                if (x.get(k) or "") != (y.get(k) or ""):
                    flags.append(label)
        if flags:
            rows.append(
                dict(
                    id=key,
                    flags=flags,
                    before=x and x["xy"],
                    after=y and y["xy"],
                    meters=d,
                )
            )
    return rows


def csv_bytes(rows):
    out = io.StringIO(newline="")

    def safe(v):
        if isinstance(v, str):
            v = " ".join(v.splitlines()).replace("\t", " ")
            if v.lstrip().startswith(tuple("=+-@＝＋－＠")):
                return "'" + v
        return v

    csv.writer(out, quoting=csv.QUOTE_ALL).writerows(
        [safe(x) for x in row] for row in rows
    )
    return out.getvalue().encode("utf-8-sig")


def faces(n):
    try:
        return font(n)
    except ValueError:
        return ImageFont.load_default(size=n)


def sheet(p, base, ready):
    im = Image.open(io.BytesIO(p.image)).convert("RGB")
    w, h = im.size
    scale = min(2, 2600 / max(w, h))
    w, h = max(1, round(w * scale)), max(1, round(h * scale))
    width = max(960, w + 64)
    out = Image.new("RGB", (width, h + 140), "white")
    offset = (width - w) // 2
    out.paste(im.resize((w, h)), (offset, 90))
    draw = ImageDraw.Draw(out)
    draw.rectangle((0, 0, width, 68), fill="#142638")
    title = "AS-BUILT / REVIEW" if ready else "DRAFT / CHECK ON SITE"
    draw.text((26, 16), title, font=faces(24), fill="white")
    draw.text(
        (width - 26, 32),
        f"R{base.number}  >  R{p.revision}    |    {len(p.state['points'])} sites",
        font=faces(20),
        anchor="rm",
        fill="#7cead0",
    )
    f = faces(15)
    draw.text(
        (26, h + 101),
        "BEACON STUDIO    /    Green = Installed     Blue = Pending     Circle = BL     Diamond = UWB     /     Local grid",
        font=f,
        fill="#163955",
    )
    for pt in p.state["points"]:
        x, y = pt["xy"]
        x = offset + round(x * scale)
        y = 90 + round(y * scale)
        col = "#087b61" if pt.get("installed") else "#125cbd"
        if pt["kind"] == "BL":
            draw.ellipse(
                (x - 8, y - 8, x + 8, y + 8), fill=col, outline="white", width=2
            )
        else:
            draw.polygon(
                [(x, y - 11), (x + 11, y), (x, y + 11), (x - 11, y)],
                fill=col,
                outline="white",
                width=2,
            )
        span = draw.textlength(pt["id"], font=f) / 2
        draw.text(
            (min(width - span - 4, max(span + 4, x)), y - 11),
            pt["id"],
            font=f,
            anchor="mb",
            fill=col,
            stroke_width=2,
            stroke_fill="white",
        )
    return out


def bundle(p, base):
    if not p.info["metric"] or not p.state["points"]:
        raise HTTPException(422, "交付需先完成标定并保存点位")
    diff = compare(base, p)
    x0, y0, k = p.info["frame"]
    points = p.state["points"]
    ready = bool(
        base.approved
        and not any(n.startswith("待补 · ") for n in p.state.get("notes", []))
        and not p.info["estimate"]
        and not p.info["demo"]
        and all(v.get("installed") for v in points)
    )
    prefix = "as-built-review" if ready else "draft"
    listing = [
        [
            "点号",
            "设备类型",
            "楼层",
            "X 米",
            "Y 米",
            "底图X像素",
            "底图Y像素",
            "设备编号",
            "安装",
            "备注",
        ]
    ]
    doc = ezdxf.new("R2010", units=ezdxf.units.M)
    for layer, color in [("BL", 5), ("UWB", 30)]:
        for state in ["INSTALLED", "PENDING"]:
            doc.layers.add(layer + "_" + state, color=color)
    m = doc.modelspace()
    for pt in points:
        x, y = pt["xy"]
        xy = (round((x - x0) / k, 5), round((y0 - y) / k, 5))
        installed = pt.get("installed")
        listing.append(
            [
                pt["id"],
                pt["kind"],
                pt["floor"],
                *xy,
                x,
                y,
                pt.get("device", ""),
                "已装" if installed else "待装",
                pt.get("note", ""),
            ]
        )
        attr = {"layer": pt["kind"] + ("_INSTALLED" if installed else "_PENDING")}
        m.add_circle(xy, 0.18, dxfattribs=attr)
        m.add_text(pt["id"], height=0.25, dxfattribs=attr).set_placement(
            (xy[0] + 0.25, xy[1] + 0.25)
        )
    text = io.StringIO()
    doc.write(text)
    buf = io.BytesIO()
    drawing = sheet(p, base, ready)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            prefix + ".dxf",
            text.getvalue().encode(doc.output_encoding, errors="dxfreplace"),
        )
        for fmt in ["PNG", "PDF"]:
            out = io.BytesIO()
            drawing.save(out, fmt, resolution=160, quality=95)
            z.writestr(prefix + "." + fmt.lower(), out.getvalue())
        z.writestr("points.csv", csv_bytes(listing))
        z.writestr(
            "changes.csv",
            csv_bytes(
                [["点号", "变动", "原像素", "新像素", "位移米"]]
                + [
                    [
                        r["id"],
                        "、".join(r["flags"]),
                        r["before"],
                        r["after"],
                        r["meters"],
                    ]
                    for r in diff
                ]
            ),
        )
        z.writestr(
            "说明.txt",
            f"{p.name}  R{base.number} → R{p.revision}\n"
            + ("竣工复核稿，需签认" if ready else "施工核对草稿，不作为验收依据")
            + f"\n设计已确认 {bool(base.approved)}　比例估算 {p.info['estimate']}　示范 {p.info['demo']}\n平面米制坐标，原点像素 ({x0},{y0})，每米 {k} 像素。DXF 仅含点位叠加层。\n"
            + "\n".join(p.state.get("notes", [])),
        )
    return prefix, buf.getvalue()
