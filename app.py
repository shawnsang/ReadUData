"""Streamlit application for document content extraction."""

import streamlit as st
import json
from pathlib import Path
from typing import Dict, Any
import tempfile
import os

from src.config import Config
from src.logger import setup_logger, get_logger
from src.document_processor import DocumentProcessorFactory

# Setup logging
setup_logger()
logger = get_logger(__name__)

# Page configuration
st.set_page_config(
    page_title=Config.PAGE_TITLE,
    page_icon=Config.PAGE_ICON,
    layout="wide",
    initial_sidebar_state="expanded"
)


def main():
    """Main Streamlit application."""
    st.title("📄 ReadUData - 订单数据抽取工具")
    st.markdown("---")
    
    # Check configuration
    if not Config.validate_config():
        st.error("⚠️ 配置错误：请设置 QWEN_API_KEY 环境变量")
        st.info("请在环境变量中设置您的 Qwen API Key，或创建 .env 文件")
        st.code("QWEN_API_KEY=your_api_key_here")
        return
    
    # Sidebar configuration
    with st.sidebar:
        st.header("⚙️ 配置选项")
        
        # Model selection
        model_options = {
            "Qwen-Plus (推荐)": Config.QWEN_PLUS_MODEL,
            "Qwen-Turbo (快速)": Config.QWEN_TURBO_MODEL
        }
        selected_model_name = st.selectbox(
            "选择 LLM 模型",
            options=list(model_options.keys()),
            index=0
        )
        selected_model = model_options[selected_model_name]
        
        # Processing options
        enable_validation = st.checkbox("启用数据验证", value=True, help="使用 LLM 验证提取数据的准确性")
        
        # Parsing strategy selection
        st.subheader("📋 解析策略")
        parsing_strategy = st.radio(
            "选择PDF解析策略",
            options=["标准解析", "增强解析"],
            index=1,  # Default to enhanced parsing
            help="标准解析：逐页处理，速度快\n增强解析：整体转换为Markdown后分块，更好处理跨页表格"
        )
        use_enhanced = parsing_strategy == "增强解析"
        
        # File type info
        st.subheader("📋 支持的文件类型")
        for file_type in Config.SUPPORTED_FILE_TYPES:
            st.text(f"• {file_type}")
        
        st.subheader("📊 处理限制")
        st.text(f"• 最大文件大小: {Config.MAX_FILE_SIZE_MB}MB")
        st.text(f"• 提取时每块最大 Token: {Config.MAX_TOKENS_PER_EXTRACTION_CHUNK}")
        st.text(f"• 验证时每块最大 Token: {Config.MAX_TOKENS_PER_VALIDATION_CHUNK}")
    
    # Main content area - 上下布局
    st.subheader("📤 上传文档")
    
    uploaded_file = st.file_uploader(
        "选择要处理的文档",
        type=[ft.lstrip('.') for ft in Config.SUPPORTED_FILE_TYPES],
        help=f"支持的文件类型: {', '.join(Config.SUPPORTED_FILE_TYPES)}"
    )
    
    if uploaded_file is not None:
        # Display file info
        file_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
        
        col1, col2 = st.columns([2, 1])
        with col1:
            st.info(f"📁 文件名: {uploaded_file.name}")
        with col2:
            st.info(f"📏 文件大小: {file_size_mb:.2f} MB")
        
        if file_size_mb > Config.MAX_FILE_SIZE_MB:
            st.error(f"❌ 文件过大！最大支持 {Config.MAX_FILE_SIZE_MB}MB")
            return
        
        # Process button with custom blue styling
        st.markdown("""
        <style>
        .stButton > button[kind="primary"] {
            background-color: #1f77b4 !important;
            border-color: #1f77b4 !important;
        }
        .stButton > button[kind="primary"]:hover {
            background-color: #1565c0 !important;
            border-color: #1565c0 !important;
        }
        </style>
        """, unsafe_allow_html=True)
        
        if st.button("🚀 开始处理", type="primary", use_container_width=True):
            process_document(uploaded_file, selected_model, enable_validation, use_enhanced)
    
    st.markdown("---")
    
    # 处理结果区域
    st.subheader("📋 处理结果")
    if 'processing_result' not in st.session_state:
        st.info("👆 请上传文档并点击处理按钮")
    else:
        display_results(st.session_state.processing_result)


