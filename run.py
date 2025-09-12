#!/usr/bin/env python3
"""启动脚本 - 运行 ReadUData Streamlit 应用"""

import subprocess
import sys
from pathlib import Path

def main():
    """启动 Streamlit 应用"""
    print("🚀 启动 ReadUData 文档内容抽取工具...")
    
    # 检查是否在项目根目录
    if not Path("app.py").exists():
        print("❌ 错误: 请在项目根目录运行此脚本")
        sys.exit(1)
    
    # 检查环境变量文件
    if not Path(".env").exists():
        print("⚠️  警告: 未找到 .env 文件")
        print("请复制 .env.example 为 .env 并配置您的 API Key")
        print("cp .env.example .env")
        print()
    
    try:
        # 启动 Streamlit 应用
        subprocess.run([
            sys.executable, "-m", "streamlit", "run", "app.py",
            "--server.port=8501",
            "--server.address=localhost",
            "--browser.gatherUsageStats=false"
        ], check=True)
    except KeyboardInterrupt:
        print("\n👋 应用已停止")
    except subprocess.CalledProcessError as e:
        print(f"❌ 启动失败: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()