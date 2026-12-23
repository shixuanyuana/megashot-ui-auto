# 赛事云导播平台 UI 自动化（megashot-ui-auto）

针对 **AI 赛事云导播平台** 测试环境 `https://z.megashot.cn:9022` 的界面点击自动化，基于 **Python + Playwright + pytest**，重点覆盖 `/recording`（录像列表）页面的真实交互，并对左侧全部 17 个菜单做导航巡检。所有用例只通过界面点击和断言完成，不直接调用后端接口，也不执行删除、设为热门、录制新视频等写操作。

## 运行结果

- 真实测试环境（`https://z.megashot.cn:9022`）：**40 passed，0 failed，0 skipped**，耗时约 2 分 30 秒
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

# 运行全部用例（账号密码仅用于本次运行，不落盘）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码
```

> `artifacts/`（报告、看板、截图）和 `.venv/` 均不入库，克隆后重新运行会自动生成。

## 快速开始

```powershell
cd D:\megashot-ui-auto
# 首次安装依赖（已创建 .venv 可跳过）
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 运行全部用例（生成 pytest-html 报告、结果数据与看板）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码

# 显示浏览器窗口，观察点击过程
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --headed

# 点击巡检并保存关键页面截图（artifacts/tour/）
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 --tour

# 只跑部分用例
.\.venv\Scripts\python.exe run_ui.py --username 你的账号 --password 你的密码 -k recording

# 启动测试看板（默认 http://127.0.0.1:8766/）
.\.venv\Scripts\python.exe dashboard_server.py
```

也可以不传命令行参数，改用环境变量提供账号密码（同样不会写入任何文件）：

```powershell
$env:MEGASHOT_USERNAME='你的账号'; $env:MEGASHOT_PASSWORD='你的密码'
.\.venv\Scripts\python.exe run_ui.py
```

> 凭据仅支持命令行参数或环境变量（`MEGASHOT_USERNAME` / `MEGASHOT_PASSWORD`），工程内没有、也不会生成保存密码的文件。

## 页面与报告

| 入口 | 说明 |
|---|---|
| `artifacts/dashboard/index.html` | 测试看板：运行概览、40 条用例明细（状态筛选 / 搜索 / 失败堆栈）、pytest-html 报告内嵌预览、巡检截图灯箱。由 `dashboard_server.py` 提供页面内触发运行 |
| `http://127.0.0.1:8766/` | 看板服务。填写账号密码后可点击「运行全部用例」「点击巡检截图」，运行过程实时显示日志，结束后页面自动刷新（账号密码仅通过环境变量传给子进程，不落盘） |
| `artifacts/report/report.html` | pytest-html 自包含测试报告，失败用例内嵌整页失败截图 |
| `artifacts/tour/index.html` | 点击巡检截图画廊（14 张，点击放大） |
| `artifacts/run/results.json` | 最近一次运行的结构化结果（用例状态、耗时、失败信息） |
| `artifacts/screenshots/` | 用例失败时的整页截图 |

直接双击 `artifacts/dashboard/index.html` 是只读模式；如需在页面上点击运行，请启动 `dashboard_server.py`。

## 用例清单（40 条）

| 文件 | 条数 | 覆盖内容 |
|---|---|---|
| `tests/test_01_login.py` | 5 | 登录页渲染（用户名/密码/登录按钮/语言按钮）、空提交必填校验、错误密码提示「密码错误」且不写 token、正确账号登录成功与账号菜单退出登录、未登录访问 `/recording` 重定向到 `/login` |
| `tests/test_02_navigation.py` | 19 | 侧边栏 5 个分组与 17 个菜单链接的文案/路由；逐一展开分组并点击全部 17 个菜单，校验路由、页面标题、菜单选中态、顶部页签、无脚本异常；顶部页签在已打开页面间切换 |
| `tests/test_03_recording_list.py` | 7 | 录像列表加载（卡片数量、标题、日期分组格式、状态徽标、时长、底部「已显示全部 N 条」）；卡片内容与列表数据一致；按录像名称 / 录像 ID / 录像状态筛选及清空筛选；无结果空态「暂无录像数据」；名称 + 状态组合筛选 |
| `tests/test_04_toolbar.py` | 4 | 「刷新」重新请求列表；「自动刷新」弹层开关与间隔选择启用/禁用；「收起 / 展开」筛选区；悬浮卡片显示编辑按钮及更多菜单（设为热门 / 删除，仅校验菜单不执行） |
| `tests/test_05_views.py` | 4 | 「日程表」切换 FullCalendar 日历及月 / 周 / 日视图切换；切回「录像列表」恢复卡片；「剪辑任务」抽屉（表头、状态筛选、录像名称/创建人筛选、空态、关闭）；抽屉按不存在的名称搜索显示暂无数据 |
| `tests/test_06_account.py` | 1 | 账号菜单展示当前账号、个人中心、退出登录，点击空白处可关闭 |

