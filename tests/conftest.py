"""让测试可以直接 import 仓库内的模块 (不需要安装包, 也不需要配置 PYTHONPATH)"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# GUI 测试在无显示环境 (CI / 远程会话) 也能跑
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# 测试期间不要把纪录写到真实存档位置
os.environ.setdefault("MYGAMES_DATA_DIR", str(ROOT / ".test-data"))
