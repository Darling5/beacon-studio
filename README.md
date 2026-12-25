# Beacon Studio · 定位工程工作台

独立的本地 Web 应用，复用 [定位布点算法 e687e6a](https://github.com/Darling5/place-location-beacons/tree/e687e6a4015e162ec6c86ba36702475d1af2cb21)。Vue 3、TypeScript、Konva、FastAPI 和 SQLAlchemy。只在受控设备上使用。公开仓库不存储用户图纸。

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

- 支持单张 JPG、PNG、单页或指定页 PDF、DXF。DWG 需要本机 Windows AutoCAD 核心。单个上传文件最多 128 MB。原图独立保存。新建 CAD 项目支持矢量预览和图层开关，详细范围见下方 V3.3 说明。
- 一张图一个项目。按目标与偏好获得推荐，选择 BL 道路初排、UWB 二维 TOF 或不重叠的混合区域。核实道路编号、现场候选安装位置与高度。比例不足先标定。无可用候选时可手动补点。自动建议由本地规则、OCR 和几何算法生成，无云端推理。
- 卷尺标定使用同页已知实长。UWB 试算假定卡片高度 1.4 米，采样步长 2 米，强证据墙体按全高处理。楼梯上下口和室内深处覆盖需另核。手动点不代表通过几何检验。
- 默认回环地址单机免登录，勿对外转发。默认 SQLite 保存在 data/projects.db，建议通过 STUDIO_DATA 指定长期目录。升级前停止服务，备份数据目录并在新版中指向原目录。文件和数据库仅限内部权限。不要向 Git 提交数据。

## 源码开发

将算法仓库指定提交检出到 engine 或同级 place-location-beacons。安装以上 Python 依赖及 pytest 和 httpx。使用 Node 22.12+，运行 npm ci、npm run build、python -m pytest tests、python run.py。可选安装 Playwright，在有 Edge 的 Windows 或已安装 Playwright Chromium 的 Linux 上运行 python tests/ui_check.py，使用独立临时库。

发布由 GitHub Actions 在主分支执行。仅发布通过测试的带版本提交，版本记录位于 notes 目录。

## V2.1 团队协作

需要团队模式时先停止服务并备份。运行 `python run.py --admin manager` 按提示设置至少 12 字符的密码，再启动服务。只有首个管理员可从终端建立。之后同组织账号共享该部署中的项目。管理员可在侧栏添加成员和停用账号。请为每个客户使用独立数据库与部署。

| 角色 | 写入权限 |
| --- | --- |
| 管理员 | 全部功能及成员管理 |
| 售前 | 建项目、规划、改点 |
| 设计 | 售前权限及历史恢复 |
| 实施 | 修改点位和记录现场变动 |
| 负责人 | 确认设计、恢复版本 |

每次保存生成版本。多人编辑使用版本号检查，旧草稿返回冲突，需另存并核对。V2.0 数据首次更新时补记升级前状态。恢复以新版本记录。默认单机 SQLite，团队服务器可将 DATABASE_URL 设置为受控 PostgreSQL 的 SQLAlchemy psycopg 连接地址。图面坐标仍使用本地平面坐标。

需要远程浏览器时，指定精确的 STUDIO_HOST 域名、启用团队登录，在受信任的 HTTPS 反向代理后面运行，限内网访问。禁止对公网暴露测试服务。会话有效 8 小时，密码使用 Argon2id。参考 [OWASP 会话指南](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) 和 [密码存储指南](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)。上线前需自行完成组织的权限、备份和部署审核。

## 现场作业

侧栏「离线作业」下载已保存版本。只在受控设备的 localhost 或 HTTPS 使用，需联网首次打开并等待网页缓存就绪。单个浏览器站点仅支持一个副本。使用独立长口令，勿复用登录密码。按 [Service Worker](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers) 缓存界面资源，跳过 API。项目与底图按 [Web Crypto](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/deriveKey) 在本机加密存入 IndexedDB。浏览器清理、系统回收空间或丢失口令都可能导致草稿无法恢复。下载者离线期间可凭口令查看该副本，撤权不会远程擦除。

- 选点核对设备，扫码由 [jsQR](https://github.com/cozmo/jsQR) 在浏览器解码照片，亦可手输。设备号在项目内唯一。现场照片每点一张压缩 JPEG，项目编码后合计最多 12 MB，每次保存含完整快照。大项目需分区域管理。
- 主动点「存本机」。联网后使用原账号手动同步，过期可在另一个标签页重新登录。版本冲突将保留副本，核对差异后人工合并。可导出含图纸与照片的明文 JSON，仅限受控设备人工核对，未实现自动导入。成功同步后清除本机副本。
- 桌面浏览器模拟窄屏与断网的自动检查不覆盖每种手机相机、系统和离线空间策略。出发前在目标设备实际断网、重开、试存和同步。

## V2.3 对比与交付

先保存设计，在「版本」中由管理员或负责人确认设计。实施后保存现场版，选择原设计的「对比与导出」。图面会标出新增、删除、移位及属性变化。按点号关联，现场移动请拖动原点。不同底图范围、比例、页码或图层禁止直接比对。

导出 ZIP 包含图像型 PDF、PNG、点位与变更 CSV、说明和 [DXF 米制点位图层](https://ezdxf.readthedocs.io/en/stable/concepts/units.html)。图纸原点和比例见说明。CSV 对可能被识别为公式的文本加前置单引号，导入时将设备号设为文本。安装记录以用户标记为准。非示范、已知比例、设计已确认且点位全部已安装时生成竣工复核稿，仍需人工验收。密集位置可能遮挡编号，请用清单和 CAD 放大复核。导出不含现场照片。

## V3.0 工程经验

识图没有可靠道路时，可在标定后选择「补画直路」，依次点击中心线两端，输入实测净宽。避免穿过建筑、跨越交叉口或把不同楼层画在一起。拐角、安装面、遮挡和换层须人工确认。默认上限 10 米，若一段路无法满足间距要求，整批返回核对提示，防止默默漏掉该路段。

1. 在较早版本上确认设计，实施后将实际位置、安装状态保存为新版本。在「版本」对比原设计，由负责人或管理员复核并点击加入经验库。可撤回，项目有新版本后旧统计自动停止参与。
2. 排除示范、估算比例、未安装完成和未复核的版本。经验表只存项目引用、原文件指纹、版本与复核者、变更计数和间距统计。每张原文件按内容去重，排除当前原图。不同编码的同一图纸仍需人工去重。资料留在本部署。
3. 仅分析全景图双端点直路，窄路按两侧交错测实际距离，宽路分别测两侧间距。检查端部覆盖、连续点列、边线匹配及 8–10 米范围。每种路型至少四个有效间隔才形成该图的中位数。
4. 同路型至少三张其他原图且各图中位数的中位数不超过 9 米时，可勾选试算 9 米上限。无解则回到默认方案。三图门槛和边线匹配容差 0.35 米、沿线端点容差 0.5 米是内测策略，需结合真实项目评估。不会放宽规范、自动替换已保存点位或训练大模型。UWB 仅统计变更。

## 团队容器部署（可选）

在解压后的发布包中，按 [Compose 服务就绪检查](https://docs.docker.com/compose/how-tos/startup-order/) 启动 PostgreSQL 16 与工作台。请为本项目使用独立目录和卷。在本地受限文件 .env 设置 STUDIO_HOST 为精确内网域名，DB_PASSWORD 与 DB_ADMIN_PASSWORD 分别为两个独立随机长十六进制串。初始数据库使用独立应用角色。仅首次启动时建立管理员。

```sh
docker compose build web
docker compose up --wait db
docker compose run --rm web python run.py --admin manager
docker compose up -d web
```

仅转发宿主机回环端口 8765。在同机受信任的 HTTPS 代理传递正确的 Host，配置上传大小与超时，团队登录 Cookie 要求 HTTPS。此配置使用 PostgreSQL 普通表和应用层几何计算，不依赖地理坐标。容器不支持 DWG。停止可运行 docker compose down，保留数据库卷。升级前先验证数据库备份与恢复，回退使用原版本及匹配的备份。

## V3.1 分步识图与复核

在「确认部署方式」里查看建议及当前缺少的条件。点击道路右侧的「定位」在图上高亮对应路段。勾选后可选填实测净宽，覆盖本次规划的宽度并保留原始识别结果。10 米及以上两侧安装，低于 10 米按两侧交错检查。原中心线不会随净宽平移。历史项目保留原识图结果。如需重新识别有已存点位的图纸，请另建项目，保留旧版本对照。

已标定的 CAD 图支持从含弧开放轻量折线中补找直路候选，需人工选择。详见[评测结果与助手接口](EVALUATION.md)。当前使用本地规则引导，可由其他客户端调用，未接入外部大模型。

## V3.2 验收与训练数据采集

初排在生成时独立留存。保存设计并确认基准后，可按批次记录变更原因，现场实施后在「版本 → 项目验收与训练授权」记录验收或返工。训练授权默认关闭。管理员核对站点分组和逐点原因后，可以单独授权并下载 JSONL。版本变化或撤回后需重新授权。详见[使用说明与数据边界](CAPTURE.md)。

## V3.3 本机 CAD

1. 导入可信 DWG 或 DXF。Windows 上 DWG 由 AutoCAD Core Console 处理。工作台从同一份解析结果绘制可缩放的二维线条、曲线、填充边界、文字和部分尺寸。CAD 图层面板可搜索、显隐原本可见的图层。显隐不改变识别、校验和导出。可开启捕捉，靠近直线端点和中点、轻量多段线顶点、圆心、弧心和弧端点时吸附。隐藏的层不参与捕捉。
2. 先选空间并校准，再布点。新建 CAD 项目不默认勾选道路，请逐段定位后选择，以免将场外道路或详图计入。Model 可参考 INSUNITS 或图面明确单位说明，核对后采用。图头的[插入单位](https://help.autodesk.com/view/ACD/2027/ENU/?guid=GUID-A58A87BB-482B-4042-A00A-EEF55A2B4FD8)和布局说明都可能与实际模型有差异。也可点选已知长度、输入米数。存在图头冲突时须复核源文件。已保存点位的项目保留原坐标，需改比例时请新建项目。旧项目未记录原始单位和空间，保留简图，可下载原图另建项目。
3. 保存点位后点顶部 CAD。Model 空间的已标定图支持在原图副本新增 STUDIO_BL、STUDIO_UWB 图层的圆和点号。DXF 由 ezdxf 重写，DWG 使用默认安装目录的 AutoCAD 核心在副本中[创建对象](https://help.autodesk.com/view/ACD/2027/ENU/?guid=GUID-D47983BA-1E5D-417D-85B8-6F3DE5F506BA)并保存，可能升级 DWG 文件格式。输出前回读点号和圆心，拒绝目标图层重名。仅写入平面坐标，未写入照片、设备和安装记录。原有 ZIP 中的 DXF 仍仅含米制点位层。
4. Windows 本机单人模式且检测到默认安装目录的 acad.exe 时，可直接打开原图副本或带点副本。每次在数据目录 cad-open 中生成独立文件，请按项目管理这些副本。桌面修改不会回传。团队、容器、离线作业均不启动桌面软件。

预览范围沿用工作台的识别图幅。字体、线型、颜色、布局视口、复杂块、外参和特殊对象可能简化或缺失。过大图纸、离线作业、旧版项目或矢量加载失败时仍使用简图。以桌面复核为准。显示曲线不代表算法已将曲线纳入布点。图层和识别结果分开显示，建筑高度注记和楼层平面标题分开判断。图纸仍需人工核实后用于施工。
