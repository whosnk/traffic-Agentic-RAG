# app/models/cache.py
from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, JSON

from app.db.base import Base


class SemanticCacheEntry(Base):
    """语义缓存条目：替代原 Redis 语义缓存，随 SQLite 持久化"""
    __tablename__ = "semantic_cache"
    id = Column(Integer, primary_key=True, index=True)
    query_text = Column(Text)          # 触发缓存的原始检索问题
    vector = Column(JSON)              # 问题的 Embedding 向量
    answer = Column(Text)              # 缓存的完整回答
    sources = Column(JSON, nullable=True)  # 回答引用的资料切片
    created_at = Column(DateTime, default=datetime.now)


class MetricCounter(Base):
    """运行指标计数器：替代原 Redis metrics:* 键"""
    __tablename__ = "metric_counters"
    name = Column(String(50), primary_key=True)
    value = Column(Integer, default=0)
