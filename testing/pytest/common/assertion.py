# -*- coding: utf-8 -*-
# @Time: 2025/7/17 10:56
# @Author: 张立新
# @Description: 公共断言方法（适配字典格式响应）
import json
import allure
from typing import Any, Dict, List, Union, Optional
from jsonpath import jsonpath
from common.logger import get_logger

logger = get_logger(__name__)


class ResponseAssertion:
    """响应断言类 - 适配字典格式响应"""
    
    def __init__(self, response: Dict):
        """
        初始化断言类
        
        Args:
            response: 响应字典，格式为 {'status_code': int, 'headers': dict, 'json': dict, 'text': str}
        """
        self.response = response
        self.status_code = response.get('status_code', 0)
        self.json_data = response.get('json')
        self.text_data = response.get('text', '')
        self.headers = response.get('headers', {})
        # 兼容旧代码：如果有response对象属性（用于响应时间）
        self._response_obj = response.get('_response_obj')
    
    @allure.step("断言状态码: {expected_code}")
    def assert_status_code(self, expected_code: int, message: str = None) -> 'ResponseAssertion':
        """
        断言响应状态码
        
        Args:
            expected_code: 期望的状态码
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        message = message or f"期望状态码 {expected_code}，实际状态码 {self.status_code}"
        
        try:
            assert self.status_code == expected_code, message
            allure.attach(f"✅ 状态码断言成功: {self.status_code}", name="状态码断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"状态码断言成功: 期望 {expected_code}，实际 {self.status_code}")
        except AssertionError as e:
            allure.attach(f"❌ 状态码断言失败: {str(e)}", name="状态码断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"状态码断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言响应包含文本: {text}")
    def assert_text_contains(self, text: str, message: str = None) -> 'ResponseAssertion':
        """
        断言响应文本包含指定内容
        
        Args:
            text: 期望包含的文本
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        message = message or f"响应文本不包含: {text}"
        
        try:
            assert text in self.text_data, message
            allure.attach(f"✅ 文本包含断言成功: 找到 '{text}'", name="文本包含断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"文本包含断言成功: 找到 '{text}'")
        except AssertionError as e:
            allure.attach(f"❌ 文本包含断言失败: {str(e)}", name="文本包含断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"文本包含断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言JSON字段值: {json_path} = {expected_value}")
    def assert_json_value(self, json_path: str, expected_value: Any, message: str = None) -> 'ResponseAssertion':
        """
        断言JSON响应中指定路径的值
        
        Args:
            json_path: JSON路径表达式 (如: data.name 或 $.data.name)
            expected_value: 期望的值
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        if self.json_data is None:
            raise AssertionError("响应不是有效的JSON格式")
        
        # 确保 json_path 以 $ 开头
        if not json_path.startswith('$'):
            json_path = '$.' + json_path.lstrip('.')
        
        actual_values = jsonpath(self.json_data, json_path)
        message = message or f"JSON路径 {json_path} 的值不匹配，期望: {expected_value}，实际: {actual_values}"
        
        try:
            assert actual_values and actual_values[0] == expected_value, message
            allure.attach(f"✅ JSON值断言成功: {json_path} = {expected_value}", name="JSON值断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"JSON值断言成功: {json_path} = {expected_value}")
        except AssertionError as e:
            allure.attach(f"❌ JSON值断言失败: {str(e)}", name="JSON值断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"JSON值断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言JSON字段存在: {json_path}")
    def assert_json_key_exists(self, json_path: str, message: str = None) -> 'ResponseAssertion':
        """
        断言JSON响应中指定路径的字段存在
        
        Args:
            json_path: JSON路径表达式
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        if self.json_data is None:
            raise AssertionError("响应不是有效的JSON格式")
        
        # 确保 json_path 以 $ 开头
        if not json_path.startswith('$'):
            json_path = '$.' + json_path.lstrip('.')
        
        actual_values = jsonpath(self.json_data, json_path)
        message = message or f"JSON路径 {json_path} 对应的字段不存在"
        
        try:
            assert actual_values is not False, message
            allure.attach(f"✅ JSON字段存在断言成功: {json_path}", name="JSON字段存在断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"JSON字段存在断言成功: {json_path}")
        except AssertionError as e:
            allure.attach(f"❌ JSON字段存在断言失败: {str(e)}", name="JSON字段存在断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"JSON字段存在断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言JSON数组长度: {json_path} 长度为 {expected_length}")
    def assert_json_array_length(self, json_path: str, expected_length: int, message: str = None) -> 'ResponseAssertion':
        """
        断言JSON数组的长度
        
        Args:
            json_path: JSON路径表达式
            expected_length: 期望的数组长度
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        if self.json_data is None:
            raise AssertionError("响应不是有效的JSON格式")
        
        # 确保 json_path 以 $ 开头
        if not json_path.startswith('$'):
            json_path = '$.' + json_path.lstrip('.')
        
        actual_values = jsonpath(self.json_data, json_path)
        message = message or f"JSON数组 {json_path} 长度不匹配，期望: {expected_length}"
        
        try:
            assert actual_values is not False, f"JSON路径 {json_path} 不存在"
            actual_length = len(actual_values[0]) if isinstance(actual_values[0], list) else len(actual_values)
            assert actual_length == expected_length, f"{message}，实际: {actual_length}"
            allure.attach(f"✅ JSON数组长度断言成功: {json_path} 长度为 {expected_length}", name="JSON数组长度断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"JSON数组长度断言成功: {json_path} 长度为 {expected_length}")
        except AssertionError as e:
            allure.attach(f"❌ JSON数组长度断言失败: {str(e)}", name="JSON数组长度断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"JSON数组长度断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言JSON字段不为空: {json_path}")
    def assert_json_not_empty(self, json_path: str, message: str = None) -> 'ResponseAssertion':
        """
        断言JSON字段不为空（支持数组、对象、字符串等类型）
        
        Args:
            json_path: JSON路径表达式
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        if self.json_data is None:
            raise AssertionError("响应不是有效的JSON格式")
        
        # 确保 json_path 以 $ 开头
        if not json_path.startswith('$'):
            json_path = '$.' + json_path.lstrip('.')
        
        actual_values = jsonpath(self.json_data, json_path)
        message = message or f"JSON字段 {json_path} 为空或不存在"
        
        try:
            assert actual_values is not False, f"JSON路径 {json_path} 不存在"
            # 获取值
            value = actual_values[0] if len(actual_values) == 1 else actual_values
            
            # 根据类型检查是否为空
            is_empty = False
            if value is None:
                is_empty = True
            elif isinstance(value, list):
                is_empty = len(value) == 0
            elif isinstance(value, dict):
                is_empty = len(value) == 0
            elif isinstance(value, str):
                is_empty = len(value.strip()) == 0
            elif isinstance(value, bool):
                is_empty = value is False
            elif isinstance(value, (int, float)):
                is_empty = value == 0
            else:
                # 其他类型，认为不为空
                is_empty = False
            
            assert not is_empty, message
            
            # 生成成功信息
            if isinstance(value, list):
                success_msg = f"✅ JSON字段不为空断言成功: {json_path} 是数组，有 {len(value)} 个元素"
            elif isinstance(value, dict):
                success_msg = f"✅ JSON字段不为空断言成功: {json_path} 是对象，有 {len(value)} 个键"
            else:
                success_msg = f"✅ JSON字段不为空断言成功: {json_path} = {value}"
            
            allure.attach(success_msg, name="JSON字段不为空断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(success_msg)
        except AssertionError as e:
            allure.attach(f"❌ JSON字段不为空断言失败: {str(e)}", name="JSON字段不为空断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"JSON字段不为空断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言响应头: {header_name} = {expected_value}")
    def assert_header_value(self, header_name: str, expected_value: str, message: str = None) -> 'ResponseAssertion':
        """
        断言响应头的值
        
        Args:
            header_name: 响应头名称
            expected_value: 期望的值
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        actual_value = self.headers.get(header_name)
        message = message or f"响应头 {header_name} 值不匹配，期望: {expected_value}，实际: {actual_value}"
        
        try:
            assert actual_value == expected_value, message
            allure.attach(f"✅ 响应头断言成功: {header_name} = {expected_value}", name="响应头断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"响应头断言成功: {header_name} = {expected_value}")
        except AssertionError as e:
            allure.attach(f"❌ 响应头断言失败: {str(e)}", name="响应头断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"响应头断言失败: {str(e)}")
            raise
        
        return self
    
    @allure.step("断言响应时间小于: {max_time}ms")
    def assert_response_time(self, max_time: float, message: str = None) -> 'ResponseAssertion':
        """
        断言响应时间
        
        Args:
            max_time: 最大响应时间(毫秒)
            message: 自定义错误信息
            
        Returns:
            ResponseAssertion: 返回自身，支持链式调用
        """
        if self._response_obj and hasattr(self._response_obj, 'elapsed'):
            response_time = self._response_obj.elapsed.total_seconds() * 1000
        else:
            # 如果没有response对象，无法获取响应时间
            logger.warning("无法获取响应时间，响应字典中没有_response_obj属性")
            return self
        
        message = message or f"响应时间超过限制，期望小于: {max_time}ms，实际: {response_time:.2f}ms"
        
        try:
            assert response_time <= max_time, message
            allure.attach(f"✅ 响应时间断言成功: {response_time:.2f}ms <= {max_time}ms", name="响应时间断言", attachment_type=allure.attachment_type.TEXT)
            logger.info(f"响应时间断言成功: {response_time:.2f}ms")
        except AssertionError as e:
            allure.attach(f"❌ 响应时间断言失败: {str(e)}", name="响应时间断言", attachment_type=allure.attachment_type.TEXT)
            logger.error(f"响应时间断言失败: {str(e)}")
            raise
        
        return self
    
    def get_json_value(self, json_path: str) -> Any:
        """
        获取JSON响应中指定路径的值
        
        Args:
            json_path: JSON路径表达式（相对于响应body，如：data.list[0].id）
            
        Returns:
            Any: 指定路径的值
        """
        if self.json_data is None:
            raise ValueError("响应不是有效的JSON格式")
        
        # 清理路径：移除首尾空白和引号
        json_path = json_path.strip().strip('"').strip("'")
        
        # 确保 json_path 以 $ 开头（jsonpath 库要求）
        if not json_path.startswith('$'):
            json_path = '$.' + json_path.lstrip('.')
        
        # 从响应的 body（json_data）开始提取
        values = jsonpath(self.json_data, json_path)
        if values is False:
            # 提供更详细的错误信息，帮助调试
            try:
                # 尝试检查路径的父路径是否存在
                path_parts = json_path.lstrip('$.').split('.')
                if len(path_parts) > 1:
                    # 检查父路径
                    parent_path = '$.' + '.'.join(path_parts[:-1])
                    parent_values = jsonpath(self.json_data, parent_path)
                    if parent_values is False:
                        raise ValueError(
                            f'JSON路径 "{json_path}" 不存在。'
                            f'父路径 "{parent_path}" 也不存在。'
                            f'响应数据结构: {json.dumps(self.json_data, ensure_ascii=False, indent=2)[:500]}'
                        )
                    elif isinstance(parent_values[0], list) and len(parent_values[0]) == 0:
                        raise ValueError(
                            f'JSON路径 "{json_path}" 不存在。'
                            f'数组 "{parent_path}" 为空，无法访问索引 [0]。'
                        )
                    else:
                        raise ValueError(
                            f'JSON路径 "{json_path}" 不存在。'
                            f'父路径 "{parent_path}" 存在，值为: {json.dumps(parent_values[0], ensure_ascii=False)[:200]}'
                        )
                else:
                    raise ValueError(
                        f'JSON路径 "{json_path}" 不存在。'
                        f'响应数据结构: {json.dumps(self.json_data, ensure_ascii=False, indent=2)[:500]}'
                    )
            except Exception:
                # 如果调试信息生成失败，使用简单错误信息
                raise ValueError(f'JSON路径 "{json_path}" 不存在')
        
        return values[0] if len(values) == 1 else values


def assert_response(response: Union[Dict, Any]) -> ResponseAssertion:
    """
    创建响应断言对象的便捷方法
    
    Args:
        response: 响应对象，可以是：
            - 字典格式: {'status_code': int, 'headers': dict, 'json': dict, 'text': str}
            - requests.Response对象: 会自动转换为字典格式
        
    Returns:
        ResponseAssertion: 断言对象
    
    示例:
        # 使用字典格式响应
        response_dict = {'status_code': 200, 'json': {'code': 0}}
        assert_response(response_dict).assert_status_code(200).assert_json_value('code', 0)
        
        # 使用requests.Response对象
        response = requests.get('https://api.example.com')
        assert_response(response).assert_status_code(200).assert_json_key_exists('data')
    """
    # 如果是requests.Response对象，转换为字典格式
    if hasattr(response, 'status_code') and hasattr(response, 'json'):
        import requests
        if isinstance(response, requests.Response):
            response_dict = {
                'status_code': response.status_code,
                'headers': dict(response.headers),
                'json': response.json() if response.content else {},
                'text': response.text,
                '_response_obj': response  # 保存原始对象用于响应时间等
            }
            return ResponseAssertion(response_dict)
    
    # 如果已经是字典格式，直接使用
    return ResponseAssertion(response)
