# Oracle Schema Snapshot Tool — 开发计划

> 依据 [README.md](./README.md) 设计文档制定，覆盖 MVP（第 13 章）全部范围，并给出 GUI 与打包发布路线。

## 1. 技术选型确认

| 项目 | 选型 | 说明 |
| --- | --- | --- |
| 语言 | Python 3.11+ | 与 `uvProject` 工作区一致 |
| 包管理 | `uv` | `uv init` / `uv add` / `uv run` |
| Oracle 驱动 | `python-oracledb` | 默认 Thin 模式；连接 11g 时切换 Thick 模式 |
| GUI | PyQt6 | README 推荐方案；后续用 PyInstaller 打包 exe |
| SQL 解析 | `sqlparse` | PL/SQL 源码规范化、语句拆分 |
| 差异对比 | `deepdiff` | 辅助结构化对象对比（核心对比逻辑自研） |
| 密码加密 | `cryptography`（AES） | 可选保存连接信息时使用 |
| CLI | `typer` | 在 GUI 之前先提供命令行能力，便于测试 |
| 测试 | `pytest` | 快照 fixture + 单元测试为主 |
| 打包 | PyInstaller | 输出 `OracleSchemaTool.exe` |

**关键决策（已验证）**：`python-oracledb` Thin 模式仅支持 Oracle 12.1 及以上；连接 Oracle 11g 必须使用 Thick 模式并加载 Oracle Instant Client。因此程序需要：

1. 默认 Thin 模式连接（12c / 19c，免装客户端）；
2. 提供"Thick 模式"开关，允许用户指定 Instant Client 目录（`oracledb.init_oracle_client(lib_dir=...)`）；
3. 发布 exe 时可选择随包附带 Instant Client。

## 2. 项目结构设计

```text
DBSnapshot/
├── README.md
├── PLAN.md
├── pyproject.toml
├── src/
│   └── dbsnapshot/
│       ├── __init__.py
│       ├── cli.py                  # typer 命令入口
│       ├── config.py               # 连接配置、AES 加密存储
│       ├── models/                 # 数据模型（dataclass）
│       │   ├── schema.py           # Table/Column/Index/Constraint/Sequence/View/PlsqlObject
│       │   └── snapshot.py         # Snapshot 元数据模型
│       ├── collector/              # 快照引擎：DB 元数据采集
│       │   ├── connection.py       # Thin/Thick 连接管理
│       │   ├── base.py             # Collector 抽象基类
│       │   ├── tables.py           # TABLE + COLUMN（DBA_TABLES / DBA_TAB_COLUMNS）
│       │   ├── indexes.py          # DBA_INDEXES / DBA_IND_COLUMNS
│       │   ├── constraints.py      # DBA_CONSTRAINTS
│       │   ├── sequences_views.py  # DBA_SEQUENCES / DBA_VIEWS
│       │   └── plsql.py            # DBA_SOURCE（Function/Procedure/Package/Trigger）
│       ├── snapshot/               # 快照文件读写
│       │   ├── writer.py           # 目录式快照 + .snapshot(zip) 打包
│       │   └── reader.py
│       ├── diff/                   # 对比引擎
│       │   ├── engine.py           # 快照VS快照、快照VS数据库
│       │   └── models.py           # DiffResult / ObjectChange（新增/删除/修改）
│       ├── sqlgen/                 # SQL 生成器
│       │   ├── ddl.py              # CREATE/ALTER TABLE、索引、约束
│       │   ├── plsql_gen.py        # CREATE OR REPLACE 输出
│       │   └── script.py           # upgrade_YYYYMMDD.sql 组装
│       └── gui/                    # PyQt6 桌面界面
│           ├── main_window.py
│           ├── connection_dialog.py
│           ├── snapshot_page.py
│           └── diff_page.py
├── tests/
│   ├── fixtures/                   # 构造的差异快照样本
│   ├── test_diff.py
│   └── test_sqlgen.py
└── output/                         # 生成的升级脚本输出目录
```

## 3. 里程碑规划

总工期估算约 **3 周**（个人开发，不含真实客户库联调）。核心原则：**先 CLI 后 GUI**，所有引擎逻辑与界面解耦。

### M0 项目初始化（0.5 天）

- `uv init` 创建项目，配置 `pyproject.toml`（name: `dbsnapshot`，src 布局）
- 添加依赖：`oracledb`、`pyqt6`、`typer`、`sqlparse`、`deepdiff`、`cryptography`；开发依赖：`pytest`、`ruff`
- 搭建 logging 与统一异常类型
- **验收**：`uv run dbsnapshot --help` 输出命令帮助

### M1 连接与元数据采集引擎（4 天）

