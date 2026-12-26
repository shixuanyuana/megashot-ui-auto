# 赛事云导播平台 UI 自动化（megashot-ui-auto）

针对 **AI 赛事云导播平台** 测试环境 `https://z.megashot.cn:9022` 的界面点击自动化，基于 **Python + Playwright + pytest**，重点覆盖 `/recording`（录像列表）页面的真实交互，并对左侧全部 17 个菜单做主内容区校验。所有用例只通过界面点击和断言完成，不直接调用后端接口，也不执行删除、设为热门、录制新视频等写操作。

## 场景管理与跨模块回归

当前目录共 129 条，按执行内容分为 67 条真实页面、30 条模拟、32 条规则与框架验证。登录需求单独计算，部分模拟用例也要先登录。首次运行冒烟回归或全部用例后，启动看板服务，按模块、单条、最近批次失败项或自定义场景运行。[场景说明与验证边界](场景操作说明.md)

在已经配置测试环境凭据的终端使用 `python run_ui.py -k test_scenario` 可运行第二批新增的 23 条场景。使用 `python run_ui.py -k "test_scenario or test_business"` 运行两批共 46 条新增用例。

## 业务查询回归

新增 [23 条业务用例与接口场景对照](业务查询回归.md)。在看板点击「业务查询回归」或用 `python run_ui.py -k test_business` 执行。15 条真实查询、8 条前端模拟均已单独验证通过。

## 新增用例前的历史运行结果

- 真实测试环境完整回归（`https://z.megashot.cn:9022`）：**83 passed，0 failed，0 skipped**，耗时约 3 分 12 秒
- 冒烟回归（`--smoke`）：**8 passed**，约 52 秒
- 公开检查（`--public-only`，无需账号）：**46 passed，37 deselected**，约 70 秒
- 点击巡检：**14 张**关键页面截图（含登录页、录像列表、筛选、空态、日程表、剪辑任务抽屉、自动刷新弹层、卡片菜单、账号菜单等）

## 克隆到另一台电脑

仓库公开地址：<https://github.com/shixuanyuana/megashot-ui-auto>

```powershell
# HTTPS 克隆（无需 GitHub 账号）
git clone https://github.com/shixuanyuana/megashot-ui-auto.git
cd megashot-ui-auto

# 创建虚拟环境并安装依赖（Python 3.10+，本机需已安装 Edge 浏览器）
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 先跑无需账号的公开检查（确认环境可用）
.\.venv\Scripts\python.exe run_ui.py --public-only

# 再跑冒烟回归 / 完整回归（账号密码仅用于本次运行，不落盘）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --smoke
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码
```

依赖版本已在 `requirements.txt` 锁定：`playwright==1.66.1`、`pytest==9.2.0`、`pytest-html==4.2.0`、`pytest-metadata==3.1.1`。

> `artifacts/`（批次产物、报告、看板、截图）和 `.venv/` 均不入库，克隆后重新运行会自动生成。

## 快速开始

```powershell
cd D:\megashot-ui-auto
# 首次安装依赖（已创建 .venv 可跳过）
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 完整回归：全部 129 条用例
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码

# 冒烟回归：只跑带 @pytest.mark.smoke 的 8 条核心用例
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --smoke

# 公开检查：只跑无需测试账号的 62 条（离线守护 + 公开登录页），不提供账号也能跑
.\.venv\Scripts\python.exe run_ui.py --public-only

# 点击巡检并保存关键页面截图（输出到当前批次 artifacts/runs/<run_id>/tour/）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --tour

# 只跑部分用例（支持 pytest 的 -k 关键字）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 -k recording

# 显示浏览器窗口、放慢操作观察点击过程
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --headed --slow-mo 300

# 启动测试看板（默认 http://127.0.0.1:8766/）
.\.venv\Scripts\python.exe dashboard_server.py
```

也可以不传命令行参数，改用环境变量提供账号密码（同样不会写入任何文件）：

```powershell
$env:MEGASHOT_USERNAME='你的账号'; $env:MEGASHOT_PASSWORD='你的密码'
.\.venv\Scripts\python.exe run_ui.py
```

> 凭据仅支持命令行参数或环境变量（`MEGASHOT_USERNAME` / `MEGASHOT_PASSWORD`），工程内没有、也不会生成保存密码的文件；缺少凭据时会在运行前提示并返回退出码 `2`。

## 批次产物（按 run_id 归档）

每次运行（用例或巡检）都会生成唯一 `run_id`（形如 `20261223_231622_b7c773`），本次的结果、报告、截图写入各自的批次目录，不再共用固定路径，也不会清空历史批次：

