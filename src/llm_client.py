"""LLM client for interacting with Qwen API."""

import json
from typing import Dict, Any, Optional, List
from openai import OpenAI
from src.config import Config
from src.logger import get_logger

logger = get_logger(__name__)


class QwenClient:
    """Client for interacting with Qwen API."""
    
    def __init__(self, model_name: str = Config.DEFAULT_MODEL):
        """Initialize Qwen client."""
        self.model_name = model_name
        self.config = Config.get_model_config(model_name)
        
        if not Config.QWEN_API_KEY:
            raise ValueError("QWEN_API_KEY environment variable is required")
            
        self.client = OpenAI(
            api_key=self.config["api_key"],
            base_url=self.config["base_url"]
        )
        
        logger.info(f"Initialized Qwen client with model: {model_name}")
    
    def extract_structured_data(self, content: str, content_type: str = "general") -> Dict[str, Any]:
        """Extract structured data from content using LLM."""
        try:
            prompt = self._build_extraction_prompt(content, content_type)
            
            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个专业的文档内容结构化专家，擅长从非结构化文本中提取关键信息并转换为JSON格式。"
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=self.config["temperature"],
                max_tokens=self.config["max_tokens"]
            )
            
            result_text = response.choices[0].message.content.strip()
            logger.info(f"LLM response received, length: {len(result_text)}")
            
            # Try to parse JSON from response
            try:
                # Extract JSON from response if it's wrapped in markdown
                if "```json" in result_text:
                    json_start = result_text.find("```json") + 7
                    json_end = result_text.find("```", json_start)
                    result_text = result_text[json_start:json_end].strip()
                elif "```" in result_text:
                    json_start = result_text.find("```") + 3
                    json_end = result_text.rfind("```")
                    result_text = result_text[json_start:json_end].strip()
                
                structured_data = json.loads(result_text)
                logger.info("Successfully parsed structured data from LLM response")
                return structured_data
                
            except json.JSONDecodeError as e:
                logger.warning(f"Failed to parse JSON from LLM response: {e}")
                return {
                    "raw_content": content,
                    "extracted_text": result_text,
                    "error": "Failed to parse structured JSON",
                    "content_type": content_type
                }
                
        except Exception as e:
            logger.error(f"Error in LLM extraction: {e}")
            return {
                "raw_content": content,
                "error": str(e),
                "content_type": content_type
            }
    
    def _build_extraction_prompt(self, content: str, content_type: str) -> str:
        """Build extraction prompt based on content type."""
        base_prompt = f"""
请从以下{content_type}内容中提取结构化信息，并以JSON格式返回。

要求：
1. 识别并提取所有重要的数字信息（金额、日期、时间、百分比、货币等）
2. 提取表格数据并保持完整性
3. 识别关键字段和它们之间的关系
4. 确保数字精度，特别是金额和百分比
5. 返回标准的JSON格式

内容：
{content}

请返回JSON格式的结构化数据：
"""
        
        if content_type == "table":
            base_prompt += """
{
  "type": "table",
  "headers": ["列名1", "列名2", ...],
  "rows": [
    ["值1", "值2", ...],
    ...
  ],
  "summary": "表格内容摘要"
}
"""
        elif content_type == "order":
            base_prompt += """
{
  "type": "order",
  "order_info": {
    "order_number": "订单号",
    "date": "日期",
    "customer": "客户信息",
    "items": [
      {
        "name": "商品名称",
        "quantity": "数量",
        "price": "单价",
        "total": "小计"
      }
    ],
    "total_amount": "总金额",
    "currency": "货币单位"
  }
}
"""
        else:
            base_prompt += """
{
  "type": "general",
  "extracted_data": {
    "key_fields": {},
    "numbers": [],
    "dates": [],
    "amounts": [],
    "tables": [],
    "text_content": "主要文本内容"
  }
}
"""
        
        return base_prompt
    
    def validate_extraction(self, original_content: str, extracted_data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate extracted data against original content."""
        try:
            validation_prompt = f"""
请验证以下提取的结构化数据是否与原始内容一致，特别关注数字、金额、日期等关键信息的准确性。

原始内容：
{original_content}

提取的数据：
{json.dumps(extracted_data, ensure_ascii=False, indent=2)}

请返回验证结果的JSON格式：
{{
  "is_valid": true/false,
  "confidence_score": 0.0-1.0,
  "issues": ["问题描述"],
  "corrected_data": {{}} // 如果有错误，提供修正后的数据
}}
"""
            
            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个数据验证专家，擅长检查提取数据的准确性。"
                    },
                    {
                        "role": "user",
                        "content": validation_prompt
                    }
                ],
                temperature=0.1,
                max_tokens=1000
            )
            
            result_text = response.choices[0].message.content.strip()
            
            # Parse validation result
            if "```json" in result_text:
                json_start = result_text.find("```json") + 7
                json_end = result_text.find("```", json_start)
                result_text = result_text[json_start:json_end].strip()
            
            validation_result = json.loads(result_text)
            logger.info(f"Validation completed with confidence: {validation_result.get('confidence_score', 0)}")
            
            return validation_result
            
        except Exception as e:
            logger.error(f"Error in validation: {e}")
            return {
                "is_valid": False,
                "confidence_score": 0.0,
                "issues": [f"Validation error: {str(e)}"],
                "corrected_data": extracted_data
            }