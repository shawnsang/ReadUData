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
    st.title("📄 ReadUData - 文档内容抽取工具")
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
        
        # File type info
        st.subheader("📋 支持的文件类型")
        for file_type in Config.SUPPORTED_FILE_TYPES:
            st.text(f"• {file_type}")
        
        st.subheader("📊 处理限制")
        st.text(f"• 最大文件大小: {Config.MAX_FILE_SIZE_MB}MB")
        st.text(f"• 每块最大 Token: {Config.MAX_TOKENS_PER_CHUNK}")
    
    # Main content area
    col1, col2 = st.columns([1, 1])
    
    with col1:
        st.subheader("📤 上传文档")
        
        uploaded_file = st.file_uploader(
            "选择要处理的文档",
            type=[ft.lstrip('.') for ft in Config.SUPPORTED_FILE_TYPES],
            help=f"支持的文件类型: {', '.join(Config.SUPPORTED_FILE_TYPES)}"
        )
        
        if uploaded_file is not None:
            # Display file info
            file_size_mb = len(uploaded_file.getvalue()) / (1024 * 1024)
            st.info(f"📁 文件名: {uploaded_file.name}")
            st.info(f"📏 文件大小: {file_size_mb:.2f} MB")
            
            if file_size_mb > Config.MAX_FILE_SIZE_MB:
                st.error(f"❌ 文件过大！最大支持 {Config.MAX_FILE_SIZE_MB}MB")
                return
            
            # Process button
            if st.button("🚀 开始处理", type="primary", use_container_width=True):
                process_document(uploaded_file, selected_model, enable_validation, col2)
    
    with col2:
        st.subheader("📋 处理结果")
        if 'processing_result' not in st.session_state:
            st.info("👆 请上传文档并点击处理按钮")
        else:
            display_results(st.session_state.processing_result)


def process_document(uploaded_file, model_name: str, enable_validation: bool, result_column):
    """Process uploaded document."""
    with result_column:
        with st.spinner("🔄 正在处理文档..."):
            try:
                # Save uploaded file to temporary location
                with tempfile.NamedTemporaryFile(delete=False, suffix=Path(uploaded_file.name).suffix) as tmp_file:
                    tmp_file.write(uploaded_file.getvalue())
                    tmp_file_path = Path(tmp_file.name)
                
                logger.info(f"Processing uploaded file: {uploaded_file.name}")
                
                # Create processor and process document
                processor = DocumentProcessorFactory.create_processor(tmp_file_path, model_name)
                result = processor.process_document(tmp_file_path, enable_validation)
                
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
    tab1, tab2, tab3 = st.tabs(["🎯 结构化数据", "📝 详细结果", "💾 下载 JSON"])
    
    with tab1:
        st.subheader("提取的结构化数据")
        extracted_data = result.get('extracted_data', {})
        
        if extracted_data.get('tables'):
            st.subheader("📊 表格数据")
            for i, table in enumerate(extracted_data['tables']):
                with st.expander(f"表格 {i+1}"):
                    st.json(table)
        
        if extracted_data.get('orders'):
            st.subheader("📋 订单数据")
            for i, order in enumerate(extracted_data['orders']):
                with st.expander(f"订单 {i+1}"):
                    st.json(order)
        
        if extracted_data.get('key_fields'):
            st.subheader("🔑 关键字段")
            st.json(extracted_data['key_fields'])
        
        if extracted_data.get('text_content'):
            st.subheader("📝 文本内容")
            for i, text in enumerate(extracted_data['text_content']):
                with st.expander(f"文本块 {i+1}"):
                    st.text(text)
    
    with tab2:
        st.subheader("详细处理结果")
        
        # Show chunks with validation info
        chunks = result.get('chunks', [])
        for i, chunk in enumerate(chunks):
            with st.expander(f"块 {i+1} - {chunk.get('chunk_type', 'unknown')} (页 {chunk.get('page_number', 'N/A')})"):
                
                # Validation status
                validation = chunk.get('validation')
                if validation:
                    if validation.get('is_valid', True):
                        st.success(f"✅ 验证通过 (置信度: {validation.get('confidence_score', 0):.2f})")
                    else:
                        st.warning(f"⚠️ 验证失败 (置信度: {validation.get('confidence_score', 0):.2f})")
                        if validation.get('issues'):
                            st.error(f"问题: {', '.join(validation['issues'])}")
                
                # Show structured data
                st.json(chunk.get('structured_data', {}))
    
    with tab3:
        st.subheader("下载处理结果")
        
        # Prepare JSON for download
        json_str = json.dumps(result, ensure_ascii=False, indent=2)
        
        st.download_button(
            label="📥 下载完整 JSON 结果",
            data=json_str,
            file_name=f"{doc_info.get('file_name', 'document')}_extracted.json",
            mime="application/json",
            use_container_width=True
        )
        
        # Show JSON preview
        with st.expander("🔍 JSON 预览"):
            st.code(json_str, language="json")


if __name__ == "__main__":
    main()