```text
artifacts/
├─ dashboard/index.html                 看板页面（由最新批次与历史批次汇总生成）
└─ runs/<run_id>/
   ├─ manifest.json                     批次记录：类型、时间、环境、筛选条件、结论、统计、退出码
   ├─ suite/                            用例批次
   │  ├─ report.html                    pytest-html 自包含报告（失败用例内嵌截图与定位）
   │  ├─ results.json                   结构化结果（逐条状态、阶段、耗时、失败信息）
   │  └─ screenshots/                   失败取证截图（遮罩敏感输入框后整页截图）
   └─ tour/                             巡检批次
      ├─ 01_login.png … 14_venue_list.png
      ├─ summary.txt                   每张截图的说明
      └─ index.html                    巡检画廊
```

`artifacts/dashboard/index.html`、`artifacts/report/...`、`artifacts/tour/...` 等旧固定路径已废弃。

## 结论口径与退出码

命令行汇总与看板使用同一套判定（`megashot_ui/verdict.py`），区分“选中 / 未选中 / 跳过 / 失败 / 异常 / 未完成”：

| 结论 | 含义 |
|---|---|
| 全部通过 | 全部选中用例均已执行、无跳过、无失败、正常结束 |
| 选中 N 条，通过 N 条 | 用 `-k` / `--smoke` / `--public-only` 等只选了一部分且全部通过；未选中用例不计入待执行 |
| 部分跳过 | 有跳过也有通过，列出通过/跳过条数及跳过原因 Top3 |
| 全部跳过 | 选中用例全部跳过 |
| 未选中用例 | 筛选后没有任何用例被选中（`exit 5`） |
| 运行中断 | 有选中用例尚未执行完（`exit 130`） |
| 存在失败 / 执行异常 / 用例收集失败 / 结果写入失败 | 分别对应失败、异常、收集错误、结果落盘失败（写盘失败会明确提示，不会静默） |
| 巡检完成 / 巡检中断 / 巡检失败 | 点击巡检批次的三种结论 |

| 退出码 | 场景 |
|---|---|
| 0 | 全部通过 / 选中子集全部通过（含 `--smoke`、`--public-only`、`-k`） |
| 1 | 存在失败、异常、部分跳过、全部跳过、巡检失败 |
| 2 | 缺少测试账号密码（非 `--public-only` 的用例运行或 `--tour`） |
| 3 | 结果写入失败、用例收集失败、执行异常 |
| 5 | 未选中任何用例 |
| 130 | 运行中断 |

“已执行用例通过率”仅按已执行的选中用例计算，并在旁边显示 `已执行 X / 选中 Y（未选中 Z）`。

## 页面与报告

| 入口 | 说明 |
|---|---|
| `artifacts/dashboard/index.html` | 测试看板：自动化用例与点击巡检两张批次卡分别显示批次号、时间、环境、状态、结论、筛选条件与执行统计；运行概览（选中/通过/失败/跳过/已执行通过率/耗时）；用例明细（状态筛选 / 搜索 / 失败定位）；pytest-html 报告内嵌预览；巡检截图灯箱；历史批次表（最近 40 次，可打开测试报告/巡检画廊） |
| `http://127.0.0.1:8766/` | 看板服务。填写账号密码后可点击「运行全部用例」「冒烟回归」「点击巡检截图」，运行过程实时显示日志，结束后页面自动刷新（账号密码仅通过环境变量传给子进程，不落盘） |
| `artifacts/runs/<run_id>/suite/report.html` | 当前批次 pytest-html 报告，失败用例内嵌整页失败截图、失败阶段（setup/call/teardown）、页面地址与脱敏后的原因 |
| `artifacts/runs/<run_id>/suite/results.json` | 当前批次结构化结果（用例状态、阶段、耗时、失败信息、筛选条件、汇总） |
| `artifacts/runs/<run_id>/tour/index.html` | 当前批次巡检画廊（14 张，点击放大） |
| `artifacts/runs/<run_id>/manifest.json` | 当前批次记录（结论、统计、退出码、起止时间、耗时） |

**历史批次回退**：当本次运行失败、中断、结果写入失败或未收集到用例时，看板会保留本次失败/中断的提示，并回退展示最近一次成功的材料，同时明确标注“历史批次”和说明文字，不会把历史结果当作本次结果；本次失败批次自身仍保留在历史批次表中可查看。当本次是“部分跳过/全部跳过”等可用结果时，直接展示本次。

直接双击 `artifacts/dashboard/index.html` 是只读模式；如需在页面上点击运行，请启动 `dashboard_server.py`。

## 用例清单（129 条）