def process_document(uploaded_file, model_name: str, enable_validation: bool, use_enhanced: bool = False):
    """Process uploaded document."""
    with st.spinner("🔄 正在处理文档..."):
        try:
            # Save uploaded file to temporary location
            with tempfile.NamedTemporaryFile(delete=False, suffix=Path(uploaded_file.name).suffix) as tmp_file:
                tmp_file.write(uploaded_file.getvalue())
                tmp_file_path = Path(tmp_file.name)
            
            logger.info(f"Processing uploaded file: {uploaded_file.name}")
            
            # Create processor and process document
            processor = DocumentProcessorFactory.create_processor(tmp_file_path, model_name, use_enhanced)
            result = processor.process_document(tmp_file_path, enable_validation)
            
            # Add parsing strategy info to result
            result['processing_info'] = result.get('processing_info', {})
            result['processing_info']['parsing_strategy'] = '增强解析' if use_enhanced else '标准解析'
            
            # Clean up temporary file
            os.unlink(tmp_file_path)
            
            # Store result in session state
            st.session_state.processing_result = result
            
            st.success("✅ 文档处理完成！")
            logger.info(f"Document processing completed successfully")
            
        except Exception as e:
            st.error(f"❌ 处理失败: {str(e)}")
            logger.error(f"Document processing failed: {e}")
            
            # Clean up temporary file if it exists
            if 'tmp_file_path' in locals() and tmp_file_path.exists():
                os.unlink(tmp_file_path)


