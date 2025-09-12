"""Document processor with factory pattern for different document types."""

from pathlib import Path
from typing import Dict, Any, List, Optional
from abc import ABC, abstractmethod

from src.parsers import PDFParser, BaseParser
from src.parsers.base_parser import ParsedDocument, DocumentChunk
from src.llm_client import QwenClient
from src.config import Config
from src.logger import get_logger

logger = get_logger(__name__)


class DocumentProcessorFactory:
    """Factory for creating document processors."""
    
    _parsers: List[BaseParser] = [
        PDFParser(max_tokens_per_chunk=Config.MAX_TOKENS_PER_CHUNK),
        # Add more parsers here as needed
    ]
    
    @classmethod
    def get_parser(cls, file_path: Path) -> Optional[BaseParser]:
        """Get appropriate parser for the file type."""
        for parser in cls._parsers:
            if parser.can_parse(file_path):
                return parser
        return None
    
    @classmethod
    def create_processor(cls, file_path: Path, model_name: str = Config.DEFAULT_MODEL) -> 'DocumentProcessor':
        """Create document processor for the given file."""
        parser = cls.get_parser(file_path)
        if not parser:
            raise ValueError(f"No parser available for file type: {file_path.suffix}")
        
        return DocumentProcessor(parser, model_name)


class DocumentProcessor:
    """Main document processor that coordinates parsing and LLM extraction."""
    
    def __init__(self, parser: BaseParser, model_name: str = Config.DEFAULT_MODEL):
        """Initialize document processor."""
        self.parser = parser
        self.llm_client = QwenClient(model_name)
        self.model_name = model_name
        
        logger.info(f"Initialized DocumentProcessor with {parser.__class__.__name__} and {model_name}")
    
    def process_document(self, file_path: Path, enable_validation: bool = True) -> Dict[str, Any]:
        """Process document and extract structured data."""
        logger.info(f"Starting document processing: {file_path}")
        
        try:
            # Step 1: Parse document
            parsed_doc = self.parser.parse(file_path)
            logger.info(f"Document parsed successfully with {len(parsed_doc.chunks)} chunks")
            
            # Step 2: Process each chunk with LLM
            processed_chunks = []
            for i, chunk in enumerate(parsed_doc.chunks):
                logger.info(f"Processing chunk {i+1}/{len(parsed_doc.chunks)} (type: {chunk.chunk_type})")
                
                # Determine content type for better LLM prompting
                content_type = self._determine_content_type(chunk)
                
                # Extract structured data from chunk
                structured_data = self.llm_client.extract_structured_data(
                    chunk.content, content_type
                )
                
                # Add chunk metadata
                chunk_result = {
                    'chunk_index': i,
                    'chunk_type': chunk.chunk_type,
                    'page_number': chunk.page_number,
                    'original_content': chunk.content,
                    'structured_data': structured_data,
                    'metadata': chunk.metadata
                }
                
                # Validate extraction if enabled
                if enable_validation and not structured_data.get('error'):
                    validation_result = self.llm_client.validate_extraction(
                        chunk.content, structured_data
                    )
                    chunk_result['validation'] = validation_result
                    
                    if not validation_result.get('is_valid', True):
                        logger.warning(f"Validation failed for chunk {i+1}: {validation_result.get('issues', [])}")
                        if validation_result.get('corrected_data'):
                            chunk_result['structured_data'] = validation_result['corrected_data']
                
                processed_chunks.append(chunk_result)
            
            # Step 3: Combine results
            final_result = {
                'document_info': {
                    'file_path': str(file_path),
                    'file_name': file_path.name,
                    'file_type': parsed_doc.file_type,
                    'total_pages': parsed_doc.total_pages,
                    'total_chunks': len(parsed_doc.chunks),
                    'processing_model': self.model_name,
                    'metadata': parsed_doc.metadata
                },
                'extracted_data': self._combine_chunk_data(processed_chunks),
                'chunks': processed_chunks,
                'processing_summary': {
                    'total_chunks_processed': len(processed_chunks),
                    'chunks_by_type': self._get_chunk_type_summary(processed_chunks),
                    'validation_enabled': enable_validation,
                    'errors': [chunk for chunk in processed_chunks if chunk['structured_data'].get('error')]
                }
            }
            
            logger.info(f"Document processing completed successfully")
            return final_result
            
        except Exception as e:
            logger.error(f"Error processing document {file_path}: {e}")
            return {
                'document_info': {
                    'file_path': str(file_path),
                    'file_name': file_path.name,
                    'error': str(e)
                },
                'extracted_data': {},
                'chunks': [],
                'processing_summary': {
                    'error': str(e)
                }
            }
    
    def _determine_content_type(self, chunk: DocumentChunk) -> str:
        """Determine content type for better LLM processing."""
        if chunk.chunk_type == 'table':
            return 'table'
        elif chunk.chunk_type == 'image':
            return 'image'
        elif '订单' in chunk.content or '发票' in chunk.content:
            return 'order'
        else:
            return 'general'
    
    def _combine_chunk_data(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Combine data from all chunks into a unified structure."""
        combined_data = {
            'text_content': [],
            'tables': [],
            'orders': [],
            'key_fields': {},
            'numbers': [],
            'dates': [],
            'amounts': []
        }
        
        for chunk in processed_chunks:
            structured_data = chunk.get('structured_data', {})
            
            if chunk['chunk_type'] == 'table' and 'table' in str(structured_data.get('type', '')):
                combined_data['tables'].append(structured_data)
            elif 'order' in str(structured_data.get('type', '')):
                combined_data['orders'].append(structured_data)
            else:
                # Extract general data
                if isinstance(structured_data, dict):
                    extracted = structured_data.get('extracted_data', {})
                    if isinstance(extracted, dict):
                        combined_data['key_fields'].update(extracted.get('key_fields', {}))
                        combined_data['numbers'].extend(extracted.get('numbers', []))
                        combined_data['dates'].extend(extracted.get('dates', []))
                        combined_data['amounts'].extend(extracted.get('amounts', []))
                        
                        if extracted.get('text_content'):
                            combined_data['text_content'].append(extracted['text_content'])
        
        return combined_data
    
    def _get_chunk_type_summary(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, int]:
        """Get summary of chunk types."""
        summary = {}
        for chunk in processed_chunks:
            chunk_type = chunk['chunk_type']
            summary[chunk_type] = summary.get(chunk_type, 0) + 1
        return summary