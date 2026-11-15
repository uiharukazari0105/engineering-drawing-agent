"""输出通用工程图理解 IR，不要求图纸能够自动建模。"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.drawing import extract_drawing  # noqa: E402
from app.understanding import understand_drawing  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="解析工程图并输出 engineering-drawing-ir/v1")
    parser.add_argument("drawing", help="PDF/PNG/JPG/BMP 图纸路径")
    parser.add_argument("-o", "--output", help="输出 JSON 文件；省略时写到标准输出")
    parser.add_argument("--dpi", type=int, default=150, help="PDF 渲染 DPI，默认 150")
    args = parser.parse_args()

    extracted = extract_drawing(os.path.abspath(args.drawing), dpi=args.dpi)
    result = understand_drawing(extracted)
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        output = os.path.abspath(args.output)
        os.makedirs(os.path.dirname(output), exist_ok=True)
        with open(output, "w", encoding="utf-8") as handle:
            handle.write(payload + "\n")
        print(output)
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