### 用例设计说明

- **数据自适应**：筛选类用例会先从界面打开时捕获的列表数据中取第一条录像（名称、ID、状态），再据此操作并断言，不写死「测试球馆500」等当前数据；若账号下没有录像数据会自动跳过并说明原因。
- **只读安全**：不点击「删除」「设为热门」「录制新视频」「编辑」等写操作按钮，仅在界面验证这些入口可见、菜单文案正确；登录/退出只发生在独立的无头浏览器上下文中。
- **登录态复用**：整个测试会话只在夹具中真实登录一次并保存浏览器 storage state，其余用例复用登录态；登录相关的正向/反向流程用例仍使用全新上下文。
- **失败留证**：用例失败自动整页截图，写入 `artifacts/screenshots/` 并内嵌到 pytest-html 报告中。

## 工程结构

```text
D:\megashot-ui-auto
├─ run_ui.py                   统一入口：运行用例 / 点击巡检 / 生成报告与看板
├─ dashboard_server.py         测试看板服务（默认 127.0.0.1:8766，可页面触发运行）
├─ requirements.txt            playwright、pytest、pytest-html
├─ pytest.ini                  pytest 配置（默认生成 artifacts/report/report.html）
├─ megashot_ui
│  ├─ config.py                站点地址、目录、凭据读取（仅环境变量/命令行参数）
│  ├─ pages.py                 页面对象：LoginPage / ShellPage / RecordingPage
│  ├─ tour.py                  点击巡检，输出 14 张截图、summary.txt 与画廊 index.html
│  ├─ collector.py             pytest 结果收集插件，写出 artifacts/run/results.json
│  ├─ dashboard.py             汇总运行结果 / 报告 / 巡检截图生成看板页面
│  └─ dashboard_template.html  看板单页模板
├─ tests
│  ├─ conftest.py              浏览器、登录态、失败截图、结果落盘夹具
│  ├─ test_01_login.py
│  ├─ test_02_navigation.py
│  ├─ test_03_recording_list.py
│  ├─ test_04_toolbar.py
│  ├─ test_05_views.py
│  └─ test_06_account.py
└─ artifacts                   运行产物（已被 .gitignore 排除，可在本地重新生成）
   ├─ dashboard/index.html     测试看板
   ├─ report/report.html       pytest-html 测试报告
   ├─ tour/                    巡检截图与画廊
   ├─ run/results.json        最近一次运行结果
   └─ screenshots/            失败截图
```

## 被测站点关键交互（实现依据）

- 登录页 `/login`：`#form_item_username`、`#form_item_password`、主按钮登录；错误密码时顶部提示「密码错误」；成功后 token 写入 localStorage。
- 录像列表 `/recording`：顶部「录像列表 / 日程表」切换；筛选区包含录像 ID、录像名称、运动类型、所属球馆、场地、可见群组、创建人、数据分析、标记状态、年/月/日与录像状态单选（全部/未开始/录制中/处理中/完成/已取消/失败）；工具栏有筛选、清空筛选、收起/展开、刷新、自动刷新设置；卡片悬浮显示编辑与更多菜单。
- 筛选、清空筛选、刷新、日程表切换均会触发 `GET /develop/recordings?...`，地址栏同步查询参数（如 `recording_name`、`recording_id`、`video_status`）；日程表为 FullCalendar（今天 / 月 / 周 / 日）。
- 「剪辑任务」打开右侧抽屉，内含录像名称、创建人、状态筛选与任务表格。

## 说明

- 浏览器复用本机 Edge（`channel="msedge"`），无需额外下载 Chromium；如需其他浏览器可通过环境变量 `MEGASHOT_BROWSER_CHANNEL` 指定。
- 测试环境为自签名 HTTPS 证书，浏览器上下文已开启 `ignore_https_errors`。
- 页面数据会随业务变化，用例断言均基于运行时实际数据推导；若页面改版导致定位失效，请按上述交互说明调整 `megashot_ui/pages.py` 中的定位器。
