"""Document processor with factory pattern for different document types."""

from pathlib import Path
from typing import Dict, Any, List, Optional
from abc import ABC, abstractmethod

from src.parsers import PDFParser, BaseParser
from src.parsers.enhanced_pdf_parser import EnhancedPDFParser
from src.parsers.base_parser import ParsedDocument, DocumentChunk
from src.llm_client import QwenClient
from src.config import Config
from src.logger import get_logger

logger = get_logger(__name__)


class DocumentProcessorFactory:
    """Factory for creating document processors."""
    
    _parsers: List[BaseParser] = [
        PDFParser(max_tokens_per_chunk=Config.MAX_TOKENS_PER_EXTRACTION_CHUNK),
        # Add more parsers here as needed
    ]
    
    _enhanced_parsers: List[BaseParser] = [
        EnhancedPDFParser(max_tokens_per_chunk=Config.MAX_TOKENS_PER_EXTRACTION_CHUNK),
        # Add more enhanced parsers here as needed
    ]
    
    @classmethod
    def get_parser(cls, file_path: Path, use_enhanced: bool = False) -> Optional[BaseParser]:
        """Get appropriate parser for the file type.
        
        Args:
            file_path: Path to the file to parse
            use_enhanced: Whether to use enhanced parsing strategy (converts entire document first)
        """
        parser_list = cls._enhanced_parsers if use_enhanced else cls._parsers
        
        for parser in parser_list:
            if parser.can_parse(file_path):
                return parser
        return None
    
    @classmethod
    def create_processor(cls, file_path: Path, model_name: str = Config.DEFAULT_MODEL, 
                        use_enhanced: bool = False) -> 'DocumentProcessor':
        """Create document processor for the given file.
        
        Args:
            file_path: Path to the file to process
            model_name: LLM model name to use
            use_enhanced: Whether to use enhanced parsing strategy for better table handling
        """
        parser = cls.get_parser(file_path, use_enhanced)
        if not parser:
            strategy = "enhanced" if use_enhanced else "standard"
            raise ValueError(f"No {strategy} parser available for file type: {file_path.suffix}")
        
        return DocumentProcessor(parser, model_name)


