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
    
    def extract_structured_data(self, content: str, chunk_type: str = None, extraction_type: str = 'chunked') -> Dict[str, Any]:
        """Extract structured data from content using LLM."""
        try:
            # Build extraction prompt based on extraction type
            prompt = self._build_extraction_prompt(content, chunk_type or "general")
            
            # Debug: Print prompt for debugging
            logger.debug(f"LLM Prompt for chunk_type '{chunk_type}':")
            logger.debug(f"Prompt:  {prompt}")
            
            response = self.client.chat.completions.create(
                model=self.config["model"],
                messages=[
                    {
                        "role": "system",
                        "content": "你是一个专业的文档内容结构化专家，擅长从非结构化的采购订单文本中提取关键信息并转换为JSON格式。"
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
            
            # Debug: Print LLM response for debugging
            logger.debug(f"LLM Response for chunk_type '{chunk_type}':")
            logger.debug(f"Response: {result_text}")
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
                logger.warning(f"Problematic JSON text (first 1000 chars): {result_text[:1000]}")
                logger.warning(f"Full response length: {len(result_text)}")
                
                # Try to find and log the specific problematic area
                error_pos = getattr(e, 'pos', None)
                if error_pos and error_pos < len(result_text):
                    start = max(0, error_pos - 50)
                    end = min(len(result_text), error_pos + 50)
                    logger.warning(f"Error context: ...{result_text[start:end]}...")
                
                return {
                    "raw_content": content,
                    "extracted_text": result_text,
                    "error": f"Failed to parse structured JSON: {e}",
                    "chunk_type": chunk_type,
                    "json_error_position": error_pos
                }
                
        except Exception as e:
            logger.error(f"Error in LLM extraction: {e}")
            return {
                "raw_content": content,
                "error": str(e),
                "chunk_type": chunk_type
            }
    
    def _build_extraction_prompt(self, content: str, content_type: str = "general") -> str:
        """Build unified extraction prompt for all content types."""
        base_prompt = f"""
请从以下内容块中提取结构化信息，并以JSON格式返回。无论内容是文本、表格还是混合形式，都需要进行统一的8个核心字段提取。

**重点关注以下8个核心字段（用户最关心的信息）：**
1. PO号（Order）- 订单号，根据中英文订单，名称会略有不同，会在文本中出现，也会在表格中出现。会定义为采购单号，订单号，order number
2. 物料号/零件号（Part Number）- 客户的物料号或零件号，根据中英文订单，名称会略有不同，主要在表格中出现, 会定义为物料号，物料编号，货品编号， ITEM DESC.
3. 物料信息（Description）- 物料的详细描述，会在表格中出现，也可能没有这个字段描述。会定义为说明，或者描述
4. 需求时间（Delivery Date Time）- 客户需求的时间，会在文本中出现，也会在表格中出现，会定义为 到货日期，due date， 或者需求时间
5. 数量（Quantity）- 单项物品的数量，会在表格中出现
6. 单价（Unit Price）- 单项物品的单价，会在表格中出现，根据中英文订单，名称会略有不同，会定义为单价，价格，单价，单位成本
7. 总价（Amount）- 单项物品的总价，会在表格中出现。根据中英文订单，名称会略有不同，会定义为金额，总价，扩展价格。需要后续验证，数量*单价 = 总价
8. 货币（Currency）- 订单的货币种类，会在文本中出现，存在多种形式的描述，如：文本直接描述 CURRENCY:RMB，Currency CNY，或者在金额前，有货币符号 如： ￥1000.00

**货币识别规则：**
- 文本直接描述：CURRENCY:RMB、Currency CNY、CURR:USD、货币:人民币等明确标识
- 货币符号：￥、$、€、£、¥、₹、₩等符号，特别是在金额前的符号如￥1000.00
- 货币代码：RMB、CNY、USD、EUR、GBP、JPY、KRW、INR等标准代码
- 中文描述：人民币、美元、欧元、英镑、日元、韩元等文字描述
- 混合形式：Currency:RMB、货币单位:USD、币种:人民币等组合描述
- 优先级：明确文本标识 > 货币符号 > 代码 > 中文描述 > 混合形式

**统一提取要求（避免重复提取）：**
1. **内容块类型识别**：
   - 纯文本块：只提取文档级别的全局信息（PO号、交货日期、货币等）
   - 纯表格块：提取物料清单，使用全局信息补全缺失字段
   - 混合块：分别处理文本和表格部分，避免重复计数

2. **去重策略**：
   - 物料项目唯一性：使用物料号+数量+单价作为唯一标识
   - 避免重复计数：同一物料在文本描述和表格中都出现时，只在表格中提取
   - 数据一致性：确保同一物料的信息在不同位置保持一致

3. **智能字段补全策略**：
   - 如果表格中缺少PO号，从内容块其他位置提取并补充到每行数据
   - 如果表格中缺少需求时间，从内容块中找到统一的交货要求并应用
   - 如果表格中缺少货币信息，从内容块中识别货币类型并统一应用
   - 标记补全来源：区分原始数据和补全数据

4. **数据完整性和精度**：
   - 优先识别和准确提取上述8个核心字段
   - 数字精度：保持价格和金额的原始精度（保留小数点后4位）
   - 日期标准化：统一为YYYY-MM-DD格式
   - 货币标准化：人民币→RMB，美元→USD，欧元→EUR

5. **分块处理特殊要求**：
   - 不要推测或创造不存在的数据
   - 如果信息不完整，标记为待补全而不是猜测
   - 保持与其他分块的数据一致性

内容块：
{content}

请返回统一的JSON格式结构化数据：
"""
        
        # 统一的JSON输出格式，适用于所有内容类型
        base_prompt += """
{
  "type": "unified_extraction",
  "extracted_fields": {
    "po_number": "从内容块中提取的PO号/采购单号",
    "delivery_date": "从内容块中提取的需求时间/交货日期", 
    "currency": "从内容块中识别的货币类型",
    "supplier_info": "供应商相关信息",
    "customer_info": "客户相关信息"
  },
  "items": [
    {
      "po_number": "PO号",
      "part_number": "物料号/零件号", 
      "description": "物料信息描述",
      "delivery_date": "需求时间",
      "quantity": "数量",
      "unit_price": "单价",
      "amount": "总价",
      "currency": "货币",
      "data_source": "original/补全来源说明",
      "completeness_score": "数据完整性评分(0-1)",
      "unique_key": "物料号_数量_单价的组合键用于去重"
    }
  ],
  "extraction_metadata": {
    "content_type": "text/table/mixed",
    "has_duplicates": "是否检测到重复数据",
    "missing_fields": ["缺失的核心字段列表"],
    "data_quality_score": "整体数据质量评分(0-1)",
    "consistency_check": {
      "po_number_consistent": "PO号是否一致",
      "currency_consistent": "货币是否一致",
      "date_format_consistent": "日期格式是否一致"
    }
  }
}

**统一字段映射和识别规则：**

1. **PO号（Order）识别规则**：
   - 英文关键词：PO、Order、Purchase、Contract、Agreement、Reference
   - 中文关键词：订单号、采购单号、合同号、PO号、订单编号、采购订单
   - 模糊匹配：包含"订单"、"采购"、"PO"、"Order"的任意组合

2. **物料号/零件号（Part Number/Description）识别规则**：
   - 英文关键词：Part、Number、Item、Code、SKU、Model、Product
   - 中文关键词：物料号、零件号、产品编号、货品编号、型号、代码、客户物料号
   - 排除描述类：不包含Description、Specification、Detail等纯描述词

3. **物料信息（Description）识别规则**：
   - 英文关键词：Description、Specification、Detail、Info、Name、Title
   - 中文关键词：描述、说明、规格、详情、名称、物料信息
   - 组合匹配：Part Description、Product Info、Item Detail等

4. **需求时间（Delivery Date Time）识别规则**：
   - 英文关键词：Delivery、Date、Time、Due、Schedule、Required、Expected
   - 中文关键词：需求时间、交货日期、到货时间、交期、预计时间
   - 日期格式：包含日期格式的列（YYYY-MM-DD、MM/DD/YYYY等）

5. **数量（Quantity）识别规则**：
   - 英文关键词：Quantity、Qty、Count、Amount（非金额）、Volume
   - 中文关键词：数量、订购量、需求量、总量
   - 排除金额：不包含Price、Cost、Value、Total等价格词

6. **单价（Unit Price）识别规则**：
   - 英文关键词：Price、Unit、Cost、Rate（单位相关）
   - 中文关键词：单价、价格、成本、费率
   - 排除总价：不包含Total、Sum、Amount等总计词

7. **总价（Amount）识别规则**：
   - 英文关键词：Amount、Total、Sum、Value、Extended、Subtotal
   - 中文关键词：总价、金额、小计、总计、总值
   - 计算相关：Extended Price、Line Total等

8. **货币（Currency）识别规则**：
   - 英文关键词：Currency、Curr、Money、Unit（货币单位）
   - 中文关键词：货币、币种、货币单位
   - 符号识别：￥、$、€、£、¥、₹、₩等货币符号

**数据处理和补全策略：**
1. **表格数据标准化**：
   - 表头标准化：将识别的表头统一转换为8个标准字段名称
   - 数据格式统一：日期→YYYY-MM-DD，数量去单位，价格去符号，货币标准化
   - 字段顺序固定：按照8个核心字段的标准顺序排列

2. **智能字段补全**：
   - PO号补全：如果表格中没有PO号列，从文本段落中提取并应用到每行
   - 需求时间补全：如果表格中没有交货日期，从文本中找到统一需求时间并应用
   - 货币信息补全：从整个内容块中识别货币类型，统一应用到价格相关字段
   - 物料信息补全：如果只有物料号没有描述，尝试从其他位置找到对应描述

3. **数据完整性保证**：
   - 每个items项目必须包含8个核心字段，缺失字段用空字符串
   - 表格每行数据必须包含8个字段，保持数据结构一致性
   - 记录原始表头到标准字段的映射关系，便于后续验证和调试

4. **货币信息提取增强**：
   - 从表格标题、表头、单元格内容、文本段落等任意位置识别货币信息
   - 识别模式：CURRENCY:RMB、Currency CNY、CURR:USD、货币:人民币、币种:美元、￥、$、€、£、¥、₹、₩等
   - 优先级：明确标识 > 货币符号 > 金额格式推断 > 混合形式描述
   - 统一转换：￥/人民币→RMB，$→USD，€→EUR，£→GBP，¥→JPY，₹→INR，₩→KRW
"""
        
        return base_prompt
    
    def _build_unified_extraction_prompt(self, content: str) -> str:
        """构建统一提取的提示词，用于处理完整文档。"""
        prompt = f"""请从以下完整文档中提取结构化数据。这是一个完整的文档，包含多个分块，请统一分析并提取信息。

## 核心提取字段（8个标准字段）：
1. **采购单号** (purchase_order_number): 采购订单的唯一标识号码
2. **供应商名称** (supplier_name): 提供商品或服务的公司名称
3. **采购日期** (purchase_date): 采购订单的创建或签署日期
4. **总金额** (total_amount): 订单的总价值，包含税费
5. **货币类型** (currency): 金额使用的货币单位（如CNY、USD等）
6. **联系人** (contact_person): 负责此订单的联系人姓名
7. **交货日期** (delivery_date): 预期的货物交付日期
8. **付款条件** (payment_terms): 付款方式和条件说明

## 统一提取要求：
- **全局一致性**: 确保从整个文档中提取的信息保持一致，避免分块间的冲突
- **完整性优先**: 优先提取完整、准确的信息，而非部分信息
- **去重处理**: 如果多个分块包含相同信息，选择最完整、最准确的版本
- **关联分析**: 分析不同分块间的关联关系，确保提取的项目信息完整
- **表格优先**: 如果存在表格数据，优先从表格中提取结构化信息

## JSON输出格式：
```json
{{
  "type": "unified_extraction",
  "extracted_fields": {{
    "purchase_order_number": "订单号",
    "currency": "货币代码",
    "delivery_date": "YYYY-MM-DD",
  }},
  "items": [
    {{
      "product_code": "产品编码",
      "product_name": "产品名称",
      "specification": "规格说明",
      "quantity": "数量",
      "unit": "单位",
      "unit_price": "单价",
      "total_price": "总价",
      "description": "详细描述",
      "data_source": "table/text",
      "completeness_score": 0.95,
      "unique_key": "产品唯一标识"
    }}
  ],
  "tables": [
    {{
      "table_type": "product_list",
      "headers": ["列标题1", "列标题2"],
      "rows": [["数据1", "数据2"]],
      "page_number": 1
    }}
  ],
  "text_segments": [
    {{
      "segment_type": "header/footer/note",
      "content": "文本内容",
      "page_number": 1
    }}
  ],
  "extraction_metadata": {{
    "content_type": "purchase_order",
    "has_duplicates": false,
    "missing_fields": [],
    "data_quality_score": 0.95,
    "consistency_check": {{
      "field_consistency": true,
      "amount_consistency": true,
      "date_format_consistency": true
    }}
  }}
}}
```

## 待处理文档内容：
{content}

请严格按照上述JSON格式返回提取结果，确保数据的完整性和一致性。"""
        
        return prompt
    
    def validate_extraction(self, original_content: str, extracted_data: Dict[str, Any]) -> Dict[str, Any]:
        """Validate extracted data against original content."""
        try:
            # 限制原始内容长度以适应验证Token限制
            max_content_tokens = Config.MAX_TOKENS_PER_VALIDATION_CHUNK - 500  # 预留500 tokens给提示词和JSON
            truncated_content = self._truncate_content_by_tokens(original_content, max_content_tokens)
            
            validation_prompt = f"""
请验证以下提取的结构化数据是否与原始内容一致，特别关注数字、金额、日期等关键信息的准确性。

原始内容：
{truncated_content}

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
                max_tokens=Config.MAX_TOKENS_PER_VALIDATION_CHUNK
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
    
    def _truncate_content_by_tokens(self, content: str, max_tokens: int) -> str:
        """Truncate content to fit within token limit."""
        try:
            import tiktoken
            
            # 使用GPT-3.5的编码器作为近似估算
            encoding = tiktoken.get_encoding("cl100k_base")
            tokens = encoding.encode(content)
            
            if len(tokens) <= max_tokens:
                return content
            
            # 截断到指定token数量
            truncated_tokens = tokens[:max_tokens]
            truncated_content = encoding.decode(truncated_tokens)
            
            logger.warning(f"Content truncated from {len(tokens)} to {max_tokens} tokens for validation")
            return truncated_content + "\n\n[内容已截断...]"
            
        except ImportError:
            # 如果没有tiktoken，使用字符数近似估算 (1 token ≈ 4 characters for Chinese)
            max_chars = max_tokens * 4
            if len(content) <= max_chars:
                return content
            
            logger.warning(f"Content truncated from {len(content)} to {max_chars} characters for validation (tiktoken not available)")
            return content[:max_chars] + "\n\n[内容已截断...]"
        
        except Exception as e:
            logger.error(f"Error truncating content: {e}")
            # 如果截断失败，返回原内容的前半部分
            return content[:len(content)//2] + "\n\n[内容截断出错...]"