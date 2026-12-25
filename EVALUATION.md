# V3.1 内测评测方法

## 结论和限制

三处已核实米制变换的历史样段中，V3.0 找到了两处路段，V3.1 补回一处。开放轻量折线可能既有圆弧也有直段。按照 [ezdxf 1.4.5 的 bulge 定义](https://ezdxf.readthedocs.io/en/stable/dxfentities/lwpolyline.html)，只取起点 bulge 为零、长度至少 8 米的水平直段，与同层边线作第二轮互选。排除闭合符号、顶点高程不一致的折线、管线和信标图层。新候选仅供核对，不自动勾选。弧线和路口留给现场确认。

对照使用相同输入、固定范围和比例，选择中心线与抽查框相交的全部道路，按默认部署规则生成整段初排，再裁剪框内人工点和预测点。人工信标图层在解析时排除，人工点只在评分时读取。不使用经验推荐或实测宽度修正。指标描述显式选中候选后的结果，不能当作自动部署通过率。

| 2 米容差 | V3.0 | V3.1 |
| --- | ---: | ---: |
| 人工点未匹配率 | 87.8% | 85.4% |
| 预测点未匹配率 | 77.3% | 81.3% |
| 分段绝对数量误差之和 / 人工点总数 | 46.3% | 26.8% |
| 匹配距离中位数 | 1.16 m | 1.31 m |

5 米敏感性检查中，人工点未匹配率从 48.8% 降至 31.7%，预测点未匹配率从 4.5% 升至 12.5%。容差仅用于图面回归。数量更接近、位置仍有偏差，新增候选保留人工确认。人工历史图中的双排或单侧模式与现行窄路交错规则可能不同。人工点仅是对照，不代表现场验收结论。

同一批图曾参与调试，样本有限。未验证新站点泛化、无线覆盖或实际定位误差。正式验证应[按独立站点留出](https://scikit-learn.org/stable/modules/cross_validation.html#cross-validation-iterators-for-grouped-data)，同一站不同版本不跨组。工作台经验库仅按文件内容去重，独立评测时请另按站点分组。

## 本地复算

在同一平面米制坐标系内，按站点、楼层、互不重叠的区域及设备类型分段。每个样段使用固定 reference 和两版输出。两列坐标为 X 和 Y。可使用以下合成数据保存为 cases.json。

```json
[{"group":"demo","section":"BL-1","reference":[[0,0],[9,0]],"before":[[0,1]],"after":[[0,1],[9,1]]}]
```

```sh
python evaluate.py cases.json --radius 2
python evaluate.py cases.json --radius 5
```

每段独立进行 [SciPy 线性分配](https://docs.scipy.org/doc/scipy/reference/generated/scipy.optimize.linear_sum_assignment.html)。先最大化容差内配对数，再最小化这些配对的总距离。无预测时漏匹配均保留，分母为零或无有效距离显示 null。输出按输入顺序提供各段统计与汇总，无坐标。此工具不做训练集划分、自动坐标配准或单位推断。用户数据和导出的复算输入请放在仓库外。

## 分步助手接口

已登录且有规划权限的客户端向 `POST /api/projects/{id}/guide` 发送同初排接口的意图对象，可从空对象开始。写请求需携带同源工作台请求头 `X-Studio: 1`。只读建议包含 recommended、reason、action、message、ready、strong 和 pending。未提供 method 时按 BL 检查当前输入。用户选定方案后把 method 带回，再按 action 收集信息。split 与 panorama 需更换图纸，scale 需标定，select 与 trace 需确认或补画道路，width 需实测净宽，area、sites 和 height 对应 UWB 条件。preview 只说明基础输入齐备。生成仍需主动调用 plan，由规划器执行几何检查，保存需要另行确认。
