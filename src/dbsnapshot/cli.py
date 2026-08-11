"""typer CLI 入口。

命令：
    dbsnapshot snapshot  连接 Oracle 并生成结构快照
    dbsnapshot compare   对比两个快照（或快照 vs 在线数据库）
    dbsnapshot generate  根据差异报告生成升级 SQL
    dbsnapshot update    检查并应用 OTA 更新
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import typer

from dbsnapshot import __version__
from dbsnapshot.collector.connection import OracleConnConfig, connect
from dbsnapshot.collector.engine import collect_schema
from dbsnapshot.config import load_connection, save_connection
from dbsnapshot.diff.engine import compare_schemas
from dbsnapshot.diff.models import DiffReport
from dbsnapshot.errors import DBSnapshotError
from dbsnapshot.log import get_logger, setup_logging
from dbsnapshot.models.schema import SchemaModel
from dbsnapshot.models.snapshot import SnapshotData
from dbsnapshot.snapshot.reader import read_snapshot
from dbsnapshot.snapshot.writer import write_snapshot
from dbsnapshot.sqlgen.script import generate_upgrade_script

logger = get_logger(__name__)

app = typer.Typer(
    name="dbsnapshot",
    help="Oracle 数据库结构快照与差异同步工具",
    no_args_is_help=True,
    add_completion=False,
)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"dbsnapshot {__version__}")
        raise typer.Exit()


def _fail(message: str) -> None:
    typer.secho(f"错误: {message}", fg=typer.colors.RED, err=True)
    raise typer.Exit(code=1)


@app.callback()
def root(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="输出 DEBUG 日志"),
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="显示版本号"
    ),
) -> None:
    setup_logging(verbose)


def _build_conn_config(
    conn_file: str | None, host: str | None, port: int, service: str | None,
    user: str | None, password: str | None, schema: str | None,
    thick: bool, client_dir: str | None,
) -> OracleConnConfig:
    """从配置文件或命令行参数组装连接配置，缺失密码时交互式输入。"""
    if conn_file:
        config = load_connection(conn_file)
    elif host and user:
        config = OracleConnConfig(host=host, port=port, user=user,
                                  service_name=service or "ORCL")
    else:
        raise DBSnapshotError("请提供 --conn-file，或同时提供 --host 与 --user")

    if schema:
        config.schema = schema
    if thick:
        config.thick = True
    if client_dir:
        config.client_lib_dir = client_dir
    if password:
        config.password = password
    if not config.password:
        config.password = typer.prompt(f"请输入 {config.user} 的密码", hide_input=True)
    return config


@app.command()
def snapshot(
    conn_file: str | None = typer.Option(None, "--conn-file", "-c", help="连接配置 JSON 文件"),
    host: str | None = typer.Option(None, help="数据库服务器地址"),
    port: int = typer.Option(1521, help="端口"),
    service: str | None = typer.Option(None, "--service", help="Service Name"),
    user: str | None = typer.Option(None, help="连接用户名"),
    password: str | None = typer.Option(None, "--password", "-p", help="密码（缺省则交互输入）"),
    schema: str | None = typer.Option(None, help="目标 Schema，默认等于连接用户"),
    thick: bool = typer.Option(False, help="使用 Thick 模式（Oracle 11g 必须）"),
    client_dir: str | None = typer.Option(None, "--client-dir", help="Instant Client 目录"),
    output: Path = typer.Option(Path("./snapshots"), "--output", "-o", help="快照输出目录"),
    pack: bool = typer.Option(False, help="打包为 .snapshot 单文件"),
    save_conn: Path | None = typer.Option(None, "--save-conn", help="保存连接配置到指定文件"),
    save_password: bool = typer.Option(False, "--save-password", help="保存配置时加密保存密码"),
) -> None:
    """连接 Oracle 数据库并生成结构快照。"""
    try:
        config = _build_conn_config(conn_file, host, port, service, user, password,
                                    schema, thick, client_dir)
        if save_conn:
            save_connection(config, save_conn, save_password=save_password)
            typer.echo(f"连接配置已保存: {save_conn}")

        with connect(config) as conn:
            model = collect_schema(conn, config.target_schema)
            data = SnapshotData.from_model(
                model, db_version=conn.version,
                host=config.host, service_name=config.service_name)
        result = write_snapshot(data, output, pack=pack)
        typer.secho(f"快照生成完成: {result}", fg=typer.colors.GREEN)
        typer.echo(f"对象统计: {model.summary()}")
    except DBSnapshotError as e:
        _fail(str(e))


def _load_side(spec: str) -> tuple[SchemaModel, str]:
    """解析对比端。快照路径直接读取；'db:conn.json' 在线采集。"""
    if spec.startswith("db:"):
        config = load_connection(spec[3:])
        if not config.password:
            config.password = typer.prompt(
                f"请输入 {config.user}@{config.host} 的密码", hide_input=True)
        with connect(config) as conn:
            model = collect_schema(conn, config.target_schema)
        return model, f"db:{config.host}:{config.port}/{config.service_name}"
    data = read_snapshot(spec)
    return data.model, spec


@app.command()
def compare(
    source: str = typer.Argument(..., help="期望状态：快照路径或 db:conn.json"),
    target: str = typer.Argument(..., help="当前状态：快照路径或 db:conn.json"),
    output: Path = typer.Option(
        None, "--output", "-o", help="差异报告 JSON 输出路径（默认 output/diff_report_日期.json）"),
) -> None:
    """对比两个快照（或快照 vs 在线数据库），输出差异报告。"""
    try:
        source_model, source_label = _load_side(source)
        target_model, target_label = _load_side(target)
        report = compare_schemas(source_model, target_model, source_label, target_label)

        out = output or Path("output") / f"diff_report_{datetime.now():%Y%m%d}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(report.to_json_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

        summary = report.summary()
        typer.secho(
            f"对比完成: 新增 {summary['add']}，修改 {summary['modify']}，"
            f"删除 {summary['drop']}", fg=typer.colors.GREEN)
        for change in report.changes:
            typer.echo(f"  [{change.action.value:>6}] {change.object_type:<13} {change.name}")
        typer.echo(f"差异报告: {out}")
    except DBSnapshotError as e:
        _fail(str(e))


@app.command()
def generate(
    report_file: Path = typer.Argument(..., help="compare 生成的差异报告 JSON"),
    output: Path = typer.Option(Path("./output"), "--output", "-o", help="SQL 脚本输出目录"),
    include_drop: bool = typer.Option(
        False, "--include-drop", help="同时生成 DROP 类破坏性语句（默认不生成）"),
    include_tablespace: bool = typer.Option(
        False, "--include-tablespace",
        help="建表语句带 TABLESPACE 子句（默认不带，目标库无同名表空间时会报错）"),
) -> None:
    """根据差异报告生成升级 SQL 脚本 upgrade_YYYYMMDD.sql。"""
    try:
        if not report_file.exists():
            raise DBSnapshotError(f"差异报告不存在: {report_file}")
        report = DiffReport.from_json_dict(
            json.loads(report_file.read_text(encoding="utf-8")))
        script = generate_upgrade_script(
            report, include_drop=include_drop, include_tablespace=include_tablespace)

        output.mkdir(parents=True, exist_ok=True)
        out_file = output / f"upgrade_{datetime.now():%Y%m%d}.sql"
        out_file.write_text(script, encoding="utf-8")
        typer.secho(f"升级脚本已生成: {out_file}", fg=typer.colors.GREEN)
        drops = report.summary()["drop"]
        if drops and not include_drop:
            typer.echo(f"提示: {drops} 项 DROP 差异未生成语句，如需请加 --include-drop")
    except DBSnapshotError as e:
        _fail(str(e))


def main() -> None:
    app()


@app.command()
def gui() -> None:
    """启动图形界面（PyQt6 桌面程序）。"""
    try:
        from dbsnapshot.gui import run_gui
    except ImportError as e:
        _fail(f"GUI 依赖不可用（请确认已安装 pyqt6）: {e}")
    run_gui()


@app.command()
def update(
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认直接下载更新"),
) -> None:
    """检查 GitHub Releases 新版本，下载后退出时自动替换重启。"""
    from dbsnapshot import updater

    try:
        info = updater.check_update()
    except updater.UpdateError as e:
        _fail(str(e))
    if info is None:
        typer.secho(f"已是最新版本（v{__version__}）", fg=typer.colors.GREEN)
        return
    typer.secho(f"发现新版本 v{info.version}（当前 v{__version__}）",
                fg=typer.colors.YELLOW)
    if info.notes:
        typer.echo(info.notes.strip()[:500])
    if not yes and not typer.confirm("现在下载并更新吗"):
        raise typer.Exit()
    try:
        zip_path = updater.download_asset(info)
        updater.apply_update(zip_path)
    except updater.UpdateError as e:
        _fail(str(e))
    typer.secho("更新包已就绪，程序退出后将自动替换并重启",
                fg=typer.colors.GREEN)


if __name__ == "__main__":
    main()
