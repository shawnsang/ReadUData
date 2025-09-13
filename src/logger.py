"""Logging configuration using loguru."""

import sys
from loguru import logger


def setup_logger() -> None:
    """Setup colorful console logging with loguru."""
    # Remove default handler
    logger.remove()
    
    # Add colorful console handler
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
               "<level>{level: <8}</level> | "
               "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
               "<level>{message}</level>",
        level="DEBUG",  # Changed to DEBUG to show debug logs
        colorize=True,
        backtrace=True,
        diagnose=True,
    )
    
    logger.info("Logger initialized successfully")


def get_logger(name: str):
    """Get a logger instance with the given name."""
    return logger.bind(name=name)