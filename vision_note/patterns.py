"""Fabric 风格模块化 Pattern 模板加载与自动识别器。"""

from pathlib import Path
from typing import Dict, List

PATTERNS_DIR = Path(__file__).resolve().parent / "patterns"

PATTERN_DETECT_RULES: Dict[str, List[str]] = {
    "trading": ["合约", "期权", "永续", "开仓", "平仓", "止盈", "止损", "背离", "btc", "eth", "k线", "滚仓", "行权", "ma60", "macd"],
    "lecture": ["函数", "定义域", "公式", "证明", "黑板", "方程", "几何", "题干", "求解", "秒解", "例题", "讲题", "奇偶性"],
    "tutorial": ["安装", "配置", "教程", "代码", "命令", "部署", "参数", "按钮", "插件", "github", "python", "excel", "剪映"],
}


def list_patterns() -> List[str]:
    if not PATTERNS_DIR.is_dir():
        return []
    return sorted(p.stem for p in PATTERNS_DIR.glob("*.md"))


def load_pattern(name: str = "general") -> str:
    clean = (name or "general").strip().lower()
    p = PATTERNS_DIR / f"{clean}.md"
    if not p.is_file():
        p = PATTERNS_DIR / "general.md"
    if p.is_file():
        return p.read_text(encoding="utf-8")
    return "请在真实原画面上标出核心结构、关键步骤、隐蔽细节与口述规律。"


def auto_detect_pattern(title: str = "", transcript: str = "") -> str:
    haystack = f"{title} {transcript[:2000]}".lower()
    scores = {k: sum(1 for kw in kws if kw in haystack) for k, kws in PATTERN_DETECT_RULES.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 2 else "general"
