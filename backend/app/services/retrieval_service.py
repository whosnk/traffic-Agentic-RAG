# app/services/retrieval_service.py
# 知识库检索服务：文档入库解析 + FAISS/BM25 混合检索 + Rerank 精排
import logging
import os
import re
import shutil
import tempfile
from typing import List, Optional

import jieba

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from pypdf import PdfReader, PdfWriter
from rank_bm25 import BM25Okapi
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import SystemConfig, AIModelConstants
from app.db.session import SessionLocal
from app.models import User
from app.models.knowledge import KnowledgeDoc
from app.services.ai_providers import AliyunEmbeddingWrapper, AliyunReranker
from app.services.config_service import ConfigService

os.environ["ANONYMIZED_TELEMETRY"] = "False"
logger = logging.getLogger("RetrievalService")


class RetrievalService:
    def __init__(self, db: Session, current_user: Optional[User] = None):
        self.db = db
        emb_cfg = ConfigService.get_active_config(db, "embedding")
        if not emb_cfg:
            raise Exception("Embedding 配置缺失")

        user_prefs = current_user.ai_preferences if (current_user and current_user.ai_preferences) else {}
        final_emb_model = user_prefs.get("embed_model") or emb_cfg.model_name
        final_emb_key = user_prefs.get("embed_key") or emb_cfg.api_key

        self.custom_embeddings = AliyunEmbeddingWrapper(final_emb_model, final_emb_key, emb_cfg.base_url)
        self.reranker = AliyunReranker(final_emb_key, emb_cfg.base_url)

        self.index_path = settings.FAISS_INDEX_DIR_ABS
        self.vector_db = None
        if os.path.exists(os.path.join(self.index_path, "index.faiss")):
            self.vector_db = FAISS.load_local(self.index_path, self.custom_embeddings,
                                              allow_dangerous_deserialization=True)

        self.bm25_instance = None
        self.bm25_corpus = []
        self._init_bm25()

    @property
    def has_index(self) -> bool:
        return self.vector_db is not None

    def embed_query(self, text: str) -> List[float]:
        return self.custom_embeddings.embed_query(text)

    @staticmethod
    def strict_clean(text: str) -> str:
        if not text:
            return ""
        text = re.sub(r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]', '', text)
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'(?<=\d)\s+(?=[a-zA-Z])', '', text)
        text = re.sub(r'(?<=[a-zA-Z])\s+(?=/)', '', text)
        text = re.sub(r'(?<=/)\s+(?=[a-zA-Z])', '', text)
        return text.strip()

    def _init_bm25(self):
        try:
            docs = self.db.query(KnowledgeDoc).all()
            all_texts = []
            for doc in docs:
                if doc.parsed_content and isinstance(doc.parsed_content, list):
                    all_texts.extend(doc.parsed_content)
                else:
                    logger.warning(f"文档 {doc.filename} 没有 parsed_content 缓存，已跳过。")

            if all_texts:
                self.bm25_corpus = all_texts
                tokenized_corpus = [list(jieba.cut(text)) for text in all_texts]
                self.bm25_instance = BM25Okapi(tokenized_corpus)
                logger.info(f"⚡ BM25 极速构建完成，共挂载 {len(all_texts)} 条片段")
            else:
                logger.warning("BM25 初始化为空，知识库没有可用文本")
        except Exception as e:
            logger.error(f"BM25 初始化失败: {e}")

    def hybrid_search(self, search_query: str) -> List[str]:
        """FAISS 稠密 + BM25 稀疏双路召回 -> Rerank 精排 -> 阈值截断（防幻觉熔断）"""
        if not self.vector_db:
            return []

        faiss_docs = self.vector_db.similarity_search(search_query, k=40)
        bm25_docs = []
        if self.bm25_instance:
            tokenized_query = list(jieba.cut(search_query))
            scores = self.bm25_instance.get_scores(tokenized_query)
            top_n = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:20]
            bm25_docs = [Document(page_content=self.bm25_corpus[i]) for i in top_n if scores[i] > 0]

        candidates = {}
        for d in faiss_docs + bm25_docs:
            if d.page_content not in candidates:
                candidates[d.page_content] = d.page_content
        candidate_list = list(candidates.values())

        logger.info(f"🎯[Rerank] 正在对 {len(candidate_list)} 个片段进行精排...")

        final_docs = []
        try:
            rerank_results = self.reranker.rerank(search_query, candidate_list, top_n=10)
            for res in rerank_results:
                score = res.get('relevance_score', -100)
                idx = res.get('index')
                if score < AIModelConstants.DEFAULT_SCORE_THRESHOLD:
                    continue
                final_docs.append(candidate_list[idx])
        except Exception as e:
            logger.warning(f"Rerank 异常 (降级为召回前5): {e}")
            final_docs = candidate_list[:5]

        return final_docs

    # ==========================================================
    # 文档解析与入库
    # ==========================================================

    def _process_document_advanced(self, file_path: str, ext: str) -> list:
        logger.info(f"👁️ [解析路由] 启动文档解析: {file_path} (格式: {ext})")
        md_text = ""

        if ext == 'pdf':
            from docling.document_converter import DocumentConverter
            converter = DocumentConverter()

            reader = PdfReader(file_path)
            total_pages = len(reader.pages)
            batch_size = 5

            logger.info(f"📄 PDF 共 {total_pages} 页，将分 {(total_pages // batch_size) + 1} 批进行解析...")

            for i in range(0, total_pages, batch_size):
                writer = PdfWriter()
                for j in range(i, min(i + batch_size, total_pages)):
                    writer.add_page(reader.pages[j])

                with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
                    writer.write(tmp.name)
                    tmp_path = tmp.name

                try:
                    result = converter.convert(tmp_path)
                    md_text += result.document.export_to_markdown() + "\n\n"
                    logger.info(f"   ⏳ 进度：已解析 {min(i + batch_size, total_pages)} / {total_pages} 页")
                finally:
                    if os.path.exists(tmp_path):
                        os.remove(tmp_path)
            # 去除因为物理分页导致的一句话被切断的现象 (结尾没有句号等标点，直接跟着换行)
            md_text = re.sub(r'([^\.。：:；;!！?？>])\n+([^\n#*-])', r'\1\2', md_text)
        elif ext == 'txt':
            logger.info("📄 检测到 TXT 文件，采用极速纯文本读取...")
            try:
                with open(file_path, 'r', encoding='utf-8') as f:
                    md_text = f.read()
            except UnicodeDecodeError:
                with open(file_path, 'r', encoding='gbk') as f:
                    md_text = f.read()
        else:
            from docling.document_converter import DocumentConverter
            converter = DocumentConverter()
            result = converter.convert(file_path)
            md_text = result.document.export_to_markdown()

        headers_to_split_on = [("#", "章"), ("##", "节"), ("###", "条"), ("####", "款")]
        md_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on, strip_headers=False)
        md_splits = md_splitter.split_text(md_text)

        text_splitter = RecursiveCharacterTextSplitter(chunk_size=AIModelConstants.CHUNK_SIZE,
                                                       chunk_overlap=AIModelConstants.CHUNK_OVERLAP)
        final_splits = text_splitter.split_documents(md_splits)

        valid_texts = []
        for split in final_splits:
            hierarchy = [split.metadata[h] for h in ["章", "节", "条", "款"] if h in split.metadata]
            path_str = " > ".join(hierarchy) if hierarchy else "通用正文"

            content = split.page_content.strip()
            if "目 次" in path_str or "........" in content:
                continue
            content = re.sub(r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]', '', content)

            if len(content) < 15:
                continue

            clause_match = re.search(r'第[一-龥\d]+条', content)
            clause_num = clause_match.group() if clause_match else "明细条款"

            enriched_text = f"【章节】: {path_str} | 【{clause_num}】\n{content}"
            valid_texts.append(enriched_text)

        logger.info(f"✅[解析完成] 共提取 {len(valid_texts)} 个语义富化块。")
        return valid_texts

    def _add_to_indexes(self, valid_texts: list):
        if self.vector_db is None:
            self.vector_db = FAISS.from_texts(valid_texts, self.custom_embeddings)
        else:
            self.vector_db.add_texts(valid_texts)
        self.vector_db.save_local(self.index_path)

        self.bm25_corpus.extend(valid_texts)
        tokenized_corpus = [list(jieba.cut(text)) for text in self.bm25_corpus]
        self.bm25_instance = BM25Okapi(tokenized_corpus)

    def async_process_and_store(self, file_path: str, ext: str, doc_id: int):
        db = SessionLocal()
        try:
            valid_texts = self._process_document_advanced(file_path, ext)
            if not valid_texts:
                logger.warning(f"文档 {doc_id} 未提取到有效文本")
                return

            self._add_to_indexes(valid_texts)

            doc = db.query(KnowledgeDoc).filter_by(id=doc_id).first()
            if doc:
                doc.chunk_count = len(valid_texts)
                doc.parsed_content = valid_texts
                db.commit()
                logger.info(f"🎉 异步任务完成！文档ID:{doc_id} 已成功存入 {len(valid_texts)} 个切片。")
        except Exception as e:
            logger.error(f"❌ 异步解析任务崩溃: {e}")
        finally:
            db.close()

    def ingest_knowledge(self, file_upload_object, filename: str) -> list:
        logger.info(f"🚀 [知识入库] 接收文件: {filename}")
        upload_path = settings.UPLOAD_DIR
        os.makedirs(upload_path, exist_ok=True)
        file_save_path = os.path.join(upload_path, filename)

        with open(file_save_path, "wb") as buffer:
            shutil.copyfileobj(file_upload_object.file, buffer)

        try:
            ext = filename.split('.')[-1].lower()
            valid_texts = self._process_document_advanced(file_save_path, ext)
        except Exception as e:
            logger.error(f"文档解析失败: {e}")
            raise Exception(f"文档解析失败: {str(e)}")

        if not valid_texts:
            raise Exception("文档解析后没有提取到有效语义文本")

        self._add_to_indexes(valid_texts)
        return valid_texts