def display_results(result: Dict[str, Any]):
    """Display processing results."""
    if result.get('processing_summary', {}).get('error'):
        st.error(f"❌ 处理错误: {result['processing_summary']['error']}")
        return
    
    # Document info
    doc_info = result.get('document_info', {})
    st.success(f"📄 文档: {doc_info.get('file_name', 'Unknown')}")
    st.info(f"📊 总页数: {doc_info.get('total_pages', 0)} | 总块数: {doc_info.get('total_chunks', 0)}")
    
    # Processing summary
    summary = result.get('processing_summary', {})
    if summary.get('chunks_by_type'):
        st.subheader("📈 处理统计")
        for chunk_type, count in summary['chunks_by_type'].items():
            st.text(f"• {chunk_type}: {count} 块")
    
    # Tabs for different views
    tab1, tab2 = st.tabs(["📊 表格数据", "💾 合并JSON"])
    
    with tab1:
        st.subheader("📊 分析出来的表格数据")
        
        # 收集并合并所有验证后的表格数据
        merged_table_data = []
        chunks = result.get('chunks', [])
        extracted_data = result.get('extracted_data', {})
        
        # 收集所有表格数据（按文档顺序）
        all_tables = []
        
        # 首先处理直接在result根级别的items数据
        if result.get('items') and isinstance(result['items'], list):
            items = result['items']
            if items:
                # 创建表格格式的数据
                headers = [
                    "PO号（Order）",
                    "物料号/零件号（Part Number）", 
                    "物料信息（Description）",
                    "需求时间（Delivery Date Time）",
                    "数量（Quantity）",
                    "单价（Unit Price）",
                    "总价（Amount）",
                    "货币（Currency）"
                ]
                
                rows = []
                for item in items:
                    row = [
                        item.get('po_number', ''),
                        item.get('part_number', ''),
                        item.get('description', ''),
                        item.get('delivery_date', ''),
                        item.get('quantity', ''),
                        item.get('unit_price', ''),
                        item.get('amount', ''),
                        item.get('currency', '')
                    ]
                    rows.append(row)
                
                table_with_source = {
                    'headers': headers,
                    'rows': rows,
                    '_source_chunk': {
                        'chunk_index': 0,
                        'page_number': 1,
                        'chunk_type': 'direct_items_data'
                    }
                }
                all_tables.append(table_with_source)
        
        # 从chunks收集所有相关数据，避免遗漏（优先使用验证后的数据，按chunk_index和page_number排序）
        sorted_chunks = sorted(chunks, key=lambda x: (x.get('page_number', 0), x.get('chunk_index', 0)))
        
        for chunk in sorted_chunks:
            # 如果有验证结果且验证通过，使用修正后的数据
            validation = chunk.get('validation', {})
            if validation.get('is_valid', True) and validation.get('corrected_data'):
                structured_data = validation['corrected_data']
            else:
                structured_data = chunk.get('structured_data', {})
            
            # 收集表格数据，保持文档顺序
            if structured_data.get('tables'):
                for table in structured_data['tables']:
                    # 为表格添加源信息，便于追踪
                    table_with_source = table.copy() if isinstance(table, dict) else table
                    if isinstance(table_with_source, dict):
                        table_with_source['_source_chunk'] = {
                            'chunk_index': chunk.get('chunk_index', 0),
                            'page_number': chunk.get('page_number', 0),
                            'chunk_type': chunk.get('chunk_type', 'unknown')
                        }
                    all_tables.append(table_with_source)
            # 处理LLM返回的items数据
            elif structured_data.get('items') and isinstance(structured_data['items'], list):
                # 将items数据转换为表格格式
                items = structured_data['items']
                if items:
                    # 创建表格格式的数据
                    headers = [
                        "PO号（Order）",
                        "物料号/零件号（Part Number）", 
                        "物料信息（Description）",
                        "需求时间（Delivery Date Time）",
                        "数量（Quantity）",
                        "单价（Unit Price）",
                        "总价（Amount）",
                        "货币（Currency）"
                    ]
                    
                    rows = []
                    for item in items:
                        row = [
                            item.get('po_number', ''),
                            item.get('part_number', ''),
                            item.get('description', ''),
                            item.get('delivery_date', ''),
                            item.get('quantity', ''),
                            item.get('unit_price', ''),
                            item.get('amount', ''),
                            item.get('currency', '')
                        ]
                        rows.append(row)
                    
                    table_with_source = {
                        'headers': headers,
                        'rows': rows,
                        '_source_chunk': {
                            'chunk_index': chunk.get('chunk_index', 0),
                            'page_number': chunk.get('page_number', 0),
                            'chunk_type': chunk.get('chunk_type', 'items_data')
                        }
                    }
                    all_tables.append(table_with_source)
            # 如果structured_data直接包含8个标准字段中的任何一个，也添加进来
            elif any(field in structured_data for field in ['供应商名称', '采购单号', '商品名称', '数量', '单价', '金额', '采购日期', '交货日期']):
                # 将整个structured_data作为一个表格行
                table_with_source = structured_data.copy()
                table_with_source['_source_chunk'] = {
                    'chunk_index': chunk.get('chunk_index', 0),
                    'page_number': chunk.get('page_number', 0),
                    'chunk_type': chunk.get('chunk_type', 'unknown')
                }
                all_tables.append(table_with_source)
        
        # 合并表格数据
        if all_tables:
            try:
                import pandas as pd
                
                # 提取文档级别的关键信息用于补全表格
                document_po = None
                document_delivery_date = None
                document_currency = None
                
                # 从extracted_data中提取关键字段
                if extracted_data and isinstance(extracted_data, dict):
                    key_fields = extracted_data.get('key_fields', {})
                    if isinstance(key_fields, dict):
                        document_po = key_fields.get('po_number')
                        document_delivery_date = key_fields.get('delivery_date')
                        document_currency = key_fields.get('currency')
                
                # 尝试将所有表格数据合并为一个DataFrame
                combined_rows = []
                combined_headers = None
                
                for table in all_tables:
                    if isinstance(table, dict):
                        if table.get('data') and isinstance(table['data'], list):
                            # 结构化表格对象
                            combined_rows.extend(table['data'])
                        elif table.get('rows') and isinstance(table['rows'], list):
                            # 标准表格格式，包含headers和rows
                            if table.get('headers') and not combined_headers:
                                combined_headers = table['headers']
                            combined_rows.extend(table['rows'])
                        else:
                            # 直接是字典数据
                            combined_rows.append(table)
                    elif isinstance(table, list):
                        # 直接是行数据列表
                        combined_rows.extend(table)
                
                if combined_rows:
                    # 创建合并后的DataFrame
                    if combined_headers:
                        try:
                            # 检查数据行的列数，确保与表头匹配
                            if combined_rows:
                                # 获取第一行数据的列数
                                first_row_cols = len(combined_rows[0]) if isinstance(combined_rows[0], (list, tuple)) else len(list(combined_rows[0].values())) if isinstance(combined_rows[0], dict) else 0
                                header_cols = len(combined_headers)
                                
                                if first_row_cols != header_cols:
                                    logger.warning(f"Column count mismatch: headers={header_cols}, data={first_row_cols}")
                                    # 调整表头或数据以匹配
                                    if first_row_cols < header_cols:
                                        # 数据列少于表头，截断表头
                                        combined_headers = combined_headers[:first_row_cols]
                                    elif first_row_cols > header_cols:
                                        # 数据列多于表头，添加默认表头
                                        for i in range(header_cols, first_row_cols):
                                            combined_headers.append(f"Column_{i+1}")
                            
                            # 使用调整后的表头创建DataFrame
                            df = pd.DataFrame(combined_rows, columns=combined_headers)
                            
                            # 智能表头映射到8个标准字段
                            def map_header_to_standard(header):
                                """将原始表头映射到8个标准字段之一"""
                                if not isinstance(header, str):
                                    return str(header)
                                
                                header_clean = header.lower().replace(' ', '').replace('_', '').replace('-', '').replace('/', '')
                                
                                # 1. PO号（Order）映射
                                po_keywords = ['po', 'order', 'purchase', 'contract', 'agreement', 'reference', '订单号', '采购单号', '合同号', '订单编号', '采购订单']
                                if any(keyword in header_clean for keyword in po_keywords):
                                    return "PO号（Order）"
                                
                                # 2. 物料号/零件号（Part Number/Description）映射
                                part_keywords = ['part', 'number', 'item', 'code', 'sku', 'model', 'product', '物料号', '零件号', '产品编号', '货品编号', '型号', '代码', '客户物料号']
                                exclude_desc = ['description', 'specification', 'detail', 'info', 'name', '描述', '说明', '规格', '详情']
                                if any(keyword in header_clean for keyword in part_keywords) and not any(keyword in header_clean for keyword in exclude_desc):
                                    return "物料号/零件号（Part Number）"
                                
                                # 3. 物料信息（Description）映射
                                desc_keywords = ['description', 'specification', 'detail', 'info', 'name', 'title', '描述', '说明', '规格', '详情', '名称', '物料信息']
                                if any(keyword in header_clean for keyword in desc_keywords):
                                    return "物料信息（Description）"
                                
                                # 4. 需求时间（Delivery Date Time）映射
                                date_keywords = ['delivery', 'date', 'time', 'due', 'schedule', 'required', 'expected', '需求时间', '交货日期', '到货时间', '交期', '预计时间']
                                if any(keyword in header_clean for keyword in date_keywords):
                                    return "需求时间（Delivery Date Time）"
                                
                                # 5. 数量（Quantity）映射
                                qty_keywords = ['quantity', 'qty', 'count', 'volume', '数量', '订购量', '需求量', '总量']
                                exclude_price = ['price', 'cost', 'value', 'total', 'amount', '价格', '金额', '总价']
                                if any(keyword in header_clean for keyword in qty_keywords) and not any(keyword in header_clean for keyword in exclude_price):
                                    return "数量（Quantity）"
                                
                                # 6. 单价（Unit Price）映射
                                unit_price_keywords = ['price', 'unit', 'cost', 'rate', '单价', '价格', '成本', '费率']
                                exclude_total = ['total', 'sum', 'amount', 'extended', '总价', '金额', '小计', '总计']
                                if any(keyword in header_clean for keyword in unit_price_keywords) and not any(keyword in header_clean for keyword in exclude_total):
                                    return "单价（Unit Price）"
                                
                                # 7. 总价（Amount）映射
                                amount_keywords = ['amount', 'total', 'sum', 'value', 'extended', 'subtotal', '总价', '金额', '小计', '总计', '总值']
                                if any(keyword in header_clean for keyword in amount_keywords):
                                    return "总价（Amount）"
                                
                                # 8. 货币（Currency）映射
                                currency_keywords = ['currency', 'curr', 'money', '货币', '币种', '货币单位']
                                if any(keyword in header_clean for keyword in currency_keywords):
                                    return "货币（Currency）"
                                
                                # 如果无法匹配，根据位置进行智能推断
                                col_index = combined_headers.index(header) if header in combined_headers else -1
                                if col_index == 0:  # 第一列通常是PO号或物料号
                                    return "PO号（Order）"
                                elif col_index == 1:  # 第二列通常是物料号
                                    return "物料号/零件号（Part Number）"
                                elif col_index == 2:  # 第三列通常是描述
                                    return "物料信息（Description）"
                                else:
                                    return f"{header}（未映射）"
                            
                            # 应用智能映射
                            display_columns = [map_header_to_standard(col) for col in combined_headers]
                            
                            # 定义8个标准字段
                            standard_columns = [
                                "PO号（Order）",
                                "物料号/零件号（Part Number）", 
                                "物料信息（Description）",
                                "需求时间（Delivery Date Time）",
                                "数量（Quantity）",
                                "单价（Unit Price）",
                                "总价（Amount）",
                                "货币（Currency）"
                            ]
                            
                            # 创建新的DataFrame，只包含8个标准字段
                            new_df_data = {col: [] for col in standard_columns}
                            
                            # 遍历每一行数据，将原始列映射到标准字段
                            for row_idx, row in enumerate(combined_rows):
                                if isinstance(row, dict):
                                    # 字典格式的行数据
                                    row_values = list(row.values())
                                elif isinstance(row, (list, tuple)):
                                    # 列表格式的行数据
                                    row_values = list(row)
                                else:
                                    continue
                                
                                # 为每个标准字段收集数据
                                for std_col in standard_columns:
                                    collected_values = []
                                    
                                    # 查找所有映射到该标准字段的原始列
                                    for orig_idx, mapped_col in enumerate(display_columns):
                                        if mapped_col == std_col and orig_idx < len(row_values):
                                            value = row_values[orig_idx]
                                            if value and str(value).strip() and str(value).strip() != "待补充":
                                                collected_values.append(str(value).strip())
                                    
                                    # 合并收集到的值
                                    if collected_values:
                                        # 去重并合并
                                        unique_values = list(dict.fromkeys(collected_values))  # 保持顺序去重
                                        final_value = " | ".join(unique_values) if len(unique_values) > 1 else unique_values[0]
                                    else:
                                        final_value = ""
                                    
                                    new_df_data[std_col].append(final_value)
                            
                            # 创建新的DataFrame
                            df = pd.DataFrame(new_df_data)
                            
                        except Exception as e:
                            logger.error(f"Error creating DataFrame with headers: {e}")
                            # 降级处理：不使用表头
                            df = pd.DataFrame(combined_rows)
                    else:
                        df = pd.DataFrame(combined_rows)
                    
                    # 补全表格中缺失的关键字段
                    if not df.empty:
                        # DataFrame已经只包含8个标准字段，无需重新排列
                        # 所有字段都已存在，只需要处理空值填充
                        
                        # 智能补全PO号
                        po_col = "PO号（Order）"
                        if po_col in df.columns:
                            # 检查是否整列为空或待补充
                            if df[po_col].isna().all() or (df[po_col] == "待补充").all():
                                if document_po:
                                    df[po_col] = document_po
                            else:
                                # 填充空值
                                if document_po:
                                    df[po_col] = df[po_col].fillna(document_po)
                                    df[po_col] = df[po_col].replace("待补充", document_po)
                        
                        # 智能补全需求时间
                        date_col = "需求时间（Delivery Date Time）"
                        if date_col in df.columns:
                            # 检查是否整列为空或待补充
                            if df[date_col].isna().all() or (df[date_col] == "待补充").all():
                                if document_delivery_date:
                                    df[date_col] = document_delivery_date
                            else:
                                # 填充空值
                                if document_delivery_date:
                                    df[date_col] = df[date_col].fillna(document_delivery_date)
                                    df[date_col] = df[date_col].replace("待补充", document_delivery_date)
                        
                        # 智能补全货币信息
                        currency_col = "货币（Currency）"
                        if currency_col in df.columns:
                            # 检查是否整列为空或待补充
                            if df[currency_col].isna().all() or (df[currency_col] == "待补充").all():
                                if document_currency:
                                    df[currency_col] = document_currency
                            else:
                                # 填充空值
                                if document_currency:
                                    df[currency_col] = df[currency_col].fillna(document_currency)
                                    df[currency_col] = df[currency_col].replace("待补充", document_currency)
                        
                        # 清理数量和价格列的数据
                        for col in ["数量（Quantity）", "单价（Unit Price）", "总价（Amount）"]:
                            if col in df.columns:
                                # 移除非数字字符，保留数字和小数点
                                df[col] = df[col].astype(str).str.replace(r'[^\d.]', '', regex=True)
                                # 将空字符串替换为0
                                df[col] = df[col].replace('', '0')
                        
                        # 检查物料信息字段，如果全为空则不显示该列
                        desc_col = "物料信息（Description）"
                        if desc_col in df.columns:
                            # 检查是否全为空值或空字符串
                            if df[desc_col].isna().all() or (df[desc_col].astype(str).str.strip() == "").all():
                                df = df.drop(columns=[desc_col])
                                logger.info(f"物料信息列全为空，已隐藏该列")
                        
                        # 标记缺失的关键字段
                        missing_fields = []
                        for col in ["PO号（Order）", "物料号/零件号（Part Number）", "需求时间（Delivery Date Time）"]:
                            if col in df.columns and ((df[col] == "待补充").any() or df[col].isna().any()):
                                missing_fields.append(col)
                        
                        # 记录映射信息
                        mapping_info = {
                            'original_headers': combined_headers,
                            'standard_columns': list(df.columns),
                            'missing_fields': missing_fields,
                            'document_po': document_po,
                            'document_currency': document_currency,
                            'document_delivery_date': document_delivery_date
                        }
                        
                        logger.info(f"表头映射完成: 原始列{len(combined_headers)}个 -> 标准字段{len(df.columns)}个")
                        if missing_fields:
                            logger.warning(f"缺失关键字段: {missing_fields}")
                    
                    # 显示统计信息
                    st.info(f"📊 合并了 {len(all_tables)} 个表格，共 {len(df)} 行数据")
                    
                    # 显示合并后的表格
                    st.dataframe(df, use_container_width=True, height=400)
                    
                    # 提供下载选项
                    csv_data = df.to_csv(index=False, encoding='utf-8-sig')
                    st.download_button(
                        label="📥 下载合并表格 (CSV)",
                        data=csv_data,
                        file_name=f"{result.get('document_info', {}).get('file_name', 'merged_table')}.csv",
                        mime="text/csv",
                        use_container_width=True
                    )
                    
                    # 显示表格摘要统计
                    with st.expander("📈 表格统计信息"):
                        st.write(f"**行数:** {len(df)}")
                        st.write(f"**列数:** {len(df.columns)}")
                        st.write(f"**列名:** {', '.join(df.columns.astype(str))}")
                        
                        # 显示数值列的统计信息
                        numeric_cols = df.select_dtypes(include=['number']).columns
                        if len(numeric_cols) > 0:
                            st.write("**数值列统计:**")
                            st.dataframe(df[numeric_cols].describe())
                else:
                    st.warning("⚠️ 未找到可合并的表格行数据")
                    
            except Exception as e:
                st.error(f"❌ 表格合并失败: {str(e)}")
                logger.error(f"Table merging failed: {e}")
                
                # 降级显示：显示原始表格数据
                st.subheader("原始表格数据")
                for i, table in enumerate(all_tables):
                    with st.expander(f"表格 {i+1}"):
                        st.json(table)
        else:
            st.info("📋 未找到表格数据")
    
    with tab2:
        st.subheader("💾 合并后的JSON数据")
        
        # 创建合并后的JSON数据
        merged_json = {
            "document_info": result.get('document_info', {}),
            "processing_summary": result.get('processing_summary', {}),
            "merged_data": {
                "extracted_fields": {},
                "items": []
            }
        }
        
        # 收集所有extracted_fields和items数据
        all_extracted_fields = {}
        all_items = []
        
        # 直接从result中收集document_fields数据
        if result.get('document_fields'):
            document_fields = result['document_fields']
            for key, value in document_fields.items():
                if value and value != "待补充" and not isinstance(value, dict):
                    all_extracted_fields[key] = value
        
        # 直接从result中收集items数据
        if result.get('items') and isinstance(result['items'], list):
            all_items.extend(result['items'])
        
        # 从chunks中收集数据（兼容旧格式）
        chunks = result.get('chunks', [])
        for chunk in chunks:
            structured_data = chunk.get('structured_data', {})
            
            # 收集extracted_fields
            if structured_data.get('extracted_fields'):
                extracted_fields = structured_data['extracted_fields']
                for key, value in extracted_fields.items():
                    if value and value != "待补充":
                        all_extracted_fields[key] = value
            
            # 收集items
            if structured_data.get('items') and isinstance(structured_data['items'], list):
                all_items.extend(structured_data['items'])
        
        # 从extracted_data中收集数据（兼容旧格式）
        extracted_data = result.get('extracted_data', {})
        if extracted_data.get('key_fields'):
            key_fields = extracted_data['key_fields']
            for key, value in key_fields.items():
                if value and value != "待补充":
                    all_extracted_fields[key] = value
        
        # 根据extracted_fields补充items中缺失的数据
        for item in all_items:
            # 补充PO号
            if not item.get('po_number') or item.get('po_number') == "待补充":
                item['po_number'] = all_extracted_fields.get('po_number', '待补充')
            
            # 补充需求时间
            if not item.get('delivery_date') or item.get('delivery_date') == "待补充":
                item['delivery_date'] = all_extracted_fields.get('delivery_date', '待补充')
            
            # 补充货币
            if not item.get('currency') or item.get('currency') == "待补充":
                item['currency'] = all_extracted_fields.get('currency', '待补充')
        
        merged_json["merged_data"]["extracted_fields"] = all_extracted_fields
        merged_json["merged_data"]["items"] = all_items
        
        # 准备下载的JSON字符串
        merged_json_str = json.dumps(merged_json, ensure_ascii=False, indent=2)
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.download_button(
                label="📥 下载合并后的 JSON",
                data=merged_json_str,
                file_name=f"{doc_info.get('file_name', 'document')}_merged.json",
                mime="application/json",
                use_container_width=True
            )
        
        with col2:
            # 原始完整结果下载
            original_json_str = json.dumps(result, ensure_ascii=False, indent=2)
            st.download_button(
                label="📥 下载完整原始 JSON",
                data=original_json_str,
                file_name=f"{doc_info.get('file_name', 'document')}_full.json",
                mime="application/json",
                use_container_width=True
            )
        
        # 显示合并后的数据统计
        st.subheader("📊 合并数据统计")
        col1, col2, col3 = st.columns(3)
        
        with col1:
            st.metric("提取字段数", len(all_extracted_fields))
        
        with col2:
            st.metric("Items数量", len(all_items))
        
        with col3:
            total_amount = sum(float(item.get('amount', 0)) for item in all_items if item.get('amount'))
            st.metric("总金额", f"{total_amount:,.2f}")
        
        # 显示合并后JSON预览
        with st.expander("🔍 合并后 JSON 预览"):
            st.code(merged_json_str, language="json")
        
        # 显示原始JSON预览
        with st.expander("🔍 完整原始 JSON 预览"):
            st.code(original_json_str, language="json")


if __name__ == "__main__":
    main()