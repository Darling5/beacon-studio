"""Versioned view metadata and project-local photo assets. No model uploads."""

import base64, hashlib, io, math
from typing import Literal
from PIL import Image
from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import Column, LargeBinary, String
from accounts import Base


class Asset(Base):
    __tablename__ = "view_photos"
    project = Column(String, primary_key=True)
    key = Column(String, primary_key=True)
    jpeg = Column(LargeBinary, nullable=False)


class View(BaseModel):
    model_config = ConfigDict(
        extra="forbid", allow_inf_nan=False, str_strip_whitespace=True
    )
    id: str = Field(pattern="^[0-9a-f]{32}$")
    xy: tuple[float, float]
    target: tuple[float, float] | None = None
    floor: str = Field(min_length=1, max_length=32)
    label: Literal["现场", "遮挡", "禁装", "可安装", "路缘", "楼梯"] = "现场"
    note: str = Field(default="", max_length=320)
    asset: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")
    image: str | None = Field(default=None, max_length=1100000)


def encode(image):
    try:
        header, data = image.split(",", 1)
        if header != "data:image/jpeg;base64":
            raise ValueError()
        with Image.open(
            io.BytesIO(base64.b64decode(data, validate=True)), formats=["JPEG"]
        ) as im:
            if max(im.size) > 1600:
                raise ValueError()
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=90)
            return buf.getvalue()
    except Exception as exc:
        raise HTTPException(422, "照片读取失败，请用不超过 1600 像素的 JPEG") from exc


def confirmed(p, v):
    if any(
        not 0 <= a < b for xy in (v.xy, v.target) if xy for a, b in zip(xy, p["size"])
    ):
        raise HTTPException(422, "拍摄位置或朝向超出图纸")
    if v.target and math.dist(v.xy, v.target) < 0.001:
        raise HTTPException(422, "请点选与拍摄位置不同的方向点")


def store(s, p, items):
    if items is None:
        return p.state.get("views", [])
    if len({v.id for v in items}) != len(items):
        raise HTTPException(422, "照片编号重复")
    result = []
    if sum(len(v.image or "") for v in items) > 24000000:
        raise HTTPException(422, "请分批保存本次新增照片")
    for v in items:
        confirmed(p.info, v)
        data = v.model_dump(mode="json", exclude={"image"})
        if v.image:
            photo = encode(v.image)
            key = hashlib.sha256(photo).hexdigest()
            if s.get(Asset, (p.id, key)) is None:
                s.add(Asset(project=p.id, key=key, jpeg=photo))
                s.flush()
            data["asset"] = key
        elif not v.asset or not s.get(Asset, (p.id, v.asset)):
            raise HTTPException(422, "本项目缺少对应照片，请重新选择")
        result.append(data)
    return result


def reproject(old, new, items):
    if not items:
        return []
    a, b = old.get("cad"), new.get("cad")
    if (
        old["page"] != new["page"]
        or (a or b)
        and (not a or not b or a["space"] != b["space"])
    ):
        raise HTTPException(409, "照片或点位已关联当前图面，切换空间请另建项目")

    def transform(xy):
        if not a:
            return xy
        x, y, k = old["frame"]
        u, v, t = new["frame"]
        ratio = (b["unit"] or 1) * t / ((a["unit"] or 1) * k)
        return [u + (xy[0] - x) * ratio, v + (xy[1] - y) * ratio]

    out = []
    for item in items:
        data = dict(item, xy=transform(item["xy"]))
        if item.get("target"):
            data["target"] = transform(item["target"])
        for xy in (data["xy"], data.get("target")):
            if xy and any(not 0 <= n < m for n, m in zip(xy, new["size"])):
                raise HTTPException(409, "标定后已有记录超出新图幅，已保留原版本")
        out.append(data)
    return out