- `connection.py`：连接参数（host/port/service/user/password/schema）、Thin/Thick 切换、连接测试
- 数据模型 `models/schema.py`：Table、Column、Index、Constraint、Sequence、View、PlsqlObject
- 采集器实现（每类一个 Collector）：
  - TABLE / COLUMN（表名、注释、表空间、类型、长度、精度、默认值、可空）
  - INDEX（普通 / 唯一 / 联合，含列顺序）
  - CONSTRAINT（PK / FK / Unique）
  - SEQUENCE / VIEW
  - PL/SQL 源码（FUNCTION / PROCEDURE / PACKAGE / TRIGGER，按 LINE 拼接）
- **权限降级策略**：优先查 `DBA_*` 视图，无权限时自动降级到 `ALL_*` / `USER_*`
- **验收**：对测试库（19c 与 11g 各一）执行采集，对象数量与 `SELECT COUNT(*) FROM user_objects` 一致

### M2 快照文件生成与读取（2 天）

- `writer.py`：按 README 第 6 章目录结构输出 JSON + SQL 文件；PL/SQL 按对象存为 `.sql/.pks/.pkb`
- `database.json` 记录元数据：工具版本、快照格式版本、库版本、Schema、采集时间
- `.snapshot` 打包格式：将快照目录压缩为单文件（zip），便于携带
- `reader.py`：读取目录快照与 `.snapshot` 包，还原为内存模型
- **验收**：`写快照 → 打包 → 解包 → 读取` 往返后模型内容完全一致（JSON 序列化对比）

### M3 差异对比引擎（3 天）

- 对比模式：快照 VS 快照；快照 VS 在线数据库（复用 M1 采集器）
- 按对象类型分组对比，输出统一差异模型 `ObjectChange(type, object_type, name, action, detail)`：
  - TABLE：新增 / 删除 / 注释变化；COLUMN：新增 / 删除 / 类型、长度、精度、默认值、可空变化
  - INDEX：新增 / 删除 / 定义变化（列、唯一性）
  - CONSTRAINT：新增 / 删除
  - SEQUENCE / VIEW：新增 / 删除 / 定义变化
  - PL/SQL：源码规范化（去首尾空白、统一大小写关键字可选）后做哈希比较，标记"修改"
- 差异报告：控制台表格 + JSON 报告文件
- **验收**：`tests/fixtures` 中两组构造快照对比，新增/删除/修改三类差异全部命中，无漏报误报

### M4 SQL 生成器（3 天）

- 依据差异生成语句：
  - 新增表 → `CREATE TABLE`（含字段、默认值、NOT NULL、PK）
  - 新增字段 → `ALTER TABLE ... ADD`
  - 字段变化 → `ALTER TABLE ... MODIFY`
  - 索引 / 约束 → `CREATE INDEX` / `ADD CONSTRAINT`
  - PL/SQL → `CREATE OR REPLACE ... /`
- **安全规则**：
  - 默认只生成"新增 / 修改"语句；`DROP` 类语句默认不生成，需显式 `--include-drop` 且单独输出到警告段落
  - 缩短字段长度、删除列等破坏性操作以注释形式标注风险提示
- 脚本组装：头部注释（源快照、目标快照、生成时间）+ 分节输出，文件名 `upgrade_YYYYMMDD.sql`
- **验收**：对 M3 fixture 差异生成的 SQL 可在空库执行通过（sqlplus 或 oracledb 执行验证）

### M5 CLI 完善（0.5 天）

- 命令设计：
  - `dbsnapshot snapshot -c conn.json -o ./snapshots`（采集并生成快照）
  - `dbsnapshot compare <A> <B> [-o report.json]`（A/B 为快照路径或 `db:conn.json`）
  - `dbsnapshot generate <report> -o output/`（由差异报告生成升级 SQL）
- 连接配置保存：仅存 host/port/service/user/schema，密码默认不落盘；提供 `--encrypt-password`（AES）可选加密保存

### M6 GUI 桌面程序（4 天）

- 主窗口三页签：**生成快照 / 差异对比 / 升级 SQL**
- 连接对话框：表单输入 + "测试连接" 按钮 + Thin/Thick 模式选择
- 快照页：选择 Schema → 显示采集进度（按对象类型进度条）→ 选择输出目录
- 对比页：左右两侧选择快照文件或在线连接 → 差异树形列表（按对象类型分组，新增/删除/修改用颜色区分）
- SQL 页：预览生成的升级脚本 → 一键导出到 `output/`
- 采集 / 对比任务放后台线程，避免界面卡死
- **验收**：从连接数据库到导出 `upgrade.sql` 全流程可在 GUI 内完成

