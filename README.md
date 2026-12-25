# Beacon Studio · 定位工程工作台

独立的本地 Web 应用，复用 [定位布点算法 2c59581](https://github.com/Darling5/place-location-beacons/tree/2c5958103b37a5f9f9bee4f7002dc48c7993f78a)。Vue 3、TypeScript、Konva、FastAPI 和 SQLAlchemy。只在受控设备上使用。公开仓库不存储用户图纸。

## 使用发布包

从 [Releases](https://github.com/Darling5/beacon-studio/releases) 下载版本附带的 beacon-studio-v…zip。解压后进入含 run.py 的目录。推荐 Python 3.13，Mac 可将 python 换成 python3。

```sh
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell 改用 .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt -r engine/requirements.txt
python run.py
```

打开 http://127.0.0.1:8765 。可先点击「用示范园区走一遍流程」，选「知道人员在哪个区域」并确认两段道路。应得到 49 个蓝牙点。示范图使用已知边线与比例，不能用于现场。保存后重开项目可继续编辑。手动修改后需重新核对间距和遮挡。

## 真实项目

- 支持单张 JPG、PNG、单页或指定页 PDF、DXF。DWG 需要本机 Windows AutoCAD 核心。单个上传文件最多 128 MB。原图独立保存。CAD 底图为简化线稿，若显示不全请用本地导出的平面图。
- 一张图一个项目。按目标与偏好获得推荐，选择 BL 道路初排、UWB 二维 TOF 或不重叠的混合区域。核实道路编号、现场候选安装位置与高度。比例不足先标定。无可用候选时可手动补点。自动建议由本地规则、OCR 和几何算法生成，无云端推理。
- 卷尺标定使用同页已知实长。UWB 试算假定卡片高度 1.4 米，采样步长 2 米，强证据墙体按全高处理。楼梯上下口和室内深处覆盖需另核。手动点不代表通过几何检验。
- 默认回环地址单机免登录，勿对外转发。默认 SQLite 保存在 data/projects.db，建议通过 STUDIO_DATA 指定长期目录。升级前停止服务，备份数据目录并在新版中指向原目录。文件和数据库仅限内部权限。不要向 Git 提交数据。

## 源码开发

将算法仓库指定提交检出到 engine 或同级 place-location-beacons。安装以上 Python 依赖及 pytest 和 httpx。使用 Node 22.12+，运行 npm ci、npm run build、python -m pytest tests、python run.py。可选安装 Playwright，在有 Edge 的 Windows 或已安装 Playwright Chromium 的 Linux 上运行 python tests/ui_check.py，使用独立临时库。

发布由 GitHub Actions 在主分支执行。仅发布通过测试的带版本提交，版本记录位于 notes 目录。