class DocumentProcessor:
    """Main document processor that coordinates parsing and LLM extraction."""
    
    def __init__(self, parser: BaseParser, model_name: str = Config.DEFAULT_MODEL):
        """Initialize document processor."""
        self.parser = parser
        self.llm_client = QwenClient(model_name)
        self.model_name = model_name
        
        logger.info(f"Initialized DocumentProcessor with {parser.__class__.__name__} and {model_name}")
    
    def process_document(self, file_path: Path, enable_validation: bool = True, use_unified_extraction: bool = False) -> Dict[str, Any]:
        """Process document and extract structured data."""
        logger.info(f"Starting document processing: {file_path}")
        
        try:
            # Step 1: Parse document
            parsed_doc = self.parser.parse(file_path)
            logger.info(f"Document parsed successfully with {len(parsed_doc.chunks)} chunks")
            
            # 选择处理策略
            if use_unified_extraction:
                result = self._process_document_unified(parsed_doc)
            else:
                result = self._process_document_chunked(parsed_doc)
            
            # 应用验证和去重
            validated_result = self._validate_and_deduplicate_result(result)
            
            return validated_result
                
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
        """Combine data from all chunks into a unified structure with deduplication."""
        # 使用新的智能合并策略
        return self._smart_merge_extraction_results(processed_chunks)
    
    def _smart_merge_extraction_results(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """智能合并提取结果，避免重复和错乱。"""
        merged_data = {
            'document_level_fields': {},  # 文档级别的字段（PO号、交货日期、货币等）
            'items': [],  # 合并后的物料清单
            'tables': [],  # 原始表格数据
            'text_segments': [],  # 文本段落
            'extraction_summary': {
                'total_items': 0,
                'duplicates_removed': 0,
                'missing_fields_filled': 0
            }
        }
        
        # 第一步：提取文档级别的全局字段
        global_fields = self._extract_global_fields(processed_chunks)
        merged_data['document_level_fields'] = global_fields
        
        # 第二步：收集所有物料项目
        all_items = []
        for chunk in processed_chunks:
            structured_data = chunk.get('structured_data', {})
            
            # 从统一提取结果中获取items
            if structured_data.get('type') == 'unified_extraction':
                items = structured_data.get('items', [])
                for item in items:
                    # 使用全局字段补全缺失信息
                    complete_item = self._complete_item_with_global_fields(item, global_fields)
                    all_items.append(complete_item)
                
                # 保存表格和文本段落信息
                if structured_data.get('tables'):
                    merged_data['tables'].extend(structured_data['tables'])
                if structured_data.get('text_segments'):
                    merged_data['text_segments'].extend(structured_data['text_segments'])
        
        # 第三步：去重和数据清理
        deduplicated_items = self._deduplicate_items(all_items)
        merged_data['items'] = deduplicated_items
        merged_data['extraction_summary']['total_items'] = len(deduplicated_items)
        merged_data['extraction_summary']['duplicates_removed'] = len(all_items) - len(deduplicated_items)
        
        return merged_data
    
    def _extract_global_fields(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """从所有分块中提取文档级别的全局字段。"""
        global_fields = {
            'po_number': None,
            'delivery_date': None,
            'currency': None,
            'supplier_info': None,
            'customer_info': None
        }
        
        # 优先级：明确标识的字段 > 推断的字段
        confidence_scores = {
            'po_number': 0,
            'delivery_date': 0,
            'currency': 0,
            'supplier_info': 0,
            'customer_info': 0
        }
        
        for chunk in processed_chunks:
            structured_data = chunk.get('structured_data', {})
            if structured_data.get('type') == 'unified_extraction':
                extracted_fields = structured_data.get('extracted_fields', {})
                
                # 根据内容类型和位置给予不同的置信度
                chunk_confidence = 1.0
                if chunk.get('chunk_type') == 'table':
                    chunk_confidence = 0.8  # 表格中的全局字段置信度稍低
                
                for field, value in extracted_fields.items():
                    if value and value.strip() and field in global_fields:
                        current_confidence = confidence_scores[field]
                        if chunk_confidence > current_confidence:
                            global_fields[field] = value.strip()
                            confidence_scores[field] = chunk_confidence
        
        return global_fields
    
    def _complete_item_with_global_fields(self, item: Dict[str, Any], global_fields: Dict[str, Any]) -> Dict[str, Any]:
        """使用全局字段补全物料项目的缺失信息。"""
        complete_item = item.copy()
        
        # 补全缺失的全局字段
        if not complete_item.get('po_number') and global_fields.get('po_number'):
            complete_item['po_number'] = global_fields['po_number']
        
        if not complete_item.get('delivery_date') and global_fields.get('delivery_date'):
            complete_item['delivery_date'] = global_fields['delivery_date']
        
        if not complete_item.get('currency') and global_fields.get('currency'):
            complete_item['currency'] = global_fields['currency']
        
        # 确保所有8个核心字段都存在
        required_fields = [
            'po_number', 'part_number', 'description', 'delivery_date',
            'quantity', 'unit_price', 'amount', 'currency'
        ]
        
        for field in required_fields:
            if field not in complete_item or not complete_item[field]:
                complete_item[field] = ''
        
        return complete_item
    
    def _deduplicate_items(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """去除重复的物料项目。"""
        if not items:
            return []
        
        # 使用物料号作为主要去重标识
        seen_items = {}
        deduplicated = []
        
        for item in items:
            # 创建去重键：物料号 + 数量 + 单价
            dedup_key = f"{item.get('part_number', '')}__{item.get('quantity', '')}__{item.get('unit_price', '')}"
            
            if dedup_key not in seen_items:
                seen_items[dedup_key] = item
                deduplicated.append(item)
            else:
                # 如果发现重复，选择信息更完整的版本
                existing_item = seen_items[dedup_key]
                if self._is_more_complete(item, existing_item):
                    # 替换为更完整的版本
                    seen_items[dedup_key] = item
                    # 在列表中也替换
                    for i, existing in enumerate(deduplicated):
                        if existing is existing_item:
                            deduplicated[i] = item
                            break
        
        return deduplicated
    
    def _is_more_complete(self, item1: Dict[str, Any], item2: Dict[str, Any]) -> bool:
        """判断哪个物料项目信息更完整。"""
        # 计算非空字段数量
        count1 = sum(1 for v in item1.values() if v and str(v).strip())
        count2 = sum(1 for v in item2.values() if v and str(v).strip())
        
        return count1 > count2
    
    def _create_full_document_view(self, parsed_doc) -> str:
        """创建完整的文档视图，用于统一提取。"""
        full_content = f"""=== 完整文档内容 ===
文档类型: {parsed_doc.file_type}
总页数: {parsed_doc.total_pages}
总分块数: {len(parsed_doc.chunks)}

"""
        
        for i, chunk in enumerate(parsed_doc.chunks):
            full_content += f"\n--- 分块 {i+1} (类型: {chunk.chunk_type}, 页码: {chunk.page_number}) ---\n"
            full_content += chunk.content
            full_content += "\n"
        
        full_content += "\n=== 文档内容结束 ==="
        return full_content
    
    def _format_unified_extraction_result(self, unified_extraction: Dict[str, Any]) -> Dict[str, Any]:
        """格式化统一提取的结果。"""
        if unified_extraction.get('type') == 'unified_extraction':
            return {
                'document_fields': unified_extraction.get('extracted_fields', {}),
                'items': unified_extraction.get('items', []),
                'tables': unified_extraction.get('tables', []),
                'text_segments': unified_extraction.get('text_segments', []),
                'extraction_metadata': unified_extraction.get('extraction_metadata', {})
            }
        else:
            # 兼容旧格式
            return unified_extraction
    
    def _get_chunk_type_summary(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, int]:
        """Get summary of chunk types."""
        summary = {}
        for chunk in processed_chunks:
            chunk_type = chunk['chunk_type']
            summary[chunk_type] = summary.get(chunk_type, 0) + 1
        return summary
    
    def _process_document_unified(self, parsed_doc) -> Dict[str, Any]:
        """统一提取策略：将整个文档作为一个整体进行提取。"""
        try:
            # 创建完整文档视图
            full_content = self._create_full_document_view(parsed_doc)
            
            # 使用LLM进行统一提取
            unified_extraction = self.llm_client.extract_structured_data(
                full_content, 
                extraction_type='unified_extraction'
            )
            
            # 格式化提取结果
            formatted_result = self._format_unified_extraction_result(unified_extraction)
            
            return {
                'success': True,
                'document_fields': formatted_result.get('document_fields', {}),
                'items': formatted_result.get('items', []),
                'tables': formatted_result.get('tables', []),
                'text_segments': formatted_result.get('text_segments', []),
                'extraction_metadata': formatted_result.get('extraction_metadata', {}),
                'processing_method': 'unified_extraction',
                'total_chunks': len(parsed_doc.chunks)
            }
            
        except Exception as e:
            logger.error(f"统一提取失败: {str(e)}")
            # 回退到分块处理
            logger.info("回退到分块处理策略")
            return self._process_document_chunked(parsed_doc)
    
    def _validate_and_deduplicate_result(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """验证和去重提取结果。"""
        try:
            # 验证必要字段
            validated_result = self._validate_required_fields(result)
            
            # 去重项目列表
            if 'items' in validated_result:
                validated_result['items'] = self._deduplicate_items(validated_result['items'])
            
            # 验证数据一致性
            consistency_report = self._check_data_consistency(validated_result)
            
            # 更新元数据
            if 'extraction_metadata' not in validated_result:
                validated_result['extraction_metadata'] = {}
            
            validated_result['extraction_metadata'].update({
                'validation_passed': True,
                'consistency_report': consistency_report,
                'deduplication_applied': True
            })
            
            return validated_result
            
        except Exception as e:
            logger.error(f"数据验证和去重失败: {str(e)}")
            return result
    
    def _validate_required_fields(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """验证必要字段的完整性。"""
        required_fields = [
            'purchase_order_number', 'supplier_name', 'purchase_date',
            'total_amount', 'currency', 'contact_person', 'delivery_date', 'payment_terms'
        ]
        
        document_fields = result.get('document_fields', {})
        missing_fields = []
        
        for field in required_fields:
            if not document_fields.get(field) or document_fields[field] in ['', 'N/A', None]:
                missing_fields.append(field)
        
        # 记录缺失字段
        if 'extraction_metadata' not in result:
            result['extraction_metadata'] = {}
        
        result['extraction_metadata']['missing_fields'] = missing_fields
        result['extraction_metadata']['completeness_score'] = 1.0 - (len(missing_fields) / len(required_fields))
        
        return result
    
    def _check_data_consistency(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """检查数据一致性。"""
        consistency_report = {
            'amount_consistency': True,
            'date_format_consistency': True,
            'currency_consistency': True,
            'issues': []
        }
        
        try:
            # 检查金额一致性
            total_amount = result.get('document_fields', {}).get('total_amount')
            items = result.get('items', [])
            
            if total_amount and items:
                items_total = sum(float(item.get('total_price', 0)) for item in items if item.get('total_price'))
                if abs(float(total_amount) - items_total) > 0.01:
                    consistency_report['amount_consistency'] = False
                    consistency_report['issues'].append(f"总金额不一致: 文档总额 {total_amount}, 项目总额 {items_total}")
            
            # 检查日期格式一致性
            date_fields = ['purchase_date', 'delivery_date']
            for field in date_fields:
                date_value = result.get('document_fields', {}).get(field)
                if date_value and not self._is_valid_date_format(date_value):
                    consistency_report['date_format_consistency'] = False
                    consistency_report['issues'].append(f"日期格式不正确: {field} = {date_value}")
            
            # 检查货币一致性
            currency = result.get('document_fields', {}).get('currency')
            if currency and currency not in ['CNY', 'USD', 'EUR', 'JPY', 'GBP']:
                consistency_report['currency_consistency'] = False
                consistency_report['issues'].append(f"未识别的货币类型: {currency}")
        
        except Exception as e:
            consistency_report['issues'].append(f"一致性检查异常: {str(e)}")
        
        return consistency_report
    
    def _is_valid_date_format(self, date_str: str) -> bool:
        """验证日期格式是否正确。"""
        import re
        # 支持 YYYY-MM-DD 和 YYYY/MM/DD 格式
        pattern = r'^\d{4}[-/]\d{2}[-/]\d{2}$'
        return bool(re.match(pattern, str(date_str)))
    
    def _process_document_chunked(self, parsed_doc) -> Dict[str, Any]:
        """分块提取策略：逐个处理文档分块。"""
        processed_chunks = []
        
        for chunk_index, chunk in enumerate(parsed_doc.chunks):
            try:
                # 生成chunk_id（使用索引和页码）
                chunk_id = f"chunk_{chunk_index}_page_{chunk.page_number or 0}"
                
                # 使用LLM提取结构化数据
                extraction_result = self.llm_client.extract_structured_data(
                    chunk.content, 
                    chunk_type=chunk.chunk_type
                )
                
                # 验证提取结果
                if self._validate_extraction_result(extraction_result):
                    processed_chunks.append({
                        'chunk_id': chunk_id,
                        'chunk_type': chunk.chunk_type,
                        'page_number': chunk.page_number,
                        'extraction_result': extraction_result
                    })
                else:
                    logger.warning(f"分块 {chunk_id} 提取结果验证失败")
                    
            except Exception as e:
                logger.error(f"处理分块 {chunk_id} 时出错: {str(e)}")
                continue
        
        # 智能合并所有分块的提取结果
        merged_data = self._smart_merge_extraction_results(processed_chunks)
        
        # 构建chunks数据以兼容app.py的显示逻辑
        chunks_for_display = []
        for chunk_data in processed_chunks:
            chunk_info = {
                'chunk_id': chunk_data.get('chunk_id'),
                'chunk_type': chunk_data.get('chunk_type'),
                'page_number': chunk_data.get('page_number'),
                'structured_data': chunk_data.get('extraction_result', {})
            }
            chunks_for_display.append(chunk_info)
        
        return {
            'success': True,
            'document_fields': merged_data.get('document_fields', {}),
            'items': merged_data.get('items', []),
            'tables': merged_data.get('tables', []),
            'text_segments': merged_data.get('text_segments', []),
            'chunks': chunks_for_display,  # 添加chunks数据以兼容app.py
            'document_info': {
                'total_chunks': len(processed_chunks),
                'processing_method': 'chunked_extraction'
            },
            'processing_summary': {
                'chunks_by_type': self._get_chunk_type_summary(processed_chunks),
                'total_chunks_processed': len(processed_chunks),
                'processing_method': 'chunked_extraction'
            },
            'extraction_metadata': {
                'total_chunks_processed': len(processed_chunks),
                'chunk_type_summary': self._get_chunk_type_summary(processed_chunks),
                'processing_method': 'chunked_extraction'
            }
        }
    
    def _validate_extraction_result(self, extraction_result: Dict[str, Any]) -> bool:
        """验证提取结果是否有效。"""
        if not extraction_result or extraction_result.get('error'):
            return False
        
        # 检查是否有有效的提取内容
        has_content = (
            extraction_result.get('extracted_fields') or
            extraction_result.get('items') or
            extraction_result.get('tables') or
            extraction_result.get('text_segments')
        )
        
        return bool(has_content)
    
    def _smart_merge_extraction_results(self, processed_chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
        """智能合并多个分块的提取结果。"""
        merged_result = {
            'document_fields': {},
            'items': [],
            'tables': [],
            'text_segments': []
        }
        
        for chunk_data in processed_chunks:
            extraction_result = chunk_data.get('extraction_result', {})
            
            # 合并文档字段
            if extraction_result.get('extracted_fields'):
                merged_result['document_fields'].update(extraction_result['extracted_fields'])
            
            # 合并物料项目
            if extraction_result.get('items'):
                merged_result['items'].extend(extraction_result['items'])
            
            # 合并表格
            if extraction_result.get('tables'):
                merged_result['tables'].extend(extraction_result['tables'])
            
            # 合并文本段落
            if extraction_result.get('text_segments'):
                merged_result['text_segments'].extend(extraction_result['text_segments'])
        
        # 去重物料项目
        if merged_result['items']:
            merged_result['items'] = self._deduplicate_items(merged_result['items'])
        
        return merged_result