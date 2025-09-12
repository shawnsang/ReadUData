@echo off
chcp 65001 >nul
echo 🚀 ReadUData 项目设置脚本
echo.

echo 📦 检查 Poetry 安装...
poetry --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Poetry 未安装，请先安装 Poetry
    echo 访问: https://python-poetry.org/docs/#installation
    pause
    exit /b 1
)
echo ✅ Poetry 已安装

echo.
echo 📥 安装项目依赖...
poetry install
if %errorlevel% neq 0 (
    echo ❌ 依赖安装失败
    pause
    exit /b 1
)
echo ✅ 依赖安装完成

echo.
echo 🔧 检查环境配置...
if not exist ".env" (
    echo ⚠️  未找到 .env 文件，复制模板...
    copy ".env.example" ".env"
    echo ✅ 已创建 .env 文件
    echo.
    echo ⚠️  请编辑 .env 文件，设置您的 QWEN_API_KEY
    echo.
) else (
    echo ✅ .env 文件已存在
)

echo.
echo 🧪 运行基础测试...
poetry run python test_basic.py

echo.
echo 🎉 设置完成！
echo.
echo 📝 下一步:
echo 1. 编辑 .env 文件，设置 QWEN_API_KEY
echo 2. 运行: poetry run python run.py
echo 3. 在浏览器访问: http://localhost:8501
echo.
pause