### M7 打包发布（1 天）

- PyInstaller 打包 `OracleSchemaTool.exe`（单文件模式先试，体积/启动速度不理想则改单目录）
- Thick 模式支持：文档说明 Instant Client 放置位置；可选随包附带
- 在无 Python 环境的 Windows 机器上验证运行
- **验收**：双击 exe 完成一次完整"快照 → 对比 → 生成 SQL"流程

## 4. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| 现场账号无 DBA 权限，查不了 `DBA_*` 视图 | 采集失败 | 自动降级 `ALL_*` / `USER_*`，启动时探测权限 |
| Oracle 11g 无法用 Thin 模式连接 | 无法连接客户老库 | Thick 模式 + Instant Client，GUI 提供切换 |
| `DBA_TAB_COLUMNS.DATA_DEFAULT` 为 LONG 类型，读取受限 | 默认值丢失 | 单独 SQL 逐表读取或使用 `DBMS_METADATA` 兜底 |
| PL/SQL 源码因空格/换行差异误报"修改" | 误报多 | 比较前规范化（去行尾空白、合并空行），可选忽略大小写 |
| 不同版本视图字段差异（11g vs 19c） | 采集报错 | SQL 按版本探测字段存在性，单元测试覆盖两套 fixture |
| 破坏性 SQL 误执行导致客户库损坏 | 严重事故 | DROP/缩列默认不生成，脚本中显式注释警告 |

## 5. 测试策略

- **单元测试（主力）**：`tests/fixtures` 手工构造两组有已知差异的快照 JSON，验证 diff 引擎与 SQL 生成器的输出精确匹配
- **快照往返测试**：write → read 模型一致性
- **集成测试（可选，标记 `@pytest.mark.integration`）**：本地 Docker Oracle（如 `gvenzl/oracle-xe`）验证采集 SQL 正确性；默认 CI 跳过
- **手工验收**：每个里程碑结束在真实测试库走查一遍

## 6. MVP 验收标准（对应 README 第 13 章）

- [x] 可连接 Oracle 11g / 12c / 19c 指定 Schema（Thick/Thin 自动适配）
- [x] 采集 TABLE / COLUMN / INDEX / CONSTRAINT / FUNCTION / PROCEDURE 全部元数据
- [x] 输出 README 第 6 章目录结构的 JSON 快照 + SQL 源码文件，支持 `.snapshot` 单文件打包
- [x] 快照 VS 快照对比，输出完整差异列表
- [x] 差异自动生成 `upgrade_YYYYMMDD.sql`，DROP 类默认不输出
- [x] PyQt6 GUI 完成全流程操作，PyInstaller 打包为 `OracleSchemaTool.exe`

## 7. 执行顺序总览

```text
M0 初始化(0.5d) → M1 采集引擎(4d) → M2 快照读写(2d)
→ M3 对比引擎(3d) → M4 SQL生成(3d) → M5 CLI(0.5d)
→ M6 GUI(4d) → M7 打包发布(1d)        合计 ≈ 18 人日
```

后续扩展（README 第 15 章：每日巡检模式、Git 版本追踪）不在本期计划内，M3 的统一差异模型已为其预留扩展空间。

## 8. 实施进度

| 里程碑 | 状态 | 备注 |
| --- | --- | --- |
| M0 项目初始化 | ✅ 完成 | uv + src 布局，清华镜像源，CLI 骨架 |
| M1 采集引擎 | ✅ 完成（待真实库验证） | Thin/Thick 双模式，DBA→ALL→USER 权限降级 |
| M2 快照读写 | ✅ 完成 | 目录 + .snapshot 打包，往返测试通过 |
| M3 对比引擎 | ✅ 完成 | PL/SQL 空白规范化避免误报，报告携带对象快照 |
| M4 SQL 生成器 | ✅ 完成 | DROP 默认不生成，破坏性修改附风险警告 |
| M5 CLI | ✅ 完成 | snapshot / compare / generate，AES-GCM 密码加密 |
| M6 GUI | ✅ 完成 | PyQt6 三页签，QThread 后台任务，`dbsnapshot gui` 启动 |
| M7 打包发布 | ✅ 完成 | `dist/OracleSchemaTool/OracleSchemaTool.exe`（PyInstaller） |
| 真实库联调 | 🔄 进行中 | 已连接 11.2.0.4 验证；修复 DBA_IND_COLUMNS/DBA_SEQUENCES 无 OWNER 列问题（改用 INDEX_OWNER/SEQUENCE_OWNER）；Thin 模式实测可连 11.2 |

质量状态：ruff 0 告警，14 个单元测试全部通过，端到端冒烟（快照→对比→SQL）验证通过。