| 文件 | 条数 | 覆盖内容 |
|---|---|---|
| `tests/test_11_links.py` | 11 | 真实页面关联、权限列表、剪辑、收费规则、凭证账单 |
| `tests/test_13_paging.py` | 4 | 虚拟列表 19、20、21、41 条边界与筛选复位 |
| `tests/test_15_simulation.py` | 8 | 权限、集锦、打点、任务筛选、规则和面板、自动刷新、真实预约试算 |
| `tests/test_09_business.py` | 15 | 八个页面的空态和恢复，直播名称、两类订单号与名称命中 |
| `tests/test_10_business_mock.py` | 8 | 六种录像状态、同名不同 ID、刷新后状态变化 |
| `tests/test_00_verdict_and_artifacts.py` | 17 | 离线回归：3 通过 37 跳过→部分跳过、`-k` 选 1→未选中不计待执行、全跳过/未选中/中断/全量通过、失败与写入失败标签、通过率口径、结果收集器统计、看板历史回退与不虚构结果 |
| `tests/test_01_login.py` | 5 | 登录页渲染（用户名/密码/登录按钮/语言按钮）、空提交必填校验、错误密码提示「密码错误」且不写 token、正确账号登录成功与账号菜单退出登录、未登录访问 `/recording` 重定向到 `/login` |
| `tests/test_02_navigation.py` | 19 | 侧边栏 5 个分组与 17 个菜单链接的文案/路由；逐一展开分组并点击全部 17 个菜单，按路由配置校验**主内容区独有元素与合法空态**（空白主体或业务错误提示直接失败，失败信息含菜单名与缺失元素）；菜单选中态、顶部页签、无脚本异常；页签在已打开页面间切换 |
| `tests/test_03_recording_list.py` | 7 | 录像列表严格解析接口（HTTP 状态/业务码/列表字段类型），与界面卡片逐条核对；按名称（模糊）/ 录像 ID（精确）/ 状态（精确）筛选及组合筛选逐条检查；清空筛选按新响应核对；合法空数组走空态断言；仅在无样本时跳过并注明原因 |
| `tests/test_04_toolbar.py` | 4 | 「刷新」重新请求列表；「自动刷新」弹层开关与间隔选择启用/禁用；「收起 / 展开」筛选区；悬浮卡片显示编辑按钮及更多菜单（设为热门 / 删除，仅校验菜单不执行） |
| `tests/test_05_views.py` | 4 | 「日程表」切换 FullCalendar 日历及月 / 周 / 日视图切换；切回「录像列表」恢复卡片；「剪辑任务」抽屉（表头、状态筛选、录像名称/创建人筛选、空态、关闭）；抽屉按不存在的名称搜索显示暂无数据 |
| `tests/test_06_account.py` | 1 | 账号菜单展示当前账号、个人中心、退出登录，点击空白处可关闭 |
| `tests/test_07_offline_guards.py` | 15 | 离线守护：接口正常/空数组/HTTP 500/业务错误/缺字段/类型错误；错误信息截断脱敏；路由主内容区接受真实内容与合法空态、拒绝空白主体与业务错误提示；失败取证截图遮罩凭据、截图失败也记录原因；脱敏函数 |
| `tests/test_08_offline_mocks.py` | 11 | 离线 Mock：非法接口明确失败、合法空数组空态、正常列表卡片；请求按路径/方法/筛选参数匹配；旧参数响应不误读；混入不匹配录像被断言发现；清空筛选期间新增录像按新响应核对；0.8 秒延迟连续 5 次加载稳定（无固定等待） |

### 用例设计说明

- **数据自适应**：筛选类用例会依据运行时接口响应（而非写死「测试球馆500」等当前数据）操作并断言，包括逐条核对界面卡片与接口返回；若账号下确实没有录像样本，需要样本的用例才会跳过并说明原因。
- **只读安全**：不点击「删除」「设为热门」「录制新视频」「编辑」等写操作按钮，仅在界面验证这些入口可见、菜单文案正确；登录/退出只发生在独立的无头浏览器上下文中。
- **登录态复用**：整个测试会话只在夹具中真实登录一次并保存浏览器 storage state，其余用例复用登录态；登录相关的正向/反向流程用例仍使用全新上下文。
- **响应绑定**：列表、筛选、清空、刷新都按实际请求路径 `/develop/recordings`、GET 方法与筛选参数匹配响应，避免读到旧请求的返回。
- **显式等待**：菜单就绪、目标视图、表格或空态、悬浮按钮可见均使用显式等待与条件断言，不使用固定 `sleep` 或全站网络空闲等待。
- **分阶段失败取证**：登录失败（`setup:auth_state`）、打开录像页失败（`setup:recording_page`）在浏览器上下文关闭前截图留证，普通用例在 setup/call/teardown 失败时取证；截图遮罩账号等敏感输入框，失败原因经脱敏后写入报告，截图本身失败也会记录原因而不掩盖原错误。
- **分层标记**：`smoke`（8 条冒烟）、`login`、`login_required`（需要真实登录态的 67 条），可用 `-m` 自由组合；`--public-only` 等价于 `-m "not login_required"`，无需账号即可验证离线守护与公开登录页。

