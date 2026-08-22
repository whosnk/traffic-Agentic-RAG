# app/services/local_cache.py
# 进程内语义缓存 + 指标计数：替代原 Redis 方案，持久化到 SQLite
import logging
import threading

import numpy as np

from app.core.constants import ChatConstants
from app.db.session import SessionLocal
from app.models.cache import SemanticCacheEntry, MetricCounter

logger = logging.getLogger("LocalCache")


class SemanticCache:
    """语义缓存：向量常驻内存做余弦匹配，条目落 SQLite 保证重启不丢"""
    _lock = threading.Lock()
    _loaded = False
    _vectors = None   # np.ndarray, shape (n, dim)
    _entries = []     # [(answer, sources), ...] 与 _vectors 行对齐

    @classmethod
    def _ensure_loaded(cls):
        if cls._loaded:
            return
        with cls._lock:
            if cls._loaded:
                return
            db = SessionLocal()
            try:
                rows = db.query(SemanticCacheEntry).all()
                vecs, entries = [], []
                for row in rows:
                    if row.vector:
                        vecs.append(np.asarray(row.vector, dtype=np.float32))
                        entries.append((row.answer, row.sources or []))
                cls._vectors = np.vstack(vecs) if vecs else None
                cls._entries = entries
                cls._loaded = True
                logger.info(f"语义缓存已加载 {len(entries)} 条历史条目")
            except Exception as e:
                logger.warning(f"语义缓存加载失败（首次运行属正常）: {e}")
                cls._vectors, cls._entries, cls._loaded = None, [], True
            finally:
                db.close()

    @classmethod
    def lookup(cls, query_vector, threshold=ChatConstants.CACHE_SIM_THRESHOLD):
        cls._ensure_loaded()
        with cls._lock:
            if cls._vectors is None or not cls._entries:
                return None, None
            q = np.asarray(query_vector, dtype=np.float32)
            if q.shape[0] != cls._vectors.shape[1]:
                # 换过 Embedding 模型导致维度不一致，视为未命中
                return None, None
            q_norm = np.linalg.norm(q)
            if q_norm == 0:
                return None, None
            sims = cls._vectors @ q / (np.linalg.norm(cls._vectors, axis=1) * q_norm + 1e-10)
            best = int(np.argmax(sims))
            if sims[best] > threshold:
                return cls._entries[best]
            return None, None

    @classmethod
    def store(cls, query_text, query_vector, answer, sources):
        cls._ensure_loaded()
        db = SessionLocal()
        try:
            db.add(SemanticCacheEntry(
                query_text=query_text,
                vector=[float(v) for v in query_vector],
                answer=answer,
                sources=sources or []
            ))
            db.commit()
        except Exception as e:
            db.rollback()
            logger.error(f"语义缓存写入失败: {e}")
            return
        finally:
            db.close()

        with cls._lock:
            vec = np.asarray(query_vector, dtype=np.float32).reshape(1, -1)
            if cls._vectors is None:
                cls._vectors = vec
            elif vec.shape[1] == cls._vectors.shape[1]:
                cls._vectors = np.vstack([cls._vectors, vec])
            else:
                return
            cls._entries.append((answer, sources or []))


class Metrics:
    """轻量计数器：total_queries / cache_hits 等"""

    @staticmethod
    def incr(name: str, amount: int = 1):
        db = SessionLocal()
        try:
            row = db.get(MetricCounter, name)
            if row is None:
                db.add(MetricCounter(name=name, value=amount))
            else:
                row.value = (row.value or 0) + amount
            db.commit()
        except Exception as e:
            db.rollback()
            logger.warning(f"指标 {name} 更新失败: {e}")
        finally:
            db.close()

    @staticmethod
    def get(db, name: str) -> int:
        try:
            row = db.get(MetricCounter, name)
            return int(row.value) if row and row.value else 0
        except Exception:
            return 0
