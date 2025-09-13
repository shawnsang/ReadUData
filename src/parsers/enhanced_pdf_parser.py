"""Enhanced PDF document parser that converts entire document to markdown first."""

import pdfplumber
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import re

from .base_parser import BaseParser, DocumentChunk, ParsedDocument
from src.logger import get_logger

logger = get_logger(__name__)


class EnhancedPDFParser(BaseParser):
    """Enhanced PDF parser that converts entire document to markdown first."""
    
    def __init__(self, max_tokens_per_chunk: int = 2000):
        super().__init__(max_tokens_per_chunk)
        self.table_detection_threshold = 3  # Minimum rows to consider as table
    
    def can_parse(self, file_path: Path) -> bool:
        """Check if file is a PDF."""
        return file_path.suffix.lower() == '.pdf'
    
    def parse(self, file_path: Path) -> ParsedDocument:
        """Parse PDF document by sequential chunking, preserving table integrity."""
        logger.info(f"Starting enhanced PDF parsing: {file_path}")
        
        try:
            # Step 1: Convert entire PDF to markdown
            markdown_content, metadata, total_pages = self._convert_pdf_to_markdown(file_path)
            
            # Step 2: Create sequential chunks preserving table integrity
            chunks = self._create_sequential_chunks(markdown_content, total_pages)
            
            parsed_doc = ParsedDocument(
                file_path=file_path,
                chunks=chunks,
                total_pages=total_pages,
                file_type='pdf',
                metadata=metadata
            )
            
            logger.info(f"Enhanced PDF parsing completed with {len(chunks)} chunks")
            return parsed_doc
            
        except Exception as e:
            logger.error(f"Error in enhanced PDF parsing {file_path}: {e}")
            raise
    
    def _convert_pdf_to_markdown(self, file_path: Path) -> Tuple[str, Dict[str, Any], int]:
        """Convert entire PDF to markdown format."""
        markdown_lines = []
        metadata = {}
        total_pages = 0
        
        with pdfplumber.open(file_path) as pdf:
            total_pages = len(pdf.pages)
            metadata = {
                'title': pdf.metadata.get('Title', ''),
                'author': pdf.metadata.get('Author', ''),
                'creator': pdf.metadata.get('Creator', ''),
                'creation_date': str(pdf.metadata.get('CreationDate', '')),
            }
            
            logger.info(f"Converting {total_pages} pages to markdown")
            
            for page_num, page in enumerate(pdf.pages, 1):
                logger.info(f"Processing page {page_num}/{total_pages}")
                
                # Add page marker
                markdown_lines.append(f"\n<!-- PAGE {page_num} -->\n")
                
                # Extract and convert tables first (to preserve structure)
                table_positions = []
                
                try:
                    tables = page.extract_tables()
                    if tables:
                        for table_idx, table in enumerate(tables):
                            if table and len(table) >= self.table_detection_threshold:
                                # Clean table data to handle None values and formatting issues
                                cleaned_table = self._clean_table_data(table)
                                if cleaned_table:
                                    table_md = self._convert_table_to_markdown(cleaned_table, page_num, table_idx)
                                    table_positions.append({
                                        'content': table_md,
                                        'bbox': None  # Simplified for now
                                    })
                except Exception as e:
                    logger.warning(f"Table extraction failed on page {page_num}: {e}")
                    # Continue without tables if extraction fails
                
                # Extract text content
                text = page.extract_text()
                if text and text.strip():
                    # Clean and format text
                    cleaned_text = self._clean_text_content(text)
                    
                    # Insert tables at appropriate positions if we have bbox info
                    if table_positions:
                        text_with_tables = self._insert_tables_in_text(cleaned_text, table_positions)
                        markdown_lines.append(text_with_tables)
                    else:
                        markdown_lines.append(cleaned_text)
                        # Add tables at the end if no position info
                        for table_pos in table_positions:
                            markdown_lines.append(table_pos['content'])
                else:
                    # Page has only tables, no text
                    for table_pos in table_positions:
                        markdown_lines.append(table_pos['content'])
        
        markdown_content = '\n'.join(markdown_lines)
        
        # 在日志中显示完全导出的 Markdown 文本
        logger.info(f"完全导出的 Markdown 文本 ({len(markdown_content)} 字符):")
        logger.info("=" * 80)
        logger.info(markdown_content)
        logger.info("=" * 80)
        
        return markdown_content, metadata, total_pages
    
    def _clean_table_data(self, table: List[List]) -> List[List]:
        """Clean table data to handle None values and formatting issues."""
        if not table:
            return []
        
        cleaned_table = []
        max_cols = 0
        
        # First pass: determine maximum number of columns and clean data
        for row in table:
            if row:
                cleaned_row = []
                for cell in row:
                    if cell is not None:
                        # Clean cell content
                        cell_str = str(cell).strip()
                        # Handle multi-line cells by replacing newlines with spaces
                        cell_str = cell_str.replace('\n', ' ').replace('\r', ' ')
                        # Remove excessive whitespace
                        cell_str = ' '.join(cell_str.split())
                        cleaned_row.append(cell_str)
                    else:
                        cleaned_row.append('')
                
                if cleaned_row and any(cell.strip() for cell in cleaned_row):  # Skip empty rows
                    max_cols = max(max_cols, len(cleaned_row))
                    cleaned_table.append(cleaned_row)
        
        # Second pass: normalize column count
        normalized_table = []
        for row in cleaned_table:
            # Pad or trim to max_cols
            while len(row) < max_cols:
                row.append('')
            normalized_table.append(row[:max_cols])
        
        return normalized_table
    
    def _convert_table_to_markdown(self, table: List[List], page_num: int, table_idx: int) -> str:
        """Convert table data to markdown format."""
        if not table or len(table) == 0:
            return ""
        
        markdown_lines = []
        markdown_lines.append(f"\n### 表格 {table_idx + 1} (第{page_num}页)\n")
        
        # Process headers
        headers = table[0] if table else []
        if headers:
            # Clean headers
            clean_headers = [str(h).strip() if h is not None else '' for h in headers]
            # Filter out empty headers
            if any(h.strip() for h in clean_headers):
                markdown_lines.append('| ' + ' | '.join(clean_headers) + ' |')
                markdown_lines.append('|' + '---|' * len(clean_headers))
            else:
                # No valid headers, treat first row as data
                clean_row = [str(cell).strip() if cell is not None else '' for cell in headers]
                markdown_lines.append('| ' + ' | '.join(clean_row) + ' |')
                return '\n'.join(markdown_lines) + '\n'
        
        # Process data rows
        data_rows = table[1:] if len(table) > 1 else []
        for row in data_rows:
            clean_row = [str(cell).strip() if cell is not None else '' for cell in row]
            # Ensure row has same number of columns as headers
            while len(clean_row) < len(headers):
                clean_row.append('')
            markdown_lines.append('| ' + ' | '.join(clean_row[:len(headers)]) + ' |')
        
        markdown_lines.append('')  # Empty line after table
        return '\n'.join(markdown_lines)
    
    def _clean_text_content(self, text: str) -> str:
        """Clean and format text content."""
        # Remove excessive whitespace
        text = re.sub(r'\n\s*\n\s*\n', '\n\n', text)
        text = re.sub(r'[ \t]+', ' ', text)
        
        # Detect and format potential headers
        lines = text.split('\n')
        formatted_lines = []
        
        for line in lines:
            line = line.strip()
            if not line:
                formatted_lines.append('')
                continue
            
            # Detect potential headers (short lines, all caps, etc.)
            if len(line) < 50 and (line.isupper() or re.match(r'^[\d\.]+\s+', line)):
                formatted_lines.append(f"## {line}")
            else:
                formatted_lines.append(line)
        
        return '\n'.join(formatted_lines)
    
    def _insert_tables_in_text(self, text: str, table_positions: List[Dict]) -> str:
        """Insert tables at appropriate positions in text (simplified approach)."""
        # For now, append tables at the end
        # In a more sophisticated implementation, you could use bbox coordinates
        # to determine the exact insertion points
        result = text
        for table_pos in table_positions:
            result += '\n' + table_pos['content']
        return result
    

    
    def _create_sequential_chunks(self, markdown_content: str, total_pages: int) -> List[DocumentChunk]:
        """Create page-based chunks from markdown content, one page per chunk to avoid splitting order lines."""
        chunks = []
        
        # Split content by page markers
        pages = re.split(r'<!-- PAGE \d+ -->', markdown_content)
        
        for page_idx, page_content in enumerate(pages):
            if not page_content.strip():
                continue
            
            page_num = page_idx if page_idx > 0 else 1
            
            # Create one chunk per page to preserve order line integrity
            # Determine the primary content type of the page
            content_parts = self._split_content_by_tables(page_content)
            
            # Check if page contains primarily tables or text
            has_tables = any(part['type'] == 'table' for part in content_parts)
            chunk_type = 'table' if has_tables else 'text'
            
            # Create a single chunk for the entire page
            page_chunk = DocumentChunk(
                content=page_content.strip(),
                chunk_type=chunk_type,
                page_number=page_num,
                metadata={
                    'is_complete_page': True,
                    'content_type': 'purchase_order_page',
                    'chunk_index': page_idx,
                    'has_tables': has_tables,
                    'page_parts_count': len(content_parts)
                }
            )
            chunks.append(page_chunk)
        
        return chunks
    
    def _split_content_by_tables(self, page_content: str) -> List[Dict[str, Any]]:
        """Split page content into sequential parts (text and tables)."""
        parts = []
        
        # Find all table matches with their positions
        table_pattern = r'### 表格 \d+ \(第\d+页\)\n(.*?)(?=\n### |\n<!-- |$)'
        table_matches = list(re.finditer(table_pattern, page_content, re.DOTALL))
        
        current_pos = 0
        
        for match in table_matches:
            # Add text content before this table
            text_before = page_content[current_pos:match.start()].strip()
            if text_before:
                parts.append({
                    'type': 'text',
                    'content': text_before
                })
            
            # Add the table
            parts.append({
                'type': 'table',
                'content': match.group(0)
            })
            
            current_pos = match.end()
        
        # Add remaining text content
        remaining_text = page_content[current_pos:].strip()
        if remaining_text:
            parts.append({
                'type': 'text',
                'content': remaining_text
            })
        
        return parts
    
    def _create_text_chunks_from_buffer(self, text_buffer: str, page_num: int, start_chunk_index: int) -> List[DocumentChunk]:
        """Create text chunks from accumulated text buffer."""
        chunks = []
        
        # Split by token limit while preserving structure
        text_chunks = self.split_text_by_tokens(text_buffer.strip(), self.max_tokens_per_chunk)
        
        for i, chunk_text in enumerate(text_chunks):
            chunk = DocumentChunk(
                content=chunk_text,
                chunk_type='text',
                page_number=page_num,
                metadata={
                    'chunk_index': start_chunk_index + i,
                    'total_text_chunks': len(text_chunks),
                    'is_sequential': True
                }
            )
            chunks.append(chunk)
        
        return chunks