## 工程结构

```text
D:\megashot-ui-auto
├─ run_ui.py                   统一入口：完整/冒烟/公开检查/点击巡检，生成批次产物与看板
├─ dashboard_server.py         测试看板服务（默认 127.0.0.1:8766，可页面触发全部/冒烟/巡检）
├─ requirements.txt            锁定版本：playwright、pytest、pytest-html、pytest-metadata
├─ pytest.ini                  pytest 配置：严格 marker、-ra、报告路径由运行时传入
├─ megashot_ui
│  ├─ config.py                站点地址、批次目录、凭据读取（仅环境变量/命令行参数）
│  ├─ verdict.py               统一结论判定（命令行与看板共用）
│  ├─ runs.py                  run_id 批次、manifest 原子读写与结论收尾
│  ├─ pages.py                 页面对象、严格列表解析、17 个路由主内容区配置、显式等待
│  ├─ assertions.py            界面卡片与接口响应逐条核对、筛选断言
│  ├─ evidence.py              失败取证、敏感信息脱敏、报告附件
│  ├─ offline.py               离线 Mock 样本与响应构造
│  ├─ tour.py                  点击巡检，输出 14 张截图、summary.txt 与画廊 index.html
│  ├─ collector.py             pytest 结果收集插件：选中/未选中/跳过/阶段统计，写 results.json
│  ├─ dashboard.py             汇总最新批次与历史批次生成看板数据
│  └─ dashboard_template.html  看板单页模板
├─ tests
│  ├─ conftest.py              浏览器、登录态、离线 Mock、分阶段取证、结果落盘夹具
│  ├─ test_00_verdict_and_artifacts.py
│  ├─ test_01_login.py
│  ├─ test_02_navigation.py
│  ├─ test_03_recording_list.py
│  ├─ test_04_toolbar.py
│  ├─ test_05_views.py
│  ├─ test_06_account.py
│  ├─ test_07_offline_guards.py
│  └─ test_08_offline_mocks.py
└─ artifacts                   运行产物（已被 .gitignore 排除，可在本地重新生成）
   ├─ dashboard/index.html     测试看板
   └─ runs/<run_id>/           按批次归档的 manifest、报告、结果、截图、巡检画廊
```

## 被测站点关键交互（实现依据）

- 登录页 `/login`：`#form_item_username`、`#form_item_password`、主按钮登录；错误密码时顶部提示「密码错误」；成功后 token 写入 localStorage。
- 录像列表 `/recording`：顶部「录像列表 / 日程表」切换；筛选区包含录像 ID、录像名称、运动类型、所属球馆、场地、可见群组、创建人、数据分析、标记状态、年/月/日与录像状态单选（全部/未开始/录制中/处理中/完成/已取消/失败）；工具栏有筛选、清空筛选、收起/展开、刷新、自动刷新设置；卡片悬浮显示编辑与更多菜单。
- 列表接口 `GET /develop/recordings?page_num=1&page_size=20&type=video[&recording_name=&recording_id=&video_status=...]`，`type=plan` 为日程表；名称筛选为模糊匹配，ID 与状态为精确匹配；状态接口值为 `completed / uploading / recording / pending / cancelled|failed`。
- 筛选、清空筛选、刷新、日程表切换均会触发上述请求并在地址栏同步查询参数；日程表为 FullCalendar（今天 / 月 / 周 / 日）。
- 「剪辑任务」打开右侧抽屉，内含录像名称、创建人、状态筛选与任务表格。

## 说明

- 浏览器复用本机 Edge（`channel="msedge"`），无需额外下载 Chromium；如需其他浏览器可通过环境变量 `MEGASHOT_BROWSER_CHANNEL` 指定。
- 测试环境为自签名 HTTPS 证书，浏览器上下文已开启 `ignore_https_errors`。
- 页面数据会随业务变化，用例断言均基于运行时实际数据推导；若页面改版导致定位失效，请按上述交互说明调整 `megashot_ui/pages.py` 中的定位器与 `ROUTE_CONTENT` 配置。
