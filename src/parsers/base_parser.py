"""Base parser abstract class."""

from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
from pathlib import Path


@dataclass
class DocumentChunk:
    """Represents a chunk of document content."""
    content: str
    chunk_type: str  # 'text', 'table', 'image', 'chart'
    page_number: Optional[int] = None
    position: Optional[Dict[str, float]] = None  # x, y, width, height
    metadata: Optional[Dict[str, Any]] = None


@dataclass
class ParsedDocument:
    """Represents a parsed document."""
    file_path: Path
    chunks: List[DocumentChunk]
    total_pages: int
    file_type: str
    metadata: Dict[str, Any]


class BaseParser(ABC):
    """Abstract base class for document parsers."""
    
    def __init__(self, max_tokens_per_chunk: int = 1000):
        """Initialize parser with configuration."""
        self.max_tokens_per_chunk = max_tokens_per_chunk
    
    @abstractmethod
    def can_parse(self, file_path: Path) -> bool:
        """Check if this parser can handle the given file."""
        pass
    
    @abstractmethod
    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse the document and return structured content."""
        pass
    
    def estimate_tokens(self, text: str) -> int:
        """Estimate token count for text (rough approximation)."""
        # Rough estimation: 1 token ≈ 4 characters for Chinese, 1 token ≈ 4 characters for English
        return len(text) // 3
    
    def split_text_by_tokens(self, text: str, max_tokens: int) -> List[str]:
        """Split text into chunks based on token limit."""
        if self.estimate_tokens(text) <= max_tokens:
            return [text]
        
        chunks = []
        sentences = text.split('。')  # Split by Chinese period
        if len(sentences) == 1:
            sentences = text.split('.')  # Split by English period
        
        current_chunk = ""
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
                
            test_chunk = current_chunk + sentence + "。"
            if self.estimate_tokens(test_chunk) <= max_tokens:
                current_chunk = test_chunk
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + "。"
        
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        return chunks