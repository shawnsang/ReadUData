"""PDF document parser using pdfplumber."""

import pdfplumber
from pathlib import Path
from typing import List, Dict, Any, Optional
from PIL import Image
import io

from .base_parser import BaseParser, DocumentChunk, ParsedDocument
from src.logger import get_logger

logger = get_logger(__name__)


class PDFParser(BaseParser):
    """PDF parser using pdfplumber library."""
    
    def can_parse(self, file_path: Path) -> bool:
        """Check if file is a PDF."""
        return file_path.suffix.lower() == '.pdf'
    
    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse PDF document and extract content."""
        logger.info(f"Starting to parse PDF: {file_path}")
        
        chunks = []
        total_pages = 0
        metadata = {}
        
        try:
            with pdfplumber.open(file_path) as pdf:
                total_pages = len(pdf.pages)
                metadata = {
                    'title': pdf.metadata.get('Title', ''),
                    'author': pdf.metadata.get('Author', ''),
                    'creator': pdf.metadata.get('Creator', ''),
                    'creation_date': str(pdf.metadata.get('CreationDate', '')),
                }
                
                logger.info(f"PDF has {total_pages} pages")
                
                for page_num, page in enumerate(pdf.pages, 1):
                    logger.info(f"Processing page {page_num}/{total_pages}")
                    
                    # Extract text content
                    text_chunks = self._extract_text_from_page(page, page_num)
                    chunks.extend(text_chunks)
                    
                    # Extract tables
                    table_chunks = self._extract_tables_from_page(page, page_num)
                    chunks.extend(table_chunks)
                    
                    # Extract images
                    image_chunks = self._extract_images_from_page(page, page_num)
                    chunks.extend(image_chunks)
        
        except Exception as e:
            logger.error(f"Error parsing PDF {file_path}: {e}")
            raise
        
        parsed_doc = ParsedDocument(
            file_path=file_path,
            chunks=chunks,
            total_pages=total_pages,
            file_type='pdf',
            metadata=metadata
        )
        
        logger.info(f"Successfully parsed PDF with {len(chunks)} chunks")
        return parsed_doc
    
    def _extract_text_from_page(self, page, page_num: int) -> List[DocumentChunk]:
        """Extract text content from a PDF page."""
        chunks = []
        
        try:
            text = page.extract_text()
            if text and text.strip():
                # Split text into manageable chunks
                text_chunks = self.split_text_by_tokens(text, self.max_tokens_per_chunk)
                
                for i, chunk_text in enumerate(text_chunks):
                    chunk = DocumentChunk(
                        content=chunk_text,
                        chunk_type='text',
                        page_number=page_num,
                        metadata={
                            'chunk_index': i,
                            'total_chunks_on_page': len(text_chunks)
                        }
                    )
                    chunks.append(chunk)
                    
                logger.info(f"Extracted {len(text_chunks)} text chunks from page {page_num}")
        
        except Exception as e:
            logger.warning(f"Error extracting text from page {page_num}: {e}")
        
        return chunks
    
    def _extract_tables_from_page(self, page, page_num: int) -> List[DocumentChunk]:
        """Extract table content from a PDF page."""
        chunks = []
        
        try:
            tables = page.extract_tables()
            
            for table_idx, table in enumerate(tables):
                if table and len(table) > 0:
                    # Convert table to structured format
                    table_data = {
                        'headers': table[0] if table else [],
                        'rows': table[1:] if len(table) > 1 else [],
                        'total_rows': len(table),
                        'total_columns': len(table[0]) if table else 0
                    }
                    
                    # Convert table to text representation for LLM processing
                    table_text = self._table_to_text(table_data)
                    
                    chunk = DocumentChunk(
                        content=table_text,
                        chunk_type='table',
                        page_number=page_num,
                        metadata={
                            'table_index': table_idx,
                            'table_data': table_data,
                            'bbox': getattr(page.extract_table(table), 'bbox', None)
                        }
                    )
                    chunks.append(chunk)
                    
                logger.info(f"Extracted {len(tables)} tables from page {page_num}")
        
        except Exception as e:
            logger.warning(f"Error extracting tables from page {page_num}: {e}")
        
        return chunks
    
    def _extract_images_from_page(self, page, page_num: int) -> List[DocumentChunk]:
        """Extract image content from a PDF page."""
        chunks = []
        
        try:
            # Note: pdfplumber doesn't directly extract images
            # This is a placeholder for image extraction logic
            # You might need to use other libraries like PyMuPDF for image extraction
            
            # For now, we'll create a placeholder for images if they exist
            if hasattr(page, 'images') and page.images:
                for img_idx, img in enumerate(page.images):
                    chunk = DocumentChunk(
                        content=f"[Image {img_idx + 1} on page {page_num}]",
                        chunk_type='image',
                        page_number=page_num,
                        position={
                            'x': img.get('x0', 0),
                            'y': img.get('y0', 0),
                            'width': img.get('width', 0),
                            'height': img.get('height', 0)
                        },
                        metadata={
                            'image_index': img_idx,
                            'image_info': img
                        }
                    )
                    chunks.append(chunk)
                    
                logger.info(f"Found {len(page.images)} images on page {page_num}")
        
        except Exception as e:
            logger.warning(f"Error extracting images from page {page_num}: {e}")
        
        return chunks
    
    def _table_to_text(self, table_data: Dict[str, Any]) -> str:
        """Convert table data to text representation."""
        if not table_data['rows']:
            return "Empty table"
        
        text_lines = []
        
        # Add headers
        if table_data['headers']:
            headers = [str(h) if h is not None else '' for h in table_data['headers']]
            text_lines.append(' | '.join(headers))
            text_lines.append('-' * len(' | '.join(headers)))
        
        # Add rows
        for row in table_data['rows']:
            row_text = [str(cell) if cell is not None else '' for cell in row]
            text_lines.append(' | '.join(row_text))
        
        return '\n'.join(text_lines)