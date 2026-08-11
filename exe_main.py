"""PyInstaller 打包入口：直接启动图形界面。

打包命令见 PLAN.md M7：
    uv run pyinstaller --noconfirm --windowed --name OracleSchemaTool ^
        --collect-all oracledb exe_main.py
"""

from dbsnapshot.gui import run_gui

if __name__ == "__main__":
    run_gui()
