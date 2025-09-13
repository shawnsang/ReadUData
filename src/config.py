"""Configuration management for ReadUData application."""

import os
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Application configuration class."""
    
    # LLM API Configuration
    QWEN_API_KEY: Optional[str] = os.getenv("QWEN_API_KEY")
    QWEN_BASE_URL: str = os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    
    # Model Configuration
    QWEN_PLUS_MODEL: str = "qwen-plus"
    QWEN_TURBO_MODEL: str = "qwen-turbo"
    DEFAULT_MODEL: str = QWEN_PLUS_MODEL
    
    # Processing Configuration
    MAX_TOKENS_PER_CHUNK: int = 1000  # 保留用于兼容性
    MAX_TOKENS_PER_EXTRACTION_CHUNK: int = 600  # 提取时每块的Token数
    MAX_TOKENS_PER_VALIDATION_CHUNK: int = 2000  # 验证时每块的Token数
    MAX_FILE_SIZE_MB: int = 50
    
    # Supported file types
    SUPPORTED_FILE_TYPES: list[str] = [".pdf", ".docx", ".doc", ".txt"]
    
    # Streamlit Configuration
    PAGE_TITLE: str = "ReadUData - 文档内容抽取工具"
    PAGE_ICON: str = "📄"
    
    @classmethod
    def validate_config(cls) -> bool:
        """Validate required configuration."""
        if not cls.QWEN_API_KEY:
            return False
        return True
    
    @classmethod
    def get_model_config(cls, model_name: str) -> dict:
        """Get model-specific configuration."""
        base_config = {
            "api_key": cls.QWEN_API_KEY,
            "base_url": cls.QWEN_BASE_URL,
            "model": model_name,
            "temperature": 0.1,
            "max_tokens": 2000,
        }
        
        if model_name == cls.QWEN_TURBO_MODEL:
            base_config["temperature"] = 0.3
            base_config["max_tokens"] = 1500
            
        return base_config