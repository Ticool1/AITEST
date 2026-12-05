# -*- coding: utf-8 -*-
"""用例 SQL 和平台库共用的数据库连接。"""
import pymysql
from typing import Dict, Any, Optional
from common.logger import get_logger

try:
    import psycopg2
    from psycopg2.extras import DictCursor as PgDictCursor
except Exception:  # pragma: no cover - 可选依赖
    psycopg2 = None
    PgDictCursor = None

logger = get_logger(__name__)


class DatabaseManager:
    """数据库管理器 - 管理单个数据库连接"""
    
    def __init__(self, config: Dict[str, Any], project: str = None, env: str = None):
        """
        初始化数据库管理器
        
        Args:
            config: 数据库配置字典
            project: 项目名称（用于日志）
            env: 环境名称（用于日志）
        """
        self.config = config
        self.project = project
        self.env = env
        self.logger = logger
        self.connection = None
        self._connect()
    
    def _connect(self):
        """建立数据库连接"""
        try:
            engine = self.config.get('engine', 'mysql')
            if engine in ('postgresql', 'postgres', 'psql'):
                if psycopg2 is None:
                    raise ImportError("未安装 psycopg2/psycopg2-binary，无法连接 PostgreSQL")
                self.connection = psycopg2.connect(
                    host=self.config.get('host', 'localhost'),
                    port=int(self.config.get('port', 5432)),
                    user=self.config.get('user', 'postgres'),
                    password=self.config.get('password', ''),
                    dbname=self.config.get('database', ''),
                    cursor_factory=PgDictCursor,
                )
                self.connection.autocommit = True
            else:
                self.connection = pymysql.connect(
                    host=self.config.get('host', 'localhost'),
                    port=int(self.config.get('port', 3306)),
                    user=self.config.get('user', 'root'),
                    password=self.config.get('password', ''),
                    database=self.config.get('database', ''),
                    charset=self.config.get('charset', 'utf8mb4'),
                    autocommit=True,
                    cursorclass=pymysql.cursors.DictCursor,
                )
            self.logger.info(f"数据库连接成功: {self.config.get('host')}/{self.config.get('database')}")
        except Exception as e:
            self.logger.error(f"数据库连接失败: {str(e)}")
            raise
    
    def execute_query(self, sql: str, params: Optional[tuple] = None):
        """
        执行查询
        
        Args:
            sql: SQL查询语句
            params: 查询参数（元组）
        
        Returns:
            查询结果列表
        """
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(sql, params)
                return list(cursor.fetchall())
        except Exception as e:
            self.logger.error(f"查询执行失败: {sql}, 错误: {str(e)}")
            raise
    
    def execute_query_one(self, sql: str, params: Optional[tuple] = None):
        """
        执行查询，返回单条记录
        
        Args:
            sql: SQL查询语句
            params: 查询参数（元组）
        
        Returns:
            单条查询结果
        """
        try:
            with self.connection.cursor() as cursor:
                cursor.execute(sql, params)
                return cursor.fetchone()
        except Exception as e:
            self.logger.error(f"查询执行失败: {sql}, 错误: {str(e)}")
            raise
    
    def update(self, sql: str, params: Optional[tuple] = None) -> int:
        """
        执行更新/插入/删除
        
        Args:
            sql: SQL语句
            params: 参数（元组）
        
        Returns:
            受影响的行数
        """
        try:
            with self.connection.cursor() as cursor:
                affected = cursor.execute(sql, params)
                self.connection.commit()
                return affected
        except Exception as e:
            self.logger.error(f"更新执行失败: {sql}, 错误: {str(e)}")
            self.connection.rollback()
            raise
    
    def executemany(self, sql: str, params_list: list) -> int:
        """
        批量执行更新类语句
        
        Args:
            sql: SQL语句
            params_list: 参数列表
        
        Returns:
            受影响的总行数
        """
        try:
            with self.connection.cursor() as cursor:
                affected = cursor.executemany(sql, params_list)
                self.connection.commit()
                return affected
        except Exception as e:
            self.logger.error(f"批量执行失败: {sql}, 错误: {str(e)}")
            self.connection.rollback()
            raise

    def execute_scalar(self, sql: str, params: Optional[tuple] = None):
        """
        执行查询并返回第一行第一列（常用于 count/sum 等聚合）。
        """
        row = self.execute_query_one(sql, params)
        if row is None:
            return None
        if isinstance(row, dict):
            return next(iter(row.values()), None)
        if isinstance(row, (list, tuple)):
            return row[0] if row else None
        return row
    
    def close(self):
        """关闭连接"""
        if self.connection:
            try:
                self.connection.close()
                self.logger.info(f"数据库连接已关闭: {self.config.get('host')}/{self.config.get('database')}")
            except Exception as e:
                self.logger.error(f"关闭数据库连接失败: {str(e)}")


